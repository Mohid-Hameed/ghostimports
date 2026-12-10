"""Built-in table of imports whose distribution name differs from the module name."""

from __future__ import annotations

# Keys are import names; "google.protobuf" is dotted because the top-level "google"
# package is a namespace shared by many unrelated distributions.
ALIASES: dict[str, str] = {
    "yaml": "PyYAML",
    "PIL": "pillow",
    "cv2": "opencv-python",
    "sklearn": "scikit-learn",
    "bs4": "beautifulsoup4",
    "dateutil": "python-dateutil",
    "attr": "attrs",
    "jwt": "PyJWT",
    "dotenv": "python-dotenv",
    "google.protobuf": "protobuf",
}


def resolve_by_alias(module: str) -> tuple[str, str]:
    """Return (distribution, source) for an import name, which may be dotted.

    source is "alias" when the table knows the module or one of its parent packages
    and "name" when the top-level module name itself is used as the distribution name.
    """
    parts = module.split(".")
    for length in range(len(parts), 0, -1):
        prefix = ".".join(parts[:length])
        if prefix in ALIASES:
            return ALIASES[prefix], "alias"
    return parts[0], "name"
