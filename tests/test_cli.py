from pathlib import Path

from ghostimports.cli import main


def test_version_prints_name_and_version(capsys):
    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == "ghostimports 0.1.0"


SAMPLE = Path(__file__).parent.parent / "samples" / "agentpr"


def test_imports_lists_third_party_modules_of_sample(capsys):
    assert main(["imports", str(SAMPLE)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "PIL  src/agentpr/loader.py:5  (1 use)",
        "requests  src/agentpr/fast.py:1  (2 uses)",
        "yaml  src/agentpr/loader.py:4  (1 use)",
    ]


def test_imports_rejects_missing_directory(tmp_path, capsys):
    assert main(["imports", str(tmp_path / "missing")]) == 2
    assert "not a directory" in capsys.readouterr().err


def test_check_reports_undeclared_sample_imports(capsys):
    assert main(["check", str(SAMPLE)]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "undeclared: PIL (pillow, via alias)  src/agentpr/loader.py:5",
        "undeclared: yaml (PyYAML, via alias)  src/agentpr/loader.py:4",
    ]


def test_check_exit_zero_still_prints_findings(capsys):
    assert main(["check", str(SAMPLE), "--exit-zero"]) == 0
    assert "undeclared: yaml (PyYAML, via alias)" in capsys.readouterr().out


def test_check_is_clean_when_everything_is_declared(tmp_path, capsys):
    (tmp_path / "app.py").write_text("import yaml\nimport requests\nimport foo_bar\n")
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "app"\nversion = "0"\ndependencies = ["pyyaml>=6", "Foo.Bar"]\n'
    )
    (tmp_path / "requirements.txt").write_text("requests==2.31  # http\n")
    assert main(["check", str(tmp_path)]) == 0
    assert capsys.readouterr().out == ""


def test_check_names_the_import_when_no_alias_applies(tmp_path, capsys):
    (tmp_path / "app.py").write_text("import requests\n")
    assert main(["check", str(tmp_path)]) == 1
    assert capsys.readouterr().out == "undeclared: requests (requests, via name)  app.py:1\n"


def test_check_rejects_missing_directory(tmp_path, capsys):
    assert main(["check", str(tmp_path / "missing")]) == 2
    assert "not a directory" in capsys.readouterr().err
