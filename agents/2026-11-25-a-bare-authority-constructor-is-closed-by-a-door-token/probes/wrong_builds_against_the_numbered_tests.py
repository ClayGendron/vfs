"""The spec's numbered tests, written out, run against the intended build and against plausible wrong builds.

Usage, from the repository root: ``uv run --no-project --python 3.13 python
agents/<this work directory>/probes/wrong_builds_against_the_numbered_tests.py src/vfs/authority.py``. The intended
build is decisions 1 to 4 applied by ``door_token_applied.py``; each wrong build is a text edit of it. The output is one line per build naming the tests that fail it; a wrong build that no test
fails is printed as ``passes every test``. The docs-export test and the docs fence are not modelled here.
"""

from __future__ import annotations

import copy
import dataclasses
import inspect
import pickle
import sys

from door_token_applied import applied, load

INTENDED = applied(sys.argv[1])
CHECK = """        if door is not _DOOR:
            msg = f"an Authority is built through a door, never by its constructor: {', '.join(_DOORS)}"
            raise TypeError(msg)
"""
SHAPE_TAIL = """            msg = "the anonymous principal is only ever the sole subject and the actor of Authority.anonymous()"
            raise ValueError(msg)
"""
WRONG = {
    "intended build": [],
    "no KW_ONLY marker (door is a sixth positional parameter)": [("    _: KW_ONLY\n", "")],
    "token checked after the six shape rules": [(CHECK, ""), (SHAPE_TAIL, SHAPE_TAIL + CHECK)],
    "token checked only when provenance is edge": [
        ("if door is not _DOOR:", 'if self.provenance == "edge" and door is not _DOOR:')
    ],
    "token checked as `door is None` (any object passes)": [("if door is not _DOOR:", "if door is None:")],
    "token kept as a hidden field (compare=False, repr=False)": [
        ("    door: InitVar[object] = None\n", "    door: object = field(default=None, compare=False, repr=False)\n"),
        (
            "def __post_init__(self, door: object) -> None:",
            "def __post_init__(self) -> None:\n        door = self.door",
        ),
    ],
    "a private sixth door `_rebuild` passing the token, not in _DOORS": [
        (
            "    @property\n    def is_system",
            "    @classmethod\n    def _rebuild(cls, **kw: object) -> Authority:\n        return cls(**kw, door=_DOOR)  # type: ignore[arg-type]\n\n    @property\n    def is_system",
        ),
    ],
    "the same sixth door, passing the token through a local name": [
        (
            "    @property\n    def is_system",
            "    @classmethod\n    def _rebuild(cls, **kw: object) -> Authority:\n        token = _DOOR\n        return cls(**kw, door=token)  # type: ignore[arg-type]\n\n    @property\n    def is_system",
        ),
    ],
    "message built from a hand-written string, not _DOORS": [
        ("{', '.join(_DOORS)}", "Authority.of, Authority.on_behalf_of, Authority.system, Authority.anonymous"),
    ],
}


def load_variant(text: str):  # noqa: ANN201
    return load(text, f"authority_variant_{abs(hash(text))}"), text


def tests(m, text):  # noqa: ANN001, ANN201, C901
    A, P = m.Authority, m.Principal
    alice = P("alice")

    def raises_type_error_naming_doors(build) -> bool:  # noqa: ANN001
        try:
            build()
        except TypeError as exc:
            return all(d in str(exc) for d in m._DOORS)
        except Exception:  # noqa: BLE001
            return False
        return False

    def t_bare() -> bool:
        calls = [
            lambda: A(subjects=frozenset({alice}), actor=alice, provenance="edge"),
            lambda: A(frozenset({alice}), alice, "constructed"),
            lambda: A(subjects=frozenset({alice}), actor=alice, provenance="edge", door=None),
            lambda: A(subjects=frozenset({alice}), actor=alice, provenance="edge", door=object()),
        ]
        if not all(raises_type_error_naming_doors(c) for c in calls):
            return False
        classmethods = {n for n, v in vars(A).items() if isinstance(v, classmethod) and not n.startswith("_")}
        prefixed = [d.removeprefix("Authority.") for d in m._DOORS if d.startswith("Authority.")]
        return classmethods <= set(prefixed) and all(
            callable(getattr(vars(A).get(n), "__func__", vars(A).get(n))) for n in prefixed
        )

    def t_order() -> bool:
        return raises_type_error_naming_doors(lambda: A(frozenset({alice}), alice, "system"))

    def t_replace() -> bool:
        return raises_type_error_naming_doors(
            lambda: dataclasses.replace(A.of(alice), source_identity="x")
        ) and raises_type_error_naming_doors(lambda: dataclasses.replace(A.of(alice)))

    def t_copy_replace() -> bool:
        return sys.version_info < (3, 13) or raises_type_error_naming_doors(lambda: copy.replace(A.of(alice)))

    def t_round_trip() -> bool:
        bot = P("bot", kind="service", scopes=frozenset({"r"}))
        values = [
            A.of(alice),
            A.on_behalf_of({alice}, actor=alice),
            A.system(),
            A.anonymous(),
            A.on_behalf_of({alice, P("bob")}, actor=bot, source_identity="i|a"),
        ]
        for v in values:
            made = [copy.copy(v), copy.deepcopy(v)] + [
                pickle.loads(pickle.dumps(v, p)) for p in range(pickle.HIGHEST_PROTOCOL + 1)
            ]
            if not all(x == v and hash(x) == hash(v) and type(x) is A for x in made):
                return False
        return True

    def t_not_a_field() -> bool:
        names = ["subjects", "actor", "provenance", "narrowing", "source_identity"]
        return (
            [f.name for f in dataclasses.fields(A)] == names
            and list(A.__slots__) == names
            and "door" not in repr(A.system())
        )

    def t_shape_with_token() -> bool:
        try:
            A(subjects=frozenset({alice}), actor=alice, provenance="system", door=m._DOOR)
        except ValueError as exc:
            return "system provenance" in str(exc)
        return False

    def t_count() -> bool:
        for d in m._DOORS:
            fn = getattr(A, d.removeprefix("Authority.")) if d.startswith("Authority.") else getattr(m, d)
            if inspect.getsource(fn).count("door=_DOOR") != 1:
                return False
        return text.count("door=_DOOR") == len(m._DOORS)

    return {
        "bare": t_bare,
        "order": t_order,
        "replace": t_replace,
        "copy.replace": t_copy_replace,
        "round trip": t_round_trip,
        "not a field": t_not_a_field,
        "shape with token": t_shape_with_token,
        "one token site per door": t_count,
    }


print(f"python {sys.version.split()[0]}")
for label, edits in WRONG.items():
    text = INTENDED
    for old, new in edits:
        assert old in text, (label, old)
        text = text.replace(old, new)
    try:
        module, source = load_variant(text)
    except Exception as exc:  # noqa: BLE001
        print(f"{label:62} import fails: {type(exc).__name__}: {exc}")
        continue
    failed = []
    for name, test in tests(module, source).items():
        try:
            ok = test()
        except Exception:  # noqa: BLE001
            ok = False
        if not ok:
            failed.append(name)
    print(f"{label:62} {'passes every test' if not failed else 'fails: ' + ', '.join(failed)}")
