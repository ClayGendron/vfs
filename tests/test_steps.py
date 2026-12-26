"""Tests for ``vfs.steps`` and the generated ``vfs.params.PARAMS`` table."""

from __future__ import annotations

import inspect
import json
from collections import UserList
from collections.abc import Callable, Mapping
from dataclasses import MISSING, FrozenInstanceError, dataclass, field, fields
from pathlib import Path as FilePath
from types import MappingProxyType
from typing import Any, Literal, get_args, get_origin, get_type_hints

import pytest

import vfs.params as params_module
import vfs.steps as steps_module
from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.models import Edge, Entry
from vfs.ops import ALL_OPS, KEYED_OPS, WRITE_GATED_OPS, ByteRange, Op, TwoPathOperation
from vfs.params import PARAMS, RULES, VALUE_RULES, ParamSpec
from vfs.paths import Path
from vfs.steps import (
    _ROW_META,
    STEPS,
    ChmodStep,
    EditStep,
    ExecStep,
    Line,
    MkedgeStep,
    MoveStep,
    Mutation,
    Step,
    WriteStep,
    rows_of,
)
from vfs.storage.replace import EditOperation
from vfs.vid import Vid

FIXTURE = FilePath(__file__).resolve().parent / "fixtures" / "params" / "table.json"

_BASE_TYPE_FOR_KIND: dict[str, Any] = {
    "path": Path,
    "str": str,
    "int": int,
    "bool": bool,
    "bytes": bytes,
    "dict": Mapping[str, Any],
    "str_map": Mapping[str, str],
    "vid": Vid | Literal["absent"],
    "vids": Mapping[str, Vid | Literal["absent"]],
    "str_seq": tuple[str, ...],
    "path_seq": tuple[Path, ...],
    "str_set": frozenset[str],
    "range": ByteRange,
    "entries": tuple[Entry, ...],
    "edits": tuple[EditOperation, ...],
    "edges": tuple[Edge, ...],
    "pairs": tuple[TwoPathOperation, ...],
    "version_key": str,
}

_REQUIRED_SAMPLE_FOR_KIND: dict[str, Any] = {
    "path": Path("/x"),
    "str": "x",
    "bool": True,
    "int": 1,
    "bytes": b"x",
}


def _serialize_spec(spec: ParamSpec) -> dict[str, Any]:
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


def _choice_type(hint: Any) -> Any:
    """*hint* without the ``None`` a nullable field adds."""
    return next(arg for arg in get_args(hint) if arg is not type(None)) if type(None) in get_args(hint) else hint


def test_every_op_has_one_step_class() -> None:
    assert tuple(STEPS) == get_args(Op)
    assert set(STEPS) == ALL_OPS
    assert len(STEPS) == len(ALL_OPS)
    for op, step_type in STEPS.items():
        assert issubclass(step_type, Step), op
        assert step_type.verb == op
        expected_name = "".join(part.capitalize() for part in op.split("_")) + "Step"
        assert step_type.__name__ == expected_name
    assert not hasattr(steps_module, "RunStep")


def test_mutation_is_the_write_gated_ops() -> None:
    mutations = {op for op, step_type in STEPS.items() if issubclass(step_type, Mutation)}
    assert mutations == WRITE_GATED_OPS
    assert len(mutations) == len(WRITE_GATED_OPS)
    assert issubclass(ChmodStep, Mutation)
    assert issubclass(ExecStep, Step)
    assert not issubclass(ExecStep, Mutation)


def test_the_table_built_equals_the_frozen_table() -> None:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    expected_params = fixture["params"]
    assert set(PARAMS) == set(expected_params)
    for op, expected_rows in expected_params.items():
        actual_rows = [_serialize_spec(spec) for spec in PARAMS[op]]
        assert actual_rows == expected_rows, op


def test_the_rules_are_unchanged() -> None:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert {op: [repr(r) for r in rules] for op, rules in RULES.items()} == fixture["rules"]
    assert {op: [repr(r) for r in rules] for op, rules in VALUE_RULES.items()} == fixture["value_rules"]


def test_params_py_writes_no_row() -> None:
    source = FilePath(params_module.__file__).read_text(encoding="utf-8")
    assert source.count("ParamSpec(") == 0


def test_the_call_rows_close_each_verb() -> None:
    for op, specs in PARAMS.items():
        assert specs[-1].name == "authority" and specs[-1].kind == "authority", op
        if op in KEYED_OPS:
            assert specs[-2].name == "request_key" and specs[-2].kind == "request_key", op
        else:
            assert all(spec.name != "request_key" for spec in specs), op


def test_no_step_class_has_a_call_row_as_a_field() -> None:
    for op, step_type in STEPS.items():
        for spec in rows_of(step_type):
            assert spec.kind not in ("authority", "request_key"), (op, spec)


def test_non_row_base_fields_do_not_change_built_rows() -> None:
    @dataclass(frozen=True, slots=True, kw_only=True, repr=False)
    class ExtendedBase(Step):
        authority: Authority
        via: Line | None = None
        reach: tuple[Path, ...] = field(init=False, default=())
        subtree: bool = field(init=False, default=False)

    @dataclass(frozen=True, slots=True, kw_only=True, repr=False)
    class SubStep(ExtendedBase):
        verb = "grants"
        path: Path = steps_module.param(  # noqa: RUF009
            "path", required=True, doc="list the grants on this path and its ancestors"
        )

    assert rows_of(SubStep) == rows_of(STEPS["grants"])


def test_each_class_follows_its_verbs_signature() -> None:
    """The table's defaults too: the gate never puts one in, so the wire and a caller in process would differ."""
    for op, step_type in STEPS.items():
        sig = inspect.signature(getattr(AsyncVirtualFileSystem, op))
        method_params = [
            (name, param.default)
            for name, param in sig.parameters.items()
            if name not in ("self", "authority", "request_key")
        ]
        for spec in PARAMS[op]:
            assert spec.default is None or sig.parameters[spec.name].default == spec.default, (op, spec.name)
        step_params: list[tuple[str, object]] = []
        for f in fields(step_type):
            spec = f.metadata.get(_ROW_META)
            if spec is None:
                continue
            row_name = spec.name or f.name
            default = inspect.Parameter.empty if f.default is MISSING else f.default
            step_params.append((row_name, default))
        assert [name for name, _ in step_params] == [name for name, _ in method_params], op
        for (s_name, s_default), (m_name, m_default) in zip(step_params, method_params, strict=True):
            assert s_name == m_name, (op, s_name, m_name)
            assert s_default == m_default and type(s_default) is type(m_default), (
                op,
                s_name,
                s_default,
                type(s_default),
                m_default,
                type(m_default),
            )
    walk = inspect.signature(AsyncVirtualFileSystem.traverse).parameters
    assert (walk["depth"].default, walk["limit"].default) == (1, 128)


def test_each_field_type_follows_its_kind() -> None:
    for op, step_type in STEPS.items():
        hints = get_type_hints(step_type, include_extras=True)
        for f in fields(step_type):
            spec: ParamSpec | None = f.metadata.get(_ROW_META)
            if spec is None:
                continue
            row_name = spec.name or f.name
            if spec.kind == "str_seq" and row_name == "paths":
                base: Any = tuple[Path, ...]
            elif spec.kind == "str" and spec.choices is not None:
                base = _choice_type(hints[f.name])
                literal = base is not str
                assert not literal or get_origin(base) is Literal, (op, f.name, base)
                assert not literal or spec.choices <= set(get_args(base)), (op, f.name, spec.choices, base)
            else:
                base = _BASE_TYPE_FOR_KIND[spec.kind]
            expected = base | None if (spec.nullable and not spec.required) else base
            assert hints[f.name] == expected, (op, f.name, hints[f.name], expected)


def test_a_field_with_choices_is_typed_as_its_verbs_parameter_is() -> None:
    checked: set[str] = set()
    for op, step_type in STEPS.items():
        sig = inspect.signature(getattr(AsyncVirtualFileSystem, op))
        for f in fields(step_type):
            spec: ParamSpec | None = f.metadata.get(_ROW_META)
            if spec is None or spec.choices is None:
                continue
            assert f.type == sig.parameters[spec.name or f.name].annotation, (op, f.name, f.type)
            checked.add(f"{op}.{f.name}")
    assert checked == {
        "mkedge.provenance",
        "glob.case_mode",
        "glob.kind",
        "grep.case_mode",
        "grep.output_mode",
        "traverse.method",
        "grant.level",
        "set_posture.posture",
    }


def test_the_paths_parameter_keeps_its_name_on_the_step() -> None:
    scope_verbs = {"glob", "grep", "search"}
    batch_verbs = {"read", "stat", "versions", "ls", "chmod", "edit", "delete", "restore", "traverse"}
    found_scope: set[str] = set()
    found_batch: set[str] = set()
    for op, step_type in STEPS.items():
        for f in fields(step_type):
            spec: ParamSpec | None = f.metadata.get(_ROW_META)
            if spec is None:
                continue
            assert f.name != "reach", (op, f.name)
            if (spec.name or f.name) == "paths":
                assert f.name == "paths", (op, f.name)
                if spec.kind == "str_seq":
                    found_scope.add(op)
                elif spec.kind == "path_seq":
                    found_batch.add(op)
                else:
                    raise AssertionError(f"unexpected paths kind on {op}: {spec.kind}")
    assert found_scope == scope_verbs
    assert found_batch == batch_verbs


def test_a_step_is_frozen() -> None:
    system = Authority.system()
    for op, step_type in STEPS.items():
        kwargs: dict[str, Any] = {"authority": system}
        first_field: str | None = None
        for f in fields(step_type):
            spec: ParamSpec | None = f.metadata.get(_ROW_META)
            if spec is None:
                continue
            if first_field is None:
                first_field = f.name
            if spec.required:
                kwargs[f.name] = _REQUIRED_SAMPLE_FOR_KIND[spec.kind]
        instance = step_type(**kwargs)
        assert not hasattr(instance, "__dict__"), op
        assert first_field is not None
        try:
            ctor: Any = step_type
            ctor(None)
        except TypeError:
            pass
        else:
            raise AssertionError(f"{op} step accepted a positional argument")
        try:
            setattr(instance, first_field, None)
        except FrozenInstanceError:
            pass
        else:
            raise AssertionError(f"{op} step accepted mutation of {first_field}")


def test_a_steps_repr_holds_no_body() -> None:
    alice = Authority.of(Principal("alice"))
    marker = "SUPER_SECRET_BODY_MARKER_9911"
    w = steps_module.build("write", {"path": "/a.md", "content": marker}, authority=alice)
    assert marker not in repr(w)
    assert repr(w) == "WriteStep(/a.md, 1 path, user)"
    ex = steps_module.build(
        "exec",
        {"path": "/tools/run", "stdin": marker.encode(), "env": {"SECRET": marker}},
        authority=alice,
    )
    assert marker not in repr(ex)
    assert repr(ex) == "ExecStep(/tools/run, 1 path, user)"
    multi = steps_module.build("read", {"paths": ["/a.md", "/b.md"]}, authority=alice)
    assert repr(multi) == "ReadStep(/a.md, 2 paths, user)"


def test_an_exec_step_holds_its_arguments() -> None:
    alice = Authority.of(Principal("alice"))
    payload = b"x"
    step = steps_module.build(
        "exec",
        {
            "path": "/tools/t",
            "args": ["a"],
            "arguments": {"k": 1},
            "stdin": payload,
            "cwd": "/work",
            "env": {"K": "v"},
        },
        authority=alice,
    )
    assert isinstance(step, ExecStep)
    assert step.reach == (Path("/tools/t"),)
    assert step.touches("/work") is False
    assert step.cwd == Path("/work")
    assert step.tool == "t"
    assert step.stdin is payload
    assert isinstance(step.env, MappingProxyType)
    assert isinstance(step.arguments, MappingProxyType)
    assert step.subtree is False
    env_mut: Any = step.env
    with pytest.raises(TypeError):
        env_mut["K"] = "mutated"
    empty = steps_module.build("exec", {"path": "/tools/t", "stdin": b""}, authority=alice)
    none_in = steps_module.build("exec", {"path": "/tools/t", "stdin": None}, authority=alice)
    assert isinstance(empty, ExecStep) and isinstance(none_in, ExecStep)
    assert empty.stdin == b"" and none_in.stdin is None and empty != none_in


def test_a_built_step_is_frozen() -> None:
    alice = Authority.of(Principal("alice"))
    step = steps_module.build(
        "edit",
        {"paths": ["/a.md"], "old": "a", "new": "b", "if_vids": {"/a.md": "v1"}},
        authority=alice,
        via=Line(text="sed ...", cwd="/"),
    )
    assert isinstance(step, EditStep)
    for attr in ("paths", "subtree", "authority", "via"):
        with pytest.raises(FrozenInstanceError):
            setattr(step, attr, None)
    assert isinstance(step.if_vids, MappingProxyType)
    vids_mut: Any = step.if_vids
    with pytest.raises(TypeError):
        vids_mut["/a.md"] = "v2"
    ex = steps_module.build("exec", {"path": "/tools/t", "arguments": {"a": 1}}, authority=alice)
    assert isinstance(ex, ExecStep) and isinstance(ex.arguments, MappingProxyType)
    args_mut: Any = ex.arguments
    with pytest.raises(TypeError):
        args_mut["a"] = 2


def test_paths_and_subtree_of_each_verb() -> None:
    alice = Authority.of(Principal("alice"))
    cases: list[tuple[Op, dict[str, object], tuple[Path, ...], bool]] = [
        ("read", {"path": "/a.md", "range": (0, 5)}, (Path("/a.md"),), False),
        ("read", {"paths": ["/a.md", "/b.md"], "columns": ["content"]}, (Path("/a.md"), Path("/b.md")), False),
        ("stat", {"path": "/a.md"}, (Path("/a.md"),), False),
        ("stat", {"paths": ["/a.md", "/b.md"]}, (Path("/a.md"), Path("/b.md")), False),
        ("ls", {"path": "/dir", "after": "/dir/a.md"}, (Path("/dir"),), True),
        ("ls", {"paths": ["/d1", "/d2"]}, (Path("/d1"), Path("/d2")), True),
        ("tree", {"path": "/dir"}, (Path("/dir"),), True),
        ("write", {"path": "/a.md", "content": "hi"}, (Path("/a.md"),), False),
        (
            "write",
            {"entries": [Entry(path=Path("/a.md"), content="1"), Entry(path=Path("/b.md"), content="2")]},
            (Path("/a.md"), Path("/b.md")),
            False,
        ),
        ("edit", {"path": "/a.md", "old": "a", "new": "b"}, (Path("/a.md"),), False),
        ("edit", {"paths": ["/a.md", "/b.md"], "old": "a", "new": "b"}, (Path("/a.md"), Path("/b.md")), False),
        ("delete", {"path": "/dir", "cascade": True}, (Path("/dir"),), True),
        ("delete", {"path": "/dir", "cascade": False}, (Path("/dir"),), False),
        ("delete", {"paths": ["/a", "/b"], "cascade": True}, (Path("/a"), Path("/b")), True),
        ("restore", {"path": "/trash/a.md"}, (Path("/trash/a.md"), Path("/a.md")), True),
        (
            "restore",
            {"path": "/trash/a.md", "to": "/b.md"},
            (Path("/trash/a.md"), Path("/b.md"), Path("/a.md")),
            True,
        ),
        ("restore", {"paths": ["/a.md", "/b.md"]}, (Path("/a.md"), Path("/b.md")), True),
        ("destroy", {"path": "/trash"}, (Path("/trash"),), True),
        ("destroy", {"path": "/trash/a.md"}, (Path("/trash/a.md"), Path("/a.md")), True),
        ("accept_body", {"path": "/a.md"}, (Path("/a.md"),), False),
        ("versions", {"path": "/a.md"}, (Path("/a.md"),), False),
        ("versions", {"paths": ["/a.md", "/b.md"]}, (Path("/a.md"), Path("/b.md")), False),
        ("mkdir", {"path": "/dir"}, (Path("/dir"),), False),
        ("mkedge", {"source": "/a", "target": "/b", "edge_type": "ref"}, (Path("/a"), Path("/b")), False),
        (
            "mkedge",
            {"edges": [Edge(source=Path("/a"), target=Path("/b"), edge_type="ref")]},
            (Path("/a"), Path("/b")),
            False,
        ),
        ("rmedge", {"source": "/a", "target": "/b", "edge_type": "ref"}, (Path("/a"), Path("/b")), False),
        (
            "rmedge",
            {"edges": [Edge(source=Path("/a"), target=Path("/b"), edge_type="ref")]},
            (Path("/a"), Path("/b")),
            False,
        ),
        ("move", {"src": "/a", "dest": "/b"}, (Path("/a"), Path("/b")), True),
        ("move", {"moves": [TwoPathOperation(src="/a", dest="/b")]}, (Path("/a"), Path("/b")), True),
        ("copy", {"src": "/a", "dest": "/b"}, (Path("/a"), Path("/b")), True),
        ("copy", {"copies": [TwoPathOperation(src="/a", dest="/b")]}, (Path("/a"), Path("/b")), True),
        ("chmod", {"path": "/a.sh", "executable": True}, (Path("/a.sh"),), False),
        ("chmod", {"paths": ["/a.sh", "/b.sh"], "executable": False}, (Path("/a.sh"), Path("/b.sh")), False),
        ("glob", {"pattern": "*.md", "paths": None}, (Path("/"),), True),
        ("glob", {"pattern": "*.md", "paths": ["/d1", "/d2"]}, (Path("/d1"), Path("/d2")), True),
        ("grep", {"pattern": "x", "paths": None}, (Path("/"),), True),
        ("grep", {"pattern": "x", "paths": ["/d1"]}, (Path("/d1"),), True),
        ("search", {"query": "q", "paths": None}, (Path("/"),), True),
        ("search", {"query": "q", "paths": ["/d1"]}, (Path("/d1"),), True),
        ("traverse", {"method": "outbound", "path": "/a"}, (Path("/a"), Path("/")), True),
        ("traverse", {"method": "meet", "paths": ["/a", "/b"]}, (Path("/a"), Path("/b"), Path("/")), True),
        ("exec", {"path": "/tools/t"}, (Path("/tools/t"),), False),
        ("grant", {"path": "/p", "principal": "u", "level": "read"}, (Path("/p"),), True),
        ("revoke", {"path": "/p", "principal": "u"}, (Path("/p"),), True),
        ("grants", {"path": "/p"}, (Path("/p"),), False),
        ("set_posture", {"path": "/p", "posture": "read"}, (Path("/p"),), True),
        ("add_member", {"group": "group:g", "member": "u", "path": "/"}, (Path("/"),), False),
        ("remove_member", {"group": "group:g", "member": "u", "path": "/"}, (Path("/"),), False),
    ]
    covered_ops: set[Op] = set()
    for op, call, expected_paths, expected_subtree in cases:
        step = steps_module.build(op, call, authority=alice)
        assert step.reach == expected_paths, (op, step.reach, expected_paths)
        assert step.subtree is expected_subtree, (op, step.subtree, expected_subtree)
        covered_ops.add(op)
    assert covered_ops == ALL_OPS
    ls_step = steps_module.build("ls", {"path": "/dir", "after": "/dir/a.md"}, authority=alice)
    assert ls_step.reach == (Path("/dir"),)


def _deepest_of(*mounts: str) -> Callable[[Path], Path]:
    """A mount route over *mounts* beside the root: the deepest mount at or above a path."""

    def mount_of(path: Path) -> Path:
        held = [mount for mount in mounts if path == mount or path.startswith(f"{mount}/")]
        return Path(max(held, key=len)) if held else Path("/")

    return mount_of


def _listing_call(op: Op, root: str) -> dict[str, object]:
    """The arguments of the listing verb *op* scoped to *root*."""
    if op in ("ls", "tree"):
        return {"path": root}
    return {"query" if op == "search" else "pattern": "x", "paths": [root]}


@pytest.mark.parametrize("op", ["read", "stat", "ls", "restore", "destroy"])
def test_a_trash_address_on_a_second_mount_shows_the_original_path(op: Op) -> None:
    alice = Authority.of(Principal("alice"))
    call = {"path": "/trash/work/contracts/old.md"}
    step = steps_module.build(op, call, authority=alice, mount_of=_deepest_of("/work"))
    assert step.reach == (Path("/trash/work/contracts/old.md"), Path("/work/contracts/old.md"))
    assert step.touches("/work/contracts") is True


def test_a_batch_of_trash_addresses_shows_each_mounts_original_path() -> None:
    alice = Authority.of(Principal("alice"))
    call = {"paths": ["/trash/a.md", "/trash/work/b.md", "/work/c.md"]}
    step = steps_module.build("read", call, authority=alice, mount_of=_deepest_of("/work"))
    assert step.reach == (
        Path("/trash/a.md"),
        Path("/trash/work/b.md"),
        Path("/work/c.md"),
        Path("/a.md"),
        Path("/work/b.md"),
    )


def test_a_trash_address_is_read_in_the_deepest_mount_that_holds_it() -> None:
    alice = Authority.of(Principal("alice"))
    mount_of = _deepest_of("/work", "/work/deep")
    nested = steps_module.build("read", {"path": "/trash/work/deep/a.md"}, authority=alice, mount_of=mount_of)
    assert nested.reach == (Path("/trash/work/deep/a.md"), Path("/work/deep/a.md"))
    head = steps_module.build("ls", {"path": "/trash/work/deep"}, authority=alice, mount_of=mount_of)
    assert head.reach == (Path("/trash/work/deep"), Path("/work/deep"))


@pytest.mark.parametrize(("mount", "prefix"), [("/", ""), ("/work", "/work")])
@pytest.mark.parametrize("op", ["ls", "tree", "glob", "grep", "search"])
def test_the_bare_trash_root_of_a_mount_shows_the_mounts_root(op: Op, mount: str, prefix: str) -> None:
    alice = Authority.of(Principal("alice"))
    trash = f"/trash{prefix}"
    step = steps_module.build(op, _listing_call(op, trash), authority=alice, mount_of=_deepest_of("/work"))
    assert step.reach == (Path(trash), Path(mount))
    assert step.touches(f"{prefix}/contracts") is True


def test_traverse_reaches_subtree_for_fs_outbound_and_mount_root_otherwise() -> None:
    alice = Authority.of(Principal("alice"))
    mount_of = _deepest_of("/work")
    fs_walk = steps_module.build(
        "traverse", {"method": "outbound", "path": "/public", "edge_types": ("fs",)}, authority=alice, mount_of=mount_of
    )
    assert fs_walk.subtree is True and fs_walk.reach == (Path("/public"),)
    assert fs_walk.touches("/public/secret.md") is True and fs_walk.touches("/contracts") is False

    root_walk = steps_module.build(
        "traverse", {"method": "outbound", "path": "/", "edge_types": ("fs",)}, authority=alice, mount_of=mount_of
    )
    assert root_walk.touches("/contracts") is True

    authored = steps_module.build(
        "traverse", {"method": "outbound", "path": "/work/public/index.md"}, authority=alice, mount_of=mount_of
    )
    assert authored.subtree is True and authored.reach == (Path("/work/public/index.md"), Path("/work"))
    assert authored.touches("/work/contracts") is True and authored.touches("/other/contracts") is False

    inbound_fs = steps_module.build(
        "traverse",
        {"method": "inbound", "path": "/work/public/index.md", "edge_types": ("fs",)},
        authority=alice,
        mount_of=mount_of,
    )
    assert inbound_fs.reach == (Path("/work/public/index.md"), Path("/work"))
    assert inbound_fs.touches("/work/contracts") is True


@pytest.mark.parametrize("op", ["stat", "read", "versions", "grants"])
def test_a_step_that_is_no_subtree_step_touches_the_mounts_root_alone_at_the_bare_trash_root(op: Op) -> None:
    alice = Authority.of(Principal("alice"))
    step = steps_module.build(op, {"path": "/trash/work"}, authority=alice, mount_of=_deepest_of("/work"))
    assert step.reach == (Path("/trash/work"), Path("/work"))
    assert step.touches("/work") is True
    assert step.touches("/work/contracts") is False


@pytest.mark.parametrize("trash", ["/trash", "/trash/work"])
def test_a_destroy_of_the_bare_trash_root_shows_no_other_path(trash: str) -> None:
    alice = Authority.of(Principal("alice"))
    step = steps_module.build("destroy", {"path": trash}, authority=alice, mount_of=_deepest_of("/work"))
    assert step.reach == (Path(trash),)
    assert step.touches("/contracts") is False and step.touches("/work/contracts") is False


def test_a_batch_naming_the_mounts_root_and_its_trash_root_shows_the_root_once() -> None:
    alice = Authority.of(Principal("alice"))
    call = {"paths": ["/work", "/trash/work"]}
    step = steps_module.build("stat", call, authority=alice, mount_of=_deepest_of("/work"))
    assert step.reach == (Path("/work"), Path("/trash/work"))


def test_trash_text_in_a_path_no_mount_heads_shows_no_original_path() -> None:
    alice = Authority.of(Principal("alice"))
    call = {"path": "/work/trash/contracts/old.md"}
    rooted = steps_module.build("read", call, authority=alice)
    elsewhere = steps_module.build("read", call, authority=alice, mount_of=_deepest_of("/other"))
    assert rooted.reach == elsewhere.reach == (Path("/work/trash/contracts/old.md"),)


def test_a_restore_to_on_a_second_mount_shows_the_sources_original_and_the_destination() -> None:
    alice = Authority.of(Principal("alice"))
    call = {"path": "/trash/work/contracts/old.md", "to": "/work/open/out.md"}
    step = steps_module.build("restore", call, authority=alice, mount_of=_deepest_of("/work"))
    assert step.reach == (
        Path("/trash/work/contracts/old.md"),
        Path("/work/open/out.md"),
        Path("/work/contracts/old.md"),
    )


def test_a_step_made_by_hand_takes_the_mount_route() -> None:
    alice = Authority.of(Principal("alice"))
    path = Path("/trash/work")
    step = steps_module.DestroyStep(path=path, authority=alice, mount_of=_deepest_of("/work"))
    assert step.reach == (path,)
    assert steps_module.DestroyStep(path=path, authority=alice).reach == (path, Path("/work"))


def test_a_single_form_keeps_its_form() -> None:
    alice = Authority.of(Principal("alice"))
    w = steps_module.build("write", {"path": "/a.md", "content": "x", "entries": None}, authority=alice)
    assert isinstance(w, WriteStep) and w.entries is None and w.path == Path("/a.md")
    ed = steps_module.build("edit", {"path": "/a.md", "old": "a", "new": "b", "edits": None}, authority=alice)
    assert isinstance(ed, EditStep) and ed.edits is None and ed.paths is None
    ch = steps_module.build("chmod", {"path": "/a.sh", "paths": None, "executable": True}, authority=alice)
    assert isinstance(ch, ChmodStep) and ch.paths is None and ch.path == Path("/a.sh")
    mv = steps_module.build("move", {"src": "/a", "dest": "/b", "moves": None}, authority=alice)
    assert isinstance(mv, MoveStep) and mv.moves is None and mv.src == Path("/a") and mv.dest == Path("/b")
    mk = steps_module.build(
        "mkedge", {"source": "/a", "target": "/b", "edge_type": "ref", "edges": None}, authority=alice
    )
    assert isinstance(mk, MkedgeStep) and mk.edges is None and mk.source == Path("/a")
    gen = (Entry(path=Path(f"/f{i}.md"), content="c") for i in range(5))
    batch = steps_module.build("write", {"entries": gen}, authority=alice)
    assert isinstance(batch, WriteStep) and batch.entries is not None and len(batch.entries) == 5


def test_touches() -> None:
    alice = Authority.of(Principal("alice"))
    step = steps_module.build("write", {"path": "/contracts/acme.md", "content": "x"}, authority=alice)
    assert step.touches("/") is True
    assert step.touches("/contracts") is True
    assert step.touches("/contracts/acme.md") is True
    assert step.touches("/contracts2") is False
    assert step.touches("/contracts/acme.md/child") is False

    cascading = steps_module.build("delete", {"path": "/contracts", "cascade": True}, authority=alice)
    assert cascading.touches("/contracts/acme.md") is True
    assert cascading.touches("/contracts2/acme.md") is False
    non_cascading = steps_module.build("delete", {"path": "/contracts", "cascade": False}, authority=alice)
    assert non_cascading.touches("/contracts/acme.md") is False
    assert non_cascading.touches("/contracts") is True

    unscoped = steps_module.build("grep", {"pattern": "secret", "paths": None}, authority=alice)
    assert unscoped.touches("/anything/deep/file.txt") is True
    assert unscoped.touches("/") is True

    with pytest.raises(ValueError):
        step.touches("contracts/acme.md")
    with pytest.raises(ValueError):
        step.touches("/bad\x00path")


def test_a_ten_thousand_entry_step_copies_no_entry(monkeypatch: pytest.MonkeyPatch) -> None:
    alice = Authority.of(Principal("alice"))
    copies = 0
    real_copy = Entry.model_copy

    def spy_copy(self: Entry, *args: Any, **kwargs: Any) -> Entry:
        nonlocal copies
        copies += 1
        return real_copy(self, *args, **kwargs)

    monkeypatch.setattr(Entry, "model_copy", spy_copy)
    entries = [Entry(path=Path(f"/bulk/f{i}.md"), content="x") for i in range(10_000)]
    step = steps_module.build("write", {"entries": entries}, authority=alice)
    assert isinstance(step, WriteStep) and step.entries is not None
    assert len(step.reach) == 10_000
    assert all(step.entries[i] is entries[i] for i in range(10_000))
    assert copies == 0


def test_str_set_step_fields_coerce_sets_and_sequences_to_frozenset() -> None:
    """Mutant: reallocate an existing frozenset or fail to normalize dict_keys, UserList, or duplicate sequences."""
    alice = Authority.of(Principal("alice"))
    existing = frozenset({"content", "size_bytes"})
    step_existing = steps_module.build("read", {"path": "/a.md", "columns": existing}, authority=alice)
    assert isinstance(step_existing, steps_module.ReadStep)
    assert step_existing.columns is existing

    step_none = steps_module.build("read", {"path": "/a.md", "columns": None}, authority=alice)
    assert isinstance(step_none, steps_module.ReadStep)
    assert step_none.columns is None

    for raw, expected in (
        ({"content", "size_bytes"}, existing),
        ({"content": 1, "size_bytes": 2}.keys(), existing),
        (["content", "content", "size_bytes"], existing),
        (("content", "size_bytes"), existing),
        (UserList(["content", "content", "size_bytes"]), existing),
        ([], frozenset()),
        ({}.keys(), frozenset()),
        (UserList(), frozenset()),
    ):
        step = steps_module.build("read", {"path": "/a.md", "columns": raw}, authority=alice)
        assert isinstance(step, steps_module.ReadStep)
        assert type(step.columns) is frozenset and step.columns == expected
