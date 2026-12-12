import json
from pathlib import Path

from ghostimports.analyze import ImportFinding, Report, UnusedDependency
from ghostimports.render import render_json, render_sarif, render_text

ROOT = Path("/repo")


def sample_report() -> Report:
    return Report(
        undeclared=[ImportFinding("yaml", "PyYAML", "alias", ROOT / "src/app.py", 3)],
        undeclared_test=[
            ImportFinding("pytest", "pytest", "module", ROOT / "tests/t.py", 1, "test")
        ],
        not_installed=[ImportFinding("PIL", "pillow", "alias", ROOT / "src/img.py", 7)],
        unused=[
            UnusedDependency("requests", ROOT / "pyproject.toml"),
            UnusedDependency("rich", ROOT / "requirements.txt"),
        ],
        optional=[ImportFinding("ujson", "ujson", "module", ROOT / "src/fast.py", 5, "guarded")],
    )


def test_text_matches_the_historical_line_format():
    assert render_text(sample_report()) == (
        "undeclared: yaml (PyYAML, via alias)  /repo/src/app.py:3\n"
        "undeclared (test): pytest (pytest, via module)  /repo/tests/t.py:1\n"
        "not installed: PIL (pillow, via alias)  /repo/src/img.py:7\n"
        "unused: requests\n"
        "unused: rich\n"
        "optional: ujson (guarded)  /repo/src/fast.py:5\n"
    )


def test_text_of_empty_report_is_empty():
    assert render_text(Report()) == ""


def test_json_structure():
    document = json.loads(render_json(sample_report(), ROOT, Path("/venv/bin/python")))
    assert document == {
        "version": 1,
        "root": "/repo",
        "python": "/venv/bin/python",
        "findings": [
            {
                "bucket": "undeclared",
                "module": "yaml",
                "distribution": "PyYAML",
                "source": "alias",
                "file": "src/app.py",
                "line": 3,
            },
            {
                "bucket": "undeclared_test",
                "module": "pytest",
                "distribution": "pytest",
                "source": "module",
                "file": "tests/t.py",
                "line": 1,
            },
            {
                "bucket": "not_installed",
                "module": "PIL",
                "distribution": "pillow",
                "source": "alias",
                "file": "src/img.py",
                "line": 7,
            },
            {
                "bucket": "unused",
                "module": None,
                "distribution": "requests",
                "source": "declared",
                "file": "pyproject.toml",
                "line": 1,
            },
            {
                "bucket": "unused",
                "module": None,
                "distribution": "rich",
                "source": "declared",
                "file": "requirements.txt",
                "line": 1,
            },
            {
                "bucket": "optional",
                "module": "ujson",
                "distribution": "ujson",
                "source": "module",
                "file": "src/fast.py",
                "line": 5,
            },
        ],
        "summary": {
            "undeclared": 1,
            "undeclared_test": 1,
            "not_installed": 1,
            "unused": 2,
            "optional": 1,
        },
    }


def test_json_of_empty_report_has_zero_counts_and_null_python():
    document = json.loads(render_json(Report(), ROOT, None))
    assert document["findings"] == []
    assert document["python"] is None
    assert set(document["summary"].values()) == {0}


def test_json_keys_are_sorted_so_output_is_stable():
    text = render_json(sample_report(), ROOT, None)
    assert text == json.dumps(json.loads(text), indent=2, sort_keys=True) + "\n"


def test_json_keeps_paths_outside_root_unchanged():
    report = Report(
        undeclared=[ImportFinding("yaml", "PyYAML", "alias", Path("elsewhere/a.py"), 2)]
    )
    document = json.loads(render_json(report, ROOT, None))
    assert document["findings"][0]["file"] == "elsewhere/a.py"


def test_sarif_structure():
    document = json.loads(render_sarif(sample_report(), ROOT))
    assert document["version"] == "2.1.0"
    (run,) = document["runs"]
    driver = run["tool"]["driver"]
    assert driver["name"] == "ghostimports"
    assert {rule["id"]: rule["name"] for rule in driver["rules"]} == {
        "GI001": "undeclared",
        "GI002": "unused",
        "GI003": "not-installed",
        "GI004": "optional",
    }
    assert {rule["id"]: rule["defaultConfiguration"]["level"] for rule in driver["rules"]} == {
        "GI001": "error",
        "GI002": "error",
        "GI003": "error",
        "GI004": "note",
    }
    summary = [
        (
            result["ruleId"],
            result["level"],
            result["locations"][0]["physicalLocation"]["artifactLocation"]["uri"],
            result["locations"][0]["physicalLocation"]["region"]["startLine"],
        )
        for result in run["results"]
    ]
    assert summary == [
        ("GI001", "error", "src/app.py", 3),
        ("GI001", "error", "tests/t.py", 1),
        ("GI003", "error", "src/img.py", 7),
        ("GI002", "error", "pyproject.toml", 1),
        ("GI002", "error", "requirements.txt", 1),
        ("GI004", "note", "src/fast.py", 5),
    ]


def test_sarif_of_empty_report_has_no_results():
    document = json.loads(render_sarif(Report(), ROOT))
    assert document["runs"][0]["results"] == []
