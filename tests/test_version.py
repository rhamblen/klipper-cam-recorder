"""The footer version must tell the truth, so keep it in step with CHANGELOG.md.

- "X.Y.Z-dev": unreleased work, so CHANGELOG must have an [Unreleased] section.
- "X.Y.Z":     a release, so it must be the newest released CHANGELOG section.
"""

import re
from pathlib import Path

from app import __version__

CHANGELOG = (Path(__file__).parent.parent / "CHANGELOG.md").read_text(encoding="utf-8")


def test_version_is_semver():
    assert re.fullmatch(r"\d+\.\d+\.\d+(-dev)?", __version__), __version__


def test_version_matches_changelog():
    released = re.findall(r"^## \[(\d+\.\d+\.\d+)\]", CHANGELOG, flags=re.M)
    if __version__.endswith("-dev"):
        assert re.search(r"^## \[Unreleased\]", CHANGELOG, flags=re.M)
        base = __version__.removesuffix("-dev")
        assert base not in released, f"{base} is already released; bump the -dev version"
    else:
        assert released and released[0] == __version__, (
            f"app {__version__} != newest CHANGELOG release {released[:1]}"
        )
