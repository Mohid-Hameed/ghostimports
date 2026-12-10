import os

import pytest

from ghostimports.cli import main


def test_no_subcommand_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main([])
    assert exit_info.value.code == 2
    assert "usage" in capsys.readouterr().err.lower()


def test_unknown_subcommand_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["frobnicate"])
    assert exit_info.value.code == 2
    assert "usage" in capsys.readouterr().err.lower()


def test_imports_without_path_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["imports"])
    assert exit_info.value.code == 2
    assert "usage" in capsys.readouterr().err.lower()


def test_imports_with_unknown_option_is_a_usage_error(tmp_path, capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["imports", str(tmp_path), "--bogus"])
    assert exit_info.value.code == 2
    assert "unrecognized" in capsys.readouterr().err


def test_imports_rejects_a_file_path(tmp_path, capsys):
    source = tmp_path / "one.py"
    source.write_text("import yaml\n")
    assert main(["imports", str(source)]) == 2
    captured = capsys.readouterr()
    assert "not a directory" in captured.err
    assert captured.out == ""


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="needs permission checks")
def test_unreadable_source_file_is_reported_and_skipped(tmp_path, capsys):
    locked = tmp_path / "locked.py"
    locked.write_text("import yaml\n")
    locked.chmod(0)
    (tmp_path / "ok.py").write_text("import requests\n")
    try:
        code = main(["imports", str(tmp_path)])
    finally:
        locked.chmod(0o644)
    captured = capsys.readouterr()
    assert code in (0, 1, 2)
    assert "requests" in captured.out
    assert "locked.py" in captured.err


def test_directory_named_like_python_file_does_not_crash(tmp_path, capsys):
    (tmp_path / "pkg.py").mkdir()
    (tmp_path / "ok.py").write_text("import requests\n")
    assert main(["imports", str(tmp_path)]) == 0
    assert "requests" in capsys.readouterr().out


def test_broken_symlink_python_file_does_not_crash(tmp_path, capsys):
    (tmp_path / "dangling.py").symlink_to(tmp_path / "nowhere.py")
    (tmp_path / "ok.py").write_text("import requests\n")
    assert main(["imports", str(tmp_path)]) == 0
    captured = capsys.readouterr()
    assert "requests" in captured.out
    assert "Traceback" not in captured.err
