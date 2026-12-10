"""Read the dependencies a project declares in pyproject.toml and requirements files."""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

# A requirement starts with its name; what follows must be an extra, specifier, marker,
# direct-reference "@" or the end. This rejects URLs ("https://...") and paths ("pkg/sub").
_REQUIREMENT_NAME = re.compile(
    r"^([A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)(?:\s+--|\s*(?:\[|[<>=!~;@(]|$))"
)
_INLINE_COMMENT = re.compile(r"\s+#.*$")
_SEPARATOR_RUN = re.compile(r"[-_.]+")


@dataclass(frozen=True)
class DeclaredDep:
    name: str
    group: str
    source: Path


def normalize_name(name: str) -> str:
    """Normalize a distribution name per PEP 503."""
    return _SEPARATOR_RUN.sub("-", name).lower()


def _requirement_name(requirement: str) -> str | None:
    match = _REQUIREMENT_NAME.match(requirement.strip())
    return normalize_name(match.group(1)) if match else None


def _deps_from_requirements(
    requirements: Iterable[object], group: str, source: Path
) -> Iterator[DeclaredDep]:
    for requirement in requirements:
        # Dependency groups may hold {"include-group": ...} tables; those declare no package.
        if not isinstance(requirement, str):
            continue
        name = _requirement_name(requirement)
        if name is not None:
            yield DeclaredDep(name, group, source)


def parse_pyproject(path: Path) -> list[DeclaredDep]:
    """Declared dependencies from [project] and [dependency-groups] of a pyproject.toml."""
    with path.open("rb") as handle:
        document = tomllib.load(handle)

    project = document.get("project", {})
    deps = list(_deps_from_requirements(project.get("dependencies", []), "main", path))
    for extra, requirements in project.get("optional-dependencies", {}).items():
        deps.extend(_deps_from_requirements(requirements, f"optional:{extra}", path))
    for requirements in document.get("dependency-groups", {}).values():
        deps.extend(_deps_from_requirements(requirements, "dev", path))
    return deps


def _logical_lines(text: str) -> Iterator[str]:
    pending = ""
    for physical in text.splitlines():
        # pip does not continue a comment line onto the next line.
        if physical.endswith("\\") and not physical.lstrip().startswith("#"):
            pending += physical[:-1] + " "
            continue
        yield pending + physical
        pending = ""
    if pending:
        yield pending


def parse_requirements(path: Path) -> list[DeclaredDep]:
    """Declared dependencies from a requirements file.

    Files whose name contains "dev" (requirements-dev.txt) are labelled dev, others main.
    """
    group = "dev" if "dev" in path.name.lower() else "main"
    requirements = []
    for line in _logical_lines(path.read_text(encoding="utf-8-sig")):
        line = _INLINE_COMMENT.sub("", line).strip()
        if not line or line.startswith(("#", "-")):
            continue
        requirements.append(line)
    return list(_deps_from_requirements(requirements, group, path))
