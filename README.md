# ghostimports

Find Python imports your project never declared, deps it never uses, and imports missing from the environment, all offline.

## The problem

Coding agents often write Python that imports packages the project never declares in `pyproject.toml` or `requirements.txt`. Sometimes the import works on the author's machine because the package happens to be installed. The mistake shows up later in CI or production, and reviewers have to catch it by reading every import by hand.

Existing tools have two gaps here. Many guess which distribution provides an import by matching names, so aliases like `yaml` -> `PyYAML` or `PIL` -> `pillow` come out wrong. They also tend not to treat `try/except ImportError` fallbacks differently from hard imports.

ghostimports is a CLI with no third-party dependencies. It reads the repo's source, its dependency files, and the target interpreter's installed metadata. In one pass it reports undeclared, unused and not-installed packages, and it exits non-zero so it can run as a pre-merge gate.

## How it works

The code is a pipeline of pure modules, so each step can be tested alone.

```mermaid
flowchart LR
  A[repo dir] --> B[scanner: ast walk]
  B --> C[classify: drop stdlib and first-party]
  A --> D[declared: pyproject and requirements]
  E[target python] --> F[envmap: packages_distributions]
  G[alias table] --> F
  C --> H[analyze]
  D --> H
  F --> H
  I[tool.ghostimports config] --> H
  H --> J{render}
  J --> K[text]
  J --> L[JSON]
  J --> M[SARIF]
  H --> N[exit code]
```

Data flow:

1. `scanner.py` walks the target directory, skipping `.venv`, build and dot directories, and parses each `.py` file with `ast`. It yields `ImportRecord(module_top, file, line, kind)`. `kind` is `hard`, `guarded`, `type_checking` or `test`. Relative imports are dropped.
2. `classify.py` removes standard-library modules (`sys.stdlib_module_names`) and first-party modules. First-party modules are the top-level packages and modules found in the repo root and in `src/`.
3. `declared.py` parses `pyproject.toml` with `tomllib` (`[project].dependencies`, optional dependencies, `[dependency-groups]`) and the `requirements*.txt` files. Each entry is reduced to a PEP 503 normalized name with a group label (`main`, `optional:<x>`, `dev`).
4. `envmap.py` builds an import-to-distributions map. It runs a short snippet in the target interpreter through `subprocess`. The snippet prints `packages_distributions()` and the installed distribution names as JSON. The interpreter is `--python`, else `<repo>/.venv/bin/python`, else `sys.executable`. If an import is not in the environment, the alias table is tried, then the normalized import name itself.
5. `analyze.py` joins these into a `Report` with the buckets `undeclared`, `unused`, `not_installed`, `optional` and `ignored`, and applies the `[tool.ghostimports]` config (ignore lists, extra mappings).
6. `render.py` writes the report as text, JSON or SARIF 2.1.0. `cli.py` (argparse) provides the `imports` and `check` subcommands.

Exit codes: 0 clean, 1 findings, 2 usage error. `--exit-zero` forces 0 in place of 1. A write failure for `--output` still exits 2.

Trade-offs:

- Installed packages are resolved from the target interpreter's metadata, not from names. This is accurate, but it means the tool runs a subprocess. The default `<repo>/.venv` interpreter is executed, so on a checkout you do not trust (a pull request from a fork, say) it runs whatever binary that branch committed. In CI, pass `--python` with an interpreter you provisioned yourself, or `--no-env`.
- For packages that are not installed, the mapping falls back to a small built-in alias table, then to the import name. Every finding states which source produced its mapping: `env`, `alias` or `name`. An import outside the table whose distribution has a different name needs a `mapping` entry in the config.
- Guarded imports (`try/except ImportError`, `if TYPE_CHECKING`) and imports under `tests/` are kept apart from hard imports. Guarded undeclared imports are reported as `optional`, at note level, and do not count as hard failures.
- Requirements files are read only from the repository root. `-r`/`-c` includes and `-e` lines are skipped.
- If the chosen interpreter cannot be run, ghostimports prints a warning to stderr and falls back to the alias table instead of failing.

## What's different

| | ghostimports | deptry | pipreqs | ruff / flake8 | pip check / pip-audit |
| --- | --- | --- | --- | --- | --- |
| Reports undeclared imports | Yes | Yes | No (generates a requirements file instead) | No | No |
| Reports declared-but-unused deps | Yes | Yes | No | No | No |
| Separate not-installed bucket | Yes | No | No | No | No |
| Import-to-distribution mapping | The target interpreter's `packages_distributions()`, then an alias table, then the import name | Mostly names and its own lookups | PyPI lookups for names | None | None |
| Treats guarded imports separately | Yes (`optional` bucket) | Not claimed here | Not claimed here | No | No |
| Compares source against declared deps | Yes | Yes | No | No | No |
| SARIF output | Yes | No | No | Not claimed here | Not claimed here |
| Needs network | No | Not claimed here | Yes (PyPI lookups) | No | `pip-audit`: not claimed here |
| Looks at source imports | Yes | Yes | Yes | Within one file only | No |

ruff and flake8 catch unused imports inside a file, but they do not know which distribution provides a module or what the project declares. `pip check` and `pip-audit` check installed-package consistency and vulnerabilities, not source imports.

## Quickstart

Requirements: Python 3.11 or newer (`tomllib` is in the standard library from 3.11) and [uv](https://docs.astral.sh/uv/). The steps are the same on macOS and Linux.

1. Install uv by following its documentation. On macOS, `brew install uv` also works.
2. From a checkout of this repository, install the project:

```
uv sync
```

Usage:

```
ghostimports imports DIR
ghostimports check DIR [--python PATH | --no-env] [--exit-zero]
                        [--format text|json|sarif] [--output FILE]
                        [--ignore MODULE ...]
```

List the third-party imports of the sample project:

```
$ uv run ghostimports imports samples/agentpr
PIL  src/agentpr/loader.py:5  (1 use)
pytest  tests/test_loader.py:1  (1 use)
requests  src/agentpr/fast.py:6  (2 uses)
ujson  src/agentpr/fast.py:2  (1 use)
yaml  src/agentpr/loader.py:4  (1 use)
```

Check the sample against its declared dependencies and the environment:

```
$ uv run ghostimports check samples/agentpr --exit-zero
undeclared: PIL (pillow, via alias)  src/agentpr/loader.py:5
undeclared: yaml (PyYAML, via alias)  src/agentpr/loader.py:4
not installed: PIL (pillow, via alias)  src/agentpr/loader.py:5
not installed: requests (requests, via name)  src/agentpr/fast.py:6
not installed: yaml (PyYAML, via alias)  src/agentpr/loader.py:4
unused: click
optional: ujson (guarded)  src/agentpr/fast.py:2
ignored: 1
```

The sample's `ujson` import is guarded, so it lands in `optional` rather than `undeclared`. The `ignored: 1` line counts what the project's `[tool.ghostimports]` config suppressed.

Write SARIF 2.1.0 for CI (first result shown, rest of the output omitted):

```
$ uv run ghostimports check samples/agentpr --format sarif --exit-zero
{
  "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
  "runs": [
    {
      "results": [
        {
          "level": "error",
          "locations": [
            {
              "physicalLocation": {
                "artifactLocation": {
                  "uri": "src/agentpr/loader.py",
                  "uriBaseId": "%SRCROOT%"
                },
                "region": {
                  "startLine": 5
                }
              }
            }
          ],
          "message": {
            "text": "PIL (pillow) is imported but not declared"
          },
          "ruleId": "GI001"
        },
        ...
```

SARIF rules:

| Rule | Name | Level | Meaning |
| --- | --- | --- | --- |
| GI001 | undeclared | error | Import is not declared as a dependency |
| GI002 | unused | error | Declared dependency is never imported |
| GI003 | not-installed | error | Import is not installed in the target environment |
| GI004 | optional | note | Guarded or type-checking import of an undeclared package |

Configuration lives in the `[tool.ghostimports]` table of the checked repo's `pyproject.toml`:

```toml
[tool.ghostimports]
ignore_modules = ["PIL"]            # drop these imports from every bucket
ignore_unused = ["gunicorn"]        # declared deps that are used but never imported
mapping = { mymod = "my-dist" }     # extra import -> distribution entries, checked before the env
exclude = ["scripts/**"]            # glob paths the scanner skips
```

`--ignore MODULE` (repeatable) adds to `ignore_modules`. `--no-env` skips the interpreter and uses only the alias table. `--output FILE` writes the report to a file instead of stdout.

### Not yet implemented

None. All planned features are implemented.

## Project structure and tests

```
src/ghostimports/
  scanner.py    ast walk, ImportRecord, hard/guarded/type_checking/test kinds
  classify.py   drop stdlib and first-party modules
  declared.py   pyproject.toml and requirements*.txt parsing
  envmap.py     target interpreter metadata via subprocess
  aliases.py    built-in alias table
  config.py     [tool.ghostimports] loading
  analyze.py    join into a Report
  render.py     text, JSON, SARIF
  cli.py        argparse entry point
samples/agentpr/   sample project used in the examples above
tests/             pytest suite
```

Run the tests:

```
uv run pytest -q
```

## About

This project was planned and built by an autonomous multi-agent pipeline (AutonomousLab) under the owner's account.
