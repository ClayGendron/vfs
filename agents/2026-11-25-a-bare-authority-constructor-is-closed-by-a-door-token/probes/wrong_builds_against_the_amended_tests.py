"""The amended spec's numbered unit tests, written out, run against the amended build and against wrong builds of it.

Usage, from the repository root: ``uv run --no-project --python <3.11|3.12|3.13> python
agents/<this work directory>/probes/wrong_builds_against_the_amended_tests.py src/vfs/authority.py [out.py]``.
The amended build is decisions 1 to 4 applied by ``door_token_applied.py``, an empty ``_REBUILD_DOORS``, the
``__init_subclass__`` of decision 15 with its docstring, and the class docstring sentences of "What the docs must
say". With a second argument the amended build's source is also written there, for ``ruff`` and ``ty``. Tests 1 to 7,
10 and 13 are modelled, and, apart, the clause the second read offers for test 10; test 10's ``vfs.__all__`` clause reads a stand-in empty ``__all__``, since the copy is loaded
alone. One line per build names the tests that fail it, or prints ``passes every test``.
"""

from __future__ import annotations

import copy
import dataclasses
import inspect
import pickle
import re
import sys
from pathlib import Path

from door_token_applied import applied, load

HOOK_ANCHOR = "    def __post_init__(self, door: object) -> None:\n"
HOOK = (
    "    def __init_subclass__(cls, **kwargs: object) -> None:\n"
    '        """Refuse every subclass with ``TypeError`` naming the doors, so no override of the check builds one."""\n'
    "        msg = f\"Authority takes no subclass; an Authority is built through a door: {', '.join(_DOORS)}\"\n"
    "        raise TypeError(msg)\n\n"
)
TUPLE_ANCHOR = '"Authority.anonymous")\n'
CLASS_DOC_OLD = "    a session that caches a decision. Rights are re-derived from it on\n    every call.\n"
CLASS_DOC_NEW = (
    CLASS_DOC_OLD + "\n    The constructor is not for callers: called without the module's own\n"
    "    token, ``door``, it raises ``TypeError`` naming the doors. The class\n    takes no subclass.\n"
)
PROPERTY_ANCHOR = "    @property\n    def is_system(self) -> bool:\n        return self.actor.is_system\n"


def amended() -> str:
    text = applied(sys.argv[1])
    for old in (HOOK_ANCHOR, TUPLE_ANCHOR, CLASS_DOC_OLD):
        assert old in text, old
    text = text.replace(HOOK_ANCHOR, HOOK + HOOK_ANCHOR)
    text = text.replace(TUPLE_ANCHOR, TUPLE_ANCHOR + "_REBUILD_DOORS: Final[tuple[str, ...]] = ()\n")
    return text.replace(CLASS_DOC_OLD, CLASS_DOC_NEW)


AMENDED = amended()
PUBLIC_MINT = '''

def authority_with_provenance(principal: Principal, provenance: Provenance) -> Authority:
    """A public door that takes a provenance on its own."""
    return Authority(subjects=frozenset({principal}), actor=principal, provenance=provenance, door=_DOOR)
'''
WRONG = {
    "amended build": [],
    "public door with a provenance argument, listed in _DOORS": [
        (TUPLE_ANCHOR, '"Authority.anonymous", "authority_with_provenance")\n'),
        ("_ANONYMOUS_AUTHORITY: Final", PUBLIC_MINT.lstrip("\n") + "\n\n_ANONYMOUS_AUTHORITY: Final"),
    ],
    "private door taking a provenance on its own, in _REBUILD_DOORS": [
        ("_REBUILD_DOORS: Final[tuple[str, ...]] = ()", '_REBUILD_DOORS: Final[tuple[str, ...]] = ("_mint",)'),
        (
            "_ANONYMOUS_AUTHORITY: Final",
            PUBLIC_MINT.lstrip("\n").replace("authority_with_provenance", "_mint") + "\n\n_ANONYMOUS_AUTHORITY: Final",
        ),
    ],
    "hook refuses only subclasses defined outside vfs.authority": [
        (
            "        msg = f\"Authority takes no subclass;",
            "        if cls.__module__ == __name__:\n            return\n        msg = f\"Authority takes no subclass;",
        ),
    ],
    "hook message written by hand, not from _DOORS": [
        (
            "Authority takes no subclass; an Authority is built through a door: {', '.join(_DOORS)}",
            "Authority takes no subclass; an Authority is built through a door: "
            "Authority.of, Authority.on_behalf_of, Authority.system, Authority.anonymous",
        ),
    ],
    "rebuild door reaching the token by a computed name, with a decoy comment": [
        ("_REBUILD_DOORS: Final[tuple[str, ...]] = ()", '_REBUILD_DOORS: Final[tuple[str, ...]] = ("_restore",)'),
        (
            "_ANONYMOUS_AUTHORITY: Final",
            "def _restore(record: dict[str, object]) -> Authority:\n"
            "    # the token is passed as door=_DOOR\n"
            '    return Authority(**record, door=globals()["_DO" + "OR"])  # type: ignore[arg-type]\n\n\n'
            "_ANONYMOUS_AUTHORITY: Final",
        ),
    ],
    "class docstring spells _DOOR": [("token, ``door``, it raises", "token, ``_DOOR``, it raises")],
    "module-level authority built with the token, not through a door": [
        ("_ANONYMOUS_AUTHORITY: Final = Authority.anonymous()", "_ANONYMOUS_AUTHORITY: Final = Authority(subjects=frozenset({Principal(ANONYMOUS_NAME, kind=\"anonymous\")}), actor=Principal(ANONYMOUS_NAME, kind=\"anonymous\"), provenance=\"constructed\", door=_DOOR)"),
    ],
    "hook left out (decision 15 not built)": [(HOOK, "")],
    "hook refuses only a subclass that defines __post_init__": [
        (
            "        msg = f\"Authority takes no subclass;",
            "        if \"__post_init__\" not in vars(cls):\n            return\n        msg = f\"Authority takes no subclass;",
        ),
    ],
}


def resolve(m, entry: str):  # noqa: ANN001, ANN201
    return getattr(m.Authority, entry.split(".", 1)[1]) if entry.startswith("Authority.") else getattr(m, entry)


def tests(m, text):  # noqa: ANN001, ANN201, C901
    A, P = m.Authority, m.Principal
    alice = P("alice")

    def names_doors(build) -> bool:  # noqa: ANN001
        try:
            build()
        except TypeError as exc:
            return all(d in str(exc) for d in m._DOORS)
        except Exception:  # noqa: BLE001
            return False
        return False

    def t1() -> bool:
        calls = [
            lambda: A(subjects=frozenset({alice}), actor=alice, provenance="edge"),
            lambda: A(frozenset({alice}), alice, "constructed"),
            lambda: A(subjects=frozenset({alice}), actor=alice, provenance="edge", door=None),
            lambda: A(subjects=frozenset({alice}), actor=alice, provenance="edge", door=object()),
        ]
        if not all(names_doors(c) for c in calls):
            return False
        public = {n for n, v in vars(A).items() if isinstance(v, classmethod) and not n.startswith("_")}
        prefixed = [d.removeprefix("Authority.") for d in m._DOORS if d.startswith("Authority.")]
        return public <= set(prefixed) and all(
            isinstance(vars(A).get(n), classmethod) or inspect.isfunction(vars(A).get(n)) for n in prefixed
        )

    def t2() -> bool:
        return names_doors(lambda: A(frozenset({alice}), alice, "system"))

    def t3() -> bool:
        return names_doors(lambda: dataclasses.replace(A.of(alice), source_identity="x")) and names_doors(
            lambda: dataclasses.replace(A.of(alice))
        )

    def t4() -> bool:
        return sys.version_info < (3, 13) or names_doors(lambda: copy.replace(A.of(alice)))

    def t5() -> bool:
        bot = P("bot", kind="service", scopes=frozenset({"r"}))
        values = [
            A.of(alice),
            A.on_behalf_of({alice}, actor=alice),
            A.system(),
            A.anonymous(),
            A.on_behalf_of({alice, P("bob")}, actor=bot, source_identity="i|a"),
        ]
        made = [
            (v, x)
            for v in values
            for x in [copy.copy(v), copy.deepcopy(v)]
            + [pickle.loads(pickle.dumps(v, p)) for p in range(pickle.HIGHEST_PROTOCOL + 1)]
        ]
        return len(made) == 5 * (pickle.HIGHEST_PROTOCOL + 3) and all(
            x == v and hash(x) == hash(v) and type(x) is A for v, x in made
        )

    def t6() -> bool:
        names = ["subjects", "actor", "provenance", "narrowing", "source_identity"]
        return (
            [f.name for f in dataclasses.fields(A)] == names
            and list(A.__slots__) == names
            and "door" not in repr(A.system())
        )

    def t7() -> bool:
        try:
            A(subjects=frozenset({alice}), actor=alice, provenance="system", door=m._DOOR)
        except ValueError as exc:
            return "system provenance" in str(exc)
        return False

    def t10() -> bool:
        exported: list[str] = []
        for entry in m._DOORS + m._REBUILD_DOORS:
            if inspect.getsource(resolve(m, entry)).count("door=_DOOR") != 1:
                return False
        if len(re.findall(r"\b_DOOR\b", text)) != len(m._DOORS) + len(m._REBUILD_DOORS) + 2:
            return False
        return all(
            e.startswith("_") and inspect.isfunction(getattr(m, e, None)) and e not in m._DOORS and e not in exported
            for e in m._REBUILD_DOORS
        )

    def t13() -> bool:
        def plain() -> None:
            type("Sub", (A,), {"__slots__": (), "__post_init__": lambda self, door=None: None})

        def dataclass_sub() -> None:
            dataclasses.dataclass(frozen=True, slots=True)(type("Sub", (A,), {}))

        return names_doors(plain) and names_doors(dataclass_sub)

    def t10_write_in() -> bool:
        return all(
            "provenance" not in inspect.signature(resolve(m, e)).parameters for e in m._DOORS + m._REBUILD_DOORS
        )

    return {
        "1": t1,
        "2": t2,
        "3": t3,
        "4": t4,
        "5": t5,
        "6": t6,
        "7": t7,
        "10": t10,
        "13": t13,
        "10's offered clause (no door has a parameter named provenance)": t10_write_in,
    }


print(f"python {sys.version.split()[0]}")
if len(sys.argv) > 2:
    Path(sys.argv[2]).write_text(AMENDED)
TOKEN_COUNT = len(re.findall(r"\b_DOOR\b", AMENDED))
print(f"amended build: _DOOR occurs {TOKEN_COUNT} times as a word")
for n, (label, edits) in enumerate(WRONG.items()):
    text = AMENDED
    for old, new in edits:
        assert old in text, (label, old)
        text = text.replace(old, new)
    try:
        module = load(text, f"authority_variant_{n}")
    except Exception as exc:  # noqa: BLE001
        print(f"{label:72} import fails: {type(exc).__name__}: {exc}")
        continue
    failed = []
    for name, test in tests(module, text).items():
        try:
            ok = test()
        except Exception:  # noqa: BLE001
            ok = False
        if not ok:
            failed.append(name)
    print(f"{label:72} {'passes every test' if not failed else 'fails tests ' + ', '.join(failed)}")
