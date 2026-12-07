"""The oracles referee the engine, so they must not dispatch to it."""

from __future__ import annotations

import importlib
import inspect
import pkgutil

import pytest

import tests.support.oracles as oracles
from tests.support.oracles import derived
from vfs.models import Observation
from vfs.paths import Path
from vfs.results import Rows


def test_oracles_import_nothing_from_the_seam() -> None:
    for info in pkgutil.iter_modules(oracles.__path__, prefix=f"{oracles.__name__}."):
        module = importlib.import_module(info.name)
        source = inspect.getsource(module)
        assert "vfs.native" not in source and "_native" not in source, info.name
        bound = {name for name, value in vars(module).items() if getattr(value, "__module__", None) == "vfs.native"}
        assert not bound, (info.name, bound)


@pytest.mark.parametrize(
    ("rows", "key"),
    [(["/a", "/b"], None), (["/a"], "/a")],
    ids=["a-page-over-its-limit", "a-key-that-does-not-advance"],
)
async def test_a_drain_refuses_a_page_over_its_limit_or_a_key_that_does_not_advance(
    rows: list[str], key: str | None
) -> None:
    """Guards: a page over its limit passed over, or a cursor that repeats a key hanging the drain."""
    calls: list[Path | None] = []

    async def listing(*, after: Path | None = None, limit: int | None = None) -> Rows[Observation]:
        calls.append(after)
        if len(calls) > 3:
            raise RuntimeError("the drain asked again for a key it was already given")
        next_after = None if key is None else Path(key)
        return Rows[Observation](rows=[Observation(path=Path(path)) for path in rows], next_after=next_after)

    with pytest.raises(AssertionError):
        await derived.drain(listing, 1)
