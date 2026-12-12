import subprocess
import sys
from pathlib import Path

SAMPLE = Path(__file__).parent.parent / "samples" / "agentpr"


def run_cli(*args, cwd=None):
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


def test_sample_full_output_is_exactly_yaml_and_pil():
    completed = run_cli("check", "--no-env", str(SAMPLE), "--exit-zero")
    assert completed.returncode == 0
    assert completed.stderr == ""
    assert completed.stdout.splitlines() == [
        "undeclared: PIL (pillow, via alias)  src/agentpr/loader.py:5",
        "undeclared: yaml (PyYAML, via alias)  src/agentpr/loader.py:4",
        "unused: click",
        "optional: ujson (guarded)  src/agentpr/fast.py:2",
        "ignored: 1",
    ]


def test_ignore_flag_is_repeatable_and_counted(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        "[project]\nname='demo'\nversion='1'\ndependencies=[]\n",
    )
    write(tmp_path, "app.py", "import yaml\nimport PIL\nimport ujson\n")

    completed = run_cli("check", "--no-env", str(tmp_path), "--ignore", "yaml", "--ignore", "PIL")

    assert completed.returncode == 1
    assert completed.stdout.splitlines() == [
        "undeclared: ujson (ujson, via name)  app.py:3",
        "ignored: 2",
    ]


def test_ignore_flag_combines_with_pyproject_ignore_modules(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        "[project]\nname='demo'\nversion='1'\ndependencies=[]\n"
        "[tool.ghostimports]\nignore_modules=['yaml']\n",
    )
    write(tmp_path, "app.py", "import yaml\nimport PIL\n")

    completed = run_cli("check", "--no-env", str(tmp_path), "--ignore", "PIL")

    assert completed.returncode == 0
    assert completed.stdout == "ignored: 2\n"


def test_sample_without_exit_zero_exits_one():
    assert run_cli("check", "--no-env", str(SAMPLE)).returncode == 1


def test_realistic_repo_with_all_declaration_sources(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        "[project]\nname='demo'\nversion='1'\n"
        "dependencies=['PyYAML>=6; python_version>\"3.8\"', 'Pillow[extra]']\n"
        "[project.optional-dependencies]\ncv=['opencv-python-headless']\n"
        "[dependency-groups]\ndev=['pytest>=8', {include-group='lint'}]\n"
        "lint=['ruff']\n",
    )
    write(tmp_path, "requirements.txt", "# pins\n-r base.txt\nrequests==2.0  # http\n")
    write(tmp_path, "requirements-dev.txt", "python_dateutil\n-e .\n")
    write(
        tmp_path,
        "src/demo/app.py",
        "import yaml, PIL, requests, pytest, dateutil\nimport os\nfrom . import x\n"
        "import demo.other\n",
    )
    write(tmp_path, "src/demo/__init__.py", "")
    write(tmp_path, "src/demo/other.py", "import numpy\nimport bs4\n")
    completed = run_cli("check", "--no-env", str(tmp_path))
    assert completed.returncode == 1
    lines = completed.stdout.splitlines()
    assert lines == [
        "undeclared: bs4 (beautifulsoup4, via alias)  src/demo/other.py:2",
        "undeclared: numpy (numpy, via name)  src/demo/other.py:1",
    ]


def test_fully_declared_repo_is_silent_and_exits_zero(tmp_path):
    write(
        tmp_path, "pyproject.toml", "[project]\nname='d'\ndependencies=['PyJWT','python-dotenv']\n"
    )
    write(tmp_path, "m.py", "import jwt\nimport dotenv\nimport sys\n")
    completed = run_cli("check", "--no-env", str(tmp_path))
    assert (completed.returncode, completed.stdout, completed.stderr) == (0, "", "")


def test_check_from_cwd_dot_prints_relative_paths(tmp_path):
    write(tmp_path, "pkg/a.py", "import sklearn\n")
    completed = run_cli("check", "--no-env", ".", cwd=tmp_path)
    assert completed.stdout.splitlines() == [
        "undeclared: sklearn (scikit-learn, via alias)  pkg/a.py:1"
    ]


def test_venv_and_build_directories_do_not_produce_findings(tmp_path):
    write(tmp_path, "pyproject.toml", "[project]\nname='d'\n")
    write(tmp_path, ".venv/lib/site.py", "import yaml\n")
    write(tmp_path, "build/x.py", "import yaml\n")
    completed = run_cli("check", "--no-env", str(tmp_path))
    assert completed.returncode == 0
    assert completed.stdout == ""


def test_dotted_google_protobuf_alias_and_other_google_package(tmp_path):
    write(tmp_path, "m.py", "from google.protobuf import message\nimport google.cloud.storage\n")
    completed = run_cli("check", "--no-env", str(tmp_path), "--exit-zero")
    out = completed.stdout
    assert "undeclared: google (protobuf, via alias)  " in out
    assert "undeclared: google (google, via name)  " in out


def test_requirements_only_repo_declares_without_pyproject(tmp_path):
    write(tmp_path, "requirements.txt", "attrs==23\nPyYAML\n")
    write(tmp_path, "a.py", "import attr\nimport yaml\nimport cv2\n")
    completed = run_cli("check", "--no-env", str(tmp_path))
    assert completed.returncode == 1
    assert completed.stdout.splitlines() == ["undeclared: cv2 (opencv-python, via alias)  a.py:3"]
