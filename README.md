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
                        [--format text|json|sarif] [--output FILE]
                        [--ignore MODULE ...]
```

`check` reports three kinds of findings and exits 1 when there are any (2 on a usage error):

- `undeclared`: a third-party import that no dependency declares.
- `not installed`: an import whose distribution is missing from the target interpreter.
- `unused`: a main dependency that is never imported. Optional and dev groups are not checked.

Imports are mapped to distributions through the interpreter's installed metadata, then the alias table (`yaml` -> `PyYAML`), then the import name. The interpreter is `--python PATH`, else `DIR/.venv/bin/python` (`DIR/.venv/Scripts/python.exe` on Windows) if it exists, else the interpreter running ghostimports. `--no-env` skips the interpreter and uses only the alias table. If the interpreter cannot be run, a warning goes to stderr and the alias table is used.

The default `DIR/.venv` interpreter is executed, so on a checkout you do not trust (a pull request from a fork, say) it runs whatever binary that branch committed. In CI, pass `--python` with an interpreter you provisioned yourself, or `--no-env`.

Requirements files are grouped by name: `requirements.txt` is main, a name containing `dev` is dev, and any other `requirements-X.txt` is `requirements:X`. Only main dependencies can be reported unused.

### Sample

```
$ uv run ghostimports check samples/agentpr --no-env --exit-zero
undeclared: PIL (pillow, via alias)  src/agentpr/loader.py:5
undeclared: yaml (PyYAML, via alias)  src/agentpr/loader.py:4
unused: click
optional: ujson (guarded)  src/agentpr/fast.py:2
ignored: 1
```

`samples/agentpr` declares `requests`, `click` and `gunicorn` but imports `requests`, `yaml` and `PIL`. Its `ignore_unused` setting hides `gunicorn`, which only runs from the command line, and the `ignored: 1` line counts it. Without `--no-env`, imports whose distribution is missing from the checked interpreter also get `not installed:` lines.

### Configuration

Projects can silence known cases in the `[tool.ghostimports]` table of the checked repo's `pyproject.toml`:

```toml
[tool.ghostimports]
ignore_modules = ["PIL"]            # drop these imports from every bucket
ignore_unused = ["gunicorn"]        # declared deps that are used but never imported
mapping = { mymod = "my-dist" }     # extra import -> distribution entries, checked before the env
exclude = ["scripts/**"]            # glob paths the scanner skips
```

Unknown keys produce a warning on stderr. `--ignore MODULE` (repeatable) adds to `ignore_modules`. When anything was suppressed, the text report ends with `ignored: N`: the number of distinct modules dropped by `ignore_modules`, plus the number of dependencies hidden by `ignore_unused`.

`exclude` patterns use shell-style globs (`fnmatch`) matched against the path relative to the checked directory, written with `/` separators. `*` also matches `/`, so `scripts/*` and `scripts/**` both cover everything below `scripts`. Patterns are anchored at the start: `scripts/**` matches only the top-level `scripts` directory, while `*/scripts/**` matches only nested ones, and `*.py` matches every Python file because `*` crosses directories. A directory that matches is not walked at all.

### Output formats

`--format` selects `text` (the default), `json` or `sarif`. `--output FILE` writes the report to FILE instead of stdout; if FILE cannot be written, ghostimports prints the reason to stderr and exits 2, even with `--exit-zero`.

Exit codes are the same for every format: 0 when clean, 1 when there are findings, 2 on a usage error. `--exit-zero` turns 1 into 0.

JSON output has sorted keys, so repeated runs on the same repo are byte-identical. `root` is the absolute path of DIR, `python` is the interpreter that was read (`null` with `--no-env`), and `file` is relative to `root`. `module` is `null` for unused dependencies, which point at `pyproject.toml` or the requirements file they came from, line 1. `summary` counts findings per bucket, including `undeclared_test` for undeclared imports in test files.

```
$ uv run ghostimports check samples/agentpr --no-env --format json --exit-zero
{
  "findings": [
    {
      "bucket": "undeclared",
      "distribution": "pillow",
      "file": "src/agentpr/loader.py",
      "line": 5,
      "module": "PIL",
      "source": "alias"
    },
    ...
  ],
  "python": null,
  "root": "/home/me/ghostimports/samples/agentpr",
  "summary": {
    "not_installed": 0,
    "optional": 1,
    "undeclared": 2,
    "undeclared_test": 0,
    "unused": 1
  },
  "version": 1
}
```

SARIF output is version 2.1.0 with one run whose driver is `ghostimports`. Artifact URIs are percent-encoded paths relative to the repository, with `uriBaseId` set to `%SRCROOT%`.

```
$ uv run ghostimports check samples/agentpr --no-env --format sarif --exit-zero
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

| Rule | Name | Level | Reported for |
| --- | --- | --- | --- |
| GI001 | undeclared | error | an import no dependency declares, in source or test files |
| GI002 | unused | error | a main dependency that is never imported |
| GI003 | not-installed | error | an import missing from the target interpreter |
| GI004 | optional | note | an undeclared import under `try/except ImportError` or `TYPE_CHECKING` |

## Limits

- `-r`/`-c` includes and `-e` lines in requirements files are skipped, so dependencies declared in an included file are not seen unless that file is itself named `requirements*.txt` in the repository root.
- Only `requirements*.txt` files in the repository root are read.
- The alias table has ten entries. Other imports whose name differs from their distribution are resolved through the interpreter's metadata, or need a `mapping` entry.
- `--python` that cannot be run produces a warning and falls back to the alias table rather than failing.

## License

MIT
