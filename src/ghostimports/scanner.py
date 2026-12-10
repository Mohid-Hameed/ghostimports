"""Collect top-level imported module names from the Python files under a directory."""

from __future__ import annotations

import ast
import os
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

IGNORED_DIR_NAMES = frozenset({".venv", "venv", "build", "dist", "node_modules", "__pycache__"})


@dataclass(frozen=True)
class ImportRecord:
    module: str
    file: Path
    line: int
    # Full dotted name, needed to tell apart distributions sharing a namespace package
    # such as "google". Excluded from equality so records compare by module, file and line.
    dotted_name: str = field(default="", compare=False)


def _is_ignored_dir(name: str) -> bool:
    return name in IGNORED_DIR_NAMES or name.startswith(".")


def _python_files(root: Path) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root):
        # Editing dirnames in place stops os.walk from descending into ignored dirs.
        dirnames[:] = sorted(name for name in dirnames if not _is_ignored_dir(name))
        for filename in sorted(filenames):
            if filename.endswith(".py"):
                yield Path(dirpath) / filename


def _imports_in_tree(tree: ast.AST, file: Path) -> Iterator[ImportRecord]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield ImportRecord(alias.name.split(".")[0], file, node.lineno, alias.name)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield ImportRecord(node.module.split(".")[0], file, node.lineno, node.module)


def scan_dir(path: Path) -> Iterator[ImportRecord]:
    """Yield an ImportRecord per absolute import statement name, with files relative to `path`.

    Files that cannot be parsed are reported on stderr and skipped.
    """
    root = Path(path)
    for source_file in _python_files(root):
        relative_file = source_file.relative_to(root)
        try:
            tree = ast.parse(source_file.read_bytes(), filename=str(relative_file))
        except (OSError, SyntaxError, ValueError) as error:
            print(f"ghostimports: skipping {relative_file}: {error}", file=sys.stderr)
            continue
        records = sorted(_imports_in_tree(tree, relative_file), key=lambda r: r.line)
        yield from records
