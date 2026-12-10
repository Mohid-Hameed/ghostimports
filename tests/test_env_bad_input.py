import subprocess
import sys
from pathlib import Path

import pytest

from ghostimports import envmap
from ghostimports.cli import main
from ghostimports.envmap import load_env


def fake_interpreter(directory: Path, body: str) -> Path:
    script = directory / "fakepython"
    script.write_text(f"#!{sys.executable}\n{body}\n")
    script.chmod(0o755)
    return script


def test_interpreter_printing_invalid_utf8_warns_instead_of_crashing(tmp_path, capsys):
    python = fake_interpreter(tmp_path, "import sys\nsys.stdout.buffer.write(b'\\xff\\xfe')")
    assert load_env(python) is None
    assert "warning" in capsys.readouterr().err


def test_interpreter_timeout_warns_and_returns_none(tmp_path, monkeypatch, capsys):
    def time_out(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="python", timeout=envmap.TIMEOUT_SECONDS)

    monkeypatch.setattr(envmap.subprocess, "run", time_out)
    assert load_env(tmp_path / "python") is None
    assert "warning" in capsys.readouterr().err


def test_distribution_list_given_as_a_string_is_not_read_per_character(tmp_path, capsys):
    python = fake_interpreter(
        tmp_path,
        'print(\'{"packages": {"yaml": "PyYAML"}, "installed": []}\')',
    )
    assert load_env(python) is None
    assert "unexpected output" in capsys.readouterr().err


def test_installed_given_as_a_string_is_not_read_per_character(tmp_path, capsys):
    python = fake_interpreter(
        tmp_path,
        'print(\'{"packages": {}, "installed": "requests"}\')',
    )
    assert load_env(python) is None
    assert "unexpected output" in capsys.readouterr().err


def test_null_json_output_warns(tmp_path, capsys):
    python = fake_interpreter(tmp_path, "print('null')")
    assert load_env(python) is None
    assert "warning" in capsys.readouterr().err


def test_python_flag_pointing_at_a_directory_warns_and_falls_back(tmp_path, capsys):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text("import yaml\n")
    code = main(["check", str(repo), "--python", str(tmp_path), "--exit-zero"])
    captured = capsys.readouterr()
    assert code == 0
    assert "warning" in captured.err
    assert "Traceback" not in captured.err
    assert "undeclared: yaml" in captured.out


def test_python_flag_without_value_is_a_usage_error(tmp_path, capsys):
    with pytest.raises(SystemExit) as stop:
        main(["check", str(tmp_path), "--python"])
    assert stop.value.code == 2
    assert "--python" in capsys.readouterr().err


def test_failing_venv_interpreter_falls_back_to_aliases_with_warning(tmp_path, capsys):
    repo = tmp_path / "repo"
    (repo / ".venv" / "bin").mkdir(parents=True)
    (repo / "app.py").write_text("import yaml\n")
    fake = repo / ".venv" / "bin" / "python"
    fake.write_text(f"#!{sys.executable}\nimport sys\nsys.exit(3)\n")
    fake.chmod(0o755)
    assert main(["check", str(repo)]) == 1
    captured = capsys.readouterr()
    assert "warning" in captured.err
    assert "undeclared: yaml (PyYAML, via alias)" in captured.out
