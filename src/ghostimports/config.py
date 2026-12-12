"""Read the [tool.ghostimports] table of the target repo's pyproject.toml."""

from __future__ import annotations

import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path


class ConfigError(ValueError):
    """The [tool.ghostimports] table cannot be read or has a value of the wrong type."""


@dataclass(frozen=True)
class Config:
    ignore_modules: frozenset[str] = frozenset()
    ignore_unused: frozenset[str] = frozenset()
    mapping: dict[str, str] | None = None
    exclude: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.mapping is None:
            object.__setattr__(self, "mapping", {})


_LIST_KEYS = ("ignore_modules", "ignore_unused", "exclude")
_KNOWN_KEYS = frozenset((*_LIST_KEYS, "mapping"))


def _string_list(value: object, key: str, path: Path) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(entry, str) for entry in value):
        raise ConfigError(f"{path}: [tool.ghostimports] {key} must be an array of strings")
    return value


def _string_table(value: object, key: str, path: Path) -> dict[str, str]:
    if not isinstance(value, dict) or not all(isinstance(entry, str) for entry in value.values()):
        raise ConfigError(
            f"{path}: [tool.ghostimports] {key} must be a table of strings "
            "(import name = distribution name)"
        )
    return dict(value)


def load_config(root: Path) -> Config:
    """Config from root/pyproject.toml; defaults when the file or table is absent.

    Unknown keys are reported on stderr and otherwise ignored, so a config written for a
    newer version still runs.
    """
    path = root / "pyproject.toml"
    try:
        with path.open("rb") as handle:
            document = tomllib.load(handle)
    except FileNotFoundError:
        return Config()
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path}: invalid TOML: {error}") from error
    except UnicodeDecodeError as error:
        raise ConfigError(f"{path}: not valid UTF-8 text: {error}") from error
    except OSError as error:
        raise ConfigError(f"{path}: cannot be read: {error}") from error

    tool = document.get("tool", {})
    if not isinstance(tool, dict):
        raise ConfigError(f"{path}: [tool] must be a table, not {type(tool).__name__}")
    table = tool.get("ghostimports", {})
    if not isinstance(table, dict):
        raise ConfigError(
            f"{path}: [tool.ghostimports] must be a table, not {type(table).__name__}"
        )

    for key in sorted(table.keys() - _KNOWN_KEYS):
        print(
            f"ghostimports: warning: {path}: unknown key {key!r} in [tool.ghostimports]",
            file=sys.stderr,
        )

    return Config(
        ignore_modules=frozenset(
            _string_list(table.get("ignore_modules", []), "ignore_modules", path)
        ),
        ignore_unused=frozenset(
            _string_list(table.get("ignore_unused", []), "ignore_unused", path)
        ),
        mapping=_string_table(table.get("mapping", {}), "mapping", path),
        exclude=tuple(_string_list(table.get("exclude", []), "exclude", path)),
    )
