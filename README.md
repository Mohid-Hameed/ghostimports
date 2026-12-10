# ghostimports

Find Python imports your project never declared, deps it never uses, and imports missing from the environment, all offline.

Coding agents often write code that imports packages the project never declares in `pyproject.toml` or `requirements.txt`, and the import still works locally because the package happens to be installed. The mistake only shows up later in CI or production, and reviewers have to spot it by reading every import by hand.

## Install

```
uv sync
```

## Usage

```
ghostimports imports DIR
ghostimports check DIR [--python PATH | --no-env] [--exit-zero]
```

`check` reports three kinds of findings and exits 1 when there are any (2 on a usage error):

- `undeclared`: a third-party import that no dependency declares.
- `not installed`: an import whose distribution is missing from the target interpreter.
- `unused`: a main dependency that is never imported. Optional and dev groups are not checked.

Imports are mapped to distributions through the interpreter's installed metadata, then the alias table (`yaml` -> `PyYAML`), then the import name. The interpreter is `--python PATH`, else `DIR/.venv/bin/python` (`DIR/.venv/Scripts/python.exe` on Windows) if it exists, else the interpreter running ghostimports. `--no-env` skips the interpreter and uses only the alias table. If the interpreter cannot be run, a warning goes to stderr and the alias table is used.

### Sample

```
$ uv run ghostimports check samples/agentpr --exit-zero
undeclared: PIL (pillow, via alias)  src/agentpr/loader.py:5
undeclared: yaml (PyYAML, via alias)  src/agentpr/loader.py:4
unused: click
```

`samples/agentpr` declares `requests` and `click` but imports `requests`, `yaml` and `PIL`. If `requests` is not installed in the interpreter you check against, a `not installed: requests` line is added.
