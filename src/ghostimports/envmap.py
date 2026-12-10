"""Ask the target interpreter which imports its installed distributions provide."""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from ghostimports.declared import normalize_name

TIMEOUT_SECONDS = 30

# Runs inside the target interpreter, so it must only use its standard library.
SNIPPET = """
import json
from importlib.metadata import distributions, packages_distributions

names = sorted({d.metadata["Name"] for d in distributions() if d.metadata["Name"]})
print(json.dumps({"packages": packages_distributions(), "installed": names}))
"""


@dataclass(frozen=True)
class EnvInfo:
    import_map: dict[str, tuple[str, ...]]
    installed: frozenset[str]


def find_python(root: Path, explicit: Path | None = None) -> Path:
    """Pick --python, else the repo's .venv interpreter if present, else this interpreter."""
    if explicit is not None:
        return explicit
    for relative in (".venv/bin/python", ".venv/Scripts/python.exe"):
        venv_python = root / relative
        if venv_python.exists():
            return venv_python
    return Path(sys.executable)


def load_env(python: Path) -> EnvInfo | None:
    """Query the interpreter's installed metadata.

    Returns None after printing a warning to stderr when the interpreter cannot be run
    or its output is unusable, so callers can fall back to the alias table.
    """
    try:
        completed = subprocess.run(
            [str(python), "-I", "-c", SNIPPET],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired, UnicodeDecodeError) as error:
        return _warn(python, str(error))
    if completed.returncode != 0:
        detail = completed.stderr.strip().splitlines()[-1:] or [f"exit code {completed.returncode}"]
        return _warn(python, detail[0])
    try:
        payload = json.loads(completed.stdout)
        import_map = {
            module: tuple(sorted({normalize_name(dist) for dist in _name_list(dists)}))
            for module, dists in payload["packages"].items()
        }
        installed = frozenset(normalize_name(name) for name in _name_list(payload["installed"]))
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        return _warn(python, f"unexpected output ({error})")
    return EnvInfo(import_map=import_map, installed=installed)


def _name_list(value: object) -> list[str]:
    # A bare string would otherwise be iterated one character at a time.
    if not isinstance(value, list) or not all(isinstance(name, str) for name in value):
        raise TypeError(f"expected a list of names, got {value!r}")
    return value


def _warn(python: Path, reason: str) -> None:
    print(
        f"ghostimports: warning: could not read environment of {python}: {reason}; "
        "using the alias table only",
        file=sys.stderr,
    )
