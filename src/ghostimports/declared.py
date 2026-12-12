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


class DeclaredDependencyError(ValueError):
    """A dependency file cannot be read or does not have the expected shape."""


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


def _requirement_list(value: object, description: str, path: Path) -> list[object]:
    if not isinstance(value, list):
        raise DeclaredDependencyError(
            f"{path}: {description} must be an array, not {type(value).__name__}"
        )
    return value


def _table(value: object, description: str, path: Path) -> dict[str, object]:
    if not isinstance(value, dict):
        raise DeclaredDependencyError(
            f"{path}: {description} must be a table, not {type(value).__name__}"
        )
    return value


def parse_pyproject(path: Path) -> list[DeclaredDep]:
    """Declared dependencies from [project] and [dependency-groups] of a pyproject.toml."""
    try:
        with path.open("rb") as handle:
            document = tomllib.load(handle)
    except tomllib.TOMLDecodeError as error:
        raise DeclaredDependencyError(f"{path}: invalid TOML: {error}") from error
    except UnicodeDecodeError as error:
        raise DeclaredDependencyError(f"{path}: not valid UTF-8 text: {error}") from error
    except OSError as error:
        raise DeclaredDependencyError(f"{path}: cannot be read: {error}") from error

    project = _table(document.get("project", {}), "[project]", path)
    dependencies = _requirement_list(
        project.get("dependencies", []), "[project] dependencies", path
    )
    deps = list(_deps_from_requirements(dependencies, "main", path))
    optional = _table(
        project.get("optional-dependencies", {}), "[project] optional-dependencies", path
    )
    for extra, requirements in optional.items():
        listed = _requirement_list(requirements, f"optional-dependencies.{extra}", path)
        deps.extend(_deps_from_requirements(listed, f"optional:{extra}", path))
    groups = _table(document.get("dependency-groups", {}), "[dependency-groups]", path)
    for group_name, requirements in groups.items():
        listed = _requirement_list(requirements, f"dependency-groups.{group_name}", path)
        deps.extend(_deps_from_requirements(listed, f"group:{group_name}", path))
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

    requirements.txt is main, requirements-dev.txt is dev, and any other requirements-X.txt
    is labelled "requirements:X" so test, ci and lint tools are never reported unused.
    """
    suffix = path.stem.lower().removeprefix("requirements").lstrip("-_.")
    if not suffix:
        group = "main"
    elif "dev" in suffix:
        group = "dev"
    else:
        group = f"requirements:{suffix}"
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise DeclaredDependencyError(f"{path}: not valid UTF-8 text: {error}") from error
    except OSError as error:
        raise DeclaredDependencyError(f"{path}: cannot be read: {error}") from error
    requirements = []
    for line in _logical_lines(text):
        line = _INLINE_COMMENT.sub("", line).strip()
        if not line or line.startswith(("#", "-")):
            continue
        requirements.append(line)
    return list(_deps_from_requirements(requirements, group, path))
