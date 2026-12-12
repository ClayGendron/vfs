"""Probe ty 0.0.60 on (1) plain @dataclass + param()->Any, (2) @dataclass_transform, and (3) Annotated."""

from __future__ import annotations

from dataclasses import MISSING, dataclass, field
from typing import Annotated, Any, ClassVar, Final, TypeVar, dataclass_transform

from vfs.ops import Op
from vfs.params import ParamKind, ParamSpec
from vfs.paths import Path  # noqa: TC001 — runtime type for get_type_hints

_T = TypeVar("_T")
ROW_META: Final = "vfs.param"


def param(
    kind: ParamKind,
    *,
    name: str | None = None,
    required: bool = False,
    nullable: bool = True,
    minimum: int | None = None,
    maximum: int | None = None,
    choices: frozenset[str] | None = None,
    default: Any = None,
    doc: str = "",
) -> Any:
    spec = ParamSpec(
        name=name or "",
        kind=kind,
        required=required,
        nullable=nullable,
        minimum=minimum,
        maximum=maximum,
        choices=choices,
        default=None if required else default,
        doc=doc,
    )
    if required:
        return field(metadata={ROW_META: spec})
    return field(default=default, metadata={ROW_META: spec})


def required_param(
    kind: ParamKind,
    *,
    name: str | None = None,
    nullable: bool = True,
    minimum: int | None = None,
    maximum: int | None = None,
    choices: frozenset[str] | None = None,
    doc: str = "",
) -> Any:
    return param(
        kind,
        name=name,
        required=True,
        nullable=nullable,
        minimum=minimum,
        maximum=maximum,
        choices=choices,
        doc=doc,
    )


def principal() -> Any:
    return required_param("str", doc="a user's sub or a group:<name> id")


def columns() -> Any:
    return param("str_set", doc="row fields to fetch and render")


# --- Approach 2: @dataclass_transform including dataclasses.field ---
@dataclass_transform(frozen_default=True, kw_only_default=True, field_specifiers=(field, required_param, principal))
def step_cls(cls: type[_T]) -> type[_T]:
    return dataclass(frozen=True, slots=True, kw_only=True, repr=False)(cls)


@step_cls
class StepDT:
    authority: str
    via: str | None = None
    paths: tuple[Path, ...] = field(init=False)


@step_cls
class GrantDT(StepDT):
    verb: ClassVar[Op] = "grant"
    path: Path = required_param("path", doc="the prefix")
    principal: str = principal()
    level: str = required_param("str", doc="level")


@step_cls
class DestroyDT(StepDT):
    verb: ClassVar[Op] = "destroy"
    path: Path = param("path", nullable=False, default="/.vfs/trash", doc="trash path")


# --- Approach 3: Annotated[T, ...] ---
@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class DestroyAnnotated:
    verb: ClassVar[Op] = "destroy"
    path: Annotated[Path, "meta"] = "/.vfs/trash"


def exercise() -> None:
    _g_ok = GrantDT(authority="alice", path=Path("/a"), principal="bob", level="read")
    _g_missing = GrantDT(authority="alice", path=Path("/a"))
    _g_init_false = GrantDT(authority="alice", path=Path("/a"), principal="bob", level="read", paths=())
    _d_ok = DestroyDT(authority="alice")
    _d_bad_type = DestroyDT(authority="alice", path="/.vfs/trash")
    _ = (_g_ok, _g_missing, _g_init_false, _d_ok, _d_bad_type, MISSING)
