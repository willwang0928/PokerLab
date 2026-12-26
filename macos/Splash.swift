// The loading screen: drawn by the app itself, so it is there before the server is.
//
// The bar shows stages that really finished (see `Stage`); between two of them it stands
// still. Nothing here waits: the screen goes as soon as the page has drawn itself.

import AppKit

/// Startup steps in order. `done` is the share of a normal start that has passed once the
/// step is finished, measured on an Intel MacBook.
enum Stage: Int, CaseIterable {
    case launch, python, engine, app, data, page

    var done: CGFloat { [0.04, 0.12, 0.45, 0.75, 0.85, 1.0][rawValue] }
    /// What is happening after this step, until the next one finishes.
    var next: String {
        ["Opening the card room", "Learning the hand rankings", "Preparing your opponents",
         "Opening your saved progress", "Setting the table", ""][rawValue]
    }
    /// The word the server prints when it has finished the step ("stage engine").
    var word: String? { [nil, "python", "engine", "app", nil, nil][rawValue] }
}

final class Splash: NSView {
    private let art = CALayer()
    private let backdrop = CAGradientLayer()
    private let floor = CAGradientLayer()
    private let glow = CAGradientLayer()
    private let track = CALayer()
    private let bar = CAGradientLayer()
    private let status = NSTextField(labelWithString: "")
    private let detail = NSTextField(wrappingLabelWithString: "")
    private let buttons = NSStackView()
    private var actions: [() -> Void] = []
    private var cards: [CALayer] = []
    private let calm = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
    private(set) var stage = Stage.launch

    private let gold = NSColor(red: 0.94, green: 0.79, blue: 0.42, alpha: 1)
    private let barWidth: CGFloat = 280
    private let artSize = CGSize(width: 420, height: 340)

    override init(frame: NSRect) {
        super.init(frame: frame)
        wantsLayer = true
        autoresizingMask = [.width, .height]
        layer!.backgroundColor = NSColor(red: 0.031, green: 0.043, blue: 0.063, alpha: 1).cgColor
        for (g, color) in [(backdrop, NSColor(red: 0.10, green: 0.14, blue: 0.19, alpha: 1)),
                           (floor, NSColor(red: 0.05, green: 0.19, blue: 0.14, alpha: 1))] {
            g.type = .radial
            g.colors = [color.cgColor, color.withAlphaComponent(0).cgColor]
            layer!.addSublayer(g)
        }
        backdrop.startPoint = CGPoint(x: 0.5, y: 1.05); backdrop.endPoint = CGPoint(x: 1.1, y: 0.35)
        floor.startPoint = CGPoint(x: 0.5, y: -0.1); floor.endPoint = CGPoint(x: 1.05, y: 0.5)
        layer!.addSublayer(art)
        drawArt()

        status.font = .systemFont(ofSize: 13, weight: .medium)
        status.textColor = NSColor(white: 0.72, alpha: 1)
        detail.font = .systemFont(ofSize: 13)
        detail.textColor = NSColor(white: 0.72, alpha: 1)
        detail.isHidden = true
        buttons.spacing = 10
        for v in [status, detail, buttons] as [NSView] {
            v.translatesAutoresizingMaskIntoConstraints = false
            addSubview(v)
            v.centerXAnchor.constraint(equalTo: centerXAnchor).isActive = true
        }
        status.alignment = .center; detail.alignment = .center
        NSLayoutConstraint.activate([
            status.topAnchor.constraint(equalTo: centerYAnchor, constant: 142),
            detail.topAnchor.constraint(equalTo: status.bottomAnchor, constant: 8),
            detail.widthAnchor.constraint(lessThanOrEqualToConstant: 440),
            buttons.topAnchor.constraint(equalTo: detail.bottomAnchor, constant: 18),
        ])
        reset()
    }

    required init?(coder _: NSCoder) { fatalError("not used") }

    override func layout() {
        super.layout()
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        backdrop.frame = bounds
        floor.frame = bounds
        art.frame = CGRect(x: (bounds.midX - artSize.width / 2).rounded(), y: (bounds.midY - 125).rounded(),
                           width: artSize.width, height: artSize.height)
        CATransaction.commit()
    }

    // MARK: drawing

    private func drawArt() {
        let scale = NSScreen.main?.backingScaleFactor ?? 2
        let logo = CGPoint(x: artSize.width / 2, y: 236)
        glow.type = .radial
        glow.colors = [gold.withAlphaComponent(0.20).cgColor, gold.withAlphaComponent(0).cgColor]
        glow.startPoint = CGPoint(x: 0.5, y: 0.5); glow.endPoint = CGPoint(x: 1, y: 1)
        glow.frame = CGRect(x: logo.x - 170, y: logo.y - 170, width: 340, height: 340)
        art.addSublayer(glow)

        // Four aces fan out behind the mark.
        for (i, suit) in ["heart", "club", "diamond", "spade"].enumerated() {
            let card = CALayer()
            card.bounds = CGRect(x: 0, y: 0, width: 80, height: 112)
            card.anchorPoint = CGPoint(x: 0.5, y: -0.25)
            card.position = CGPoint(x: logo.x, y: logo.y - 62)
            card.backgroundColor = NSColor(red: 0.96, green: 0.95, blue: 0.92, alpha: 1).cgColor
            card.cornerRadius = 7
            card.borderWidth = 0.5
            card.borderColor = NSColor(white: 0, alpha: 0.25).cgColor
            card.shadowOpacity = 0.45; card.shadowRadius = 9; card.shadowOffset = CGSize(width: 0, height: -4)
            let red = suit == "heart" || suit == "diamond"
            let ink = red ? NSColor(red: 0.78, green: 0.06, blue: 0.18, alpha: 1) : NSColor(white: 0.09, alpha: 1)
            card.addSublayer(text("A", serif(17), ink, CGRect(x: 7, y: 87, width: 20, height: 21), scale, .left))
            card.addSublayer(symbol(suit, ink, CGRect(x: 8, y: 75, width: 10, height: 11), scale))
            let angle = (1.5 - CGFloat(i)) * 0.33
            card.transform = CATransform3DMakeRotation(angle, 0, 0, 1)
            card.setValue(angle, forKey: "fan")
            art.addSublayer(card)
            cards.append(card)
        }

        let tile = CAGradientLayer()
        tile.frame = CGRect(x: logo.x - 44, y: logo.y - 44, width: 88, height: 88)
        tile.colors = [NSColor(red: 0.20, green: 0.83, blue: 0.60, alpha: 1), NSColor(red: 0.02, green: 0.59, blue: 0.41, alpha: 1),
                       NSColor(red: 0.07, green: 0.31, blue: 0.29, alpha: 1)].map(\.cgColor)
        tile.startPoint = CGPoint(x: 0, y: 1); tile.endPoint = CGPoint(x: 1, y: 0)
        tile.cornerRadius = 25
        tile.borderWidth = 1; tile.borderColor = NSColor(white: 1, alpha: 0.22).cgColor
        tile.shadowOpacity = 0.6; tile.shadowRadius = 16; tile.shadowOffset = CGSize(width: 0, height: -8)
        tile.addSublayer(symbol("spade", .white, CGRect(x: 23, y: 21, width: 42, height: 46), scale))
        art.addSublayer(tile)

        art.addSublayer(text("PokerLab", serif(44), NSColor(red: 1, green: 0.98, blue: 0.92, alpha: 1),
                             CGRect(x: 0, y: 76, width: artSize.width, height: 60), scale, .center))
        art.addSublayer(text("HEADS-UP NO-LIMIT HOLD’EM", .systemFont(ofSize: 11, weight: .semibold), gold.withAlphaComponent(0.85),
                             CGRect(x: 0, y: 54, width: artSize.width, height: 16), scale, .center, spacing: 2.4))

        track.frame = CGRect(x: (artSize.width - barWidth) / 2, y: 14, width: barWidth, height: 5)
        track.cornerRadius = 2.5
        track.backgroundColor = NSColor(white: 1, alpha: 0.10).cgColor
        track.masksToBounds = true
        bar.colors = [NSColor(red: 0.77, green: 0.58, blue: 0.23, alpha: 1).cgColor, NSColor(red: 0.98, green: 0.87, blue: 0.56, alpha: 1).cgColor]
        bar.startPoint = CGPoint(x: 0, y: 0.5); bar.endPoint = CGPoint(x: 1, y: 0.5)
        bar.cornerRadius = 2.5
        bar.anchorPoint = CGPoint(x: 0, y: 0)
        bar.bounds = CGRect(x: 0, y: 0, width: 0, height: 5)
        track.addSublayer(bar)
        art.addSublayer(track)
        setAccessibilityElement(true)
        setAccessibilityRole(.progressIndicator)
        setAccessibilityLabel("Starting PokerLab")
    }

    private func serif(_ size: CGFloat) -> NSFont {
        let base = NSFont.systemFont(ofSize: size, weight: .bold)
        return base.fontDescriptor.withDesign(.serif).flatMap { NSFont(descriptor: $0, size: size) } ?? base
    }

    private func text(_ s: String, _ font: NSFont, _ color: NSColor, _ frame: CGRect, _ scale: CGFloat,
                      _ align: CATextLayerAlignmentMode, spacing: CGFloat = 0) -> CATextLayer {
        let t = CATextLayer()
        t.string = NSAttributedString(string: s, attributes: [.font: font, .foregroundColor: color, .kern: spacing])
        t.frame = frame; t.alignmentMode = align; t.contentsScale = scale
        return t
    }

    private func symbol(_ suit: String, _ color: NSColor, _ frame: CGRect, _ scale: CGFloat) -> CALayer {
        let l = CALayer()
        l.frame = frame; l.contentsScale = scale; l.contentsGravity = .resizeAspect
        if let image = NSImage(systemSymbolName: "suit.\(suit).fill", accessibilityDescription: nil)?
            .withSymbolConfiguration(.init(pointSize: frame.height, weight: .regular)) {
            l.contents = NSImage(size: image.size, flipped: false) { r in
                image.draw(in: r)
                color.set()
                r.fill(using: .sourceAtop)
                return true
            }.layerContents(forContentsScale: scale)
        }
        return l
    }

    // MARK: progress

    /// Back to the start, with the cards dealt again.
    func reset() {
        stage = .launch
        detail.isHidden = true
        buttons.isHidden = true
        track.isHidden = false
        alphaValue = 1
        isHidden = false
        show(.launch)
        guard !calm else { return }
        for (i, card) in cards.enumerated() {
            let deal = CASpringAnimation(keyPath: "transform.rotation.z")
            deal.fromValue = 0
            deal.toValue = card.value(forKey: "fan")
            deal.damping = 13; deal.stiffness = 120; deal.mass = 0.9
            deal.duration = deal.settlingDuration
            deal.beginTime = CACurrentMediaTime() + 0.05 * Double(i)
            deal.fillMode = .backwards
            card.add(deal, forKey: "deal")
        }
        let pulse = CABasicAnimation(keyPath: "opacity")
        pulse.fromValue = 0.55; pulse.toValue = 1
        pulse.duration = 1.1; pulse.autoreverses = true; pulse.repeatCount = .infinity
        pulse.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
        glow.add(pulse, forKey: "pulse")
    }

    /// `stage` has finished.
    func reached(_ s: Stage) { if s.rawValue > stage.rawValue { show(s) } }

    private func show(_ s: Stage) {
        stage = s
        say(s.next)
        CATransaction.begin()
        CATransaction.setAnimationDuration(calm ? 0 : 0.25)
        bar.bounds.size.width = barWidth * s.done
        CATransaction.commit()
        setAccessibilityValue("\(Int(s.done * 100)) percent")
    }

    func say(_ line: String) { status.stringValue = line }

    /// Show a problem in place of the bar, with something to do about it.
    func problem(_ title: String, _ text: String, _ choices: [(String, () -> Void)]) {
        isHidden = false
        alphaValue = 1
        track.isHidden = true
        glow.removeAllAnimations()
        say(title)
        detail.stringValue = text
        detail.isHidden = false
        actions = choices.map(\.1)
        buttons.arrangedSubviews.forEach { $0.removeFromSuperview() }
        for (i, choice) in choices.enumerated() {
            let b = NSButton(title: choice.0, target: self, action: #selector(chosen(_:)))
            b.tag = i
            b.controlSize = .large
            b.bezelStyle = .rounded
            if i == 0 { b.keyEquivalent = "\r" }
            buttons.addArrangedSubview(b)
        }
        buttons.isHidden = false
        NSAccessibility.post(element: self, notification: .announcementRequested,
                             userInfo: [.announcement: "\(title) \(text)", .priority: NSAccessibilityPriorityLevel.high.rawValue])
    }

    @objc private func chosen(_ b: NSButton) { actions[b.tag]() }

    #if TEST_HOOK
    func press(_ i: Int) { if !buttons.isHidden, i < actions.count { actions[i]() } }
    #endif

    /// Fade into the page underneath.
    func finish() {
        guard !isHidden else { return }
        reached(.page)
        NSAnimationContext.runAnimationGroup({ c in
            c.duration = calm ? 0 : 0.35
            animator().alphaValue = 0
        }, completionHandler: { [self] in
            if stage == .page { isHidden = true; glow.removeAllAnimations() }
        })
    }
}
