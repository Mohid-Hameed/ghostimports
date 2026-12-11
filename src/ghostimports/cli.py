import argparse
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from ghostimports import __version__
from ghostimports.analyze import ImportFinding, Report, analyze
from ghostimports.classify import third_party
from ghostimports.declared import DeclaredDependencyError
from ghostimports.envmap import EnvInfo, find_python, load_env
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


def _format_report_lines(report: Report) -> list[str]:
    def describe(finding: ImportFinding) -> str:
        return (
            f"{finding.module} ({finding.distribution}, via {finding.resolved_by})"
            f"  {finding.file.as_posix()}:{finding.line}"
        )

    return (
        [f"undeclared: {describe(finding)}" for finding in report.undeclared]
        + [f"undeclared (test): {describe(finding)}" for finding in report.undeclared_test]
        + [f"not installed: {describe(finding)}" for finding in report.not_installed]
        + [f"unused: {dependency.name}" for dependency in report.unused]
        + [
            f"optional: {finding.module} ({finding.kind})  {finding.file.as_posix()}:{finding.line}"
            for finding in report.optional
        ]
    )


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
        records = list(third_party(scan_dir(args.path), args.path))
        for line in _format_import_lines(records):
            print(line)
    elif args.command == "check":
        if not args.path.is_dir():
            print(f"ghostimports: not a directory: {args.path}", file=sys.stderr)
            return 2
        env: EnvInfo | None = None
        if not args.no_env:
            env = load_env(find_python(args.path, args.python))
        try:
            report = analyze(args.path, env)
        except DeclaredDependencyError as error:
            print(f"ghostimports: {error}", file=sys.stderr)
            return 2
        for line in _format_report_lines(report):
            print(line)
        if report.has_findings and not args.exit_zero:
            return 1
    return 0
