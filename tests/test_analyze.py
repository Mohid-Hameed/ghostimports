from pathlib import Path

import pytest
from conftest import write

from ghostimports.analyze import analyze
from ghostimports.config import Config
from ghostimports.envmap import EnvInfo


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


def test_dependency_in_requirements_test_file_is_never_unused(tmp_path):
    make_repo(tmp_path, "import os\n", [])
    write(tmp_path, "requirements-test.txt", "pytest\n")

    assert analyze(tmp_path, None, Config()).unused == []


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


GUARDED_UJSON = "try:\n    import ujson\nexcept ImportError:\n    import json\n"


def test_guarded_undeclared_import_goes_to_optional_without_failing(tmp_path):
    make_repo(tmp_path, GUARDED_UJSON, [])

    report = analyze(tmp_path)

    [finding] = report.optional
    assert (finding.module, finding.kind, finding.line) == ("ujson", "guarded", 2)
    assert report.undeclared == []
    assert not report.has_findings


def test_type_checking_import_is_optional(tmp_path):
    source = "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import requests\n"
    make_repo(tmp_path, source, [])

    report = analyze(tmp_path)

    assert [(f.module, f.kind) for f in report.optional] == [("requests", "type_checking")]
    assert not report.has_findings


def test_declared_guarded_import_is_not_listed_as_optional(tmp_path):
    make_repo(tmp_path, GUARDED_UJSON, ["ujson"])

    report = analyze(tmp_path)

    assert report.optional == []
    assert report.unused == []


def test_guarded_import_missing_from_env_is_not_reported_not_installed(tmp_path):
    make_repo(tmp_path, GUARDED_UJSON, [])

    report = analyze(tmp_path, env({}, set()))

    assert report.not_installed == []
    assert [f.module for f in report.optional] == ["ujson"]


def test_module_imported_hard_and_guarded_counts_as_hard(tmp_path):
    make_repo(tmp_path, GUARDED_UJSON, [])
    write(tmp_path, "other.py", "import ujson\n")

    report = analyze(tmp_path)

    [finding] = report.undeclared
    assert (finding.module, finding.file.name, finding.kind) == ("ujson", "other.py", "hard")
    assert report.optional == []


def test_hard_import_after_guarded_one_in_same_file_counts_as_hard(tmp_path):
    make_repo(tmp_path, GUARDED_UJSON + "import ujson\n", [])

    report = analyze(tmp_path)

    assert [(f.module, f.line) for f in report.undeclared] == [("ujson", 5)]
    assert report.optional == []


@pytest.mark.parametrize(
    "relative",
    [
        "tests/test_a.py",
        "test/helpers.py",
        "pkg/tests/sub/util.py",
        "test_app.py",
        "app_test.py",
        "pkg/conftest.py",
    ],
)
def test_undeclared_import_in_test_file_is_reported_as_test(tmp_path, relative):
    make_repo(tmp_path, "x = 1\n", [])
    write(tmp_path, relative, "import pytest\n")

    report = analyze(tmp_path)

    assert [f.module for f in report.undeclared_test] == ["pytest"]
    assert report.undeclared == []
    assert report.has_findings


@pytest.mark.parametrize("relative", ["contest.py", "testing.py", "latest/app.py", "tests.py"])
def test_non_test_paths_are_not_treated_as_tests(tmp_path, relative):
    make_repo(tmp_path, "x = 1\n", [])
    write(tmp_path, relative, "import pytest\n")

    report = analyze(tmp_path)

    assert [f.module for f in report.undeclared] == ["pytest"]
    assert report.undeclared_test == []


def test_test_import_declared_in_dev_requirements_passes(tmp_path):
    make_repo(tmp_path, "x = 1\n", [])
    write(tmp_path, "requirements-dev.txt", "pytest>=8\n")
    write(tmp_path, "tests/test_a.py", "import pytest\n")

    report = analyze(tmp_path)

    assert not report.has_findings


def test_test_import_declared_in_main_or_optional_group_passes(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        "[project]\nname = 'demo'\ndependencies = ['requests']\n"
        "[project.optional-dependencies]\nextra = ['pytest']\n",
    )
    write(tmp_path, "tests/test_a.py", "import pytest\nimport requests\n")

    report = analyze(tmp_path)

    assert report.undeclared_test == []
    assert [u.name for u in report.unused] == []


def test_import_in_both_test_and_source_files_is_judged_by_source(tmp_path):
    make_repo(tmp_path, GUARDED_UJSON, [])
    write(tmp_path, "tests/test_a.py", "import ujson\n")

    report = analyze(tmp_path)

    assert [f.module for f in report.optional] == ["ujson"]
    assert report.undeclared_test == []


def test_guarded_import_in_test_file_is_a_test_import(tmp_path):
    make_repo(tmp_path, "x = 1\n", [])
    write(tmp_path, "tests/test_a.py", GUARDED_UJSON)

    report = analyze(tmp_path)

    assert [f.module for f in report.undeclared_test] == ["ujson"]
    assert report.optional == []


def test_test_only_import_counts_as_using_main_dependency(tmp_path):
    make_repo(tmp_path, "x = 1\n", ["pytest"])
    write(tmp_path, "tests/test_a.py", "import pytest\n")

    assert analyze(tmp_path).unused == []


def test_ignore_modules_drops_undeclared_import_and_counts_it(tmp_path):
    make_repo(tmp_path, "import PIL\nimport yaml\n", [])
    config = Config(ignore_modules=frozenset({"PIL"}))

    report = analyze(tmp_path, None, config)

    assert [finding.module for finding in report.undeclared] == ["yaml"]
    assert report.ignored == 1


def test_ignore_modules_drops_not_installed_and_still_counts_the_dependency_as_used(tmp_path):
    make_repo(tmp_path, "import PIL\n", ["pillow"])
    config = Config(ignore_modules=frozenset({"PIL"}))

    report = analyze(tmp_path, env({}, set()), config)

    assert report.not_installed == []
    assert report.unused == []
    assert report.ignored == 1


def test_ignore_modules_drops_optional_imports(tmp_path):
    make_repo(tmp_path, "try:\n    import ujson\nexcept ImportError:\n    ujson = None\n", [])

    report = analyze(tmp_path, None, Config(ignore_modules=frozenset({"ujson"})))

    assert report.optional == []
    assert report.ignored == 1


def test_ignore_unused_hides_declared_dependency_and_counts_it(tmp_path):
    make_repo(tmp_path, "import os\n", ["gunicorn", "requests"])
    config = Config(ignore_unused=frozenset({"Gunicorn"}))

    report = analyze(tmp_path, None, config)

    assert [dep.name for dep in report.unused] == ["requests"]
    assert report.ignored == 1


def test_nothing_ignored_when_config_matches_no_finding(tmp_path):
    make_repo(tmp_path, "import yaml\n", ["pyyaml"])
    config = Config(ignore_modules=frozenset({"PIL"}), ignore_unused=frozenset({"gunicorn"}))

    assert analyze(tmp_path, None, config).ignored == 0


def test_mapping_is_checked_before_the_env(tmp_path):
    make_repo(tmp_path, "import mymod\n", ["my-dist"])
    info = env({"mymod": ("other-dist",)}, {"other-dist", "my-dist"})

    report = analyze(tmp_path, info, Config(mapping={"mymod": "My_Dist"}))

    assert report.undeclared == []
    assert report.unused == []


def test_dotted_mapping_key_maps_a_namespace_import(tmp_path):
    make_repo(tmp_path, "from acme.billing import api\n", ["acme-billing"])
    info = env({"acme": ("acme-core", "acme-billing")}, {"acme-core", "acme-billing"})

    report = analyze(tmp_path, info, Config(mapping={"acme.billing": "acme-billing"}))

    assert report.undeclared == []
    assert report.unused == []


def test_mid_level_mapping_key_maps_a_deeper_import(tmp_path):
    make_repo(tmp_path, "from google.cloud.storage import Client\n", ["google-cloud-storage"])

    report = analyze(tmp_path, None, Config(mapping={"google.cloud": "google-cloud-storage"}))

    assert report.undeclared == []
    assert report.unused == []


def test_dotted_mapping_key_wins_over_top_level_key(tmp_path):
    make_repo(tmp_path, "from acme.billing import api\n", [])

    [finding] = analyze(
        tmp_path, None, Config(mapping={"acme": "acme-core", "acme.billing": "acme-billing"})
    ).undeclared

    assert (finding.distribution, finding.resolved_by) == ("acme-billing", "config")


def test_mapped_import_is_undeclared_with_config_source(tmp_path):
    make_repo(tmp_path, "import mymod\n", [])

    [finding] = analyze(tmp_path, None, Config(mapping={"mymod": "my-dist"})).undeclared

    assert (finding.distribution, finding.resolved_by) == ("my-dist", "config")


def test_mapped_distribution_missing_from_env_is_not_installed(tmp_path):
    make_repo(tmp_path, "import mymod\n", ["my-dist"])

    report = analyze(tmp_path, env({}, set()), Config(mapping={"mymod": "my-dist"}))

    assert [finding.module for finding in report.not_installed] == ["mymod"]


def test_analyze_reads_tool_ghostimports_from_pyproject(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        "[project]\nname = 'demo'\ndependencies = ['gunicorn']\n"
        "[tool.ghostimports]\nignore_modules = ['PIL']\nignore_unused = ['gunicorn']\n"
        "exclude = ['scripts/**']\n",
    )
    write(tmp_path, "app.py", "import PIL\n")
    write(tmp_path, "scripts/tool.py", "import yaml\n")

    report = analyze(tmp_path)

    assert not report.has_findings
    assert report.ignored == 2


def test_exclude_skips_matching_files_at_any_depth(tmp_path):
    make_repo(tmp_path, "import os\n", [])
    write(tmp_path, "scripts/a.py", "import yaml\n")
    write(tmp_path, "scripts/deep/b.py", "import PIL\n")
    write(tmp_path, "other/c.py", "import numpy\n")

    report = analyze(tmp_path, None, Config(exclude=("scripts/**",)))

    assert [finding.module for finding in report.undeclared] == ["numpy"]
