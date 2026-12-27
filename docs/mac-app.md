# PokerLab.app for macOS

PokerLab as an ordinary Mac app: open it from Applications or the Dock, play, and close it.
No terminal, editor or Docker.

It is a small window ([`macos/main.swift`](../macos/main.swift)) around the same server and
the same compiled frontend as the website. Opening the app starts `python -m pokerlab` for
this Mac only; the window shows it in the web view that comes with macOS; closing the window
or quitting stops it. There is no separate desktop version of anything else.

## Install and update

You need macOS 13 or later, Apple's command line tools (`xcode-select --install`), Python
3.11 or later and, to build only, Node.js. In the PokerLab folder:

```sh
make app
```

The same command **updates** the app after the code changes (`git pull && make app`). It
builds and test-starts the new version in a temporary folder first. Only if that works does
it close the running app, back up the saved progress, replace the app and open it again. If
anything fails before that, the installed app is untouched. The app does not update itself.

To keep it in the Dock, open it, then right-click its icon → Options → Keep in Dock.

## Using it

* **Closing the window quits**, as does ⌘Q. A hand in play and a running Lab experiment end;
  finished hands and all progress are saved. ⌘H hides it, ⌘M minimises it.
* **Progress from a browser.** A browser keeps PokerLab's progress for the address where it
  was played, so the app starts empty. **File → Bring Progress from Browser…** opens PokerLab
  at the old address (`http://localhost:5173`); there choose Progress → Export, then in the
  app Progress → Import. Nothing is removed from the browser. Hand histories are not part of
  an export; answers and graded decisions are.

## Where things are

| | |
|---|---|
| App (about 30 MB) | `/Applications/PokerLab.app` |
| Saved progress | `~/Library/Application Support/PokerLab/pokerlab.sqlite3` |
| Backups, daily when used and at each update; newest 14 kept | `~/Library/Application Support/PokerLab/backups` |
| The window's copy of progress, and its profile key | `~/Library/WebKit/io.github.willwang0928.pokerlab` |
| Log of this run and the previous one; `app.log`: when and why the app opened and closed | `~/Library/Logs/PokerLab` |
| Unfinished experiments and training runs | `~/Library/Application Support/PokerLab/runs.sqlite3` |

The app contains its own copy of the code, so moving or editing the project folder does not
affect it until the next `make app`. It uses the Python already installed rather than
carrying one (that would add over 100 MB). **If that Python version is removed or replaced
by another, the app says so; run `make app` again.**

To uninstall, delete the app; to delete the progress too, delete the folders above.

## Details

* The server listens on `127.0.0.1:8917` only. The port is fixed because the web view stores
  progress per address. If another program has it, the app says so.
* The server holds one end of a pipe whose other end the app holds
  (`POKERLAB_EXIT_WITH_STDIN`). When the app ends in any way, even force-quit, the server
  sees the pipe close and shuts down.
* The loading screen ([`macos/Splash.swift`](../macos/Splash.swift)) is drawn by the app itself.
  Its bar moves only when a startup step has finished: the server prints each one
  (`POKERLAB_STAGES`), and the page says when it has drawn. Nothing waits for the animation.
  A startup problem is shown there, with **Try Again** and **Show Log**.
* If the server crashes, the same screen offers to start it again.
* The app is signed for local use only ("ad hoc"). It opens normally on the Mac that built it;
  sending it to others would need an Apple developer account, or they build it themselves.
