import subprocess
import sys
from pathlib import Path


def run_check(root: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "ghostimports", "check", "--no-env", str(root), *extra],
        capture_output=True,
        check=False,
        text=True,
    )


def write(root: Path, relative: str, text: str) -> None:
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def test_mixed_repo_reports_every_bucket_with_the_right_exit_code(tmp_path):
    write(tmp_path, "pyproject.toml", "[project]\nname='app'\ndependencies=['requests']\n")
    write(tmp_path, "requirements-dev.txt", "pytest\n")
    write(tmp_path, "src/app/__init__.py", "")
    write(
        tmp_path,
        "src/app/core.py",
        "import requests\n"
        "try:\n"
        "    import ujson\n"
        "except ImportError:\n"
        "    import json\n"
        "from typing import TYPE_CHECKING\n"
        "if TYPE_CHECKING:\n"
        "    import numpy\n"
        "import PIL\n",
    )
    write(tmp_path, "tests/test_core.py", "import pytest\nimport hypothesis\n")
    completed = run_check(tmp_path)
    lines = completed.stdout.splitlines()
    assert completed.returncode == 1
    assert completed.stderr == ""
    assert lines[:2] == [
        "undeclared: PIL (pillow, via alias)  src/app/core.py:9",
        "undeclared (test): hypothesis (hypothesis, via name)  tests/test_core.py:2",
    ]
    assert set(lines[2:]) == {
        "optional: ujson (guarded)  src/app/core.py:3",
        "optional: numpy (type_checking)  src/app/core.py:8",
    }
    assert len(lines) == 4


def test_only_optional_imports_print_but_exit_zero(tmp_path):
    write(tmp_path, "pyproject.toml", "[project]\nname='app'\n")
    write(
        tmp_path,
        "fast.py",
        "try:\n    import ujson\nexcept (KeyError, ModuleNotFoundError):\n    ujson = None\n",
    )
    completed = run_check(tmp_path)
    assert completed.returncode == 0
    assert completed.stdout.splitlines() == ["optional: ujson (guarded)  fast.py:2"]


def test_module_imported_hard_and_guarded_is_reported_as_hard(tmp_path):
    write(tmp_path, "a.py", "try:\n    import ujson\nexcept ImportError:\n    pass\n")
    write(tmp_path, "b.py", "import ujson\n")
    completed = run_check(tmp_path)
    assert completed.returncode == 1
    assert completed.stdout.splitlines() == ["undeclared: ujson (ujson, via name)  b.py:1"]


def test_bare_except_and_nested_try_guard_imports(tmp_path):
    write(
        tmp_path,
        "m.py",
        "try:\n"
        "    import orjson\n"
        "except:\n"
        "    pass\n"
        "try:\n"
        "    try:\n"
        "        import msgpack\n"
        "    except ValueError:\n"
        "        pass\n"
        "except ImportError:\n"
        "    pass\n",
    )
    completed = run_check(tmp_path)
    assert completed.returncode == 0
    assert set(completed.stdout.splitlines()) == {
        "optional: orjson (guarded)  m.py:2",
        "optional: msgpack (guarded)  m.py:7",
    }


def test_import_in_try_whose_handler_catches_other_errors_stays_hard(tmp_path):
    write(tmp_path, "m.py", "try:\n    import ujson\nexcept ValueError:\n    pass\n")
    completed = run_check(tmp_path)
    assert completed.returncode == 1
    assert completed.stdout.splitlines() == ["undeclared: ujson (ujson, via name)  m.py:2"]


def test_test_imports_declared_in_any_group_pass_and_do_not_count_as_unused(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        "[project]\nname='app'\ndependencies=['requests']\n"
        "[project.optional-dependencies]\nyaml=['PyYAML']\n"
        "[dependency-groups]\ndev=['pytest']\n",
    )
    write(tmp_path, "app.py", "import requests\n")
    write(tmp_path, "conftest.py", "import pytest\n")
    write(tmp_path, "test/helpers.py", "import yaml\nimport requests\n")
    completed = run_check(tmp_path)
    assert (completed.returncode, completed.stdout, completed.stderr) == (0, "", "")


def test_test_file_naming_conventions_all_produce_undeclared_test(tmp_path):
    write(tmp_path, "pkg/test_a.py", "import alpha\n")
    write(tmp_path, "pkg/b_test.py", "import beta\n")
    write(tmp_path, "conftest.py", "import gamma\n")
    write(tmp_path, "tests/sub/util.py", "import delta\n")
    completed = run_check(tmp_path)
    assert completed.returncode == 1
    assert completed.stdout.splitlines() == [
        "undeclared (test): alpha (alpha, via name)  pkg/test_a.py:1",
        "undeclared (test): beta (beta, via name)  pkg/b_test.py:1",
        "undeclared (test): delta (delta, via name)  tests/sub/util.py:1",
        "undeclared (test): gamma (gamma, via name)  conftest.py:1",
    ]


def test_declared_guarded_import_is_silent_and_marks_dependency_used(tmp_path):
    write(tmp_path, "pyproject.toml", "[project]\nname='app'\ndependencies=['ujson']\n")
    write(tmp_path, "fast.py", "try:\n    import ujson\nexcept ImportError:\n    import json\n")
    completed = run_check(tmp_path)
    assert (completed.returncode, completed.stdout, completed.stderr) == (0, "", "")
