"""Give two families one method too many, and print which form of the family test goes red.

Run with PYTHONPATH at a regrouped copy's `src`. The families are changed in this process alone.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from vfs.storage import protocol


async def method(self: object, **kwargs: Any) -> None: ...


def derived(ops: frozenset[str] | set[str]) -> frozenset[str]:
    """The ops derived for a double that has the methods *ops* and nothing else."""
    return protocol.storage_ops(type("Double", (), dict.fromkeys(ops, method))())


def by_its_own_verbs_and_no_fewer() -> list[str]:
    """The families that fail the test: its own verbs derive its ops, and the verbs less any one derive none."""
    return [
        family.__name__
        for family, ops in protocol._FAMILY_OPS
        if derived(ops) != ops or any(derived(ops - {op}) for op in ops)
    ]


def widened(family: type, extra: str) -> type:
    """*family* with one method too many, under its own name."""
    return runtime_checkable(type(family.__name__, (family, Protocol), {extra: method}))


def by_the_other_tests() -> dict[str, bool]:
    """The assertions through `storage_ops` that a storage with everything, and one with part of a family, answer."""
    every = frozenset().union(*(ops for _family, ops in protocol._FAMILY_OPS))
    return {
        "everything derives every op": derived(every) == every,
        "restore alone claims no family": not derived({"restore"}),
        "mkedge alone claims no family": not derived({"mkedge"}),
        "the four of the file write family": derived({"write", "mkdir", "delete", "move"})
        == {"write", "mkdir", "delete", "move"},
    }


print("# Which test shows that a family asks for its own verbs alone, on the regrouped copy\n")
sound = protocol._FAMILY_OPS
print(f"- the {len(sound)} families as drawn: failing {by_its_own_verbs_and_no_fewer()}; others {by_the_other_tests()}")
for name, extra in (("SupportsTrash", "delete"), ("SupportsEdges", "write"), ("SupportsTree", "ls")):
    protocol._FAMILY_OPS = tuple(  # ty: ignore[invalid-assignment]
        (widened(family, extra) if family.__name__ == name else family, ops) for family, ops in sound
    )
    print(
        f"- {name} made to ask for {extra} too: failing {by_its_own_verbs_and_no_fewer()}; others {by_the_other_tests()}"
    )
