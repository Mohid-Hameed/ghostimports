import argparse
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from ghostimports import __version__
from ghostimports.classify import third_party
from ghostimports.scanner import ImportRecord, scan_dir


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ghostimports",
        description="Find undeclared, unused and not-installed Python imports, offline.",
    )
    parser.add_argument("--version", action="store_true", help="print the version and exit")
    subcommands = parser.add_subparsers(dest="command")
    imports_parser = subcommands.add_parser(
        "imports", help="list third-party top-level modules imported by a directory"
    )
    imports_parser.add_argument("path", type=Path, help="directory to scan")
    return parser


def _format_import_lines(records: Sequence[ImportRecord]) -> list[str]:
    first_seen: dict[str, ImportRecord] = {}
    counts: Counter[str] = Counter()
    for record in records:
        first_seen.setdefault(record.module, record)
        counts[record.module] += 1
    lines = []
    for module in sorted(first_seen):
        first = first_seen[module]
        uses = counts[module]
        noun = "use" if uses == 1 else "uses"
        lines.append(f"{module}  {first.file.as_posix()}:{first.line}  ({uses} {noun})")
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.version:
        print(f"ghostimports {__version__}")
    elif args.command is None:
        parser.error("a subcommand is required (imports)")
    elif args.command == "imports":
        if not args.path.is_dir():
            print(f"ghostimports: not a directory: {args.path}", file=sys.stderr)
            return 2
        records = list(third_party(scan_dir(args.path), args.path))
        for line in _format_import_lines(records):
            print(line)
    return 0
