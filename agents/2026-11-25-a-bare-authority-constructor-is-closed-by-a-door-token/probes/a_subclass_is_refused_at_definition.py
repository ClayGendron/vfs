"""Whether one ``__init_subclass__`` closes the subclass path while every door, copy and pickle still work.

Usage, from the repository root: ``uv run --no-project --python <3.11|3.12|3.13> python
agents/<this work directory>/probes/a_subclass_is_refused_at_definition.py src/vfs/authority.py``. The door token
of decisions 1 to 4 is applied by ``door_token_applied.py``; the probe then adds to ``Authority`` a
``__init_subclass__`` that raises ``TypeError`` naming the doors, loads the result, and prints what a subclass
definition, the four doors and the round trips give.
"""

from __future__ import annotations

import copy
import dataclasses
import pickle
import sys

from door_token_applied import applied, load

text = applied(sys.argv[1])
anchor = "    def __post_init__(self, door: object) -> None:\n"
hook = (
    "    def __init_subclass__(cls, **kwargs: object) -> None:\n"
    "        msg = f\"Authority takes no subclass; an Authority is built through a door: {', '.join(_DOORS)}\"\n"
    "        raise TypeError(msg)\n\n"
)
assert anchor in text
m = load(text.replace(anchor, hook + anchor), "closed_authority")
A, P = m.Authority, m.Principal
print(f"python {sys.version.split()[0]}")
for label, define in (
    ("plain subclass", lambda: type("Sub", (A,), {"__slots__": (), "__post_init__": lambda self, door=None: None})),
    ("dataclass subclass", lambda: dataclasses.dataclass(frozen=True, slots=True)(type("Sub", (A,), {}))),
):
    try:
        define()
        print(f"{label:20} DEFINED")
    except TypeError as exc:
        print(f"{label:20} REFUSED TypeError names_every_door={all(d in str(exc) for d in m._DOORS)}")
alice = P("alice")
values = [A.of(alice), A.on_behalf_of({alice}, actor=alice), A.system(), A.anonymous()]
trips = sum(
    1
    for v in values
    for x in [copy.copy(v), copy.deepcopy(v)]
    + [pickle.loads(pickle.dumps(v, p)) for p in range(pickle.HIGHEST_PROTOCOL + 1)]
    if x == v and type(x) is A
)
print(f"doors build: {len(values)}; equal round trips: {trips} of {len(values) * (pickle.HIGHEST_PROTOCOL + 3)}")
