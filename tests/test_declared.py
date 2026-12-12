from pathlib import Path

import pytest

from ghostimports.declared import (
    DeclaredDep,
    DeclaredDependencyError,
    normalize_name,
    parse_pyproject,
    parse_requirements,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("PyYAML", "pyyaml"),
        ("python_dateutil", "python-dateutil"),
        ("Zope.Interface", "zope-interface"),
        ("a--b__c..d-_.e", "a-b-c-d-e"),
        ("requests", "requests"),
    ],
)
def test_normalize_name(raw, expected):
    assert normalize_name(raw) == expected


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("requests", ["requests"]),
        ("requests>=2.31", ["requests"]),
        ("requests == 2.31.0", ["requests"]),
        ("Django~=4.2,<5", ["django"]),
        ("uvicorn[standard]>=0.30", ["uvicorn"]),
        ("pywin32; sys_platform == 'win32'", ["pywin32"]),
        ('colorama>=0.4 ; python_version < "3.12"', ["colorama"]),
        ("pkg @ https://example.com/pkg.tar.gz", ["pkg"]),
        ("My_Pkg.Name!=1.0", ["my-pkg-name"]),
        ("# only a comment", []),
        ("requests  # pinned for CI", ["requests"]),
        ("-r base.txt", []),
        ("-e .", []),
        ("--index-url https://pypi.example.com/simple", []),
        ("https://example.com/pkg.whl", []),
        ("git+https://github.com/org/pkg.git#egg=pkg", []),
        ("./local/path", []),
        ("", []),
    ],
)
def test_parse_requirements_lines(tmp_path, line, expected):
    path = tmp_path / "requirements.txt"
    path.write_text(line + "\n")

    assert [dep.name for dep in parse_requirements(path)] == expected


def test_parse_requirements_file_with_mixed_content(tmp_path):
    path = tmp_path / "requirements.txt"
    path.write_text("# deps\n-r base.txt\nrequests>=2\n\nPyYAML[extra] \\\n    >=6\nPillow\n")

    deps = parse_requirements(path)

    assert deps == [
        DeclaredDep("requests", "main", path),
        DeclaredDep("pyyaml", "main", path),
        DeclaredDep("pillow", "main", path),
    ]


def test_requirements_dev_file_is_labelled_dev(tmp_path):
    path = tmp_path / "requirements-dev.txt"
    path.write_text("pytest\n")

    assert parse_requirements(path) == [DeclaredDep("pytest", "dev", path)]


@pytest.mark.parametrize(
    ("name", "group"),
    [
        ("requirements.txt", "main"),
        ("requirements-test.txt", "requirements:test"),
        ("requirements_ci.txt", "requirements:ci"),
        ("requirements-lint.txt", "requirements:lint"),
    ],
)
def test_requirements_file_suffix_names_its_group(tmp_path, name, group):
    path = tmp_path / name
    path.write_text("ruff\n")

    assert parse_requirements(path) == [DeclaredDep("ruff", group, path)]


def test_parse_pyproject_reads_main_optional_and_dependency_groups(tmp_path):
    path = tmp_path / "pyproject.toml"
    path.write_text(
        """
[project]
name = "demo"
dependencies = ["requests>=2", "PyYAML[extra]; python_version > '3.8'"]

[project.optional-dependencies]
fast = ["orjson"]
img = ["Pillow>=10"]

[dependency-groups]
dev = ["pytest", {include-group = "lint"}]
lint = ["ruff"]
"""
    )

    assert parse_pyproject(path) == [
        DeclaredDep("requests", "main", path),
        DeclaredDep("pyyaml", "main", path),
        DeclaredDep("orjson", "optional:fast", path),
        DeclaredDep("pillow", "optional:img", path),
        DeclaredDep("pytest", "group:dev", path),
        DeclaredDep("ruff", "group:lint", path),
    ]


def test_parse_pyproject_with_invalid_utf8_raises_declared_dependency_error(tmp_path):
    path = tmp_path / "pyproject.toml"
    path.write_bytes(b'[project]\nname = "\xff\xfe"\n')

    with pytest.raises(DeclaredDependencyError, match="pyproject.toml.*UTF-8"):
        parse_pyproject(path)


def test_parse_pyproject_on_a_directory_raises_declared_dependency_error(tmp_path):
    path = tmp_path / "pyproject.toml"
    path.mkdir()

    with pytest.raises(DeclaredDependencyError, match="cannot be read"):
        parse_pyproject(path)


def test_parse_requirements_on_a_directory_raises_declared_dependency_error(tmp_path):
    path = tmp_path / "requirements.txt"
    path.mkdir()

    with pytest.raises(DeclaredDependencyError, match="cannot be read"):
        parse_requirements(path)


def test_parse_pyproject_without_dependency_tables(tmp_path):
    path = tmp_path / "pyproject.toml"
    path.write_text('[project]\nname = "demo"\n')

    assert parse_pyproject(path) == []


def test_parse_pyproject_sample_declares_requests():
    sample = Path(__file__).parent.parent / "samples" / "agentpr" / "pyproject.toml"

    assert "requests" in {dep.name for dep in parse_pyproject(sample)}
