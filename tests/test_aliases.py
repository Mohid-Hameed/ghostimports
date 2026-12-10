import pytest

from ghostimports.aliases import ALIASES, resolve_by_alias


@pytest.mark.parametrize(
    ("module", "dist"),
    [
        ("yaml", "PyYAML"),
        ("PIL", "pillow"),
        ("cv2", "opencv-python"),
        ("sklearn", "scikit-learn"),
        ("bs4", "beautifulsoup4"),
        ("dateutil", "python-dateutil"),
        ("attr", "attrs"),
        ("jwt", "PyJWT"),
        ("dotenv", "python-dotenv"),
        ("google.protobuf", "protobuf"),
    ],
)
def test_known_alias_resolves_with_alias_source(module, dist):
    assert resolve_by_alias(module) == (dist, "alias")


@pytest.mark.parametrize("module", ["requests", "numpy", "google"])
def test_unknown_module_falls_back_to_its_own_name(module):
    assert resolve_by_alias(module) == (module, "name")


def test_lookup_is_case_sensitive_like_import_names():
    assert resolve_by_alias("pil") == ("pil", "name")


def test_table_has_ten_entries():
    assert len(ALIASES) == 10
