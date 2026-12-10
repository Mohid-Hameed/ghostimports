from pathlib import Path

from ghostimports.cli import main
from ghostimports.scanner import scan_dir


def write(root: Path, relative: str, text: str) -> None:
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(text.encode("utf-8"))


def test_empty_directory_prints_nothing_and_exits_zero(tmp_path, capsys):
    assert main(["imports", str(tmp_path)]) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_single_statement_importing_same_module_twice_counts_two_uses(tmp_path, capsys):
    write(tmp_path, "a.py", "import yaml, yaml\n")
    assert main(["imports", str(tmp_path)]) == 0
    assert capsys.readouterr().out == "yaml  a.py:1  (2 uses)\n"


def test_first_occurrence_is_lowest_line_in_earliest_file(tmp_path, capsys):
    write(tmp_path, "a.py", "x = 1\nimport yaml\nimport yaml\n")
    write(tmp_path, "b.py", "import yaml\n")
    main(["imports", str(tmp_path)])
    assert capsys.readouterr().out == "yaml  a.py:2  (3 uses)\n"


def test_unicode_and_space_in_paths_and_module_names(tmp_path, capsys):
    write(tmp_path, "my dir/módulo.py", "import café\n")
    main(["imports", str(tmp_path)])
    assert capsys.readouterr().out == "café  my dir/módulo.py:1  (1 use)\n"


def test_utf8_bom_file_is_parsed(tmp_path):
    write(tmp_path, "a.py", "﻿import yaml\n")
    assert [record.module for record in scan_dir(tmp_path)] == ["yaml"]


def test_null_byte_and_invalid_encoding_files_are_skipped_not_fatal(tmp_path, capsys):
    write(tmp_path, "nul.py", "import yaml\x00\n")
    (tmp_path / "bad.py").write_bytes(b"# coding: utf-8\nimport os\xff\xfe\n")
    write(tmp_path, "good.py", "import requests\n")
    assert main(["imports", str(tmp_path)]) == 0
    captured = capsys.readouterr()
    assert captured.out == "requests  good.py:1  (1 use)\n"
    assert "nul.py" in captured.err
    assert "bad.py" in captured.err


def test_very_deeply_nested_expression_does_not_crash_the_run(tmp_path, capsys):
    write(tmp_path, "deep.py", "x = " + "(" * 5000 + "1" + ")" * 5000 + "\n")
    write(tmp_path, "good.py", "import requests\n")
    assert main(["imports", str(tmp_path)]) == 0
    assert capsys.readouterr().out == "requests  good.py:1  (1 use)\n"


def test_many_files_and_very_long_line_are_scanned(tmp_path, capsys):
    for index in range(300):
        write(tmp_path, f"pkg_dir/m{index}.py", "import yaml\n")
    write(tmp_path, "long.py", "x = '" + "a" * 500_000 + "'\nimport requests\n")
    main(["imports", str(tmp_path)])
    assert capsys.readouterr().out.splitlines() == [
        "requests  long.py:2  (1 use)",
        "yaml  pkg_dir/m0.py:1  (300 uses)",
    ]
