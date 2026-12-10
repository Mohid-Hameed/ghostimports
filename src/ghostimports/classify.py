"""Separate third-party imports from standard library and first-party ones."""

from __future__ import annotations

import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

from ghostimports.scanner import ImportRecord


def first_party_modules(root: Path) -> frozenset[str]:
    """Names of packages and modules importable from the repo root or its src/ directory."""
    names: set[str] = set()
    for search_dir in (root, root / "src"):
        if not search_dir.is_dir():
            continue
        for entry in search_dir.iterdir():
            if entry.is_dir() and (entry / "__init__.py").is_file():
                names.add(entry.name)
            elif entry.is_file() and entry.suffix == ".py":
                names.add(entry.stem)
    return frozenset(names)


def third_party(records: Iterable[ImportRecord], root: Path) -> Iterator[ImportRecord]:
    """Yield only the records whose module is neither stdlib nor first-party."""
    first_party = first_party_modules(root)
    for record in records:
        if record.module in sys.stdlib_module_names or record.module in first_party:
            continue
        yield record
