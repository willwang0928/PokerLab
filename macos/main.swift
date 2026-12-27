// PokerLab.app: a window around the ordinary PokerLab server.
//
// It starts `python -m pokerlab` (the same server and compiled frontend as the website),
// shows it in macOS's own web view, and stops it on quit. No game logic lives here.
// Built and installed by macos/build.sh; see docs/mac-app.md.

import AppKit
import WebKit

let info = Bundle.main.infoDictionary ?? [:]
let appName = info["CFBundleName"] as? String ?? "PokerLab"
// Fixed: the web view stores progress per address, so another port would look empty.
let port = info["PokerLabPort"] as? Int ?? 8917
let python = info["PokerLabPython"] as? String ?? "/usr/bin/python3"
let site = URL(string: "http://localhost:\(port)/")!
// Where the development website runs, and so where a browser keeps earlier progress.
let browserPort = 5173

let library = FileManager.default.urls(for: .libraryDirectory, in: .userDomainMask)[0]
let dataDir = library.appendingPathComponent("Application Support/\(appName)")
let logDir = library.appendingPathComponent("Logs/\(appName)")

/// Notes when and why the app opens, waits and closes, in app.log beside the server's log.
/// Survives restarts; about 100 KB are kept, in two files.
func note(_ text: String) {
    let file = logDir.appendingPathComponent("app.log")
    let fm = FileManager.default
    try? fm.createDirectory(at: logDir, withIntermediateDirectories: true)
    if let size = (try? fm.attributesOfItem(atPath: file.path))?[.size] as? Int, size > 50_000 {
        let old = logDir.appendingPathComponent("app.previous.log")
        try? fm.removeItem(at: old)
        try? fm.moveItem(at: file, to: old)
    }
    if !fm.fileExists(atPath: file.path) { fm.createFile(atPath: file.path, contents: nil) }
    guard let out = try? FileHandle(forWritingTo: file) else { return }
    defer { try? out.close() }
    let f = ISO8601DateFormatter()
    f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    _ = try? out.seekToEnd()
    try? out.write(contentsOf: Data("\(f.string(from: Date())) [\(getpid())] \(text)\n".utf8))
}

/// One `python -m pokerlab` process.
final class Server {
    let process = Process()
    let log: URL
    private let lifeline = Pipe()  // closes when this app ends, however it ends
    var onExit: (() -> Void)?
    private let ended = DispatchGroup()

    init(port: Int, log name: String) throws {
        let fm = FileManager.default
        try fm.createDirectory(at: dataDir, withIntermediateDirectories: true,
                               attributes: [.posixPermissions: 0o700])
        try fm.createDirectory(at: logDir, withIntermediateDirectories: true)
        // Only this run's log and the one before are kept.
        log = logDir.appendingPathComponent("\(name).log")
        let old = logDir.appendingPathComponent("\(name).previous.log")
        try? fm.removeItem(at: old)
        try? fm.moveItem(at: log, to: old)
        fm.createFile(atPath: log.path, contents: nil)
        let out = try FileHandle(forWritingTo: log)

        let res = Bundle.main.resourceURL!
        process.executableURL = URL(fileURLWithPath: python)
        process.arguments = ["-s", "-P", "-m", "pokerlab"]
        process.currentDirectoryURL = dataDir
        let own = ProcessInfo.processInfo.environment
        process.environment = [
            "HOME": NSHomeDirectory(),
            "PATH": "/usr/bin:/bin",
            "TMPDIR": own["TMPDIR"] ?? "/tmp",
            "LANG": "en_US.UTF-8",
            "PYTHONPATH": res.appendingPathComponent("python").path,
            "PYTHONDONTWRITEBYTECODE": "1",  // the app bundle is never changed at run time
            "PYTHONUNBUFFERED": "1",
            "POKERLAB_HOST": "127.0.0.1",  // this Mac only
            "POKERLAB_PORT": String(port),
            "POKERLAB_STATIC_DIR": res.appendingPathComponent("frontend").path,
            "POKERLAB_DATA_DIR": dataDir.path,
            "POKERLAB_CORS_ORIGINS": "",
            "POKERLAB_EXIT_WITH_STDIN": "1",
            "POKERLAB_AUTO_BACKUP_HOURS": "24",
            "POKERLAB_ACCESS_LOG": "0",
            "POKERLAB_STAGES": "1",  // print each startup step, for the loading screen
        ]
        process.standardInput = lifeline
        process.standardOutput = out
        process.standardError = out
        ended.enter()
        process.terminationHandler = { [weak self, ended] p in
            note("\(name) server \(p.processIdentifier) ended, \(p.terminationReason == .exit ? "exit code" : "signal") \(p.terminationStatus)")
            ended.leave()
            DispatchQueue.main.async { self?.onExit?() }
        }
        do { try process.run() } catch { ended.leave(); throw error }
        note("\(name) server \(process.processIdentifier) started on port \(port)")
    }

    var hasEnded: Bool { ended.wait(timeout: .now()) == .success }

    /// Ask it to stop (it finishes its writes), and insist after 12 seconds. Nothing here
    /// uses the main queue, which can be blocked while the app is quitting.
    func stop() {
        onExit = nil
        process.terminate()
        DispatchQueue.global().asyncAfter(deadline: .now() + 12) { [self] in
            if !hasEnded { kill(process.processIdentifier, SIGKILL) }
        }
    }
}

func portIsTaken(_ port: Int) -> Bool {
    let fd = socket(AF_INET, SOCK_STREAM, 0)
    defer { close(fd) }
    var addr = sockaddr_in()
    addr.sin_family = sa_family_t(AF_INET)
    addr.sin_port = in_port_t(port).bigEndian
    addr.sin_addr.s_addr = inet_addr("127.0.0.1")
    return withUnsafePointer(to: &addr) {
        $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
            connect(fd, $0, socklen_t(MemoryLayout<sockaddr_in>.size)) == 0
        }
    }
}

final class App: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate, WKScriptMessageHandler {
    var window: NSWindow!
    var web: WKWebView!
    let splash = Splash(frame: .zero)
    var server: Server?
    var browserServer: Server?
    var quitting = false
    var quitReason = "asked to quit (menu, Dock, log-out or another program)"
    var sigterm: DispatchSourceSignal?

    func applicationDidFinishLaunching(_: Notification) {
        // A second copy would fight over the port and the database: show the first.
        let me = NSRunningApplication.current
        if let id = Bundle.main.bundleIdentifier,
           let other = NSRunningApplication.runningApplications(withBundleIdentifier: id)
               .first(where: { $0 != me && !$0.isTerminated }) {
            note("already open as \(other.processIdentifier); showing that one")
            other.activate()
            exit(0)
        }
        signal(SIGTERM, SIG_IGN)  // `kill` (used by the updater) quits in the normal way
        sigterm = DispatchSource.makeSignalSource(signal: SIGTERM, queue: .main)
        sigterm?.setEventHandler { self.quitReason = "SIGTERM"; NSApp.terminate(nil) }
        sigterm?.resume()

        note("opened, version \(info["CFBundleVersion"] as? String ?? "?")")
        NSApp.mainMenu = makeMenu()
        makeWindow()
        start(attempt: 0)
        #if TEST_HOOK
        after(0.9) { self.picture("splash.png") }
        // "again" in the data folder presses Try Again once the problem is shown.
        Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { _ in
            let f = dataDir.appendingPathComponent("again")
            if FileManager.default.fileExists(atPath: f.path) { try? FileManager.default.removeItem(at: f); self.splash.press(0) }
        }
        #endif
    }

    // MARK: starting

    func start(attempt: Int) {
        if quitting { return }
        // After a crash the old server needs a moment to notice and go away.
        if portIsTaken(port) {
            if attempt == 0 { note("port \(port) is taken; waiting for it") }
            if attempt == 1 { splash.say("Waiting for the last session to close") }
            if attempt < 60 { return after(0.25) { self.start(attempt: attempt + 1) } }
            return fail("Another program is using port \(port).", "Quit it (or restart the Mac), then open \(appName) again.")
        }
        guard FileManager.default.isExecutableFile(atPath: python) else {
            return fail("Python was not found.", "\(appName) was built for \(python), which is gone. Run “make app” in the PokerLab folder to rebuild it.")
        }
        do {
            let s = try Server(port: port, log: "server")
            s.onExit = { [weak self] in self?.serverStopped() }
            server = s
            splash.reset()
            waitUntilReady(s, until: Date() + 60)
        } catch {
            fail("PokerLab could not be started.", error.localizedDescription)
        }
    }

    func waitUntilReady(_ s: Server, until deadline: Date) {
        let printed = (try? String(contentsOf: s.log, encoding: .utf8)) ?? ""
        for stage in Stage.allCases { if let w = stage.word, printed.contains("stage \(w)\n") { splash.reached(stage) } }
        var request = URLRequest(url: site.appendingPathComponent("api/health"))
        request.timeoutInterval = 2
        URLSession.shared.dataTask(with: request) { _, response, _ in
            DispatchQueue.main.async {
                guard s === self.server, s.process.isRunning, !self.quitting else { return }
                if (response as? HTTPURLResponse)?.statusCode == 200 {
                    self.splash.reached(.data)
                    note("server is ready")
                    self.web.load(URLRequest(url: site))
                } else if Date() > deadline {
                    self.fail("PokerLab is taking too long to start.", "Details are in the log.")
                } else {
                    self.after(0.05) { self.waitUntilReady(s, until: deadline) }
                }
            }
        }.resume()
    }

    func serverStopped() {
        if quitting { return }
        server = nil
        fail("The PokerLab server stopped.", "Saved progress is safe; a hand in play is lost.")
    }

    func fail(_ title: String, _ text: String) {
        note("problem shown: \(title) \(text)")
        web.isHidden = true
        // A server that is still there would hold the port against the next one.
        server?.stop()
        server = nil
        splash.problem(title, text, [
            ("Try Again", { [weak self] in self?.splash.reset(); self?.start(attempt: 0) }),
            ("Show Log", { [weak self] in self?.showLogs(nil) }),
            ("Quit", { NSApp.terminate(nil) }),
        ])
        #if TEST_HOOK
        after(0.5) { self.picture("problem.png") }
        #endif
    }

    // MARK: quitting

    func applicationShouldTerminateAfterLastWindowClosed(_: NSApplication) -> Bool {
        quitReason = "its window was closed"
        return true
    }

    func applicationShouldTerminate(_: NSApplication) -> NSApplication.TerminateReply {
        if quitting { return .terminateLater }
        quitting = true
        note("closing: \(quitReason)")
        window?.orderOut(nil)
        let servers = [server, browserServer].compactMap { $0 }.filter { !$0.hasEnded }
        servers.forEach { $0.stop() }
        // Common modes: the run loop is in a modal mode while a reply is pending.
        let wait = Timer(timeInterval: 0.05, repeats: true) { t in
            if servers.allSatisfy(\.hasEnded) { t.invalidate(); NSApp.reply(toApplicationShouldTerminate: true) }
        }
        RunLoop.main.add(wait, forMode: .common)
        RunLoop.main.add(wait, forMode: .modalPanel)
        return .terminateLater
    }

    // MARK: window

    func makeWindow() {
        let config = WKWebViewConfiguration()
        config.userContentController.add(self, name: "pokerlab")  // the page says "ready"
        web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = self
        web.uiDelegate = self
        web.isHidden = true
        web.autoresizingMask = [.width, .height]
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1400, height: 900),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = appName
        window.minSize = NSSize(width: 480, height: 600)
        window.isReleasedWhenClosed = false
        window.appearance = NSAppearance(named: .darkAqua)
        window.backgroundColor = NSColor(red: 0.02, green: 0.03, blue: 0.06, alpha: 1)
        let content = window.contentView!
        web.frame = content.bounds
        splash.frame = content.bounds
        content.addSubview(web)
        content.addSubview(splash)
        window.center()
        window.setFrameAutosaveName("main")
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func webView(_: WKWebView, didFinish _: WKNavigation!) {
        web.isHidden = false
        window.makeFirstResponder(web)  // so F, C, R and Space work at once
        // In case the page never says it is ready.
        after(3) { if !self.web.isHidden, self.server != nil { self.splash.finish() } }
        #if TEST_HOOK
        runTestScript()
        #endif
    }

    /// The page has drawn its first screen.
    func userContentController(_: WKUserContentController, didReceive message: WKScriptMessage) {
        if message.body as? String == "ready", server != nil { web.isHidden = false; splash.finish() }
    }

    func webView(_: WKWebView, didFailProvisionalNavigation _: WKNavigation!, withError error: Error) {
        // Not a failure: a link that was opened elsewhere, or a download.
        if quitting || server == nil || (error as NSError).code == NSURLErrorCancelled || !web.isHidden { return }
        fail("PokerLab could not open its page.", error.localizedDescription)
    }

    func webViewWebContentProcessDidTerminate(_ web: WKWebView) {
        note("the page's process ended; loading it again")
        web.reload()
    }

    // Links to other sites open in the browser; "download" links are saved.
    func webView(_: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if action.shouldPerformDownload { return decisionHandler(.download) }
        guard let url = action.request.url, url.scheme == "http" || url.scheme == "https",
              url.host != site.host || url.port != site.port else { return decisionHandler(.allow) }
        NSWorkspace.shared.open(url)
        decisionHandler(.cancel)
    }

    func webView(_: WKWebView, navigationAction _: WKNavigationAction, didBecome download: WKDownload) {
        download.delegate = self
    }

    func download(_: WKDownload, decideDestinationUsing _: URLResponse, suggestedFilename name: String,
                  completionHandler: @escaping (URL?) -> Void) {
        #if TEST_HOOK
        if !FileManager.default.fileExists(atPath: dataDir.appendingPathComponent("panel").path) {
            return completionHandler(dataDir.appendingPathComponent(name))
        }
        #endif
        let panel = NSSavePanel()
        panel.nameFieldStringValue = name
        panel.beginSheetModal(for: window) { answer in
            guard answer == .OK, let url = panel.url else { return completionHandler(nil) }
            try? FileManager.default.removeItem(at: url)  // the panel asked before replacing
            completionHandler(url)
        }
    }

    func webView(_: WKWebView, runOpenPanelWith options: WKOpenPanelParameters, initiatedByFrame _: WKFrameInfo,
                 completionHandler: @escaping ([URL]?) -> Void) {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = options.allowsMultipleSelection
        panel.beginSheetModal(for: window) { completionHandler($0 == .OK ? panel.urls : nil) }
    }

    // MARK: menu

    func makeMenu() -> NSMenu {
        let bar = NSMenu()
        func menu(_ title: String, _ items: [NSMenuItem]) {
            let m = NSMenu(title: title)
            items.forEach(m.addItem)
            let holder = NSMenuItem()
            holder.submenu = m
            bar.addItem(holder)
        }
        func item(_ title: String, _ action: Selector, _ key: String = "", target: AnyObject? = nil) -> NSMenuItem {
            let i = NSMenuItem(title: title, action: action, keyEquivalent: key)
            i.target = target
            return i
        }
        let others = item("Hide Others", #selector(NSApplication.hideOtherApplications(_:)), "h")
        others.keyEquivalentModifierMask = [.command, .option]
        menu(appName, [
            item("About \(appName)", #selector(NSApplication.orderFrontStandardAboutPanel(_:))), .separator(),
            item("Hide \(appName)", #selector(NSApplication.hide(_:)), "h"), others, .separator(),
            item("Quit \(appName)", #selector(NSApplication.terminate(_:)), "q"),
        ])
        menu("File", [
            item("Bring Progress from Browser…", #selector(progressFromBrowser(_:)), target: self),
            item("Show Saved Data in Finder", #selector(showData(_:)), target: self),
            item("Show Logs in Finder", #selector(showLogs(_:)), target: self), .separator(),
            item("Close Window", #selector(NSWindow.performClose(_:)), "w"),
        ])
        menu("Edit", [
            item("Undo", Selector(("undo:")), "z"), item("Redo", Selector(("redo:")), "Z"), .separator(),
            item("Cut", #selector(NSText.cut(_:)), "x"), item("Copy", #selector(NSText.copy(_:)), "c"),
            item("Paste", #selector(NSText.paste(_:)), "v"), item("Select All", #selector(NSText.selectAll(_:)), "a"),
        ])
        let full = item("Enter Full Screen", #selector(NSWindow.toggleFullScreen(_:)), "f")
        full.keyEquivalentModifierMask = [.command, .control]
        menu("Window", [item("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m"), full])
        return bar
    }

    @objc func showData(_: Any?) { NSWorkspace.shared.open(dataDir) }
    @objc func showLogs(_: Any?) { NSWorkspace.shared.open(logDir) }

    /// Browsers keep PokerLab's progress for the address it was played at. This serves
    /// PokerLab at that address again, so the progress can be exported there.
    @objc func progressFromBrowser(_: Any?) {
        let address = "http://localhost:\(browserPort)"
        let a = alert("Bring progress from your browser",
                      "PokerLab will open in your browser at \(address), where earlier progress is kept.\n\n"
                      + "1. In the browser: Progress → Export.\n2. In this window: Progress → Import, and choose that file.\n\n"
                      + "If you used a different browser, open the address there. Nothing is removed from the browser.")
        a.addButton(withTitle: "Open Browser")
        a.addButton(withTitle: "Cancel")
        guard a.runModal() == .alertFirstButtonReturn else { return }
        openBrowserCopy(at: URL(string: address)!)
    }

    func openBrowserCopy(at url: URL) {
        // Already there when the development server is running.
        if !portIsTaken(browserPort) {
            do { browserServer = try Server(port: browserPort, log: "browser") } catch {
                alert("The browser copy could not be started.", error.localizedDescription).runModal()
                return
            }
        }
        func open(_ tries: Int) {
            if portIsTaken(browserPort) { NSWorkspace.shared.open(url) }
            else if tries > 0 { after(0.25) { open(tries - 1) } }
            else { alert("The browser copy did not start.", "Details are in the log.").runModal() }
        }
        open(120)
    }

    // MARK: helpers

    func alert(_ title: String, _ text: String) -> NSAlert {
        let a = NSAlert()
        a.messageText = title
        a.informativeText = text
        return a
    }

    func after(_ s: Double, _ f: @escaping () -> Void) { DispatchQueue.main.asyncAfter(deadline: .now() + s, execute: f) }

    #if TEST_HOOK
    /// The loading screen as it is now (the web view's own snapshot does not include it).
    func picture(_ name: String) {
        let size = splash.bounds.size
        guard let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: Int(size.width), pixelsHigh: Int(size.height),
                                         bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                                         colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0),
              let c = NSGraphicsContext(bitmapImageRep: rep), let layer = splash.layer else { return }
        (layer.presentation() ?? layer).render(in: c.cgContext)
        try? rep.representation(using: .png, properties: [:])?.write(to: dataDir.appendingPathComponent(name))
    }

    // Only in builds made with TEST_HOOK=1: runs <data folder>/test.js in the page and
    // writes its result to test.out.
    func runTestScript() {
        let js = dataDir.appendingPathComponent("test.js")
        guard let code = try? String(contentsOf: js, encoding: .utf8) else { return }
        try? FileManager.default.removeItem(at: js)
        web.callAsyncJavaScript(code, arguments: [:], in: nil, in: .page) { result in
            var text: String
            switch result {
            case let .success(v): text = "\(v)"
            case let .failure(e): text = "ERROR \(e)"
            }
            if text.hasPrefix("BROWSER") { self.openBrowserCopy(at: URL(string: "about:blank")!) }
            if text.hasPrefix("CLICK") {  // "CLICK x y": a real mouse click there
                let xy = text.split(separator: " ").compactMap { Double($0) }
                let at = NSPoint(x: xy[0], y: self.web.bounds.height - xy[1])
                for type in [NSEvent.EventType.leftMouseDown, .leftMouseUp] {
                    self.window.sendEvent(NSEvent.mouseEvent(
                        with: type, location: at, modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime,
                        windowNumber: self.window.windowNumber, context: nil, eventNumber: 0, clickCount: 1, pressure: 1)!)
                }
                self.after(2) {
                    let sheet = self.window.attachedSheet.map { "\(type(of: $0)) \($0.frame.size)" } ?? "none"
                    try? sheet.write(to: dataDir.appendingPathComponent("sheet.out"), atomically: true, encoding: .utf8)
                }
            }
            if text.hasPrefix("CLOSE") { self.window.performClose(nil) }
            self.web.takeSnapshot(with: nil) { image, _ in
                if let t = image?.tiffRepresentation, let png = NSBitmapImageRep(data: t)?.representation(using: .png, properties: [:]) {
                    try? png.write(to: dataDir.appendingPathComponent("test.png"))
                }
                text += "\n"
                try? text.write(to: dataDir.appendingPathComponent("test.out"), atomically: true, encoding: .utf8)
            }
        }
    }
    #endif
}

let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
