from pathlib import Path

from ghostimports.classify import first_party_modules, third_party
from ghostimports.scanner import ImportRecord, scan_dir


def write(root: Path, relative: str, text: str = "") -> None:
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)


def test_first_party_in_repo_root_layout(tmp_path):
    write(tmp_path, "mypkg/__init__.py")
    write(tmp_path, "helpers.py")
    write(tmp_path, "docs/readme.txt")
    write(tmp_path, "scripts/run.py")

    assert first_party_modules(tmp_path) == {"mypkg", "helpers"}


def test_first_party_in_src_layout(tmp_path):
    write(tmp_path, "src/agentpr/__init__.py")
    write(tmp_path, "src/single.py")

    assert first_party_modules(tmp_path) == {"agentpr", "single"}


def test_first_party_without_src_directory_or_packages(tmp_path):
    assert first_party_modules(tmp_path) == frozenset()


def test_third_party_drops_stdlib_and_first_party(tmp_path):
    write(tmp_path, "src/agentpr/__init__.py")
    write(tmp_path, "src/agentpr/loader.py", "import os\nimport yaml\nimport agentpr.util\n")
    write(tmp_path, "app.py", "import requests\nimport helpers\n")
    write(tmp_path, "helpers.py")

    remaining = [r.module for r in third_party(scan_dir(tmp_path), tmp_path)]

    assert sorted(remaining) == ["requests", "yaml"]


def test_third_party_keeps_record_details(tmp_path):
    record = ImportRecord("PIL", Path("a.py"), 4)

    assert list(third_party([record], tmp_path)) == [record]
