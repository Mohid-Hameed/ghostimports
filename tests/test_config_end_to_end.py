import json
import subprocess
import sys
from pathlib import Path

PYPROJECT_HEAD = "[project]\nname='demo'\nversion='1'\n"


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "ghostimports", *args],
        capture_output=True,
        check=False,
        text=True,
    )


def write(root: Path, relative: str, text: str) -> None:
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def fake_python(directory: Path, installed: list[str]) -> Path:
    script = directory / "fakepython"
    payload = json.dumps({"packages": {}, "installed": installed})
    script.write_text(f"#!{sys.executable}\nprint({payload!r})\n")
    script.chmod(0o755)
    return script


def test_mapping_exclude_and_ignore_unused_work_together(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        PYPROJECT_HEAD
        + "dependencies=['my-dist','Gun_Icorn']\n"
        + "[tool.ghostimports]\n"
        + "mapping={mymod='my-dist'}\n"
        + "ignore_unused=['gun-icorn']\n"
        + "exclude=['scripts/**']\n",
    )
    write(tmp_path, "app.py", "import mymod\n")
    write(tmp_path, "scripts/tool.py", "import notdeclared\n")

    completed = run_cli("check", "--no-env", str(tmp_path))

    assert completed.returncode == 0
    assert completed.stdout.splitlines() == ["ignored: 1"]
    assert completed.stderr == ""


def test_unknown_key_warns_on_stderr_but_still_reports(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        PYPROJECT_HEAD + "dependencies=[]\n[tool.ghostimports]\nbogus=1\n",
    )
    write(tmp_path, "app.py", "import ujson\n")

    completed = run_cli("check", "--no-env", str(tmp_path))

    assert completed.returncode == 1
    assert "bogus" in completed.stderr
    assert completed.stdout.splitlines() == ["undeclared: ujson (ujson, via name)  app.py:1"]


def test_ignored_declared_module_missing_from_env_is_silent(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        PYPROJECT_HEAD + "dependencies=['click']\n[tool.ghostimports]\nignore_modules=['click']\n",
    )
    write(tmp_path, "app.py", "import click\n")
    interpreter = fake_python(tmp_path, [])

    completed = run_cli("check", str(tmp_path), "--python", str(interpreter))

    assert completed.returncode == 0
    assert "click" not in completed.stdout.replace("ignored", "")


def test_ignored_module_is_absent_from_json_output(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        PYPROJECT_HEAD + "dependencies=[]\n[tool.ghostimports]\nignore_modules=['PIL']\n",
    )
    write(tmp_path, "app.py", "import PIL\n")

    completed = run_cli("check", "--no-env", str(tmp_path), "--format", "json")

    assert completed.returncode == 0
    json.loads(completed.stdout)
    assert "PIL" not in completed.stdout


def test_ignore_flag_applies_to_guarded_imports(tmp_path):
    write(tmp_path, "pyproject.toml", PYPROJECT_HEAD + "dependencies=[]\n")
    write(
        tmp_path,
        "app.py",
        "try:\n    import ujson\nexcept ImportError:\n    ujson = None\n",
    )

    completed = run_cli("check", "--no-env", str(tmp_path), "--ignore", "ujson")

    assert completed.returncode == 0
    assert completed.stdout.splitlines() == ["ignored: 1"]


def test_config_type_error_is_a_usage_error_without_traceback(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        PYPROJECT_HEAD + "dependencies=[]\n[tool.ghostimports]\nignore_modules='PIL'\n",
    )
    write(tmp_path, "app.py", "import PIL\n")

    completed = run_cli("check", "--no-env", str(tmp_path))

    assert completed.returncode == 2
    assert "Traceback" not in completed.stderr
    assert "ignore_modules" in completed.stderr


def test_exclude_applies_to_the_imports_command(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        PYPROJECT_HEAD + "dependencies=[]\n[tool.ghostimports]\nexclude=['scripts/**']\n",
    )
    write(tmp_path, "scripts/tool.py", "import secretmod\n")
    write(tmp_path, "app.py", "import yaml\n")

    completed = run_cli("imports", str(tmp_path))

    assert "secretmod" not in completed.stdout
    assert "yaml" in completed.stdout
