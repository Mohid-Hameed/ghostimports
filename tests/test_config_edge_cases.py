from pathlib import Path

from ghostimports.analyze import analyze
from ghostimports.config import Config, load_config
from ghostimports.envmap import EnvInfo
from ghostimports.scanner import scan_dir


def write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_empty_config_table_gives_defaults_without_warning(tmp_path, capsys):
    write(tmp_path, "pyproject.toml", "[tool.ghostimports]\n")

    config = load_config(tmp_path)

    assert config == Config()
    assert capsys.readouterr().err == ""


def test_each_unknown_key_gets_its_own_warning(tmp_path, capsys):
    write(tmp_path, "pyproject.toml", "[tool.ghostimports]\nzeta = 1\nalpha = 2\nexclude = []\n")

    load_config(tmp_path)

    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 2
    assert "'alpha'" in lines[0]
    assert "'zeta'" in lines[1]


def test_module_imported_many_times_counts_as_one_ignored_import(tmp_path):
    write(tmp_path, "pyproject.toml", "[project]\nname='d'\ndependencies=[]\n")
    write(tmp_path, "app.py", "import PIL\nimport PIL.Image\n")
    write(tmp_path, "other.py", "from PIL import Image\n")

    report = analyze(tmp_path, None, Config(ignore_modules=frozenset(["PIL"])))

    assert report.undeclared == []
    assert report.ignored == 1


def test_ignore_unused_matches_unnormalized_spelling(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        "[project]\nname='d'\ndependencies=['Foo.Bar_baz>=1']\n",
    )

    report = analyze(tmp_path, None, Config(ignore_unused=frozenset(["FOO_bar-BAZ"])))

    assert report.unused == []
    assert report.ignored == 1


def test_ignore_unused_dependency_declared_in_two_files_counts_once(tmp_path):
    write(tmp_path, "pyproject.toml", "[project]\nname='d'\ndependencies=['gunicorn']\n")
    write(tmp_path, "requirements.txt", "gunicorn\n")

    report = analyze(tmp_path, None, Config(ignore_unused=frozenset(["gunicorn"])))

    assert report.ignored == 1


def test_unicode_module_name_in_mapping_resolves_to_declared_dependency(tmp_path):
    write(tmp_path, "pyproject.toml", "[project]\nname='d'\ndependencies=['my-dist']\n")
    write(tmp_path, "app.py", "import módulo\n")

    report = analyze(tmp_path, None, Config(mapping={"módulo": "my-dist"}))

    assert report.undeclared == []
    assert report.unused == []


def test_exclude_pattern_with_spaces_in_directory_name(tmp_path):
    write(tmp_path, "my scripts/run.py", "import yaml\n")
    write(tmp_path, "keep.py", "import json\n")

    modules = {record.module for record in scan_dir(tmp_path, ["my scripts/**"])}

    assert modules == {"json"}


def test_ignored_count_scales_to_many_modules(tmp_path):
    write(tmp_path, "pyproject.toml", "[project]\nname='d'\ndependencies=[]\n")
    names = [f"mod{index}" for index in range(300)]
    write(tmp_path, "app.py", "".join(f"import {name}\n" for name in names))

    report = analyze(tmp_path, None, Config(ignore_modules=frozenset(names)))

    assert report.ignored == 300
    assert report.undeclared == []
    assert report.not_installed == []


def test_empty_config_leaves_not_installed_finding_and_zero_ignored(tmp_path):
    write(tmp_path, "pyproject.toml", "[project]\nname='d'\ndependencies=['other']\n")
    write(tmp_path, "app.py", "import other\n")
    info = EnvInfo(import_map={}, installed=frozenset())

    report = analyze(tmp_path, info, Config())

    assert [finding.module for finding in report.not_installed] == ["other"]
    assert report.ignored == 0
