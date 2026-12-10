from pathlib import Path

from ghostimports.analyze import analyze
from ghostimports.envmap import EnvInfo


def write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def make_repo(root: Path, source: str, dependencies: list[str]) -> None:
    listed = ", ".join(f'"{name}"' for name in dependencies)
    write(root, "pyproject.toml", f"[project]\nname = 'demo'\ndependencies = [{listed}]\n")
    write(root, "app.py", source)


def env(import_map: dict[str, tuple[str, ...]], installed: set[str]) -> EnvInfo:
    return EnvInfo(import_map=import_map, installed=frozenset(installed))


def test_env_maps_private_module_to_declared_distribution(tmp_path):
    make_repo(tmp_path, "import _private_mod\n", ["some-dist"])
    info = env({"_private_mod": ("some-dist",)}, {"some-dist"})

    report = analyze(tmp_path, info)

    assert report.undeclared == []
    assert report.not_installed == []
    assert report.unused == []


def test_env_mapped_module_is_undeclared_with_env_source(tmp_path):
    make_repo(tmp_path, "import _private_mod\n", [])
    info = env({"_private_mod": ("some-dist",)}, {"some-dist"})

    report = analyze(tmp_path, info)

    [finding] = report.undeclared
    assert (finding.module, finding.distribution, finding.resolved_by) == (
        "_private_mod",
        "some-dist",
        "env",
    )
    assert (finding.file.name, finding.line) == ("app.py", 1)


def test_env_wins_over_alias_table(tmp_path):
    make_repo(tmp_path, "import yaml\n", ["ruamel-yaml"])
    info = env({"yaml": ("ruamel-yaml",)}, {"ruamel-yaml"})

    assert analyze(tmp_path, info).undeclared == []


def test_namespace_package_is_narrowed_by_the_dotted_alias(tmp_path):
    make_repo(tmp_path, "from google.protobuf import message\n", ["protobuf"])
    info = env({"google": ("google-cloud-storage", "protobuf")}, {"protobuf"})

    report = analyze(tmp_path, info)

    assert report.undeclared == []
    assert report.unused == []


def test_declared_dependency_never_imported_is_unused(tmp_path):
    make_repo(tmp_path, "import requests\n", ["requests", "Click>=8"])

    report = analyze(tmp_path)

    assert [unused.name for unused in report.unused] == ["click"]
    assert report.unused[0].source == tmp_path / "pyproject.toml"
    assert report.has_findings


def test_alias_import_counts_as_using_the_declared_distribution(tmp_path):
    make_repo(tmp_path, "import yaml\n", ["PyYAML"])

    assert analyze(tmp_path).unused == []


def test_optional_and_dev_dependencies_are_never_unused(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        "[project]\nname = 'demo'\ndependencies = []\n"
        "[project.optional-dependencies]\nspeed = ['orjson']\n"
        "[dependency-groups]\nlint = ['ruff']\n",
    )
    write(tmp_path, "requirements-dev.txt", "pytest\n")
    write(tmp_path, "app.py", "print('hi')\n")

    assert analyze(tmp_path).unused == []


def test_dependency_declared_twice_is_reported_once(tmp_path):
    make_repo(tmp_path, "print('hi')\n", ["click"])
    write(tmp_path, "requirements.txt", "click\n")

    assert [unused.name for unused in analyze(tmp_path).unused] == ["click"]


def test_import_missing_from_env_is_not_installed(tmp_path):
    make_repo(tmp_path, "import requests\nimport yaml\n", ["requests", "PyYAML"])
    info = env({"yaml": ("pyyaml",)}, {"pyyaml"})

    report = analyze(tmp_path, info)

    [finding] = report.not_installed
    assert (finding.module, finding.distribution, finding.resolved_by) == (
        "requests",
        "requests",
        "name",
    )
    assert report.undeclared == []


def test_not_installed_uses_alias_distribution_name(tmp_path):
    make_repo(tmp_path, "import PIL\n", ["pillow"])

    [finding] = analyze(tmp_path, env({}, set())).not_installed

    assert (finding.module, finding.distribution, finding.resolved_by) == ("PIL", "pillow", "alias")


def test_without_env_nothing_is_reported_not_installed(tmp_path):
    make_repo(tmp_path, "import requests\n", ["requests"])

    report = analyze(tmp_path, None)

    assert report.not_installed == []
    assert not report.has_findings


def test_alias_fallback_installed_in_env_is_not_reported(tmp_path):
    make_repo(tmp_path, "import PIL\n", ["pillow"])

    assert analyze(tmp_path, env({}, {"pillow"})).not_installed == []
