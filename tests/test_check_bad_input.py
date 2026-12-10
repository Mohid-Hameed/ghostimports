from pathlib import Path

import pytest

from ghostimports.cli import main


def write(root: Path, relative: str, text: str | bytes) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")


def run_check(root: Path, capsys) -> tuple[int, str, str]:
    try:
        code = main(["check", "--no-env", str(root)])
    except SystemExit as exit_request:
        code = exit_request.code
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def assert_clean_failure(code, err):
    assert code == 2
    assert err.strip()
    assert "Traceback" not in err


def test_malformed_pyproject_is_a_usage_error_not_a_traceback(tmp_path, capsys):
    write(tmp_path, "app.py", "import yaml\n")
    write(tmp_path, "pyproject.toml", "[project\ndependencies = [\n")
    code, _, err = run_check(tmp_path, capsys)
    assert_clean_failure(code, err)
    assert "pyproject.toml" in err


def test_pyproject_with_invalid_utf8_is_a_usage_error(tmp_path, capsys):
    write(tmp_path, "app.py", "import yaml\n")
    write(tmp_path, "pyproject.toml", b'[project]\nname = "\xff\xfe"\n')
    code, _, err = run_check(tmp_path, capsys)
    assert_clean_failure(code, err)
    assert "pyproject.toml" in err


def test_requirements_with_invalid_utf8_is_a_usage_error(tmp_path, capsys):
    write(tmp_path, "app.py", "import yaml\n")
    write(tmp_path, "requirements.txt", b"requests\n\xff\xfe\x00bad\n")
    code, _, err = run_check(tmp_path, capsys)
    assert_clean_failure(code, err)
    assert "requirements.txt" in err


def test_dependencies_given_as_a_string_is_rejected_not_read_per_character(tmp_path, capsys):
    write(tmp_path, "app.py", "import requests\n")
    write(tmp_path, "pyproject.toml", '[project]\ndependencies = "requests"\n')
    code, out, err = run_check(tmp_path, capsys)
    assert_clean_failure(code, err)
    assert out == ""


def test_dependencies_given_as_a_table_is_rejected(tmp_path, capsys):
    write(tmp_path, "app.py", "import requests\n")
    write(tmp_path, "pyproject.toml", "[project.dependencies]\nrequests = '1'\n")
    code, _, err = run_check(tmp_path, capsys)
    assert_clean_failure(code, err)


def test_optional_dependencies_with_non_table_value_is_rejected(tmp_path, capsys):
    write(tmp_path, "app.py", "import requests\n")
    write(tmp_path, "pyproject.toml", '[project]\noptional-dependencies = ["requests"]\n')
    code, _, err = run_check(tmp_path, capsys)
    assert_clean_failure(code, err)


def test_directory_named_like_a_requirements_file_is_not_a_crash(tmp_path, capsys):
    write(tmp_path, "app.py", "import requests\n")
    (tmp_path / "requirements-extra.txt").mkdir()
    code, out, err = run_check(tmp_path, capsys)
    assert "Traceback" not in err
    assert code == 1
    assert "undeclared: requests" in out


def test_check_rejects_a_file_path(tmp_path, capsys):
    target = tmp_path / "app.py"
    target.write_text("import yaml\n")
    code, _, err = run_check(target, capsys)
    assert code == 2
    assert "not a directory" in err


def test_check_without_path_and_with_unknown_option_are_usage_errors(tmp_path, capsys):
    for argv in (["check"], ["check", "--no-env", str(tmp_path), "--bogus"]):
        with pytest.raises(SystemExit) as exit_request:
            main(argv)
        assert exit_request.value.code == 2
        assert "Traceback" not in capsys.readouterr().err
