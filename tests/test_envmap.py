import json
import stat
import sys
from pathlib import Path

from ghostimports.envmap import EnvInfo, find_python, load_env


def fake_interpreter(directory: Path, body: str, name: str = "fakepython") -> Path:
    """Write an executable script that ignores its arguments and runs body."""
    script = directory / name
    script.write_text(f"#!{sys.executable}\n{body}\n")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return script


def test_load_env_reads_import_map_and_normalizes_names(tmp_path):
    payload = {
        "packages": {"yaml": ["PyYAML"], "_private_mod": ["Some_Dist"], "ns": ["a.b", "A-B"]},
        "installed": ["PyYAML", "Some_Dist", "requests"],
    }
    python = fake_interpreter(tmp_path, f"print({json.dumps(json.dumps(payload))})")

    env = load_env(python)

    assert env == EnvInfo(
        import_map={"yaml": ("pyyaml",), "_private_mod": ("some-dist",), "ns": ("a-b",)},
        installed=frozenset({"pyyaml", "some-dist", "requests"}),
    )


def test_failing_interpreter_warns_and_returns_none(tmp_path, capsys):
    python = fake_interpreter(tmp_path, "import sys\nsys.stderr.write('boom\\n')\nsys.exit(3)")

    assert load_env(python) is None

    err = capsys.readouterr().err
    assert "warning" in err
    assert "boom" in err


def test_missing_interpreter_warns_and_returns_none(tmp_path, capsys):
    assert load_env(tmp_path / "nope") is None
    assert "warning" in capsys.readouterr().err


def test_non_json_output_warns_and_returns_none(tmp_path, capsys):
    python = fake_interpreter(tmp_path, "print('not json')")

    assert load_env(python) is None
    assert "unexpected output" in capsys.readouterr().err


def test_json_with_wrong_shape_warns_and_returns_none(tmp_path, capsys):
    python = fake_interpreter(tmp_path, "print('{\"packages\": {}}')")

    assert load_env(python) is None
    assert "unexpected output" in capsys.readouterr().err


def test_load_env_against_the_real_interpreter_sees_pytest():
    env = load_env(Path(sys.executable))

    assert env is not None
    assert "pytest" in env.installed
    assert "pytest" in env.import_map


def test_find_python_prefers_explicit_path(tmp_path):
    explicit = tmp_path / "custom"
    (tmp_path / ".venv" / "bin").mkdir(parents=True)
    (tmp_path / ".venv" / "bin" / "python").write_text("")

    assert find_python(tmp_path, explicit) == explicit


def test_find_python_uses_repo_venv_when_present(tmp_path):
    venv_python = tmp_path / ".venv" / "bin" / "python"
    venv_python.parent.mkdir(parents=True)
    venv_python.write_text("")

    assert find_python(tmp_path) == venv_python


def test_find_python_uses_windows_venv_layout(tmp_path):
    venv_python = tmp_path / ".venv" / "Scripts" / "python.exe"
    venv_python.parent.mkdir(parents=True)
    venv_python.write_text("")

    assert find_python(tmp_path) == venv_python


def test_find_python_falls_back_to_current_interpreter(tmp_path):
    assert find_python(tmp_path) == Path(sys.executable)
