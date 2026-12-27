"""Run the API server: ``python -m pokerlab``.

Always one process: live games, Lab experiments and rate-limit counters are held in this
process's memory, so a second worker would not see them (see ``docs/deployment.md``).
Behind a reverse proxy, uvicorn trusts forwarded client addresses only from the
addresses in ``FORWARDED_ALLOW_IPS`` (default ``127.0.0.1``). ``POKERLAB_STATIC_DIR``
makes it also serve the built frontend (the Docker image does).

``POKERLAB_EXIT_WITH_STDIN=1`` ties the server to the program that started it: when its
standard input closes, it shuts down as on SIGTERM. The Mac app (``macos/``) holds the
other end, so no server is left behind even if the app is force-quit.

``POKERLAB_STAGES=1`` prints a line as each startup step finishes (``stage engine``), which
the Mac app's loading screen shows. The steps themselves are the same without it.
"""

import os
import signal
import threading

import uvicorn


def _stage(name: str) -> None:
    if os.getenv("POKERLAB_STAGES") == "1":
        print(f"stage {name}", flush=True)


def _stop_when_stdin_closes() -> None:
    try:
        while os.read(0, 1024):
            pass
    except OSError:
        pass
    os.kill(os.getpid(), signal.SIGTERM)


def main() -> None:
    if os.getenv("POKERLAB_EXIT_WITH_STDIN") == "1":
        threading.Thread(target=_stop_when_stdin_closes, daemon=True).start()
    _stage("python")
    from . import equity  # noqa: F401  (builds the hand-ranking tables, the longest step)

    _stage("engine")
    from .api import app  # noqa: F401

    _stage("app")
    uvicorn.run(
        "pokerlab.api.app:app",
        host=os.getenv("POKERLAB_HOST", "127.0.0.1"),
        port=int(os.getenv("POKERLAB_PORT", "8000")),
        workers=1,
        server_header=False,  # do not advertise the server software
        access_log=os.getenv("POKERLAB_ACCESS_LOG", "1") != "0",
        timeout_graceful_shutdown=10,
        # Longer than browsers and proxies keep an idle connection. With uvicorn's 5 seconds,
        # a player who thought for about that long could move just as the server hung up.
        timeout_keep_alive=900,
    )


if __name__ == "__main__":
    main()
