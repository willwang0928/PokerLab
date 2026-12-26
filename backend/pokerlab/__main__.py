"""Run the API server: ``python -m pokerlab``.

Always one process: live games, Lab experiments and rate-limit counters are held in this
process's memory, so a second worker would not see them (see ``docs/deployment.md``).
Behind a reverse proxy, uvicorn trusts forwarded client addresses only from the
addresses in ``FORWARDED_ALLOW_IPS`` (default ``127.0.0.1``). ``POKERLAB_STATIC_DIR``
makes it also serve the built frontend (the Docker image does).

``POKERLAB_EXIT_WITH_STDIN=1`` ties the server to the program that started it: when its
standard input closes, it shuts down as on SIGTERM. The Mac app (``macos/``) holds the
other end, so no server is left behind even if the app is force-quit.
"""

import os
import signal
import threading

import uvicorn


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
    uvicorn.run(
        "pokerlab.api.app:app",
        host=os.getenv("POKERLAB_HOST", "127.0.0.1"),
        port=int(os.getenv("POKERLAB_PORT", "8000")),
        workers=1,
        server_header=False,  # do not advertise the server software
        access_log=os.getenv("POKERLAB_ACCESS_LOG", "1") != "0",
        timeout_graceful_shutdown=10,
    )


if __name__ == "__main__":
    main()
