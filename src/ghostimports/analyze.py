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
from ghostimports.scanner import ImportRecord, scan_dir


@dataclass(frozen=True)
class UndeclaredImport:
    module: str
    distribution: str
    resolved_by: str
    file: Path
    line: int


@dataclass
class Report:
    undeclared: list[UndeclaredImport] = field(default_factory=list)

    @property
    def has_findings(self) -> bool:
        return bool(self.undeclared)


def declared_dependencies(root: Path) -> list[DeclaredDep]:
    deps: list[DeclaredDep] = []
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        deps.extend(parse_pyproject(pyproject))
    for requirements in sorted(root.glob("requirements*.txt")):
        deps.extend(parse_requirements(requirements))
    return deps


def _first_record_per_module(records: list[ImportRecord]) -> dict[str, ImportRecord]:
    first_seen: dict[str, ImportRecord] = {}
    for record in records:
        first_seen.setdefault(record.module, record)
    return first_seen


def analyze(root: Path) -> Report:
    declared_names = {dep.name for dep in declared_dependencies(root)}
    first_seen = _first_record_per_module(list(third_party(scan_dir(root), root)))
    report = Report()
    for module in sorted(first_seen):
        distribution, resolved_by = resolve_by_alias(module)
        if normalize_name(distribution) in declared_names:
            continue
        record = first_seen[module]
        report.undeclared.append(
            UndeclaredImport(module, distribution, resolved_by, record.file, record.line)
        )
    return report
