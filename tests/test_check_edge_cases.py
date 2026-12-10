from pathlib import Path

from ghostimports.cli import main
from ghostimports.declared import parse_requirements


def write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_google_protobuf_import_is_covered_by_declared_protobuf(tmp_path, capsys):
    write(tmp_path, "app.py", "from google.protobuf import message\n")
    write(tmp_path, "requirements.txt", "protobuf>=4\n")
    assert main(["check", "--no-env", str(tmp_path)]) == 0
    assert capsys.readouterr().out == ""


def test_requirements_file_with_utf8_bom_keeps_first_requirement(tmp_path):
    path = tmp_path / "requirements.txt"
    path.write_bytes(b"\xef\xbb\xbfrequests>=2\nflask\n")
    assert [dep.name for dep in parse_requirements(path)] == ["requests", "flask"]


def test_requirement_with_per_requirement_hash_option_is_declared(tmp_path):
    path = tmp_path / "requirements.txt"
    path.write_text("requests --hash=sha256:abcdef\n", encoding="utf-8")
    assert [dep.name for dep in parse_requirements(path)] == ["requests"]


def test_comment_ending_in_backslash_does_not_swallow_next_requirement(tmp_path):
    path = tmp_path / "requirements.txt"
    path.write_text("# note \\\nrequests\nflask\n", encoding="utf-8")
    assert [dep.name for dep in parse_requirements(path)] == ["requests", "flask"]


def test_module_imported_in_many_files_is_reported_once_at_first_use(tmp_path, capsys):
    write(tmp_path, "b.py", "import numpy\n")
    write(tmp_path, "a.py", "\n\nimport numpy\nimport numpy\n")
    assert main(["check", "--no-env", str(tmp_path)]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 1
    assert lines[0].startswith("undeclared: numpy (numpy, via name)")
    assert lines[0].endswith("a.py:3")


def test_findings_are_sorted_by_module_name(tmp_path, capsys):
    write(tmp_path, "m.py", "import zlib_ng\nimport yaml\nimport aiohttp\nimport PIL\n")
    assert main(["check", "--no-env", str(tmp_path)]) == 1
    modules = [line.split()[1] for line in capsys.readouterr().out.splitlines()]
    assert modules == sorted(modules)
    assert set(modules) == {"zlib_ng", "yaml", "aiohttp", "PIL"}


def test_declared_name_with_mixed_separators_and_case_matches_import(tmp_path, capsys):
    write(tmp_path, "m.py", "import my_pkg\nimport yaml\n")
    write(
        tmp_path,
        "pyproject.toml",
        '[project]\nname = "x"\ndependencies = ["My.Pkg>=1", "py_yaml"]\n',
    )
    assert main(["check", "--no-env", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "my_pkg" not in out
    assert "undeclared: yaml (PyYAML, via alias)" in out


def test_dependency_declared_only_in_optional_group_counts_as_declared(tmp_path, capsys):
    write(tmp_path, "m.py", "import pillow_heif\nimport PIL\n")
    write(
        tmp_path,
        "pyproject.toml",
        '[project]\nname = "x"\n[project.optional-dependencies]\n'
        'img = ["Pillow", "pillow-heif"]\n'
        '[dependency-groups]\ndev = [{include-group = "img"}]\n',
    )
    assert main(["check", "--no-env", str(tmp_path)]) == 0
    assert capsys.readouterr().out == ""
