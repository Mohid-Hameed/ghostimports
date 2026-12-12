import json
from pathlib import Path

import pytest

from ghostimports.cli import main

SAMPLE = Path(__file__).parent.parent / "samples" / "agentpr"


def test_sarif_output_has_schema_version_rules_and_locations(capsys):
    assert main(["check", str(SAMPLE), "--no-env", "--format", "sarif"]) == 1
    document = json.loads(capsys.readouterr().out)

    assert document["$schema"].endswith("sarif-2.1.0.json")
    assert document["version"] == "2.1.0"
    (run,) = document["runs"]
    assert run["tool"]["driver"]["name"] == "ghostimports"
    rules = {rule["id"]: rule for rule in run["tool"]["driver"]["rules"]}
    assert set(rules) == {"GI001", "GI002", "GI003", "GI004"}
    assert rules["GI004"]["defaultConfiguration"]["level"] == "note"
    assert run["results"]
    for finding in run["results"]:
        assert finding["ruleId"] in rules
        (location,) = finding["locations"]
        uri = location["physicalLocation"]["artifactLocation"]["uri"]
        assert not uri.startswith("/")
        assert location["physicalLocation"]["region"]["startLine"] >= 1


def test_json_format_prints_findings_and_summary(capsys):
    assert main(["check", str(SAMPLE), "--no-env", "--format", "json"]) == 1
    document = json.loads(capsys.readouterr().out)

    assert document["version"] == 1
    assert document["python"] is None
    modules = {f["module"] for f in document["findings"] if f["bucket"] == "undeclared"}
    assert modules == {"yaml", "PIL"}
    assert document["summary"]["undeclared"] == 2


def test_output_flag_writes_file_and_keeps_stdout_empty(tmp_path, capsys):
    target = tmp_path / "report.sarif"
    code = main(["check", str(SAMPLE), "--no-env", "--format", "sarif", "--output", str(target)])

    assert code == 1
    assert capsys.readouterr().out == ""
    assert json.loads(target.read_text(encoding="utf-8"))["version"] == "2.1.0"


def test_output_to_unwritable_path_is_a_usage_error(tmp_path, capsys):
    target = tmp_path / "missing-dir" / "report.json"
    code = main(["check", str(SAMPLE), "--no-env", "--format", "json", "--output", str(target)])

    assert code == 2
    assert "cannot write" in capsys.readouterr().err


def test_unknown_format_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as exit_request:
        main(["check", str(SAMPLE), "--format", "xml"])

    assert exit_request.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_sarif_with_exit_zero_on_sample_prints_version(capsys):
    argv = ["check", str(SAMPLE), "--no-env", "--format", "sarif", "--exit-zero"]
    assert main(argv) == 0
    assert '"version": "2.1.0"' in capsys.readouterr().out
