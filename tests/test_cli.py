import json
import sys
from pathlib import Path

import pytest

from ghostimports.cli import main


def test_version_prints_name_and_version(capsys):
    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == "ghostimports 0.1.0"


SAMPLE = Path(__file__).parent.parent / "samples" / "agentpr"


def test_imports_lists_third_party_modules_of_sample(capsys):
    assert main(["imports", str(SAMPLE)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "PIL  src/agentpr/loader.py:5  (1 use)",
        "pytest  tests/test_loader.py:1  (1 use)",
        "requests  src/agentpr/fast.py:6  (2 uses)",
        "ujson  src/agentpr/fast.py:2  (1 use)",
        "yaml  src/agentpr/loader.py:4  (1 use)",
    ]


def test_imports_rejects_missing_directory(tmp_path, capsys):
    assert main(["imports", str(tmp_path / "missing")]) == 2
    assert "not a directory" in capsys.readouterr().err


def test_check_reports_undeclared_sample_imports(capsys):
    assert main(["check", "--no-env", str(SAMPLE)]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "undeclared: PIL (pillow, via alias)  src/agentpr/loader.py:5",
        "undeclared: yaml (PyYAML, via alias)  src/agentpr/loader.py:4",
        "unused: click",
        "optional: ujson (guarded)  src/agentpr/fast.py:2",
        "ignored: 1",
    ]


def test_check_exit_zero_still_prints_findings(capsys):
    assert main(["check", "--no-env", str(SAMPLE), "--exit-zero"]) == 0
    assert "undeclared: yaml (PyYAML, via alias)" in capsys.readouterr().out


def test_check_is_clean_when_everything_is_declared(tmp_path, capsys):
    (tmp_path / "app.py").write_text("import yaml\nimport requests\nimport foo_bar\n")
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "app"\nversion = "0"\ndependencies = ["pyyaml>=6", "Foo.Bar"]\n'
    )
    (tmp_path / "requirements.txt").write_text("requests==2.31  # http\n")
    assert main(["check", "--no-env", str(tmp_path)]) == 0
    assert capsys.readouterr().out == ""


def test_check_names_the_import_when_no_alias_applies(tmp_path, capsys):
    (tmp_path / "app.py").write_text("import requests\n")
    assert main(["check", "--no-env", str(tmp_path)]) == 1
    assert capsys.readouterr().out == "undeclared: requests (requests, via name)  app.py:1\n"


def test_check_rejects_missing_directory(tmp_path, capsys):
    assert main(["check", "--no-env", str(tmp_path / "missing")]) == 2
    assert "not a directory" in capsys.readouterr().err


def fake_python(directory: Path, installed: list[str]) -> Path:
    script = directory / "fakepython"
    payload = json.dumps({"packages": {}, "installed": installed})
    script.write_text(f"#!{sys.executable}\nprint({payload!r})\n")
    script.chmod(0o755)
    return script


def test_check_with_python_flag_reports_unused_and_not_installed(tmp_path, capsys):
    interpreter = fake_python(tmp_path, ["click", "pyyaml", "pillow"])
    assert main(["check", str(SAMPLE), "--python", str(interpreter), "--exit-zero"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "not installed: requests (requests, via name)  src/agentpr/fast.py:6" in lines
    assert "unused: click" in lines
    assert not any(line.startswith("not installed: yaml") for line in lines)


def test_no_env_skips_the_not_installed_check(capsys):
    assert main(["check", str(SAMPLE), "--no-env", "--exit-zero"]) == 0
    out = capsys.readouterr().out
    assert "not installed" not in out
    assert "unused: click" in out


def test_unusable_python_flag_warns_and_falls_back_to_aliases(tmp_path, capsys):
    assert main(["check", str(SAMPLE), "--python", str(tmp_path / "missing")]) == 1
    captured = capsys.readouterr()
    assert "warning" in captured.err
    assert "undeclared: yaml (PyYAML, via alias)" in captured.out
    assert "not installed" not in captured.out


def test_python_and_no_env_cannot_be_combined(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["check", str(SAMPLE), "--python", "x", "--no-env"])
    assert exit_info.value.code == 2


def test_repo_venv_interpreter_is_used_by_default(tmp_path, capsys):
    (tmp_path / "app.py").write_text("import requests\n")
    venv_bin = tmp_path / ".venv" / "bin"
    venv_bin.mkdir(parents=True)
    fake_python(venv_bin, []).rename(venv_bin / "python")
    assert main(["check", str(tmp_path)]) == 1
    assert "not installed: requests" in capsys.readouterr().out


def test_check_prints_undeclared_test_import_without_failing_on_optional(tmp_path, capsys):
    (tmp_path / "app.py").write_text("try:\n    import ujson\nexcept ImportError:\n    pass\n")
    assert main(["check", "--no-env", str(tmp_path)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "optional: ujson (guarded)  app.py:2",
    ]
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_app.py").write_text("import pytest\n")
    assert main(["check", "--no-env", str(tmp_path)]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "undeclared (test): pytest (pytest, via name)  tests/test_app.py:1",
        "optional: ujson (guarded)  app.py:2",
    ]
