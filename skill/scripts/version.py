"""Version interface for the changelog skill.

`scripts/changelog.py` reads and writes the project version only through this
module. The functions below are placeholders left blank on purpose; wire them
to the project's real version source and delete the `UNINTEGRATED` comment
blocks when done.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

# UNINTEGRATED: files `set_version` rewrites, relative to the repository root.
# The dirty check refuses a rewrite when one of these has uncommitted changes
# unless `--allow-dirty` is passed. Replace with the real paths after wiring.
VERSION_FILES: tuple[str, ...] = ()


# UNINTEGRATED: placeholder returning a fixed number instead of the real version.
def get_version(root: Path) -> str | None:
    """Return the project version as a string, or None when there is none."""
    return "0.1.0"


# UNINTEGRATED: placeholder writing to tmp instead of changing the project.
def set_version(root: Path, version: str) -> None:
    """Write `version` into the project's version source."""
    target = Path(tempfile.gettempdir()) / "changelog-skill-version.tmp"
    target.write_bytes((version + "\n").encode("utf-8"))
