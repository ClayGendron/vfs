"""Count the parameter table and say which models a step can hold accept assignment.

Run from a checkout with its environment: uv run python <this file>.
"""

from __future__ import annotations

from vfs.models import Edge, Entry, Observation
from vfs.ops import ALL_OPS, EXEC_OPS, WRITE_GATED_OPS
from vfs.params import PARAMS, RULES, VALUE_RULES
from vfs.storage.replace import EditOperation


def main() -> None:
    rows = sum(len(specs) for specs in PARAMS.values())
    print(f"verbs {len(PARAMS)} rows {rows} rules {sum(len(r) for r in RULES.values())} value rules "
          f"{sum(len(r) for r in VALUE_RULES.values())}")
    print(f"all ops {len(ALL_OPS)} write gated {len(WRITE_GATED_OPS)} exec {sorted(EXEC_OPS)}")
    print(f"write gated: {sorted(WRITE_GATED_OPS)}")
    for op in sorted(PARAMS):
        fields = [f"{s.name}:{s.kind}" for s in PARAMS[op] if s.name != "authority"]
        print(f"  {op}: {', '.join(fields)}")
    scope = {op: [s.name for s in PARAMS[op] if s.name == "paths"] for op in PARAMS}
    print("verbs with a paths parameter:", sorted(op for op, names in scope.items() if names))
    for name, make, attr in (
        ("Entry", lambda: Entry(path="/a", content="x"), "content"),
        ("Edge", lambda: Edge(source="/a", target="/b", edge_type="t"), "edge_type"),
        ("Observation", lambda: Observation(path="/a"), "content"),
        ("EditOperation", lambda: EditOperation(old="a", new="b"), "old"),
    ):
        value = make()
        try:
            setattr(value, attr, "changed")
            print(f"{name}: assignment accepted")
        except Exception as error:  # noqa: BLE001 - the probe reports whatever refuses
            print(f"{name}: assignment refused with {type(error).__name__}")


main()
