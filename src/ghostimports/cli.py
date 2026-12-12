import argparse
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from ghostimports import __version__
from ghostimports.analyze import analyze
from ghostimports.classify import third_party
from ghostimports.config import ConfigError, load_config
from ghostimports.declared import DeclaredDependencyError
from ghostimports.envmap import EnvInfo, find_python, load_env
from ghostimports.render import render_json, render_sarif, render_text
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
    check_parser = subcommands.add_parser(
        "check", help="report imports that the project does not declare"
    )
    check_parser.add_argument("path", type=Path, help="repository directory to check")
    check_parser.add_argument(
        "--exit-zero", action="store_true", help="exit 0 even when there are findings"
    )
    check_parser.add_argument(
        "--format",
        choices=("text", "json", "sarif"),
        default="text",
        help="report format (default: text)",
    )
    check_parser.add_argument(
        "--output",
        type=Path,
        metavar="FILE",
        help="write the report to FILE instead of stdout",
    )
    check_parser.add_argument(
        "--ignore",
        action="append",
        default=[],
        metavar="MODULE",
        help="drop MODULE from all findings; repeatable, adds to ignore_modules in pyproject.toml",
    )
    environment = check_parser.add_mutually_exclusive_group()
    environment.add_argument(
        "--python",
        type=Path,
        metavar="PATH",
        help="interpreter whose installed packages are checked "
        "(default: <path>/.venv/bin/python, else the running interpreter)",
    )
    environment.add_argument(
        "--no-env",
        action="store_true",
        help="skip reading the environment and use only the alias table",
    )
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
        parser.error("a subcommand is required (imports, check)")
    elif args.command == "imports":
        if not args.path.is_dir():
            print(f"ghostimports: not a directory: {args.path}", file=sys.stderr)
            return 2
        try:
            config = load_config(args.path)
        except ConfigError as error:
            print(f"ghostimports: {error}", file=sys.stderr)
            return 2
        records = list(third_party(scan_dir(args.path, config.exclude), args.path))
        for line in _format_import_lines(records):
            print(line)
    elif args.command == "check":
        if not args.path.is_dir():
            print(f"ghostimports: not a directory: {args.path}", file=sys.stderr)
            return 2
        env: EnvInfo | None = None
        python: Path | None = None
        if not args.no_env:
            python = find_python(args.path, args.python)
            env = load_env(python)
        try:
            config = load_config(args.path)
            config = replace(config, ignore_modules=config.ignore_modules | set(args.ignore))
            report = analyze(args.path, env, config)
        except (ConfigError, DeclaredDependencyError) as error:
            print(f"ghostimports: {error}", file=sys.stderr)
            return 2
        if args.format == "json":
            output = render_json(report, args.path, python)
        elif args.format == "sarif":
            output = render_sarif(report, args.path)
        else:
            output = render_text(report)
        if args.output is None:
            print(output, end="")
        else:
            try:
                args.output.write_text(output, encoding="utf-8")
            except OSError as error:
                print(f"ghostimports: cannot write {args.output}: {error}", file=sys.stderr)
                return 2
        if report.has_findings and not args.exit_zero:
            return 1
    return 0
