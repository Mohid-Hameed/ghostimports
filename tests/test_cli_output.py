import json
from pathlib import Path

import pytest
from conftest import write

from ghostimports.cli import main

SAMPLE = Path(__file__).parent.parent / "samples" / "agentpr"


def run_json(root: Path, capsys) -> dict:
    main(["check", str(root), "--no-env", "--format", "json", "--exit-zero"])
    return json.loads(capsys.readouterr().out)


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


def test_json_root_is_absolute_even_when_given_as_relative_path(tmp_path, monkeypatch, capsys):
    write(tmp_path, "repo/app.py", "import yaml\n")
    monkeypatch.chdir(tmp_path)

    main(["check", "repo", "--no-env", "--format", "json", "--exit-zero"])

    document = json.loads(capsys.readouterr().out)
    assert document["root"] == (tmp_path / "repo").resolve().as_posix()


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


def test_empty_repo_json_has_empty_findings_and_zero_summary(tmp_path, capsys):
    document = run_json(tmp_path, capsys)

    assert document["findings"] == []
    assert document["version"] == 1
    assert set(document["summary"].values()) == {0}
    assert {"undeclared", "unused", "not_installed", "optional"} <= set(document["summary"])


def test_empty_repo_sarif_is_valid_with_no_results_and_all_rules(tmp_path, capsys):
    assert main(["check", str(tmp_path), "--no-env", "--format", "sarif"]) == 0
    document = json.loads(capsys.readouterr().out)

    (run,) = document["runs"]
    assert run["results"] == []
    assert [rule["id"] for rule in run["tool"]["driver"]["rules"]] == [
        "GI001",
        "GI002",
        "GI003",
        "GI004",
    ]


def test_unused_dependency_from_requirements_points_at_that_file_line_one(tmp_path, capsys):
    write(tmp_path, "requirements.txt", "# pinned\n\nleftpad==1.0\n")
    main(["check", str(tmp_path), "--no-env", "--format", "sarif", "--exit-zero"])
    (run,) = json.loads(capsys.readouterr().out)["runs"]

    (result,) = run["results"]
    location = result["locations"][0]["physicalLocation"]
    assert result["ruleId"] == "GI002"
    assert location["artifactLocation"]["uri"] == "requirements.txt"
    assert location["region"]["startLine"] == 1


def test_unused_dependency_from_pyproject_points_at_pyproject(tmp_path, capsys):
    write(tmp_path, "pyproject.toml", '[project]\nname = "x"\ndependencies = ["leftpad"]\n')
    document = run_json(tmp_path, capsys)

    (finding,) = document["findings"]
    assert (finding["bucket"], finding["file"], finding["line"]) == ("unused", "pyproject.toml", 1)
    assert finding["module"] is None


def test_unicode_and_space_in_path_survive_json_and_sarif_uris(tmp_path, capsys):
    write(tmp_path, "pkg dir/módulo ü.py", "\n\nimport requests\n")
    json_document = run_json(tmp_path, capsys)
    main(["check", str(tmp_path), "--no-env", "--format", "sarif", "--exit-zero"])
    sarif_document = json.loads(capsys.readouterr().out)

    (finding,) = json_document["findings"]
    assert finding["file"] == "pkg dir/módulo ü.py"
    assert finding["line"] == 3
    (result,) = sarif_document["runs"][0]["results"]
    uri = result["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
    assert uri == "pkg%20dir/m%C3%B3dulo%20%C3%BC.py"
    location = result["locations"][0]["physicalLocation"]["artifactLocation"]
    assert location["uriBaseId"] == "%SRCROOT%"


def test_same_module_in_many_files_is_one_finding_in_json(tmp_path, capsys):
    for index in range(30):
        write(tmp_path, f"m{index:02}.py", "import requests\nimport requests\n")
    document = run_json(tmp_path, capsys)

    assert len(document["findings"]) == 1
    assert document["summary"]["undeclared"] == 1


def test_json_output_is_byte_identical_across_runs_and_ends_with_newline(tmp_path, capsys):
    for name in ("zeta", "alpha", "mid"):
        write(tmp_path, f"{name}.py", f"import {name}_dep\n")
    main(["check", str(tmp_path), "--no-env", "--format", "json", "--exit-zero"])
    first = capsys.readouterr().out
    main(["check", str(tmp_path), "--no-env", "--format", "json", "--exit-zero"])
    second = capsys.readouterr().out

    assert first == second
    assert first.endswith("}\n")
    modules = [finding["module"] for finding in json.loads(first)["findings"]]
    assert modules == sorted(modules)


def test_output_file_is_overwritten_not_appended(tmp_path):
    target = tmp_path / "out.json"
    target.write_text("x" * 5000, encoding="utf-8")
    repo = tmp_path / "repo"
    repo.mkdir()
    main(["check", str(repo), "--no-env", "--format", "json", "--output", str(target)])

    assert json.loads(target.read_text(encoding="utf-8"))["findings"] == []


def test_malformed_pyproject_leaves_existing_output_file_untouched(tmp_path, capsys):
    repo = tmp_path / "repo"
    write(repo, "pyproject.toml", "[project\nname = ")
    report = tmp_path / "report.json"
    report.write_text("previous report", encoding="utf-8")

    code = main(["check", str(repo), "--no-env", "--format", "json", "--output", str(report)])

    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert captured.err.strip()
    assert "Traceback" not in captured.err
    assert report.read_text(encoding="utf-8") == "previous report"


def test_malformed_pyproject_does_not_create_the_output_file(tmp_path, capsys):
    repo = tmp_path / "repo"
    write(repo, "pyproject.toml", "not = [valid")
    report = tmp_path / "report.sarif"

    code = main(["check", str(repo), "--no-env", "--format", "sarif", "--output", str(report)])

    assert code == 2
    assert not report.exists()
    assert capsys.readouterr().out == ""


def test_output_path_that_is_a_directory_is_a_usage_error_with_empty_stdout(tmp_path, capsys):
    repo = tmp_path / "repo"
    write(repo, "app.py", "import yaml\n")
    target = tmp_path / "out"
    target.mkdir()

    code = main(["check", str(repo), "--no-env", "--format", "json", "--output", str(target)])

    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert "cannot write" in captured.err


def test_unwritable_output_with_exit_zero_still_fails(tmp_path, capsys):
    repo = tmp_path / "repo"
    write(repo, "app.py", "import yaml\n")
    target = tmp_path / "missing" / "report.json"

    code = main(["check", str(repo), "--no-env", "--exit-zero", "--output", str(target)])

    assert code == 2
    assert "cannot write" in capsys.readouterr().err


@pytest.mark.parametrize("flag", [["--format", "json"], ["--output", "report.json"]])
def test_imports_subcommand_rejects_report_flags(tmp_path, capsys, flag):
    with pytest.raises(SystemExit) as exit_request:
        main(["imports", str(tmp_path), *flag])

    assert exit_request.value.code == 2
    assert "unrecognized arguments" in capsys.readouterr().err


@pytest.mark.parametrize("flag", ["--format", "--output"])
def test_report_flag_without_value_is_a_usage_error(tmp_path, capsys, flag):
    with pytest.raises(SystemExit) as exit_request:
        main(["check", str(tmp_path), flag])

    assert exit_request.value.code == 2
    assert "expected one argument" in capsys.readouterr().err


def test_python_flag_pointing_nowhere_keeps_json_stdout_parseable(tmp_path, capsys):
    repo = tmp_path / "repo"
    write(repo, "app.py", "import yaml\n")

    code = main(["check", str(repo), "--python", str(tmp_path / "no-python"), "--format", "json"])

    captured = capsys.readouterr()
    assert code == 1
    assert captured.err.strip()
    assert json.loads(captured.out)["summary"]["undeclared"] == 1


@pytest.mark.parametrize(
    "content",
    [b"import yaml\n\x00\n", b"def broken(:\n", b"\xff\xfe import yaml\n"],
    ids=["null-byte", "syntax-error", "invalid-utf8"],
)
def test_undecodable_or_invalid_source_does_not_crash_json_output(tmp_path, capsys, content):
    repo = tmp_path / "repo"
    write(repo, "bad.py", content)
    write(repo, "good.py", "import requests\n")

    code = main(["check", str(repo), "--no-env", "--format", "json"])

    captured = capsys.readouterr()
    assert "Traceback" not in captured.err
    assert code == 1
    assert "requests" in {f["module"] for f in json.loads(captured.out)["findings"]}
