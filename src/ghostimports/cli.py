import argparse
from collections.abc import Sequence

from ghostimports import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ghostimports",
        description="Find undeclared, unused and not-installed Python imports, offline.",
    )
    parser.add_argument("--version", action="store_true", help="print the version and exit")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.version:
        print(f"ghostimports {__version__}")
    return 0
