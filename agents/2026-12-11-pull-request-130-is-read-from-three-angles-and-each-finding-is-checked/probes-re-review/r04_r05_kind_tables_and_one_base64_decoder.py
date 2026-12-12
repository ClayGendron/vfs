"""F4 and F5 re-review: every ParamKind has an entry in each of the three kind tables and nothing falls through; one strict base64 decoder serves tool arguments and inbound media.

Run from the pull request worktree: uv run --no-sync python <this file>
"""
import base64
import itertools
import random
from typing import get_args

import vfs.params as params
import vfs.steps as steps
from vfs.mcp import schemas
from vfs.mcp.adapter import DEFAULT_BUDGETS, WireBudgets, from_call_tool_result
from vfs.params import PARAMS, ParamKind, ParamSpec

bad = 0
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"


def say(ok: bool, tag: str, detail: str) -> None:
    global bad
    bad += 0 if ok else 1
    print(f"{tag[:2]} {'HOLDS ' if ok else 'BROKEN'}: {tag[3:]}: {detail}")


def outcome(fn) -> str:
    try:
        return f"returned {fn()!r}"[:140]
    except Exception as exc:
        return f"{type(exc).__name__}: {exc}"[:140]


def tool_argument(data: str) -> tuple[bool, str]:
    """(accepted, error kind or bytes) for `write` called with one base64 `data` argument."""
    got = schemas.call_args("write", {"path": "/a.bin", "data": data})
    if isinstance(got, dict):
        return True, repr(got["data"])
    return False, str(got.errors[0].kind)


def inbound_media(data: str, budgets: WireBudgets = DEFAULT_BUDGETS) -> tuple[bool, str]:
    """(accepted, error kinds or bytes) for a foreign reply carrying one image block."""
    answer = from_call_tool_result({"content": [{"type": "image", "data": data, "mimeType": "image/png"}], "isError": False}, at="/inbox", budgets=budgets)
    rows = [row for row in getattr(answer, "rows", []) if getattr(row, "data", None) is not None]
    if rows and not answer.errors:
        return True, repr(rows[0].data)
    return False, ",".join(str(e.kind) for e in answer.errors) or "no row"


def main() -> None:
    # ---- F4 ----
    kinds = frozenset(get_args(ParamKind))
    used = {spec.kind for specs in PARAMS.values() for spec in specs}
    for name, table in (("vfs.params._VALUE_CHECKERS", params._VALUE_CHECKERS), ("vfs.mcp.schemas._KIND_SCHEMAS", schemas._KIND_SCHEMAS), ("vfs.mcp.schemas._KIND_PARSERS", schemas._KIND_PARSERS)):
        say(frozenset(table) == kinds, f"F4 {name} keys equal get_args(ParamKind)", f"{len(table)} of {len(kinds)}; difference={sorted(frozenset(table) ^ kinds)}")
    say(used <= kinds, "F4 every kind used in PARAMS is a ParamKind member", f"used={len(used)} unused members={sorted(kinds - used)}")
    mystery = ParamSpec(name="mystery", kind="mystery_kind")  # type: ignore[arg-type]
    for label, fn in (
        ("_check_value", lambda: params._check_value("read", mystery, [{"source": "/a", "target": "/b", "edge_type": "x"}])),
        ("_kind_schema", lambda: schemas._kind_schema(mystery)),
        ("_parse_param", lambda: schemas._parse_param("read", mystery, [{"source": "/a", "target": "/b", "edge_type": "x"}])),
    ):
        got = outcome(fn)
        say(got.startswith("ValueError") and "mystery_kind" in got, f"F4 {label} on a kind outside the tables raises and reads no edges", got)
    # The one ladder that remains, in the step builder, must end in assert_never by the fix record.
    got = outcome(lambda: steps._convert_field(mystery, "mystery", ["raw", "value"]))
    say(not got.startswith("returned"), "F4 steps._convert_field on a kind outside its ladder raises", got)
    authority = ParamSpec(name="authority", kind="authority")
    for label, fn in (("_kind_schema", lambda: schemas._kind_schema(authority)), ("_parse_param", lambda: schemas._parse_param("read", authority, [{"source": "/a", "target": "/b", "edge_type": "x"}]))):
        got = outcome(fn)
        say("edges" not in got and "source" not in got and not got.startswith("returned ([") and not got.startswith("returned {'type': 'array'"), f"F4 {label} on kind 'authority' (the case the validations executed) is not given the edges entry", got)
    for label, table in (("_VALUE_CHECKERS", params._VALUE_CHECKERS), ("_KIND_SCHEMAS", schemas._KIND_SCHEMAS)):
        short = {k: v for k, v in table.items() if k != "edges"}
        got = outcome(lambda short=short, label=label: params._require_all_param_kinds(label, short))
        say(got.startswith("ValueError") and "edges" in got, f"F4 the import-time check refuses {label} with one kind missing", got)
    wire_ok = all(isinstance(schemas.input_schema(op), dict) for op in schemas.AGENT_OPS)
    say(wire_ok, "F4 input_schema builds for every served verb", f"{len(schemas.AGENT_OPS)} verbs")
    for args, label in (({"path": "/a", "authority": "system"}, "authority"), ({"edges": [{"source": "/a", "target": "/b", "edge_type": "x"}], "provenance": "system"}, "provenance")):
        op = "read" if label == "authority" else "mkedge"
        got = schemas.call_args(op, args)
        say(not isinstance(got, dict), f"F4 the wire refuses a supplied '{label}' on {op}", str(got.errors[0].message if not isinstance(got, dict) else got)[:110])

    # ---- F5 ----
    for data, canonical in (("QR==", False), ("QQ==", True), ("QUI=", True), ("QUJ=", False), ("QUJD", True), ("", True), ("QQ", False), ("QQ=", False), ("QQ==\n", False), (" QQ==", False), ("Q Q=", False), ("QQ==QQ==", False), ("====", False), ("-_-_", False), ("ab-_", False), ("QQ＝=", False), ("١QQ=", False)):
        arg_ok, arg_detail = tool_argument(data)
        media_ok, media_detail = inbound_media(data)
        same = arg_ok == media_ok == canonical
        say(same, f"F5 {data!r} ({'canonical' if canonical else 'not canonical standard base64'}) is treated alike on both paths", f"tool argument: {'accepted' if arg_ok else 'refused ' + arg_detail}; inbound media: {'accepted' if media_ok else 'refused ' + media_detail}")
    arg_kind = tool_argument("QR==")[1]
    entries = schemas.call_args("write", {"entries": [{"path": "/a.bin", "data": "QR=="}]})
    say(not isinstance(entries, dict) and str(entries.errors[0].kind) == arg_kind == "vfs.invalid", "F5 'QR==' inside write entries is refused with the same kind", f"single={arg_kind} entries={'accepted' if isinstance(entries, dict) else entries.errors[0].kind}")

    # Differential against the stdlib over every 2-symbol and a sample of 3-symbol final groups.
    wrong = 0
    total = 0
    groups = [a + b + "==" for a, b in itertools.product(ALPHABET, repeat=2)]
    rng = random.Random(130)
    groups += ["".join(rng.choice(ALPHABET) for _ in range(3)) + "=" for _ in range(6000)]
    for tail in groups:
        encoded = "QUJD" + tail
        canonical = base64.b64encode(base64.b64decode(encoded)).decode() == encoded
        accepted_arg = isinstance(schemas.call_args("write", {"path": "/a.bin", "data": encoded}), dict)
        accepted_media = inbound_media(encoded)[0]
        total += 1
        wrong += 0 if accepted_arg == accepted_media == canonical else 1
    say(wrong == 0, "F5 every padded final group is accepted exactly when the stdlib re-encodes it to itself", f"{total} encodings, {wrong} disagreements")
    rng = random.Random(5)
    round_trips = 0
    for _ in range(2000):
        raw = rng.randbytes(rng.randrange(0, 200))
        encoded = base64.b64encode(raw).decode()
        got = schemas.call_args("write", {"path": "/a.bin", "data": encoded})
        round_trips += 1 if isinstance(got, dict) and got["data"] == raw else 0
    say(round_trips == 2000, "F5 canonical encodings of random bytes decode to the same bytes", f"{round_trips} of 2000")

    # The byte ceiling on inbound media: one block, the per-block bound, the total bound.
    small = WireBudgets(media_block_bytes=8, media_bytes=8)
    at_bound = base64.b64encode(b"x" * 8).decode()
    over_bound = base64.b64encode(b"x" * 9).decode()
    say(inbound_media(at_bound, small)[0], "F5 inbound media at the 8-byte block ceiling is kept", str(inbound_media(at_bound, small)))
    say(not inbound_media(over_bound, small)[0], "F5 inbound media one byte over the block ceiling is not attached", str(inbound_media(over_bound, small)))
    huge = "A" * (((DEFAULT_BUDGETS.media_block_bytes + 2) // 3) * 4 + 4)
    say(not inbound_media(huge)[0], "F5 inbound media over 1 MiB is not attached", str(inbound_media(huge)))
    print(f"F4 F5 SUMMARY: {bad} broken case(s)")


main()
