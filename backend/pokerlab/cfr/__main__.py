"""``python -m pokerlab.cfr [--out FOLDER]``: run the Kuhn poker study (under a minute)."""

import argparse

from .study import markdown, run, write


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m pokerlab.cfr", description=__doc__)
    ap.add_argument("--out", help="write results.json and results.md here (default: print)")
    a = ap.parse_args(argv)
    result = run()
    if a.out:
        for path in write(result, a.out):
            print(path)
    else:
        print(markdown(result))


if __name__ == "__main__":
    main()
