from pathlib import Path

import pytest

from ghostimports.analyze import analyze
from ghostimports.scanner import scan_dir


def write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def kinds(root: Path) -> dict[tuple[str, int], str]:
    return {(record.module, record.line): record.kind for record in scan_dir(root)}


def test_scanner_tags_imports_in_test_files_with_kind_test(tmp_path):
    write(tmp_path, "tests/test_a.py", "import pytest\n")
    write(tmp_path, "pkg/conftest.py", "import hypothesis\n")
    write(tmp_path, "pkg/util_test.py", "import mock\n")
    assert kinds(tmp_path) == {
        ("pytest", 1): "test",
        ("hypothesis", 1): "test",
        ("mock", 1): "test",
    }


def test_multiple_names_in_one_guarded_statement_are_all_guarded(tmp_path):
    write(tmp_path, "a.py", "try:\n    import ujson, orjson\nexcept ImportError:\n    pass\n")
    assert kinds(tmp_path) == {("ujson", 2): "guarded", ("orjson", 2): "guarded"}


def test_any_import_error_handler_among_several_guards_the_body(tmp_path):
    source = (
        "try:\n    import ujson\n"
        "except ValueError:\n    pass\n"
        "except (OSError, builtins.ModuleNotFoundError) as error:\n    pass\n"
    )
    write(tmp_path, "a.py", source)
    assert kinds(tmp_path) == {("ujson", 2): "guarded"}


def test_try_finally_without_handlers_does_not_guard(tmp_path):
    write(tmp_path, "a.py", "try:\n    import ujson\nfinally:\n    pass\n")
    assert kinds(tmp_path) == {("ujson", 2): "hard"}


def test_handler_that_catches_only_other_errors_does_not_guard(tmp_path):
    write(tmp_path, "a.py", "try:\n    import ujson\nexcept (KeyError, OSError):\n    pass\n")
    assert kinds(tmp_path) == {("ujson", 2): "hard"}


@pytest.mark.parametrize(
    ("relative", "is_test"),
    [
        ("test.py", False),
        ("contest.py", False),
        ("latest_.py", False),
        ("test_.py", True),
        ("_test.py", True),
        ("pkg/sub/conftest.py", True),
        ("src/pkg/test/helpers.py", True),
        ("tests/тест данные.py", True),
    ],
)
def test_test_path_boundaries(tmp_path, relative, is_test):
    write(tmp_path, relative, "import ghostdep\n")
    report = analyze(tmp_path)
    found = report.undeclared_test if is_test else report.undeclared
    assert [finding.module for finding in found] == ["ghostdep"]


def test_optional_bucket_is_sorted_and_reports_first_use_once(tmp_path):
    write(tmp_path, "b.py", "try:\n    import zlib_ng\nexcept ImportError:\n    pass\n")
    write(
        tmp_path,
        "a.py",
        "try:\n    import zlib_ng\n    import ujson\nexcept ImportError:\n    pass\n",
    )
    report = analyze(tmp_path)
    assert [(f.module, f.file.as_posix(), f.line) for f in report.optional] == [
        ("ujson", "a.py", 3),
        ("zlib_ng", "a.py", 2),
    ]
    assert not report.has_findings


def test_guarded_import_of_declared_main_dependency_keeps_it_used(tmp_path):
    write(tmp_path, "pyproject.toml", '[project]\nname = "x"\ndependencies = ["ujson"]\n')
    write(tmp_path, "a.py", "try:\n    import ujson\nexcept:\n    pass\n")
    report = analyze(tmp_path)
    assert report.unused == []
    assert report.optional == []
