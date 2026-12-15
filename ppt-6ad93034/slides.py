"""The operator chooses the inputs, narrative, actions and acceptance decision."""
import argparse
import json
import sys
from pathlib import Path

from deckio import inspect


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode, names in {"inspect": ("source", "report"), "build": ("plan", "output"),
                        "revise": ("source", "edits", "output"),
                        "render": ("source", "dest")}.items():
        cmd = modes.add_parser(mode, allow_abbrev=False)
        for name in names:
            cmd.add_argument(name, type=Path)
        if mode == "build":
            cmd.add_argument("--template", type=Path)
    args = vars(parser.parse_args())
    mode = args.pop("mode")
    try:
        if mode == "inspect":
            result = inspect(**args)
        elif mode == "render":
            from preview import render
            result = render(**args)
        elif mode == "build":
            from compose import build
            result = build(**args)
        else:
            from changes import revise
            result = revise(**args)
        print(json.dumps(result, ensure_ascii=False))
    except Exception as error:
        print(f"{mode}: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

