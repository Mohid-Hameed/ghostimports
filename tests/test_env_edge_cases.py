import json
import stat
import sys
from pathlib import Path

from ghostimports.analyze import analyze
from ghostimports.envmap import EnvInfo, load_env


def write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def fake_interpreter(directory: Path, payload: dict) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    script = directory / "fakepython"
    script.write_text(f"#!{sys.executable}\nprint({json.dumps(payload)!r})\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return script


def env(import_map, installed) -> EnvInfo:
    return EnvInfo(import_map=import_map, installed=frozenset(installed))


def test_interpreter_path_with_spaces_and_unicode_is_run(tmp_path):
    python = fake_interpreter(
        tmp_path / "my env é", {"packages": {"é_mod": ["Dist_One"]}, "installed": ["Dist_One"]}
    )

    assert load_env(python) == env({"é_mod": ("dist-one",)}, {"dist-one"})


def test_empty_environment_is_valid_and_not_a_fallback(tmp_path, capsys):
    python = fake_interpreter(tmp_path, {"packages": {}, "installed": []})

    assert load_env(python) == env({}, set())
    assert capsys.readouterr().err == ""


def test_large_environment_loads(tmp_path):
    packages = {f"mod{i}": [f"Dist_{i}"] for i in range(5000)}
    python = fake_interpreter(
        tmp_path, {"packages": packages, "installed": [f"Dist_{i}" for i in range(5000)]}
    )

    info = load_env(python)

    assert len(info.import_map) == 5000
    assert info.import_map["mod4999"] == ("dist-4999",)
    assert "dist-0" in info.installed


def test_duplicate_distribution_spellings_collapse_to_one(tmp_path):
    python = fake_interpreter(
        tmp_path, {"packages": {"m": ["A_b", "a-b", "A.B"]}, "installed": ["A_b", "a-b"]}
    )

    assert load_env(python).import_map == {"m": ("a-b",)}


def test_dependency_with_extras_and_marker_is_used_by_its_import(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        "[project]\nname='d'\n"
        "dependencies=['Requests[socks]>=2; python_version > \"3.8\"', 'click']\n",
    )
    write(tmp_path, "app.py", "import requests\n")

    report = analyze(tmp_path, env({"requests": ("requests",)}, {"requests", "click"}))

    assert [dep.name for dep in report.unused] == ["click"]
    assert report.undeclared == []


def test_unused_dependencies_are_sorted_and_deduplicated_across_files(tmp_path):
    write(tmp_path, "pyproject.toml", "[project]\nname='d'\ndependencies=['zeta','Alpha_Pkg']\n")
    write(tmp_path, "requirements.txt", "alpha-pkg\nmid\n")
    write(tmp_path, "app.py", "x = 1\n")

    report = analyze(tmp_path, None)

    assert [dep.name for dep in report.unused] == ["alpha-pkg", "mid", "zeta"]


def test_import_used_only_in_guarded_or_test_code_counts_as_use(tmp_path):
    write(tmp_path, "pyproject.toml", "[project]\nname='d'\ndependencies=['ujson','pytest-mock']\n")
    write(tmp_path, "app.py", "try:\n    import ujson\nexcept ImportError:\n    ujson = None\n")
    write(tmp_path, "tests/test_a.py", "import pytest_mock\n")

    report = analyze(tmp_path, env({"ujson": ("ujson",), "pytest_mock": ("pytest-mock",)}, set()))

    assert report.unused == []


def test_not_installed_findings_are_sorted_by_module(tmp_path):
    write(tmp_path, "pyproject.toml", "[project]\nname='d'\ndependencies=[]\n")
    write(tmp_path, "app.py", "import zzmod\nimport aamod\nimport mmmod\n")

    report = analyze(tmp_path, env({}, set()))

    assert [finding.module for finding in report.not_installed] == ["aamod", "mmmod", "zzmod"]
