"""The gate: which result files may be compared, and which change in a count is a regression."""

from __future__ import annotations

from typing import Any

HARNESS_VERSION = 2
"""Bumped whenever a workload or a count changes meaning; files of two versions are never compared."""

MATCH_KEYS = ("kernel_commit", "scale", "engine", "harness_version")
"""Metadata two result files must share before their counts mean the same thing."""


class RefusedError(Exception):
    """Two result files measured different things, so no count of one can be read against the other."""


# ---------------------------------------------------------------------------
# Comparability
# ---------------------------------------------------------------------------


def check_comparable(baseline: dict[str, Any], current: dict[str, Any]) -> None:
    """Raise :class:`RefusedError` naming each metadata field on which the two files differ."""
    base, cur = baseline["meta"], current["meta"]
    differing = [key for key in MATCH_KEYS if base.get(key) != cur.get(key)]
    if differing:
        detail = ", ".join(f"{key}: {base.get(key)!r} against {cur.get(key)!r}" for key in differing)
        raise RefusedError(f"the files measured different things ({detail})")
