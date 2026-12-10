"""Join scanned imports with declared dependencies into a Report."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ghostimports.aliases import resolve_by_alias
from ghostimports.classify import third_party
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


@dataclass(frozen=True)
class UnusedDependency:
    name: str
    source: Path


@dataclass
class Report:
    undeclared: list[ImportFinding] = field(default_factory=list)
    not_installed: list[ImportFinding] = field(default_factory=list)
    unused: list[UnusedDependency] = field(default_factory=list)

    @property
    def has_findings(self) -> bool:
        return bool(self.undeclared or self.not_installed or self.unused)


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


def _resolve(record: ImportRecord, env: EnvInfo | None) -> _Resolution:
    """Resolve through the environment first, then the alias table, then the module name."""
    alias_distribution, alias_source = resolve_by_alias(record.dotted_name or record.module)
    if env is not None and record.module in env.import_map:
        candidates = env.import_map[record.module]
        # A namespace package such as "google" maps to many distributions; the alias
        # table can pick the one that owns this particular dotted import.
        if alias_source == "alias" and normalize_name(alias_distribution) in candidates:
            candidates = (normalize_name(alias_distribution),)
        return _Resolution(candidates, "env", candidates[0])
    return _Resolution((normalize_name(alias_distribution),), alias_source, alias_distribution)


def _first_record_per_import(
    records: list[ImportRecord], env: EnvInfo | None
) -> dict[tuple[str, _Resolution], ImportRecord]:
    """Key by module and resolution: "google" may mean protobuf or something else."""
    first_seen: dict[tuple[str, _Resolution], ImportRecord] = {}
    for record in records:
        first_seen.setdefault((record.module, _resolve(record, env)), record)
    return first_seen


def analyze(root: Path, env: EnvInfo | None = None) -> Report:
    """Compare imports with declarations; env is None to rely on the alias table alone."""
    declared = declared_dependencies(root)
    declared_names = {dep.name for dep in declared}
    first_seen = _first_record_per_import(list(third_party(scan_dir(root), root)), env)
    report = Report()
    used_names: set[str] = set()
    for module, resolution in sorted(first_seen, key=lambda key: (key[0], key[1].distributions)):
        record = first_seen[(module, resolution)]
        used_names.update(resolution.distributions)
        finding = ImportFinding(
            module, resolution.display_name, resolution.resolved_by, record.file, record.line
        )
        if declared_names.isdisjoint(resolution.distributions):
            report.undeclared.append(finding)
        if (
            env is not None
            and resolution.resolved_by != "env"
            and resolution.distributions[0] not in env.installed
        ):
            report.not_installed.append(finding)
    reported_unused: set[str] = set()
    for dep in declared:
        if dep.group == "main" and dep.name not in used_names and dep.name not in reported_unused:
            reported_unused.add(dep.name)
            report.unused.append(UnusedDependency(dep.name, dep.source))
    report.unused.sort(key=lambda unused: unused.name)
    return report
