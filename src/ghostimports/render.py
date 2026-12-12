"""Render a Report as text, JSON or SARIF. Pure functions; callers do the I/O."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from ghostimports import __version__
from ghostimports.analyze import ImportFinding, Report

SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"

# Bucket order is also the order findings are listed in.
BUCKETS = ("undeclared", "undeclared_test", "not_installed", "unused", "optional")

_RULES = {
    "undeclared": ("GI001", "undeclared", "Import is not declared as a dependency", "error"),
    "unused": ("GI002", "unused", "Declared dependency is never imported", "error"),
    "not_installed": (
        "GI003",
        "not-installed",
        "Import is not installed in the target environment",
        "error",
    ),
    "optional": (
        "GI004",
        "optional",
        "Guarded or type-checking import of an undeclared package",
        "note",
    ),
}
# Test-only undeclared imports fail the gate just like production ones.
_RULE_KEY = {"undeclared_test": "undeclared"}


@dataclass(frozen=True)
class _Finding:
    bucket: str
    module: str | None
    distribution: str
    source: str
    file: Path
    line: int
    message: str


def _strip_root(path: Path, root: Path) -> Path:
    return path.relative_to(root) if path.is_relative_to(root) else path


def _import_message(bucket: str, finding: ImportFinding) -> str:
    target = f"{finding.module} ({finding.distribution})"
    if bucket == "undeclared":
        return f"{target} is imported but not declared"
    if bucket == "undeclared_test":
        return f"{target} is imported by tests but not declared"
    if bucket == "not_installed":
        return f"{target} is imported but not installed"
    return f"{target} is imported under {finding.kind} but not declared"


def _findings(report: Report, root: Path) -> list[_Finding]:
    import_buckets = {
        "undeclared": report.undeclared,
        "undeclared_test": report.undeclared_test,
        "not_installed": report.not_installed,
    }
    found: list[_Finding] = []
    for bucket, import_findings in import_buckets.items():
        found.extend(_import_finding(bucket, finding, root) for finding in import_findings)
    found.extend(
        _Finding(
            "unused",
            None,
            dependency.name,
            "declared",
            # Dependency files are joined onto the root as given, so a relative
            # root leaves its own prefix on them.
            _strip_root(dependency.source, root),
            1,
            f"{dependency.name} is declared but never imported",
        )
        for dependency in report.unused
    )
    found.extend(_import_finding("optional", finding, root) for finding in report.optional)
    return found


def _import_finding(bucket: str, finding: ImportFinding, root: Path) -> _Finding:
    # The scanner reports files relative to the root; only absolute paths need stripping.
    file = _strip_root(finding.file, root) if finding.file.is_absolute() else finding.file
    return _Finding(
        bucket,
        finding.module,
        finding.distribution,
        finding.resolved_by,
        file,
        finding.line,
        _import_message(bucket, finding),
    )


def render_text(report: Report) -> str:
    def describe(finding: ImportFinding) -> str:
        return (
            f"{finding.module} ({finding.distribution}, via {finding.resolved_by})"
            f"  {finding.file.as_posix()}:{finding.line}"
        )

    lines = (
        [f"undeclared: {describe(finding)}" for finding in report.undeclared]
        + [f"undeclared (test): {describe(finding)}" for finding in report.undeclared_test]
        + [f"not installed: {describe(finding)}" for finding in report.not_installed]
        + [f"unused: {dependency.name}" for dependency in report.unused]
        + [
            f"optional: {finding.module} ({finding.kind})  {finding.file.as_posix()}:{finding.line}"
            for finding in report.optional
        ]
    )
    if report.ignored:
        lines.append(f"ignored: {report.ignored}")
    return "".join(f"{line}\n" for line in lines)


def render_json(report: Report, root: Path, python: Path | None) -> str:
    findings = _findings(report, root)
    summary = {bucket: sum(1 for f in findings if f.bucket == bucket) for bucket in BUCKETS}
    document = {
        "version": 1,
        "root": root.resolve().as_posix(),
        "python": python.as_posix() if python is not None else None,
        "findings": [
            {
                "bucket": f.bucket,
                "module": f.module,
                "distribution": f.distribution,
                "source": f.source,
                "file": f.file.as_posix(),
                "line": f.line,
            }
            for f in findings
        ],
        "summary": summary,
    }
    return json.dumps(document, indent=2, sort_keys=True) + "\n"


def render_sarif(report: Report, root: Path) -> str:
    rules = [
        {
            "id": rule_id,
            "name": name,
            "shortDescription": {"text": description},
            "defaultConfiguration": {"level": level},
        }
        for rule_id, name, description, level in _RULES.values()
    ]
    results = []
    for f in _findings(report, root):
        rule_id, _, _, level = _RULES[_RULE_KEY.get(f.bucket, f.bucket)]
        results.append(
            {
                "ruleId": rule_id,
                "level": level,
                "message": {"text": f.message},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {
                                "uri": quote(f.file.as_posix()),
                                "uriBaseId": "%SRCROOT%",
                            },
                            "region": {"startLine": f.line},
                        }
                    }
                ],
            }
        )
    document = {
        "$schema": SARIF_SCHEMA,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "ghostimports",
                        "version": __version__,
                        "rules": rules,
                    }
                },
                "results": results,
            }
        ],
    }
    return json.dumps(document, indent=2, sort_keys=True) + "\n"
