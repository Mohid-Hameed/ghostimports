from pathlib import Path

import pytest

from ghostimports.cli import main


def write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def run_check(capsys, *args: str) -> tuple[int, str, str]:
    try:
        code = main(["check", "--no-env", *args])
    except SystemExit as exit_request:
        code = exit_request.code
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.mark.parametrize(
    ("table", "key"),
    [
        ('ignore_modules = "PIL"', "ignore_modules"),
        ("ignore_unused = [1, 2]", "ignore_unused"),
        ('exclude = { a = "b" }', "exclude"),
        ('mapping = ["mymod"]', "mapping"),
        ("mapping = { mymod = 3 }", "mapping"),
        ('mapping = { mymod = ["a"] }', "mapping"),
    ],
)
def test_wrongly_typed_config_value_is_a_usage_error_naming_the_key(tmp_path, capsys, table, key):
    write(tmp_path, "app.py", "import yaml\n")
    write(tmp_path, "pyproject.toml", f"[tool.ghostimports]\n{table}\n")
    code, out, err = run_check(capsys, str(tmp_path))
    assert code == 2
    assert key in err
    assert "Traceback" not in err
    assert out == ""


def test_tool_ghostimports_that_is_not_a_table_is_a_usage_error(tmp_path, capsys):
    write(tmp_path, "app.py", "import yaml\n")
    write(tmp_path, "pyproject.toml", '[tool]\nghostimports = "strict"\n')
    code, _, err = run_check(capsys, str(tmp_path))
    assert code == 2
    assert "ghostimports" in err
    assert "Traceback" not in err


def test_pyproject_that_is_a_directory_is_a_clean_failure(tmp_path, capsys):
    write(tmp_path, "app.py", "import yaml\n")
    (tmp_path / "pyproject.toml").mkdir()
    code, _, err = run_check(capsys, str(tmp_path))
    assert code == 2
    assert "pyproject.toml" in err
    assert "Traceback" not in err


def test_unknown_config_key_warns_on_stderr_without_changing_the_exit_code(tmp_path, capsys):
    write(tmp_path, "app.py", "import yaml\n")
    write(
        tmp_path,
        "pyproject.toml",
        '[project]\nname = "x"\ndependencies = ["pyyaml"]\n\n'
        '[tool.ghostimports]\nignore_module = ["PIL"]\n',
    )
    code, _, err = run_check(capsys, str(tmp_path))
    assert code == 0
    assert "ignore_module" in err
    assert "warning" in err


def test_ignore_flag_without_a_value_is_a_usage_error(tmp_path, capsys):
    write(tmp_path, "app.py", "import yaml\n")
    code, _, err = run_check(capsys, str(tmp_path), "--ignore")
    assert code == 2
    assert "--ignore" in err


def test_output_into_a_missing_directory_fails_cleanly_and_keeps_stdout_empty(tmp_path, capsys):
    write(tmp_path, "app.py", "import yaml\n")
    target = tmp_path / "no" / "such" / "report.json"
    code, out, err = run_check(capsys, str(tmp_path), "--format", "json", "--output", str(target))
    assert code == 2
    assert "report.json" in err
    assert "Traceback" not in err
    assert out == ""
