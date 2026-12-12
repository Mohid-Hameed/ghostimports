"""Collect top-level imported module names from the Python files under a directory."""

from __future__ import annotations

import ast
import os
import sys
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase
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
    # "hard", "guarded" (try body whose handlers catch ImportError), "type_checking",
    # or "test" (any import in a test file, which takes precedence over the others).
    kind: str = "hard"


def is_test_file(file: Path) -> bool:
    """Whether a path relative to the scanned root names a test file."""
    return (
        bool({"tests", "test"}.intersection(file.parts[:-1]))
        or file.name == "conftest.py"
        or file.name.startswith("test_")
        or file.stem.endswith("_test")
    )


def _is_ignored_dir(name: str) -> bool:
    return name in IGNORED_DIR_NAMES or name.startswith(".")


def _python_files(root: Path, exclude: Sequence[str] = ()) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root):
        directory = Path(dirpath)
        # Editing dirnames in place stops os.walk from descending into pruned dirs.
        dirnames[:] = sorted(
            name
            for name in dirnames
            if not _is_ignored_dir(name)
            and not _is_excluded_dir((directory / name).relative_to(root), exclude)
        )
        for filename in sorted(filenames):
            if filename.endswith(".py"):
                yield directory / filename


_IMPORT_ERROR_NAMES = frozenset(
    {"ImportError", "ModuleNotFoundError", "Exception", "BaseException"}
)


def _exception_names(expression: ast.expr | None) -> Iterator[str]:
    if isinstance(expression, ast.Name):
        yield expression.id
    elif isinstance(expression, ast.Attribute):
        yield expression.attr
    elif isinstance(expression, ast.Tuple):
        for element in expression.elts:
            yield from _exception_names(element)


def _catches_import_error(handlers: list[ast.ExceptHandler]) -> bool:
    return any(
        handler.type is None or _IMPORT_ERROR_NAMES.intersection(_exception_names(handler.type))
        for handler in handlers
    )


def _is_type_checking_test(test: ast.expr) -> bool:
    if isinstance(test, ast.Name):
        return test.id == "TYPE_CHECKING"
    return (
        isinstance(test, ast.Attribute)
        and test.attr == "TYPE_CHECKING"
        and isinstance(test.value, ast.Name)
        and test.value.id == "typing"
    )


class _ImportCollector(ast.NodeVisitor):
    """Collect imports, labelling each by its innermost enclosing guard."""

    def __init__(self, file: Path) -> None:
        self.file = file
        self.records: list[ImportRecord] = []
        self._kinds: list[str] = []

    def _kind(self) -> str:
        return self._kinds[-1] if self._kinds else "hard"

    def _visit_all(self, nodes: list[ast.stmt]) -> None:
        for node in nodes:
            self.visit(node)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.records.append(
                ImportRecord(
                    alias.name.split(".")[0], self.file, node.lineno, alias.name, self._kind()
                )
            )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level == 0 and node.module:
            self.records.append(
                ImportRecord(
                    node.module.split(".")[0], self.file, node.lineno, node.module, self._kind()
                )
            )

    def visit_Try(self, node: ast.Try) -> None:
        guarded = _catches_import_error(node.handlers)
        if guarded:
            self._kinds.append("guarded")
        self._visit_all(node.body)
        if guarded:
            self._kinds.pop()
        # Handlers, else and finally run outside the try's protection.
        for handler in node.handlers:
            self._visit_all(handler.body)
        self._visit_all(node.orelse)
        self._visit_all(node.finalbody)

    visit_TryStar = visit_Try

    def visit_If(self, node: ast.If) -> None:
        if _is_type_checking_test(node.test):
            self._kinds.append("type_checking")
            self._visit_all(node.body)
            self._kinds.pop()
        else:
            self.visit(node.test)
            self._visit_all(node.body)
        # The else branch of `if TYPE_CHECKING` runs at runtime.
        self._visit_all(node.orelse)

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        # A try around a def does not protect imports that run when the function is called.
        outer_kinds, self._kinds = self._kinds, []
        self.generic_visit(node)
        self._kinds = outer_kinds

    visit_FunctionDef = _visit_function
    visit_AsyncFunctionDef = _visit_function


def _imports_in_tree(tree: ast.AST, file: Path) -> Iterator[ImportRecord]:
    collector = _ImportCollector(file)
    collector.visit(tree)
    yield from collector.records


def _is_excluded(posix_path: str, exclude: Sequence[str]) -> bool:
    # fnmatch's "*" also crosses "/", so "scripts/**" and "scripts/*" both cover subdirectories.
    return any(fnmatchcase(posix_path, pattern) for pattern in exclude)


def _is_excluded_dir(relative_dir: Path, exclude: Sequence[str]) -> bool:
    # The trailing "/" lets "scripts/**" match the directory itself, so its tree is never walked.
    return _is_excluded(relative_dir.as_posix() + "/", exclude)


def scan_dir(path: Path, exclude: Sequence[str] = ()) -> Iterator[ImportRecord]:
    """Yield an ImportRecord per absolute import statement name, with files relative to `path`.

    Files matching an `exclude` glob (relative, "/"-separated) are skipped. Files that
    cannot be parsed are reported on stderr and skipped.
    """
    root = Path(path)
    for source_file in _python_files(root, exclude):
        relative_file = source_file.relative_to(root)
        if _is_excluded(relative_file.as_posix(), exclude):
            continue
        try:
            tree = ast.parse(source_file.read_bytes(), filename=str(relative_file))
        except (OSError, SyntaxError, ValueError) as error:
            print(f"ghostimports: skipping {relative_file}: {error}", file=sys.stderr)
            continue
        records = sorted(_imports_in_tree(tree, relative_file), key=lambda r: r.line)
        if is_test_file(relative_file):
            records = [replace(record, kind="test") for record in records]
        yield from records
