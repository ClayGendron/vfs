"""Prototype call_args(op, arguments) and run end-to-end tests against a live SQLite AsyncVirtualFileSystem."""

from __future__ import annotations

import asyncio
import base64
import binascii
import math
from collections.abc import Mapping
from typing import Any

from pydantic import ValidationError

from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.models import Edge, Entry
from vfs.ops import ALL_OPS, DEVELOPER_OPS, ByteRange, Op, TwoPathOperation
from vfs.params import INT_CEILING, PARAMS, ParamSpec
from vfs.result_errors import ErrorKind, classified
from vfs.results import Outcome, refused
from vfs.results.envelope import validation_message
from vfs.results.execution import run_of
from vfs.results.projection import ROW_FIELDS
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.replace import EditOperation
from vfs.storage.request_keys import request_key_violation
from vfs.vid import ABSENT, is_vid

AGENT_OPS: frozenset[Op] = ALL_OPS - DEVELOPER_OPS
WITHHELD: frozenset[str] = frozenset({"authority", "provenance"})
_MAX_DETAIL_CHARS = 256
_ENTRY_KEYS = frozenset({"path", "content", "data", "executable"})
_PAIR_KEYS = frozenset({"src", "dest"})
_EDGE_KEYS = frozenset({"source", "target", "edge_type", "weight", "distance"})
_EDIT_KEYS = frozenset({"old", "new", "replace_all"})
_B64_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=")

# Fetch projection helper for serve() when 'data' is requested in columns
MEDIA_METADATA_COLUMNS: frozenset[str] = frozenset({"path", "kind", "source", "mime_type", "size_bytes", "version", "vid"})


def fetch_columns(columns: frozenset[str] | None) -> frozenset[str] | None:
    """Widen fetch projection when ``data`` is requested so media blocks have MIME, size, version, and vid."""
    if columns is None or "data" not in columns:
        return columns
    return columns | MEDIA_METADATA_COLUMNS


def _invalid(op: Op, detail: str) -> Outcome:
    bounded = detail if len(detail) <= _MAX_DETAIL_CHARS else f"{detail[: _MAX_DETAIL_CHARS - 1]}…"
    ans = refused(op, classified(ErrorKind.invalid, detail=bounded))
    return run_of(ans) if op == "exec" else ans


def _is_strict_int(v: object) -> bool:
    return type(v) is int


def _is_finite_number(v: object) -> bool:
    if isinstance(v, bool):
        return False
    return isinstance(v, (int, float)) and math.isfinite(v)


def _decode_strict_base64(value: object, label: str) -> bytes:
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a base64 string, got {type(value).__name__}")
    if not value.isascii() or not _B64_CHARS.issuperset(value):
        raise ValueError(f"{label} must be strict standard RFC 4648 base64")
    if len(value) % 4 != 0:
        raise ValueError(f"{label} must have valid base64 padding")
    try:
        return base64.b64decode(value.encode("ascii"), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError(f"{label} is not valid standard base64") from exc


def _convert_entry(idx: int, raw: object) -> Entry:
    if not isinstance(raw, Mapping):
        raise ValueError(f"entries[{idx}] must be an object, got {type(raw).__name__}")
    extra = sorted(set(raw) - _ENTRY_KEYS)
    if extra:
        raise ValueError(f"entries[{idx}] has unknown field(s): {', '.join(extra)}")
    path = raw.get("path")
    if not isinstance(path, str):
        raise ValueError(f"entries[{idx}].path must be a string")
    content = raw.get("content")
    data_raw = raw.get("data")
    if content is not None and data_raw is not None:
        raise ValueError(f"entries[{idx}] takes content or data, not both")
    if content is None and data_raw is None:
        raise ValueError(f"entries[{idx}] requires content or data")
    executable = raw.get("executable")
    if executable is not None and not isinstance(executable, bool):
        raise ValueError(f"entries[{idx}].executable must be a boolean or null")
    try:
        if content is not None:
            if not isinstance(content, str):
                raise ValueError(f"entries[{idx}].content must be a string")
            return Entry(path=path, content=content, executable=executable)
        decoded = _decode_strict_base64(data_raw, f"entries[{idx}].data")
        return Entry(path=path, data=decoded, executable=executable)
    except ValidationError as exc:
        raise ValueError(f"entries[{idx}]: {validation_message(exc)}") from exc


def _convert_pair(param: str, idx: int, raw: object) -> TwoPathOperation:
    if not isinstance(raw, Mapping):
        raise ValueError(f"{param}[{idx}] must be an object, got {type(raw).__name__}")
    extra = sorted(set(raw) - _PAIR_KEYS)
    if extra:
        raise ValueError(f"{param}[{idx}] has unknown field(s): {', '.join(extra)}")
    src = raw.get("src")
    dest = raw.get("dest")
    if not isinstance(src, str) or not isinstance(dest, str):
        raise ValueError(f"{param}[{idx}] requires string src and dest")
    return TwoPathOperation(src=src, dest=dest)


def _convert_edge(idx: int, raw: object) -> Edge:
    if not isinstance(raw, Mapping):
        raise ValueError(f"edges[{idx}] must be an object, got {type(raw).__name__}")
    extra = sorted(set(raw) - _EDGE_KEYS)
    if extra:
        raise ValueError(f"edges[{idx}] has unknown field(s): {', '.join(extra)}")
    source = raw.get("source")
    target = raw.get("target")
    edge_type = raw.get("edge_type")
    if not isinstance(source, str) or not isinstance(target, str) or not isinstance(edge_type, str):
        raise ValueError(f"edges[{idx}] requires string source, target, and edge_type")
    weight = raw.get("weight")
    if weight is not None and not _is_finite_number(weight):
        raise ValueError(f"edges[{idx}].weight must be a finite number or null")
    distance = raw.get("distance")
    if distance is not None and not _is_finite_number(distance):
        raise ValueError(f"edges[{idx}].distance must be a finite number or null")
    try:
        return Edge(
            source=source,
            target=target,
            edge_type=edge_type,
            weight=None if weight is None else float(weight),
            distance=None if distance is None else float(distance),
        )
    except ValidationError as exc:
        raise ValueError(f"edges[{idx}]: {validation_message(exc)}") from exc


def _convert_edit(idx: int, raw: object) -> EditOperation:
    if not isinstance(raw, Mapping):
        raise ValueError(f"edits[{idx}] must be an object, got {type(raw).__name__}")
    extra = sorted(set(raw) - _EDIT_KEYS)
    if extra:
        raise ValueError(f"edits[{idx}] has unknown field(s): {', '.join(extra)}")
    old = raw.get("old")
    new = raw.get("new")
    if not isinstance(old, str) or not isinstance(new, str):
        raise ValueError(f"edits[{idx}] requires string old and new")
    replace_all = raw.get("replace_all", False)
    if not isinstance(replace_all, bool):
        raise ValueError(f"edits[{idx}].replace_all must be a boolean")
    return EditOperation(old=old, new=new, replace_all=replace_all)


def _convert_param(op: Op, spec: ParamSpec, value: object) -> Any:
    if value is None:
        if spec.required:
            raise ValueError(f"{op} {spec.name} is required")
        if spec.nullable:
            return None
        raise ValueError(f"{op} {spec.name} must not be null")

    kind = spec.kind
    if kind == "path":
        if not isinstance(value, str):
            raise ValueError(f"{op} {spec.name} must be a string, got {type(value).__name__}")
        return value
    if kind == "str":
        if not isinstance(value, str):
            raise ValueError(f"{op} {spec.name} must be a string, got {type(value).__name__}")
        if spec.choices is not None and value not in spec.choices:
            raise ValueError(f"{op} {spec.name} must be one of {sorted(spec.choices)}")
        return value
    if kind == "bytes":
        return _decode_strict_base64(value, f"{op} {spec.name}")
    if kind == "int":
        if not _is_strict_int(value):
            raise ValueError(f"{op} {spec.name} must be an integer, got {type(value).__name__}")
        assert isinstance(value, int)
        if spec.minimum is not None and value < spec.minimum:
            raise ValueError(f"{op} {spec.name} must be >= {spec.minimum}")
        if spec.maximum is not None and value > spec.maximum:
            raise ValueError(f"{op} {spec.name} must be <= {spec.maximum}")
        return value
    if kind == "bool":
        if not isinstance(value, bool):
            raise ValueError(f"{op} {spec.name} must be a boolean, got {type(value).__name__}")
        return value
    if kind == "dict":
        if not isinstance(value, dict):
            raise ValueError(f"{op} {spec.name} must be an object, got {type(value).__name__}")
        return dict(value)
    if kind == "vid":
        if not (value == ABSENT or is_vid(value)):
            raise ValueError(f"{op} {spec.name} must be a 20-hex vid or 'absent'")
        return value
    if kind == "vids":
        if not isinstance(value, Mapping):
            raise ValueError(f"{op} {spec.name} must be an object mapping paths to vids")
        out: dict[str, str] = {}
        for k, v in value.items():
            if not isinstance(k, str):
                raise ValueError(f"{op} {spec.name} keys must be strings")
            if not (v == ABSENT or is_vid(v)):
                raise ValueError(f"{op} {spec.name} values must be 20-hex vids or 'absent'")
            out[k] = v
        return out
    if kind in ("str_seq", "path_seq"):
        if not isinstance(value, list):
            raise ValueError(f"{op} {spec.name} must be an array of strings, got {type(value).__name__}")
        for idx, item in enumerate(value):
            if not isinstance(item, str):
                raise ValueError(f"{op} {spec.name}[{idx}] must be a string, got {type(item).__name__}")
        return tuple(value)
    if kind == "str_set":
        if not isinstance(value, list):
            raise ValueError(f"{op} {spec.name} must be an array of strings, got {type(value).__name__}")
        seen: set[str] = set()
        for idx, item in enumerate(value):
            if not isinstance(item, str):
                raise ValueError(f"{op} {spec.name}[{idx}] must be a string, got {type(item).__name__}")
            if item in seen:
                raise ValueError(f"{op} {spec.name} must not contain duplicate item {item!r}")
            if spec.name == "columns" and item not in ROW_FIELDS:
                raise ValueError(f"{op} {spec.name} unknown column {item!r}")
            seen.add(item)
        return frozenset(seen)
    if kind == "str_map":
        if not isinstance(value, Mapping):
            raise ValueError(f"{op} {spec.name} must be an object mapping strings to strings")
        out_map: dict[str, str] = {}
        for k, v in value.items():
            if not isinstance(k, str) or not isinstance(v, str):
                raise ValueError(f"{op} {spec.name} keys and values must be strings")
            out_map[k] = v
        return out_map
    if kind == "range":
        if not isinstance(value, list) or len(value) != 2:
            raise ValueError(f"{op} {spec.name} must be a 2-element array [offset, length]")
        offset, length = value
        min_v = 0 if spec.minimum is None else spec.minimum
        max_v = INT_CEILING if spec.maximum is None else spec.maximum
        if not _is_strict_int(offset) or not _is_strict_int(length):
            raise ValueError(f"{op} {spec.name} elements must be integers")
        if not (min_v <= offset <= max_v and min_v <= length <= max_v):
            raise ValueError(f"{op} {spec.name} elements must be in [{min_v}, {max_v}]")
        return ByteRange(offset, length)
    if kind == "request_key":
        problem = request_key_violation(value)
        if problem is not None:
            raise ValueError(f"{op} {spec.name} {problem}")
        return value
    if kind == "entries":
        if not isinstance(value, list):
            raise ValueError(f"{op} {spec.name} must be an array of entry objects")
        return [_convert_entry(i, item) for i, item in enumerate(value)]
    if kind == "pairs":
        if not isinstance(value, list):
            raise ValueError(f"{op} {spec.name} must be an array of {{src, dest}} objects")
        return [_convert_pair(spec.name, i, item) for i, item in enumerate(value)]
    if kind == "edges":
        if not isinstance(value, list):
            raise ValueError(f"{op} {spec.name} must be an array of edge objects")
        return [_convert_edge(i, item) for i, item in enumerate(value)]
    if kind == "edits":
        if not isinstance(value, list):
            raise ValueError(f"{op} {spec.name} must be an array of edit objects")
        return [_convert_edit(i, item) for i, item in enumerate(value)]
    raise ValueError(f"unsupported param kind {kind!r}")


def call_args(op: Op, arguments: Mapping[str, Any] | None) -> dict[str, Any] | Outcome:
    if op not in AGENT_OPS:
        raise ValueError(f"op {op!r} is not an agent-facing op")
    if arguments is None:
        raw: Mapping[str, Any] = {}
    elif not isinstance(arguments, Mapping):
        return _invalid(op, f"{op} arguments must be an object, got {type(arguments).__name__}")
    else:
        raw = arguments

    specs = {s.name: s for s in PARAMS[op] if s.name not in WITHHELD and s.kind != "authority"}
    unknown = sorted(set(raw) - set(specs))
    if unknown:
        return _invalid(op, f"{op} has unknown or forbidden argument(s): {', '.join(unknown)}")

    result: dict[str, Any] = {}
    for spec in PARAMS[op]:
        if spec.name not in specs:
            continue
        if spec.name not in raw:
            if spec.required:
                return _invalid(op, f"{op} {spec.name} is required")
            continue
        try:
            result[spec.name] = _convert_param(op, spec, raw[spec.name])
        except ValueError as exc:
            return _invalid(op, str(exc))
    return result


async def main() -> None:
    # --- Unit tests for invalid payloads ---
    secret_key = "SUPER_SECRET_TOKEN_XYZ_123"
    invalid_cases: list[tuple[str, Op, Any, str]] = [
        ("bool for int (limit)", "ls", {"path": "/", "limit": True}, "integer"),
        ("float for int (limit)", "ls", {"path": "/", "limit": 1.0}, "integer"),
        ("int below min", "ls", {"path": "/", "limit": 0}, ">= 1"),
        ("int above max", "ls", {"path": "/", "limit": INT_CEILING + 1}, "<="),
        ("bool for range offset", "read", {"path": "/a", "range": [True, 10]}, "integers"),
        ("range wrong length", "read", {"path": "/a", "range": [0]}, "2-element"),
        ("range negative", "read", {"path": "/a", "range": [-1, 5]}, "[0,"),
        ("withheld authority", "read", {"path": "/a", "authority": {"sub": "u"}}, "authority"),
        ("withheld provenance", "mkedge", {"source": "/a", "target": "/b", "edge_type": "r", "provenance": "system"}, "provenance"),
        ("retired observations", "read", {"observations": [{"path": "/a"}]}, "observations"),
        ("extra top-level key", "stat", {"path": "/a", "foo": 1}, "foo"),
        ("missing required param", "mkdir", {}, "required"),
        ("null for non-nullable bool", "mkdir", {"path": "/d", "parents": None}, "must not be null"),
        ("nested Entry owner_id", "write", {"entries": [{"path": "/a", "content": "x", "owner_id": "bob"}]}, "owner_id"),
        ("nested Entry both content and data", "write", {"entries": [{"path": "/a", "content": "x", "data": ""}]}, "not both"),
        ("nested Entry neither content nor data", "write", {"entries": [{"path": "/a"}]}, "requires content or data"),
        ("URL-safe base64 rejected", "write", {"path": "/p.bin", "data": "-_8="}, "RFC 4648"),
        ("unpadded base64 rejected", "write", {"path": "/p.bin", "data": "abc"}, "padding"),
        ("whitespace base64 rejected", "write", {"path": "/p.bin", "data": "+/8=\n"}, "RFC 4648"),
        ("non-ASCII base64 rejected", "write", {"path": "/p.bin", "data": "éééé"}, "RFC 4648"),
        ("non-finite Edge weight", "mkedge", {"edges": [{"source": "/a", "target": "/b", "edge_type": "r", "weight": float("inf")}]}, "finite"),
        ("bool Edge weight", "mkedge", {"edges": [{"source": "/a", "target": "/b", "edge_type": "r", "weight": True}]}, "finite"),
        ("reserved Edge type fs", "mkedge", {"edges": [{"source": "/a", "target": "/b", "edge_type": "fs"}]}, "reserved"),
        ("root Edge source", "mkedge", {"edges": [{"source": "/", "target": "/b", "edge_type": "r"}]}, "root"),
        ("duplicate columns", "read", {"path": "/a", "columns": ["path", "path"]}, "duplicate"),
        ("display-only column rank", "search", {"query": "hi", "columns": ["rank"]}, "unknown column"),
        ("sentinel column default", "read", {"path": "/a", "columns": ["default"]}, "unknown column"),
        ("bad vid", "write", {"path": "/a", "content": "x", "if_vid": "ABCDEF01234567890123"}, "vid"),
        ("bad request_key with space (never echoed)", "write", {"path": "/a", "content": "x", "request_key": f"{secret_key} bad"}, "ASCII"),
        ("exec bad stdin base64 -> Run exit_code=2", "exec", {"path": "/t", "stdin": "-_8="}, "RFC 4648"),
        ("non-dict arguments", "ls", ["not", "a", "dict"], "object"),
    ]
    print("--- Invalid call_args cases ---")
    for name, op, args, expected_substr in invalid_cases:
        out = call_args(op, args)
        assert isinstance(out, Outcome), f"{name}: expected Outcome, got {out!r}"
        assert not out.success
        assert out.errors[0].kind == ErrorKind.invalid
        assert expected_substr in out.errors[0].message, f"{name}: {expected_substr!r} not in {out.errors[0].message!r}"
        assert secret_key not in out.errors[0].message, f"{name}: leaked secret_key!"
        if op == "exec":
            assert out.exit_code == 2, f"{name}: expected exit_code=2, got {out.exit_code}"
        print(f"  PASS {name:44s} -> {out.errors[0].message}")

    # --- Valid call_args + live router dispatch on SQLite ---
    print("\n--- Valid call_args + live router dispatch ---")
    db = DatabaseStorage(url="sqlite+aiosqlite:///:memory:")
    fs = AsyncVirtualFileSystem(storage=db)
    auth = Authority.of(Principal("alice"))
    try:
        # 1. mkdir
        kw = call_args("mkdir", {"path": "/work", "parents": True})
        assert isinstance(kw, dict)
        r = await fs.mkdir(**kw, authority=auth)
        assert r.success

        # 2. write entries (text empty, bytes empty, bytes +/8=, executable=True)
        kw = call_args(
            "write",
            {
                "entries": [
                    {"path": "/work/a.txt", "content": "hello world\n"},
                    {"path": "/work/empty.txt", "content": ""},
                    {"path": "/work/empty.bin", "data": ""},
                    {"path": "/work/b.bin", "data": "+/8="},
                    {"path": "/work/run.sh", "content": "echo hi\n", "executable": True},
                ]
            },
        )
        assert isinstance(kw, dict)
        assert kw["entries"][2].data == b""
        assert kw["entries"][3].data == b"\xfb\xff"
        assert kw["entries"][4].executable is True
        r = await fs.write(**kw, authority=auth)
        assert r.success and len(r.rows) == 5

        # 3. read with range and columns (including data widening check)
        kw = call_args("read", {"path": "/work/b.bin", "columns": ["data"], "range": [0, 1]})
        assert isinstance(kw, dict)
        assert kw["columns"] == frozenset({"data"})
        assert kw["range"] == ByteRange(0, 1)
        widened = fetch_columns(kw["columns"])
        r = await fs.read(path=kw["path"], columns=widened, range=kw["range"], authority=auth)
        assert r.success and r.rows[0].data == b"\xfb" and r.rows[0].mime_type == "application/octet-stream"

        # 4. edit with EditOperation list
        kw = call_args("edit", {"path": "/work/a.txt", "edits": [{"old": "world", "new": "vfs", "replace_all": False}]})
        assert isinstance(kw, dict)
        r = await fs.edit(**kw, authority=auth)
        assert r.success

        # 5. chmod
        kw = call_args("chmod", {"paths": ["/work/run.sh"], "executable": False})
        assert isinstance(kw, dict)
        r = await fs.chmod(**kw, authority=auth)
        assert r.success and r.rows[0].executable is False

        # 6. mkedge (serve stamps provenance), traverse, rmedge
        kw = call_args("mkedge", {"edges": [{"source": "/work/a.txt", "target": "/work/run.sh", "edge_type": "refs", "weight": 2.5, "distance": 0.4}]})
        assert isinstance(kw, dict)
        r = await fs.mkedge(**kw, provenance="user", authority=auth)
        assert r.success
        kw_tr = call_args("traverse", {"method": "outbound", "path": "/work/a.txt", "depth": 1})
        assert isinstance(kw_tr, dict)
        r_tr = await fs.traverse(**kw_tr, authority=auth)
        assert r_tr.success and len(r_tr.edges) == 1
        kw_rm = call_args("rmedge", {"edges": [{"source": "/work/a.txt", "target": "/work/run.sh", "edge_type": "refs"}]})
        assert isinstance(kw_rm, dict)
        r_rm = await fs.rmedge(**kw_rm, authority=auth)
        assert r_rm.success

        # 7. copy & move with pairs
        kw = call_args("copy", {"copies": [{"src": "/work/a.txt", "dest": "/work/a2.txt"}]})
        assert isinstance(kw, dict)
        assert (await fs.copy(**kw, authority=auth)).success
        kw = call_args("move", {"moves": [{"src": "/work/a2.txt", "dest": "/work/a3.txt"}]})
        assert isinstance(kw, dict)
        assert (await fs.move(**kw, authority=auth)).success

        # 8. delete & restore with if_vid
        st = await fs.stat("/work/a3.txt", authority=auth)
        vid = st.rows[0].vid
        kw = call_args("delete", {"path": "/work/a3.txt", "if_vid": vid})
        assert isinstance(kw, dict)
        assert (await fs.delete(**kw, authority=auth)).success
        kw = call_args("restore", {"path": "/work/a3.txt"})
        assert isinstance(kw, dict)
        assert (await fs.restore(**kw, authority=auth)).success

        # 9. grant, grants, revoke
        kw = call_args("grant", {"path": "/work", "principal": "bob", "level": "read"})
        assert isinstance(kw, dict)
        assert (await fs.grant(**kw, authority=auth)).success
        kw = call_args("grants", {"path": "/work"})
        assert isinstance(kw, dict)
        assert (await fs.grants(**kw, authority=auth)).success
        kw = call_args("revoke", {"path": "/work", "principal": "bob"})
        assert isinstance(kw, dict)
        assert (await fs.revoke(**kw, authority=auth)).success

        # 10. exec call_args (returns unsupported on DB storage, exit_code=126)
        kw = call_args("exec", {"path": "/tools/echo", "args": ["hi"], "stdin": "YWJj", "cwd": "/work", "env": {"K": "V"}})
        assert isinstance(kw, dict)
        assert kw["stdin"] == b"abc" and kw["args"] == ("hi",) and kw["env"] == {"K": "V"}
        r_ex = await fs.exec(**kw, authority=auth)
        assert not r_ex.success and r_ex.exit_code == 126

        # 11. ls, tree, glob, grep, search, stat
        for op, args in [
            ("stat", {"path": "/work/a.txt", "columns": ["path", "vid", "executable"]}),
            ("ls", {"path": "/work", "limit": 10}),
            ("tree", {"path": "/work", "max_depth": 2}),
            ("glob", {"pattern": "*.txt", "paths": ["/work"], "kind": "file"}),
            ("grep", {"pattern": "vfs", "paths": ["/work"], "allow_scan": True}),
            ("search", {"query": "vfs", "limit": 5}),
        ]:
            kw = call_args(op, args)  # type: ignore[arg-type]
            assert isinstance(kw, dict), f"{op}: {kw}"
            res = await getattr(fs, op)(**kw, authority=auth)
            assert res.success, f"{op}: {res.errors}"
        print("  PASS: All 22 AGENT_OPS validated through call_args and dispatched against live AsyncVirtualFileSystem!")
    finally:
        await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
