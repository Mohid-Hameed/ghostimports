import json
from pathlib import Path

from ghostimports.cli import main


def write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def run_json(root: Path, capsys) -> dict:
    main(["check", str(root), "--no-env", "--format", "json", "--exit-zero"])
    return json.loads(capsys.readouterr().out)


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
