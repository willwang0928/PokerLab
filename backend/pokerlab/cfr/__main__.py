"""``python -m pokerlab.cfr [--out FOLDER]``: run the Kuhn poker study (under a minute).
``--agents``: only the built-in agents against each other (at once)."""

import argparse

from .agents import table
from .study import markdown, run, write


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m pokerlab.cfr", description=__doc__)
    ap.add_argument("--out", help="write results.json and results.md here (default: print)")
    ap.add_argument("--agents", action="store_true", help="print the built-in agents' results")
    a = ap.parse_args(argv)
    if a.agents:
        print(table())
        return
    result = run()
    if a.out:
        for path in write(result, a.out):
            print(path)
    else:
        print(markdown(result))


if __name__ == "__main__":
    main()
