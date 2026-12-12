from pathlib import Path

import pytest

from ghostimports.scanner import ImportRecord, scan_dir


def write(root: Path, relative: str, text: str) -> None:
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)


def test_records_top_level_module_for_both_import_forms(tmp_path):
    write(tmp_path, "app.py", "import a.b.c\nfrom d.e import f\nimport g, h\n")

    records = list(scan_dir(tmp_path))

    assert records == [
        ImportRecord("a", Path("app.py"), 1),
        ImportRecord("d", Path("app.py"), 2),
        ImportRecord("g", Path("app.py"), 3),
        ImportRecord("h", Path("app.py"), 3),
    ]


def test_relative_imports_are_ignored(tmp_path):
    write(tmp_path, "pkg/mod.py", "from . import x\nfrom .sibling import y\nfrom .. import z\n")

    assert list(scan_dir(tmp_path)) == []


def test_finds_nested_and_function_level_imports(tmp_path):
    write(tmp_path, "pkg/mod.py", "def f():\n    import yaml\n")
    write(tmp_path, "guarded.py", "try:\n    import ujson\nexcept ImportError:\n    pass\n")

    found = {(r.module, r.file, r.line) for r in scan_dir(tmp_path)}

    assert found == {
        ("yaml", Path("pkg/mod.py"), 2),
        ("ujson", Path("guarded.py"), 2),
    }


def test_ignored_directories_are_skipped(tmp_path):
    for name in [".venv", "venv", "build", "dist", "node_modules", "__pycache__", ".hidden"]:
        write(tmp_path, f"{name}/skipped.py", "import skipped\n")
    write(tmp_path, "src/kept.py", "import kept\n")

    assert [r.module for r in scan_dir(tmp_path)] == ["kept"]


def test_syntax_error_is_reported_and_other_files_still_scanned(tmp_path, capsys):
    write(tmp_path, "broken.py", "import os\ndef (:\n")
    write(tmp_path, "good.py", "import requests\n")

    records = list(scan_dir(tmp_path))

    assert [r.module for r in records] == ["requests"]
    assert "broken.py" in capsys.readouterr().err


def test_non_python_files_are_ignored(tmp_path):
    write(tmp_path, "notes.txt", "import nothing\n")

    assert list(scan_dir(tmp_path)) == []


def kinds(root: Path, source: str) -> dict[str, str]:
    write(root, "mod.py", source)
    return {r.module: r.kind for r in scan_dir(root)}


def test_plain_import_is_hard(tmp_path):
    assert kinds(tmp_path, "import yaml\n") == {"yaml": "hard"}


def test_try_import_error_body_is_guarded_but_handler_fallback_is_hard(tmp_path):
    source = "try:\n    import ujson\nexcept ImportError:\n    import simplejson\n"

    assert kinds(tmp_path, source) == {"ujson": "guarded", "simplejson": "hard"}


@pytest.mark.parametrize(
    "handler",
    [
        "except ModuleNotFoundError:",
        "except (ValueError, ImportError):",
        "except (ValueError, (OSError, ModuleNotFoundError)):",
        "except builtins.ImportError:",
        "except:",
        "except Exception:",
        "except BaseException:",
    ],
)
def test_handlers_that_catch_import_errors_guard_the_body(tmp_path, handler):
    source = f"try:\n    import ujson\n{handler}\n    pass\n"

    assert kinds(tmp_path, source) == {"ujson": "guarded"}


@pytest.mark.parametrize("handler", ["except ValueError:", "except (OSError, KeyError):"])
def test_handlers_for_other_errors_do_not_guard(tmp_path, handler):
    source = f"try:\n    import ujson\n{handler}\n    pass\n"

    assert kinds(tmp_path, source) == {"ujson": "hard"}


def test_any_import_error_handler_among_several_guards(tmp_path):
    source = "try:\n    import ujson\nexcept ValueError:\n    pass\nexcept ImportError:\n    pass\n"

    assert kinds(tmp_path, source) == {"ujson": "guarded"}


def test_else_and_finally_of_a_guarded_try_are_hard(tmp_path):
    source = (
        "try:\n    import a\nexcept ImportError:\n    pass\n"
        "else:\n    import b\nfinally:\n    import c\n"
    )

    assert kinds(tmp_path, source) == {"a": "guarded", "b": "hard", "c": "hard"}


def test_nested_try_inner_unrelated_handler_stays_guarded_by_outer(tmp_path):
    source = (
        "try:\n"
        "    try:\n        import inner\n    except ValueError:\n        pass\n"
        "except ImportError:\n    pass\n"
    )

    assert kinds(tmp_path, source) == {"inner": "guarded"}


def test_nested_try_inside_unrelated_outer_try_is_guarded_by_inner(tmp_path):
    source = (
        "try:\n"
        "    try:\n        import inner\n    except ImportError:\n        pass\n"
        "    import outer\n"
        "except ValueError:\n    pass\n"
    )

    assert kinds(tmp_path, source) == {"inner": "guarded", "outer": "hard"}


def test_try_around_a_function_does_not_guard_its_imports(tmp_path):
    source = "try:\n    def load():\n        import ujson\nexcept ImportError:\n    pass\n"

    assert kinds(tmp_path, source) == {"ujson": "hard"}


def test_try_inside_a_function_guards_its_body(tmp_path):
    source = "def load():\n    try:\n        import ujson\n    except ImportError:\n        pass\n"

    assert kinds(tmp_path, source) == {"ujson": "guarded"}


@pytest.mark.parametrize(
    "header",
    ["if TYPE_CHECKING:", "if typing.TYPE_CHECKING:"],
)
def test_type_checking_forms(tmp_path, header):
    source = f"{header}\n    import numpy\nelse:\n    import runtime\n"

    assert kinds(tmp_path, source) == {"numpy": "type_checking", "runtime": "hard"}


def test_unrelated_condition_is_hard(tmp_path):
    assert kinds(tmp_path, "if DEBUG:\n    import pdbpp\n") == {"pdbpp": "hard"}


def test_type_checking_inside_try_uses_innermost_context(tmp_path):
    source = (
        "try:\n    if TYPE_CHECKING:\n        import a\n    import b\n"
        "except ImportError:\n    pass\n"
    )

    assert kinds(tmp_path, source) == {"a": "type_checking", "b": "guarded"}


def test_same_module_keeps_one_record_per_statement_with_its_own_kind(tmp_path):
    source = "import ujson\ntry:\n    import ujson\nexcept ImportError:\n    pass\n"
    write(tmp_path, "mod.py", source)

    assert [(r.line, r.kind) for r in scan_dir(tmp_path)] == [(1, "hard"), (3, "guarded")]


def test_scan_dir_skips_files_matching_exclude_globs(tmp_path):
    for relative in ("keep.py", "scripts/a.py", "scripts/deep/b.py", "pkg/gen_pb2.py"):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("import yaml\n")

    records = scan_dir(tmp_path, exclude=("scripts/**", "*_pb2.py"))

    assert sorted(record.file.as_posix() for record in records) == ["keep.py"]
