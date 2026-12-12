import pytest
from conftest import write

from ghostimports.config import Config, ConfigError, load_config


def test_missing_pyproject_gives_defaults(tmp_path):
    assert load_config(tmp_path) == Config()
    assert Config().mapping == {}


def test_pyproject_without_tool_table_gives_defaults(tmp_path, capsys):
    write(tmp_path, "pyproject.toml", '[project]\nname = "x"\n')
    assert load_config(tmp_path) == Config()
    assert capsys.readouterr().err == ""


def test_all_keys_are_read(tmp_path, capsys):
    write(
        tmp_path,
        "pyproject.toml",
        '[tool.ghostimports]\nignore_modules = ["PIL"]\nignore_unused = ["gunicorn"]\n'
        'exclude = ["scripts/**"]\nmapping = { mymod = "my-dist" }\n',
    )
    config = load_config(tmp_path)
    assert config.ignore_modules == {"PIL"}
    assert config.ignore_unused == {"gunicorn"}
    assert config.exclude == ("scripts/**",)
    assert config.mapping == {"mymod": "my-dist"}
    assert capsys.readouterr().err == ""


def test_unknown_keys_warn_on_stderr_and_are_skipped(tmp_path, capsys):
    write(
        tmp_path,
        "pyproject.toml",
        '[tool.ghostimports]\nignore_module = ["PIL"]\nexclude = ["a"]\nzeta = 1\n',
    )
    config = load_config(tmp_path)
    assert config.exclude == ("a",)
    assert config.ignore_modules == frozenset()
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "unknown key 'ignore_module'" in captured.err
    assert "unknown key 'zeta'" in captured.err


@pytest.mark.parametrize(
    ("body", "key"),
    [
        ('ignore_modules = "PIL"', "ignore_modules"),
        ("ignore_unused = [1]", "ignore_unused"),
        ('exclude = { a = "b" }', "exclude"),
        ('mapping = ["a"]', "mapping"),
        ("mapping = { a = 1 }", "mapping"),
    ],
)
def test_wrong_value_type_is_a_config_error_naming_the_key(tmp_path, body, key):
    write(tmp_path, "pyproject.toml", f"[tool.ghostimports]\n{body}\n")
    with pytest.raises(ConfigError, match=key):
        load_config(tmp_path)


def test_ghostimports_not_a_table_is_a_config_error(tmp_path):
    write(tmp_path, "pyproject.toml", "[tool]\nghostimports = 3\n")
    with pytest.raises(ConfigError, match=r"\[tool.ghostimports\] must be a table"):
        load_config(tmp_path)


def test_malformed_toml_is_a_config_error(tmp_path):
    write(tmp_path, "pyproject.toml", "[tool.ghostimports\n")
    with pytest.raises(ConfigError, match="invalid TOML"):
        load_config(tmp_path)


def test_invalid_utf8_is_a_config_error(tmp_path):
    write(tmp_path, "pyproject.toml", b"\xff\xfe[tool]\n")
    with pytest.raises(ConfigError, match="UTF-8"):
        load_config(tmp_path)


def test_directory_named_pyproject_is_a_config_error(tmp_path):
    (tmp_path / "pyproject.toml").mkdir()
    with pytest.raises(ConfigError, match="cannot be read"):
        load_config(tmp_path)


def test_empty_config_table_gives_defaults_without_warning(tmp_path, capsys):
    write(tmp_path, "pyproject.toml", "[tool.ghostimports]\n")

    assert load_config(tmp_path) == Config()
    assert capsys.readouterr().err == ""


def test_each_unknown_key_gets_its_own_warning(tmp_path, capsys):
    write(tmp_path, "pyproject.toml", "[tool.ghostimports]\nzeta = 1\nalpha = 2\nexclude = []\n")

    load_config(tmp_path)

    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 2
    assert "'alpha'" in lines[0]
    assert "'zeta'" in lines[1]
