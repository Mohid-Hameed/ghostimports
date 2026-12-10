import subprocess
import sys
from pathlib import Path

SAMPLE = Path(__file__).parent.parent / "samples" / "agentpr"


def run_cli(*args, cwd=None):
    return subprocess.run(
        [sys.executable, "-m", "ghostimports", *args],
        capture_output=True,
        check=False,
        text=True,
        cwd=cwd,
    )


def write(root: Path, relative: str, text: str) -> None:
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def test_module_entry_point_on_sample_prints_expected_line():
    completed = run_cli("imports", str(SAMPLE))
    assert completed.returncode == 0
    assert "yaml  src/agentpr/loader.py" in completed.stdout
    assert completed.stderr == ""


def test_scanning_dot_from_inside_the_repo_gives_relative_paths(tmp_path):
    write(tmp_path, "app.py", "import numpy\n")
    completed = run_cli("imports", ".", cwd=tmp_path)
    assert completed.stdout.splitlines() == ["numpy  app.py:1  (1 use)"]


def test_realistic_repo_full_output(tmp_path):
    write(tmp_path, "pyproject.toml", "[project]\nname='demo'\n")
    write(tmp_path, "src/demo/__init__.py", "")
    write(
        tmp_path,
        "src/demo/core.py",
        "from __future__ import annotations\n"
        "import os, sys\n"
        "import yaml\n"
        "import numpy.linalg as la\n"
        "from . import sibling\n"
        "from demo import other\n"
        "try:\n"
        "    import ujson as json\n"
        "except ImportError:\n"
        "    import json\n"
        "def f():\n"
        "    import numpy\n"
        "    from requests.adapters import HTTPAdapter\n",
    )
    write(tmp_path, "tests/test_core.py", "import pytest\nimport yaml\nimport demo\n")
    write(tmp_path, "tools.py", "import requests\n")
    write(tmp_path, ".venv/lib/x.py", "import hidden_venv\n")
    write(tmp_path, ".git/hooks/x.py", "import hidden_git\n")
    write(tmp_path, "build/x.py", "import hidden_build\n")
    write(tmp_path, "node_modules/x.py", "import hidden_node\n")
    write(tmp_path, "broken.py", "def (:\n")
    completed = run_cli("imports", str(tmp_path))
    assert completed.returncode == 0
    assert completed.stdout.splitlines() == [
        "numpy  src/demo/core.py:4  (2 uses)",
        "pytest  tests/test_core.py:1  (1 use)",
        "requests  tools.py:1  (2 uses)",
        "ujson  src/demo/core.py:8  (1 use)",
        "yaml  src/demo/core.py:3  (2 uses)",
    ]
    assert "broken.py" in completed.stderr


def test_syntax_error_goes_to_stderr_not_stdout(tmp_path):
    write(tmp_path, "bad.py", "import (\n")
    write(tmp_path, "good.py", "import attr\n")
    completed = run_cli("imports", str(tmp_path))
    assert completed.returncode == 0
    assert completed.stdout.splitlines() == ["attr  good.py:1  (1 use)"]
    assert "bad.py" in completed.stderr
    assert "bad.py" not in completed.stdout


def test_missing_directory_exit_code_and_message(tmp_path):
    completed = run_cli("imports", str(tmp_path / "nope"))
    assert completed.returncode == 2
    assert completed.stdout == ""
    assert "nope" in completed.stderr


def test_no_arguments_is_usage_error_exit_two():
    completed = run_cli()
    assert completed.returncode == 2
    assert completed.stdout == ""


def test_root_level_module_and_package_are_first_party(tmp_path):
    write(tmp_path, "helpers.py", "import requests\n")
    write(tmp_path, "pkg/__init__.py", "")
    write(tmp_path, "main.py", "import helpers\nimport pkg.sub\nimport requests\n")
    completed = run_cli("imports", str(tmp_path))
    assert completed.stdout.splitlines() == ["requests  helpers.py:1  (2 uses)"]


def test_scanned_directory_that_is_itself_dot_named_is_still_scanned(tmp_path):
    root = tmp_path / ".work"
    write(root, "a.py", "import attr\n")
    completed = run_cli("imports", str(root))
    assert completed.stdout.splitlines() == ["attr  a.py:1  (1 use)"]
