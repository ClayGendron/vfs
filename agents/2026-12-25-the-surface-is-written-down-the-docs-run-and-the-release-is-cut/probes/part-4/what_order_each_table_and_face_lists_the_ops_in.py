"""Print the order in which each table keyed by ops, and each class that defines them, lists the ops today."""

from __future__ import annotations

import importlib
import inspect
import pkgutil
from typing import get_args

import vfs
from vfs.ops import ALL_OPS, FRONT_METHODS, Op

SURFACE = (
    "stat ls read write mkdir delete move copy chmod glob grep search traverse mkedge rmedge versions accept_body "
    "restore destroy grant revoke grants set_posture add_member remove_member tree edit exec"
).split()


def modules():
    for info in pkgutil.walk_packages(vfs.__path__, "vfs."):
        if info.name.endswith("__main__"):
            continue
        try:
            yield importlib.import_module(info.name)
        except ImportError as exc:
            print(f"- not imported: {info.name}: {exc}")


print("# What order each table and each class lists the ops in\n")
print(f"ops: {len(ALL_OPS)}; the plan's order covers them: {sorted(SURFACE) == sorted(ALL_OPS)}\n")
print("Op literal:", *get_args(Op), "\n")

found = list(modules())
print("## Module-level dicts that hold a key for every op\n")
seen: set[int] = set()
for module in found:
    for name, value in vars(module).items():
        if isinstance(value, dict) and not name.startswith("__") and id(value) not in seen and ALL_OPS <= set(value):
            seen.add(id(value))
            keys = [key for key in value if key in ALL_OPS]
            extra = [str(key) for key in value if key not in ALL_OPS]
            same = keys == list(get_args(Op))
            print(f"- {module.__name__}.{name}: {len(keys)} ops, other keys {extra}, in Op's order: {same}")
            if not same:
                print("  ", *keys)

print("\n## Module-level dicts that hold ops only, and not every op\n")
for module in found:
    for name, value in vars(module).items():
        if isinstance(value, dict) and value and not name.startswith("__") and id(value) not in seen:
            if all(isinstance(key, str) for key in value) and set(value) < ALL_OPS and len(value) > 3:
                seen.add(id(value))
                print(f"- {module.__name__}.{name}: {len(value)} ops")

print("\n## Classes whose own body defines at least 20 ops\n")
classes: dict[type, None] = {}
for module in found:
    for value in vars(module).values():
        if inspect.isclass(value) and value.__module__.startswith("vfs"):
            classes[value] = None
for cls in classes:
    own = [name for name in cls.__dict__ if name in ALL_OPS | FRONT_METHODS]
    if len(own) < 20:
        continue
    public = [name for name in cls.__dict__ if not name.startswith("_")]
    first = next(i for i, name in enumerate(public) if name in ALL_OPS)
    among = [name for name in public[first:] if name not in ALL_OPS | FRONT_METHODS]
    print(
        f"- {cls.__module__}.{cls.__name__}: {len(own)} verbs, already in the plan's order: {own == [*SURFACE, 'cli']}"
    )
    print("   order:", *own)
    print(f"   public members among or after the verbs that are no verb: {among}")
