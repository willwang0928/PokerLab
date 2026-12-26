"""Run the API server: ``python -m pokerlab``.

Always one process: live games, Lab experiments and rate-limit counters are held in this
process's memory, so a second worker would not see them (see ``docs/deployment.md``).
Behind a reverse proxy, uvicorn trusts forwarded client addresses only from the
addresses in ``FORWARDED_ALLOW_IPS`` (default ``127.0.0.1``). ``POKERLAB_STATIC_DIR``
makes it also serve the built frontend (the Docker image does).
"""

import os

import uvicorn


def main() -> None:
    uvicorn.run(
        "pokerlab.api.app:app",
        host=os.getenv("POKERLAB_HOST", "127.0.0.1"),
        port=int(os.getenv("POKERLAB_PORT", "8000")),
        workers=1,
        server_header=False,  # do not advertise the server software
        timeout_graceful_shutdown=10,
    )


if __name__ == "__main__":
    main()
