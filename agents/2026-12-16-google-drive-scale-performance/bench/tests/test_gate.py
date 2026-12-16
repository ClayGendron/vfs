"""The gate's rules, shape checks and accepted entries, on hand-made result pairs."""

from __future__ import annotations

from typing import Any

import pytest

from ..gate import HARNESS_VERSION, RefusedError, check_comparable


def _meta(**changes: Any) -> dict[str, Any]:
    meta = {
        "kernel_commit": "db76e4b3b",
        "scale": "small",
        "engine": "postgres",
        "harness_version": HARNESS_VERSION,
        "vfs_commit": "29591618",
    }
    meta.update(changes)
    return meta


def _result(meta: dict[str, Any], workloads: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {"meta": meta, "workloads": workloads or []}


@pytest.mark.parametrize("field", ["kernel_commit", "scale", "engine", "harness_version"])
def test_refuses_files_that_measured_different_things(field: str) -> None:
    with pytest.raises(RefusedError, match=field):
        check_comparable(_result(_meta()), _result(_meta(**{field: "other"})))


def test_accepts_files_from_two_heads_of_the_same_corpus() -> None:
    check_comparable(_result(_meta()), _result(_meta(vfs_commit="1bc11eba")))
