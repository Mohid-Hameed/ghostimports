import os
from pathlib import Path

import pytest

from ghostimports.cli import main
from ghostimports.scanner import scan_dir


def write(root: Path, relative: str, text: str | bytes) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")


def run_check(root: Path, capsys, *extra: str) -> tuple[int, str, str]:
    try:
        code = main(["check", "--no-env", *extra, str(root)])
    except SystemExit as exit_request:
        code = exit_request.code
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_truncated_try_block_is_skipped_with_message_and_other_files_still_checked(
    tmp_path, capsys
):
    write(tmp_path, "broken.py", "try:\n    import ujson\nexcept ImportError\n")
    write(tmp_path, "ok.py", "import yaml\n")
    code, out, err = run_check(tmp_path, capsys)
    assert code == 1
    assert "broken.py" in err
    assert "Traceback" not in err
    assert "undeclared: yaml" in out
    assert "ujson" not in out


def test_syntax_error_in_test_file_is_reported_not_silently_dropped(tmp_path, capsys):
    write(tmp_path, "tests/test_a.py", "import pytest\ndef (:\n")
    code, out, err = run_check(tmp_path, capsys)
    assert "tests/test_a.py" in err
    assert "Traceback" not in err
    assert code == 0
    assert "pytest" not in out


def test_guarded_import_with_null_byte_in_file_is_skipped_cleanly(tmp_path, capsys):
    write(tmp_path, "fast.py", b"try:\n    import ujson\nexcept ImportError:\n    pass\n\x00\n")
    code, out, err = run_check(tmp_path, capsys)
    assert "fast.py" in err
    assert "Traceback" not in err
    assert out == ""
    assert code == 0


def test_guarded_import_does_not_hide_malformed_pyproject(tmp_path, capsys):
    write(tmp_path, "fast.py", "try:\n    import ujson\nexcept ImportError:\n    pass\n")
    write(tmp_path, "pyproject.toml", "[project\n")
    code, _, err = run_check(tmp_path, capsys)
    assert code == 2
    assert "pyproject.toml" in err
    assert "Traceback" not in err


def test_python_and_no_env_conflict_is_usage_error_even_with_only_guarded_imports(tmp_path, capsys):
    write(tmp_path, "fast.py", "try:\n    import ujson\nexcept ImportError:\n    pass\n")
    with pytest.raises(SystemExit) as exit_request:
        main(["check", "--python", "py", "--no-env", str(tmp_path)])
    assert exit_request.value.code == 2
    assert "not allowed with" in capsys.readouterr().err


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read files with mode 0")
def test_unreadable_test_file_is_skipped_with_message(tmp_path, capsys):
    write(tmp_path, "tests/test_a.py", "import pytest\n")
    (tmp_path / "tests" / "test_a.py").chmod(0)
    try:
        code, out, err = run_check(tmp_path, capsys)
    finally:
        (tmp_path / "tests" / "test_a.py").chmod(0o644)
    assert "Traceback" not in err
    assert code == 0
    assert "skipping" in err
    assert "test_a.py" in err
    assert out == ""


def test_test_import_with_only_unparsable_requirements_is_usage_error(tmp_path, capsys):
    write(tmp_path, "tests/test_a.py", "import pytest\n")
    write(tmp_path, "requirements-dev.txt", b"pytest\n\xff\xfe\x00\n")
    code, _, err = run_check(tmp_path, capsys)
    assert code == 2
    assert "requirements-dev.txt" in err
    assert "Traceback" not in err


def test_scan_dir_on_missing_directory_yields_nothing_without_crashing(tmp_path):
    assert list(scan_dir(tmp_path / "absent")) == []
