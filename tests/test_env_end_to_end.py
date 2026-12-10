import json
import subprocess
import sys
from pathlib import Path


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


def fake_python(path: Path, packages: dict, installed: list[str]) -> Path:
    payload = json.dumps({"packages": packages, "installed": installed})
    write(path.parent, path.name, f"#!{sys.executable}\nprint({payload!r})\n")
    path.chmod(0o755)
    return path


def failing_python(path: Path, stderr_text: str) -> Path:
    write(path.parent, path.name, f"#!/bin/sh\necho {stderr_text} >&2\nexit 3\n")
    path.chmod(0o755)
    return path


def build_repo(root: Path) -> None:
    write(
        root,
        "pyproject.toml",
        '[project]\nname = "demo"\nversion = "0"\n'
        'dependencies = ["requests>=2", "click>=8", "some_dist"]\n'
        '[project.optional-dependencies]\nfast = ["orjson"]\n'
        '[dependency-groups]\ndev = ["pytest"]\n',
    )
    write(
        root,
        "src/demo/app.py",
        "import requests\n"
        "import _private_mod\n"
        "import yaml\n"
        "import PIL\n"
        "try:\n"
        "    import ujson\n"
        "except ImportError:\n"
        "    ujson = None\n",
    )


def test_venv_interpreter_drives_full_output(tmp_path):
    build_repo(tmp_path)
    fake_python(
        tmp_path / ".venv" / "bin" / "python",
        {"_private_mod": ["some-dist"], "requests": ["requests"], "yaml": ["PyYAML"]},
        ["requests", "some-dist", "PyYAML", "pillow"],
    )
    completed = run_cli("check", str(tmp_path), "--exit-zero")
    assert completed.returncode == 0
    assert completed.stderr == ""
    assert completed.stdout.splitlines() == [
        "undeclared: PIL (pillow, via alias)  src/demo/app.py:4",
        "undeclared: ujson (ujson, via name)  src/demo/app.py:6",
        "undeclared: yaml (pyyaml, via env)  src/demo/app.py:3",
        "not installed: ujson (ujson, via name)  src/demo/app.py:6",
        "unused: click",
    ]


def test_python_flag_overrides_venv_and_exit_code_is_one(tmp_path):
    build_repo(tmp_path)
    fake_python(tmp_path / ".venv" / "bin" / "python", {}, [])
    other = fake_python(
        tmp_path.parent / f"{tmp_path.name}-other" / "py",
        {"_private_mod": ["some-dist"], "requests": ["requests"]},
        ["requests", "some-dist", "pillow", "pyyaml", "ujson"],
    )
    completed = run_cli("check", str(tmp_path), "--python", str(other))
    assert completed.returncode == 1
    assert "not installed" not in completed.stdout
    assert "unused: click" in completed.stdout.splitlines()


def test_no_env_ignores_broken_venv_silently(tmp_path):
    build_repo(tmp_path)
    failing_python(tmp_path / ".venv" / "bin" / "python", "boom")
    completed = run_cli("check", str(tmp_path), "--no-env", "--exit-zero")
    assert completed.stderr == ""
    assert "not installed" not in completed.stdout
    assert "undeclared: _private_mod (_private_mod, via name)" in completed.stdout


def test_broken_venv_warns_once_and_still_reports_aliases(tmp_path):
    build_repo(tmp_path)
    failing_python(tmp_path / ".venv" / "bin" / "python", "boom")
    completed = run_cli("check", str(tmp_path), "--exit-zero")
    assert completed.returncode == 0
    assert completed.stderr.count("warning") == 1
    assert "boom" in completed.stderr
    assert "not installed" not in completed.stdout
    assert "undeclared: yaml (PyYAML, via alias)" in completed.stdout


def test_clean_repo_with_env_exits_zero_and_prints_nothing(tmp_path):
    write(tmp_path, "requirements.txt", "PyYAML==6.0\nPillow\n")
    write(tmp_path, "main.py", "import yaml\nfrom PIL import Image\nimport os\n")
    python = fake_python(
        tmp_path / "py", {"yaml": ["PyYAML"], "PIL": ["Pillow"]}, ["PyYAML", "Pillow"]
    )
    completed = run_cli("check", str(tmp_path), "--python", str(python))
    assert completed.returncode == 0
    assert completed.stdout == ""
    assert completed.stderr == ""


def test_declared_but_not_installed_import_is_only_not_installed(tmp_path):
    write(tmp_path, "requirements.txt", "requests\n")
    write(tmp_path, "main.py", "import requests\n")
    python = fake_python(tmp_path / "py", {}, [])
    completed = run_cli("check", str(tmp_path), "--python", str(python))
    assert completed.returncode == 1
    assert completed.stdout.splitlines() == [
        "not installed: requests (requests, via name)  main.py:1"
    ]


def test_sample_with_env_prints_unused_click_and_not_installed_requests(tmp_path):
    sample = Path(__file__).parent.parent / "samples" / "agentpr"
    python = fake_python(tmp_path / "py", {}, ["pyyaml"])
    completed = run_cli("check", str(sample), "--python", str(python), "--exit-zero")
    lines = completed.stdout.splitlines()
    assert "unused: click" in lines
    assert any(line.startswith("not installed: requests") for line in lines)
    assert not any(line.startswith("not installed: yaml") for line in lines)


def test_test_only_import_of_declared_main_dep_is_not_unused(tmp_path):
    write(tmp_path, "requirements.txt", "requests\nclick\n")
    write(tmp_path, "tests/test_x.py", "import click\n")
    write(tmp_path, "app.py", "import requests\n")
    python = fake_python(tmp_path / "py", {}, ["requests", "click"])
    completed = run_cli("check", str(tmp_path), "--python", str(python))
    assert completed.stdout == ""
    assert completed.returncode == 0
