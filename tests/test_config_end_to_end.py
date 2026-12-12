import json
import subprocess
import sys
from pathlib import Path

from conftest import write

from ghostimports.analyze import analyze
from ghostimports.config import Config
from ghostimports.envmap import EnvInfo
from ghostimports.scanner import scan_dir

PYPROJECT_HEAD = "[project]\nname='demo'\nversion='1'\n"


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "ghostimports", *args],
        capture_output=True,
        check=False,
        text=True,
    )


def fake_python(directory: Path, installed: list[str]) -> Path:
    script = directory / "fakepython"
    payload = json.dumps({"packages": {}, "installed": installed})
    script.write_text(f"#!{sys.executable}\nprint({payload!r})\n")
    script.chmod(0o755)
    return script


def test_mapping_exclude_and_ignore_unused_work_together(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        PYPROJECT_HEAD
        + "dependencies=['my-dist','Gun_Icorn']\n"
        + "[tool.ghostimports]\n"
        + "mapping={mymod='my-dist'}\n"
        + "ignore_unused=['gun-icorn']\n"
        + "exclude=['scripts/**']\n",
    )
    write(tmp_path, "app.py", "import mymod\n")
    write(tmp_path, "scripts/tool.py", "import notdeclared\n")

    completed = run_cli("check", "--no-env", str(tmp_path))

    assert completed.returncode == 0
    assert completed.stdout.splitlines() == ["ignored: 1"]
    assert completed.stderr == ""


def test_unknown_key_warns_on_stderr_but_still_reports(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        PYPROJECT_HEAD + "dependencies=[]\n[tool.ghostimports]\nbogus=1\n",
    )
    write(tmp_path, "app.py", "import ujson\n")

    completed = run_cli("check", "--no-env", str(tmp_path))

    assert completed.returncode == 1
    assert "bogus" in completed.stderr
    assert completed.stdout.splitlines() == ["undeclared: ujson (ujson, via name)  app.py:1"]


def test_ignored_declared_module_missing_from_env_is_silent(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        PYPROJECT_HEAD + "dependencies=['click']\n[tool.ghostimports]\nignore_modules=['click']\n",
    )
    write(tmp_path, "app.py", "import click\n")
    interpreter = fake_python(tmp_path, [])

    completed = run_cli("check", str(tmp_path), "--python", str(interpreter))

    assert completed.returncode == 0
    assert completed.stdout.splitlines() == ["ignored: 1"]


def test_ignored_module_is_absent_from_json_output(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        PYPROJECT_HEAD + "dependencies=[]\n[tool.ghostimports]\nignore_modules=['PIL']\n",
    )
    write(tmp_path, "app.py", "import PIL\n")

    completed = run_cli("check", "--no-env", str(tmp_path), "--format", "json")

    assert completed.returncode == 0
    json.loads(completed.stdout)
    assert "PIL" not in completed.stdout


def test_ignore_flag_applies_to_guarded_imports(tmp_path):
    write(tmp_path, "pyproject.toml", PYPROJECT_HEAD + "dependencies=[]\n")
    write(
        tmp_path,
        "app.py",
        "try:\n    import ujson\nexcept ImportError:\n    ujson = None\n",
    )

    completed = run_cli("check", "--no-env", str(tmp_path), "--ignore", "ujson")

    assert completed.returncode == 0
    assert completed.stdout.splitlines() == ["ignored: 1"]


def test_config_type_error_is_a_usage_error_without_traceback(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        PYPROJECT_HEAD + "dependencies=[]\n[tool.ghostimports]\nignore_modules='PIL'\n",
    )
    write(tmp_path, "app.py", "import PIL\n")

    completed = run_cli("check", "--no-env", str(tmp_path))

    assert completed.returncode == 2
    assert "Traceback" not in completed.stderr
    assert "ignore_modules" in completed.stderr


def test_exclude_applies_to_the_imports_command(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        PYPROJECT_HEAD + "dependencies=[]\n[tool.ghostimports]\nexclude=['scripts/**']\n",
    )
    write(tmp_path, "scripts/tool.py", "import secretmod\n")
    write(tmp_path, "app.py", "import yaml\n")

    completed = run_cli("imports", str(tmp_path))

    assert "secretmod" not in completed.stdout
    assert "yaml" in completed.stdout


def test_ignore_flag_without_a_value_is_a_usage_error(tmp_path):
    write(tmp_path, "app.py", "import yaml\n")

    completed = run_cli("check", "--no-env", str(tmp_path), "--ignore")

    assert completed.returncode == 2
    assert "--ignore" in completed.stderr


def test_config_error_is_reported_before_the_interpreter_is_probed(tmp_path):
    write(tmp_path, "pyproject.toml", "[tool.ghostimports]\nexclude = 3\n")
    marker = tmp_path / "probed"
    probe = tmp_path / "probe"
    probe.write_text(f"#!{sys.executable}\nopen({str(marker)!r}, 'w')\n")
    probe.chmod(0o755)

    completed = run_cli("check", str(tmp_path), "--python", str(probe))

    assert completed.returncode == 2
    assert not marker.exists()


def test_module_imported_many_times_counts_as_one_ignored_import(tmp_path):
    write(tmp_path, "pyproject.toml", "[project]\nname='d'\ndependencies=[]\n")
    write(tmp_path, "app.py", "import PIL\nimport PIL.Image\n")
    write(tmp_path, "other.py", "from PIL import Image\n")

    report = analyze(tmp_path, None, Config(ignore_modules=frozenset(["PIL"])))

    assert report.undeclared == []
    assert report.ignored == 1


def test_module_suppressed_as_undeclared_and_not_installed_counts_once(tmp_path):
    write(tmp_path, "pyproject.toml", "[project]\nname='d'\ndependencies=[]\n")
    write(tmp_path, "app.py", "import PIL\n")
    env = EnvInfo(import_map={}, installed=frozenset())

    report = analyze(tmp_path, env, Config(ignore_modules=frozenset(["PIL"])))

    assert report.undeclared == []
    assert report.not_installed == []
    assert report.ignored == 1


def test_ignore_unused_matches_unnormalized_spelling(tmp_path):
    write(tmp_path, "pyproject.toml", "[project]\nname='d'\ndependencies=['Foo.Bar_baz>=1']\n")

    report = analyze(tmp_path, None, Config(ignore_unused=frozenset(["FOO_bar-BAZ"])))

    assert report.unused == []
    assert report.ignored == 1


def test_ignore_unused_dependency_declared_in_two_files_counts_once(tmp_path):
    write(tmp_path, "pyproject.toml", "[project]\nname='d'\ndependencies=['gunicorn']\n")
    write(tmp_path, "requirements.txt", "gunicorn\n")

    report = analyze(tmp_path, None, Config(ignore_unused=frozenset(["gunicorn"])))

    assert report.ignored == 1


def test_unicode_module_name_in_mapping_resolves_to_declared_dependency(tmp_path):
    write(tmp_path, "pyproject.toml", "[project]\nname='d'\ndependencies=['my-dist']\n")
    write(tmp_path, "app.py", "import módulo\n")

    report = analyze(tmp_path, None, Config(mapping={"módulo": "my-dist"}))

    assert report.undeclared == []
    assert report.unused == []


def test_exclude_pattern_with_spaces_in_directory_name(tmp_path):
    write(tmp_path, "my scripts/run.py", "import yaml\n")
    write(tmp_path, "keep.py", "import json\n")

    assert {record.module for record in scan_dir(tmp_path, ["my scripts/**"])} == {"json"}


def test_exclude_prunes_directory_without_reading_its_files(tmp_path, capsys):
    write(tmp_path, "scripts/broken.py", "def (:\n")
    write(tmp_path, "keep.py", "import json\n")

    assert {record.module for record in scan_dir(tmp_path, ["scripts/**"])} == {"json"}
    assert capsys.readouterr().err == ""


def test_empty_config_leaves_not_installed_finding_and_zero_ignored(tmp_path):
    write(tmp_path, "pyproject.toml", "[project]\nname='d'\ndependencies=['other']\n")
    write(tmp_path, "app.py", "import other\n")
    env = EnvInfo(import_map={}, installed=frozenset())

    report = analyze(tmp_path, env, Config())

    assert [finding.module for finding in report.not_installed] == ["other"]
    assert report.ignored == 0
