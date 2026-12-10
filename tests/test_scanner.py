from pathlib import Path

from ghostimports.scanner import ImportRecord, scan_dir


def write(root: Path, relative: str, text: str) -> None:
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)


def test_records_top_level_module_for_both_import_forms(tmp_path):
    write(tmp_path, "app.py", "import a.b.c\nfrom d.e import f\nimport g, h\n")

    records = list(scan_dir(tmp_path))

    assert records == [
        ImportRecord("a", Path("app.py"), 1),
        ImportRecord("d", Path("app.py"), 2),
        ImportRecord("g", Path("app.py"), 3),
        ImportRecord("h", Path("app.py"), 3),
    ]


def test_relative_imports_are_ignored(tmp_path):
    write(tmp_path, "pkg/mod.py", "from . import x\nfrom .sibling import y\nfrom .. import z\n")

    assert list(scan_dir(tmp_path)) == []


def test_finds_nested_and_function_level_imports(tmp_path):
    write(tmp_path, "pkg/mod.py", "def f():\n    import yaml\n")
    write(tmp_path, "guarded.py", "try:\n    import ujson\nexcept ImportError:\n    pass\n")

    found = {(r.module, r.file, r.line) for r in scan_dir(tmp_path)}

    assert found == {
        ("yaml", Path("pkg/mod.py"), 2),
        ("ujson", Path("guarded.py"), 2),
    }


def test_ignored_directories_are_skipped(tmp_path):
    for name in [".venv", "venv", "build", "dist", "node_modules", "__pycache__", ".hidden"]:
        write(tmp_path, f"{name}/skipped.py", "import skipped\n")
    write(tmp_path, "src/kept.py", "import kept\n")

    assert [r.module for r in scan_dir(tmp_path)] == ["kept"]


def test_syntax_error_is_reported_and_other_files_still_scanned(tmp_path, capsys):
    write(tmp_path, "broken.py", "import os\ndef (:\n")
    write(tmp_path, "good.py", "import requests\n")

    records = list(scan_dir(tmp_path))

    assert [r.module for r in records] == ["requests"]
    assert "broken.py" in capsys.readouterr().err


def test_non_python_files_are_ignored(tmp_path):
    write(tmp_path, "notes.txt", "import nothing\n")

    assert list(scan_dir(tmp_path)) == []
