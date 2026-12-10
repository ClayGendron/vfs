"""Dump the current PARAMS, RULES, and VALUE_RULES table as a type-preserving JSON fixture.

Run once against the tree before rewriting ``src/vfs/params.py`` to produce
``tests/fixtures/params/table.json`` (no test ever writes the fixture):

    uv run python <work-dir>/probes/dump_table.py > tests/fixtures/params/table.json
"""

from __future__ import annotations

import json
import sys
from typing import Any

from vfs.params import PARAMS, RULES, VALUE_RULES, ParamSpec


def serialize_spec(spec: ParamSpec) -> dict[str, Any]:
    """Serialize one ``ParamSpec`` preserving all nine fields and the default's exact Python type."""
    default = list(spec.default) if isinstance(spec.default, tuple) else spec.default
    return {
        "name": spec.name,
        "kind": spec.kind,
        "required": spec.required,
        "nullable": spec.nullable,
        "minimum": spec.minimum,
        "maximum": spec.maximum,
        "choices": sorted(spec.choices) if spec.choices is not None else None,
        "default": default,
        "default_type": type(spec.default).__name__,
        "doc": spec.doc,
    }


def snapshot() -> dict[str, Any]:
    """Return the full JSON-serializable snapshot of ``PARAMS``, ``RULES``, and ``VALUE_RULES``."""
    return {
        "params": {op: [serialize_spec(spec) for spec in specs] for op, specs in PARAMS.items()},
        "rules": {op: [repr(rule) for rule in rules] for op, rules in RULES.items()},
        "value_rules": {op: [repr(rule) for rule in rules] for op, rules in VALUE_RULES.items()},
    }


def main() -> None:
    payload = json.dumps(snapshot(), indent=2, sort_keys=False) + "\n"
    sys.stdout.write(payload)


if __name__ == "__main__":
    main()
