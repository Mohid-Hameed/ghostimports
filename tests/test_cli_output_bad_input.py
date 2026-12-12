import json
from pathlib import Path

import pytest

from ghostimports.cli import main


def write(root: Path, relative: str, content: str | bytes) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")


def test_malformed_pyproject_leaves_existing_output_file_untouched(tmp_path, capsys):
    repo = tmp_path / "repo"
    write(repo, "pyproject.toml", "[project\nname = ")
    report = tmp_path / "report.json"
    report.write_text("previous report", encoding="utf-8")

    code = main(["check", str(repo), "--no-env", "--format", "json", "--output", str(report)])

    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert captured.err.strip()
    assert "Traceback" not in captured.err
    assert report.read_text(encoding="utf-8") == "previous report"


def test_malformed_pyproject_does_not_create_the_output_file(tmp_path, capsys):
    repo = tmp_path / "repo"
    write(repo, "pyproject.toml", "not = [valid")
    report = tmp_path / "report.sarif"

    code = main(["check", str(repo), "--no-env", "--format", "sarif", "--output", str(report)])

    assert code == 2
    assert not report.exists()
    assert capsys.readouterr().out == ""


def test_output_path_that_is_a_directory_is_a_usage_error_with_empty_stdout(tmp_path, capsys):
    repo = tmp_path / "repo"
    write(repo, "app.py", "import yaml\n")
    target = tmp_path / "out"
    target.mkdir()

    code = main(["check", str(repo), "--no-env", "--format", "json", "--output", str(target)])

    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert "cannot write" in captured.err


def test_unwritable_output_with_exit_zero_still_fails(tmp_path, capsys):
    repo = tmp_path / "repo"
    write(repo, "app.py", "import yaml\n")
    target = tmp_path / "missing" / "report.json"

    code = main(["check", str(repo), "--no-env", "--exit-zero", "--output", str(target)])

    assert code == 2
    assert "cannot write" in capsys.readouterr().err


@pytest.mark.parametrize("flag", [["--format", "json"], ["--output", "report.json"]])
def test_imports_subcommand_rejects_report_flags(tmp_path, capsys, flag):
    with pytest.raises(SystemExit) as exit_request:
        main(["imports", str(tmp_path), *flag])

    assert exit_request.value.code == 2
    assert "unrecognized arguments" in capsys.readouterr().err


@pytest.mark.parametrize("flag", ["--format", "--output"])
def test_report_flag_without_value_is_a_usage_error(tmp_path, capsys, flag):
    with pytest.raises(SystemExit) as exit_request:
        main(["check", str(tmp_path), flag])

    assert exit_request.value.code == 2
    assert "expected one argument" in capsys.readouterr().err


def test_python_flag_pointing_nowhere_keeps_json_stdout_parseable(tmp_path, capsys):
    repo = tmp_path / "repo"
    write(repo, "app.py", "import yaml\n")

    code = main(["check", str(repo), "--python", str(tmp_path / "no-python"), "--format", "json"])

    captured = capsys.readouterr()
    assert code == 1
    assert captured.err.strip()
    assert json.loads(captured.out)["summary"]["undeclared"] == 1


@pytest.mark.parametrize(
    "content",
    [b"import yaml\n\x00\n", b"def broken(:\n", b"\xff\xfe import yaml\n"],
    ids=["null-byte", "syntax-error", "invalid-utf8"],
)
def test_undecodable_or_invalid_source_does_not_crash_json_output(tmp_path, capsys, content):
    repo = tmp_path / "repo"
    write(repo, "bad.py", content)
    write(repo, "good.py", "import requests\n")

    code = main(["check", str(repo), "--no-env", "--format", "json"])

    captured = capsys.readouterr()
    assert "Traceback" not in captured.err
    assert code == 1
    assert "requests" in {f["module"] for f in json.loads(captured.out)["findings"]}
