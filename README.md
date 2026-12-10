# ghostimports

Find Python imports your project never declared, deps it never uses, and imports missing from the environment, all offline.

Coding agents often write code that imports packages the project never declares in `pyproject.toml` or `requirements.txt`, and the import still works locally because the package happens to be installed. The mistake only shows up later in CI or production, and reviewers have to spot it by reading every import by hand.

## Install

```
uv sync
```

## Usage

Usage instructions will be added once the commands are implemented.
