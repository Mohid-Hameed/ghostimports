import json
import subprocess
import sys
from pathlib import Path

import pytest


def run_cli(*args, cwd):
    return subprocess.run(
        [sys.executable, "-m", "ghostimports", *args],
        capture_output=True,
        check=False,
        text=True,
        cwd=cwd,
    )


def write(root: Path, relative: str, text: str) -> None:
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


@pytest.fixture
def workdir(tmp_path):
    write(
        tmp_path,
        "repo/pyproject.toml",
        '[project]\nname = "demo"\ndependencies = ["click", "requests"]\n'
        '[dependency-groups]\ndev = ["pytest"]\n',
    )
    write(tmp_path, "repo/requirements.txt", "leftpad==1.0\n")
    write(
        tmp_path,
        "repo/src/demo/app.py",
        "import requests\nimport yaml\n\ntry:\n    import ujson\nexcept ImportError:\n    ujson = None\n",
    )
    write(tmp_path, "repo/tests/test_app.py", "import pytest\nimport hypothesis\n")
    (tmp_path / "out").mkdir()
    return tmp_path


def check(workdir, *flags, root="repo"):
    return run_cli("check", root, "--no-env", *flags, cwd=workdir)


def test_json_files_are_relative_to_root_when_root_is_given_as_relative_path(workdir):
    completed = check(workdir, "--format", "json", "--exit-zero")

    findings = json.loads(completed.stdout)["findings"]
    unused = {f["distribution"]: f["file"] for f in findings if f["bucket"] == "unused"}
    assert unused == {"click": "pyproject.toml", "leftpad": "requirements.txt"}


def test_sarif_uris_are_relative_to_root_when_root_is_given_as_relative_path(workdir):
    completed = check(workdir, "--format", "sarif", "--exit-zero")

    (run,) = json.loads(completed.stdout)["runs"]
    uris = {
        result["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
        for result in run["results"]
    }
    assert uris == {
        "pyproject.toml",
        "requirements.txt",
        "src/demo/app.py",
        "tests/test_app.py",
    }


def test_relative_and_absolute_root_produce_identical_findings(workdir):
    relative = check(workdir, "--format", "json", "--exit-zero")
    absolute = check(workdir, "--format", "json", "--exit-zero", root=str(workdir / "repo"))

    assert json.loads(relative.stdout)["findings"] == json.loads(absolute.stdout)["findings"]


def test_json_summary_counts_match_the_listed_findings(workdir):
    document = json.loads(check(workdir, "--format", "json", "--exit-zero").stdout)

    for bucket, count in document["summary"].items():
        assert count == sum(1 for f in document["findings"] if f["bucket"] == bucket)
    assert document["summary"]["unused"] == 2
    assert document["summary"]["optional"] == 1
    assert document["summary"]["undeclared"] == 1


def test_sarif_and_json_report_the_same_number_of_findings(workdir):
    as_json = json.loads(check(workdir, "--format", "json", "--exit-zero").stdout)
    as_sarif = json.loads(check(workdir, "--format", "sarif", "--exit-zero").stdout)

    (run,) = as_sarif["runs"]
    assert len(run["results"]) == len(as_json["findings"])


def test_sarif_levels_follow_rules_and_test_imports_use_the_undeclared_rule(workdir):
    (run,) = json.loads(check(workdir, "--format", "sarif", "--exit-zero").stdout)["runs"]

    levels: dict[str, set[str]] = {}
    for result in run["results"]:
        levels.setdefault(result["ruleId"], set()).add(result["level"])
    assert levels == {"GI001": {"error"}, "GI002": {"error"}, "GI004": {"note"}}
    uris_by_rule = {
        result["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]: result["ruleId"]
        for result in run["results"]
    }
    assert uris_by_rule["tests/test_app.py"] == "GI001"


def test_output_file_matches_stdout_of_the_same_run_and_exit_code_is_one(workdir):
    to_stdout = check(workdir, "--format", "sarif")
    to_file = check(workdir, "--format", "sarif", "--output", "out/report.sarif")

    assert to_stdout.returncode == 1
    assert to_file.returncode == 1
    assert to_file.stdout == ""
    assert (workdir / "out" / "report.sarif").read_text(encoding="utf-8") == to_stdout.stdout


def test_text_format_flag_matches_default_output(workdir):
    default = check(workdir, "--exit-zero")
    explicit = check(workdir, "--format", "text", "--exit-zero")

    assert default.stdout == explicit.stdout
    assert "undeclared: yaml (PyYAML, via alias)  src/demo/app.py:2" in default.stdout
