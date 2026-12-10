from pathlib import Path

from ghostimports.cli import main


def test_version_prints_name_and_version(capsys):
    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == "ghostimports 0.1.0"


SAMPLE = Path(__file__).parent.parent / "samples" / "agentpr"


def test_imports_lists_third_party_modules_of_sample(capsys):
    assert main(["imports", str(SAMPLE)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "PIL  src/agentpr/loader.py:5  (1 use)",
        "requests  src/agentpr/fast.py:1  (2 uses)",
        "yaml  src/agentpr/loader.py:4  (1 use)",
    ]


def test_imports_rejects_missing_directory(tmp_path, capsys):
    assert main(["imports", str(tmp_path / "missing")]) == 2
    assert "not a directory" in capsys.readouterr().err
