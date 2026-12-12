"""Join scanned imports with declared dependencies into a Report."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ghostimports.aliases import resolve_by_alias
from ghostimports.classify import third_party
from ghostimports.config import Config, load_config
from ghostimports.declared import (
    DeclaredDep,
    normalize_name,
    parse_pyproject,
    parse_requirements,
)
from ghostimports.envmap import EnvInfo
from ghostimports.scanner import ImportRecord, scan_dir


@dataclass(frozen=True)
class ImportFinding:
    module: str
    distribution: str
    resolved_by: str
    file: Path
    line: int
    kind: str = "hard"


@dataclass(frozen=True)
class UnusedDependency:
    name: str
    source: Path


@dataclass
class Report:
    undeclared: list[ImportFinding] = field(default_factory=list)
    not_installed: list[ImportFinding] = field(default_factory=list)
    unused: list[UnusedDependency] = field(default_factory=list)
    # Undeclared imports that only test files make.
    undeclared_test: list[ImportFinding] = field(default_factory=list)
    # Undeclared guarded or TYPE_CHECKING imports; informational, never fail the gate.
    optional: list[ImportFinding] = field(default_factory=list)
    # Findings dropped because of ignore_modules or ignore_unused.
    ignored: int = 0

    @property
    def has_findings(self) -> bool:
        return bool(self.undeclared or self.undeclared_test or self.not_installed or self.unused)


def declared_dependencies(root: Path) -> list[DeclaredDep]:
    deps: list[DeclaredDep] = []
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        deps.extend(parse_pyproject(pyproject))
    for requirements in sorted(root.glob("requirements*.txt")):
        if not requirements.is_file():
            continue
        deps.extend(parse_requirements(requirements))
    return deps


@dataclass(frozen=True)
class _Resolution:
    distributions: tuple[str, ...]
    resolved_by: str
    # Name as the alias table or the import spells it, for display; env names are normalized.
    display_name: str


def _resolve(record: ImportRecord, env: EnvInfo | None, mapping: dict[str, str]) -> _Resolution:
    """Resolve through config, then the environment, then the alias table, then the module."""
    parts = (record.dotted_name or record.module).split(".")
    for length in range(len(parts), 0, -1):
        key = ".".join(parts[:length])
        if key in mapping:
            return _Resolution((normalize_name(mapping[key]),), "config", mapping[key])
    alias_distribution, alias_source = resolve_by_alias(record.dotted_name or record.module)
    if env is not None and record.module in env.import_map:
        candidates = env.import_map[record.module]
        # A namespace package such as "google" maps to many distributions; the alias
        # table can pick the one that owns this particular dotted import.
        if alias_source == "alias" and normalize_name(alias_distribution) in candidates:
            candidates = (normalize_name(alias_distribution),)
        return _Resolution(candidates, "env", candidates[0])
    return _Resolution((normalize_name(alias_distribution),), alias_source, alias_distribution)


def _records_per_import(
    records: list[ImportRecord], env: EnvInfo | None, mapping: dict[str, str]
) -> dict[tuple[str, _Resolution], list[ImportRecord]]:
    """Key by module and resolution: "google" may mean protobuf or something else."""
    grouped: dict[tuple[str, _Resolution], list[ImportRecord]] = {}
    for record in records:
        grouped.setdefault((record.module, _resolve(record, env, mapping)), []).append(record)
    return grouped


def _representative(records: list[ImportRecord]) -> tuple[str, ImportRecord]:
    """Pick the bucket and record for one import: hard beats optional beats test-only."""
    production = [record for record in records if record.kind != "test"]
    for record in production:
        if record.kind == "hard":
            return "hard", record
    if production:
        return "optional", production[0]
    return "test", records[0]


def _file_or_suppress(
    findings: list[ImportFinding],
    finding: ImportFinding,
    suppressed: bool,
    ignored_modules: set[str],
) -> None:
    if suppressed:
        ignored_modules.add(finding.module)
    else:
        findings.append(finding)


def analyze(root: Path, env: EnvInfo | None = None, config: Config | None = None) -> Report:
    """Compare imports with declarations; env is None to rely on the alias table alone.

    The config defaults to the [tool.ghostimports] table of the repo's pyproject.toml.
    Report.ignored counts distinct suppressed modules plus suppressed unused dependencies.
    """
    config = load_config(root) if config is None else config
    declared = declared_dependencies(root)
    declared_names = {dep.name for dep in declared}
    ignore_unused = {normalize_name(name) for name in config.ignore_unused}
    records = third_party(scan_dir(root, config.exclude), root)
    grouped = _records_per_import(list(records), env, config.mapping)
    report = Report()
    used_names: set[str] = set()
    ignored_modules: set[str] = set()
    ignored_unused: set[str] = set()
    for module, resolution in sorted(grouped, key=lambda key: (key[0], key[1].distributions)):
        bucket, record = _representative(grouped[(module, resolution)])
        used_names.update(resolution.distributions)
        suppressed = module in config.ignore_modules
        finding = ImportFinding(
            module,
            resolution.display_name,
            resolution.resolved_by,
            record.file,
            record.line,
            record.kind if bucket == "optional" else bucket,
        )
        if declared_names.isdisjoint(resolution.distributions):
            undeclared_bucket = {
                "hard": report.undeclared,
                "optional": report.optional,
                "test": report.undeclared_test,
            }[bucket]
            _file_or_suppress(undeclared_bucket, finding, suppressed, ignored_modules)
        if (
            bucket != "optional"
            and env is not None
            and resolution.resolved_by != "env"
            and resolution.distributions[0] not in env.installed
        ):
            _file_or_suppress(report.not_installed, finding, suppressed, ignored_modules)
    reported_unused: set[str] = set()
    for dep in declared:
        if dep.group == "main" and dep.name not in used_names and dep.name not in reported_unused:
            reported_unused.add(dep.name)
            if dep.name in ignore_unused:
                ignored_unused.add(dep.name)
            else:
                report.unused.append(UnusedDependency(dep.name, dep.source))
    report.unused.sort(key=lambda unused: unused.name)
    report.ignored = len(ignored_modules) + len(ignored_unused)
    return report
