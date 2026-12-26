"""Run the API server: ``python -m pokerlab``.

Always one process: live games, Lab experiments and rate-limit counters are held in this
process's memory, so a second worker would not see them (see ``docs/deployment.md``).
Behind a reverse proxy, uvicorn trusts forwarded client addresses only from the
addresses in ``FORWARDED_ALLOW_IPS`` (default ``127.0.0.1``).
"""

import os

import uvicorn


def main() -> None:
    uvicorn.run(
        "pokerlab.api.app:app",
        host=os.getenv("POKERLAB_HOST", "127.0.0.1"),
        port=int(os.getenv("POKERLAB_PORT", "8000")),
        workers=1,
    )


if __name__ == "__main__":
    main()
