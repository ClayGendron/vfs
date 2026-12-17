"""Typed request records for storage pre-flight judgement and replay lookup.

Every changing verb in :data:`~vfs.ops.WRITE_GATED_OPS` has one frozen dataclass
carrying its exact storage-seam parameters and defaults. Passing a typed call
value to :meth:`~vfs.storage.SupportsAdmits.admits` and
:meth:`~vfs.storage.SupportsReplayLookup.lookup_replay` replaces ``**Any``
forwarding and run-time signature binding with static type checking, while
ensuring omitted defaults produce the exact same value and replay digest as
explicit defaults.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar, Final, Literal, TypeAlias

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from vfs.models import Edge, Entry
    from vfs.ops import Op
    from vfs.paths import Path
    from vfs.storage.grants import GrantLevel, Posture
    from vfs.storage.protocol import ResolvedPair
    from vfs.storage.replace import EditOperation
    from vfs.vid import Vid


@dataclass(frozen=True, slots=True, kw_only=True)
class WriteCall:
    """Typed storage request for ``write``."""

    op: ClassVar[Literal["write"]] = "write"
    entries: list[Entry]
    if_vids: Mapping[Path, Vid | Literal["absent"]] | None = None
    if_absent: bool = False
    append: bool = False
    parents: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class EditCall:
    """Typed storage request for ``edit``."""

    op: ClassVar[Literal["edit"]] = "edit"
    edits: list[EditOperation]
    path: Path | None = None
    paths: Sequence[Path] | None = None
    if_vids: Mapping[Path, Vid | Literal["absent"]] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ChmodCall:
    """Typed storage request for ``chmod``."""

    op: ClassVar[Literal["chmod"]] = "chmod"
    executable: bool
    path: Path | None = None
    paths: Sequence[Path] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class MkdirCall:
    """Typed storage request for ``mkdir``."""

    op: ClassVar[Literal["mkdir"]] = "mkdir"
    path: Path
    parents: bool = False
    exist_ok: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class DeleteCall:
    """Typed storage request for ``delete``."""

    op: ClassVar[Literal["delete"]] = "delete"
    path: Path | None = None
    paths: Sequence[Path] | None = None
    cascade: bool = True
    if_vids: Mapping[Path, Vid | Literal["absent"]] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class RestoreCall:
    """Typed storage request for ``restore``."""

    op: ClassVar[Literal["restore"]] = "restore"
    path: Path | None = None
    paths: Sequence[Path] | None = None
    to: Path | None = None
    parents: bool = False
    if_vids: Mapping[Path, Vid | Literal["absent"]] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class DestroyCall:
    """Typed storage request for ``destroy``."""

    op: ClassVar[Literal["destroy"]] = "destroy"
    path: Path


@dataclass(frozen=True, slots=True, kw_only=True)
class AcceptBodyCall:
    """Typed storage request for ``accept_body``."""

    op: ClassVar[Literal["accept_body"]] = "accept_body"
    path: Path


@dataclass(frozen=True, slots=True, kw_only=True)
class MoveCall:
    """Typed storage request for ``move``."""

    op: ClassVar[Literal["move"]] = "move"
    operations: list[ResolvedPair]
    replace: bool = False
    if_vids: Mapping[Path, Vid | Literal["absent"]] | None = None
    if_dest_vids: Mapping[Path, Vid | Literal["absent"]] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class CopyCall:
    """Typed storage request for ``copy``."""

    op: ClassVar[Literal["copy"]] = "copy"
    operations: list[ResolvedPair]
    replace: bool = False
    if_vids: Mapping[Path, Vid | Literal["absent"]] | None = None
    if_dest_vids: Mapping[Path, Vid | Literal["absent"]] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class MkedgeCall:
    """Typed storage request for ``mkedge``."""

    op: ClassVar[Literal["mkedge"]] = "mkedge"
    edges: list[Edge]
    provenance: str = "system"
    held: frozenset[Path] = frozenset()


@dataclass(frozen=True, slots=True, kw_only=True)
class RmedgeCall:
    """Typed storage request for ``rmedge``."""

    op: ClassVar[Literal["rmedge"]] = "rmedge"
    edges: list[Edge]
    held: frozenset[Path] = frozenset()


@dataclass(frozen=True, slots=True, kw_only=True)
class GrantCall:
    """Typed storage request for ``grant``."""

    op: ClassVar[Literal["grant"]] = "grant"
    path: Path
    principal: str
    level: GrantLevel


@dataclass(frozen=True, slots=True, kw_only=True)
class RevokeCall:
    """Typed storage request for ``revoke``."""

    op: ClassVar[Literal["revoke"]] = "revoke"
    path: Path
    principal: str


@dataclass(frozen=True, slots=True, kw_only=True)
class SetPostureCall:
    """Typed storage request for ``set_posture``."""

    op: ClassVar[Literal["set_posture"]] = "set_posture"
    path: Path
    posture: Posture


@dataclass(frozen=True, slots=True, kw_only=True)
class AddMemberCall:
    """Typed storage request for ``add_member``."""

    op: ClassVar[Literal["add_member"]] = "add_member"
    group: str
    member: str


@dataclass(frozen=True, slots=True, kw_only=True)
class RemoveMemberCall:
    """Typed storage request for ``remove_member``."""

    op: ClassVar[Literal["remove_member"]] = "remove_member"
    group: str
    member: str


KeyedStorageCall: TypeAlias = (
    WriteCall
    | EditCall
    | DeleteCall
    | RestoreCall
    | MkdirCall
    | MoveCall
    | CopyCall
    | MkedgeCall
    | RmedgeCall
    | GrantCall
    | RevokeCall
)
"""Union of the eleven typed request records for verbs in :data:`~vfs.ops.KEYED_OPS`."""

ChangingCall: TypeAlias = (
    KeyedStorageCall | ChmodCall | DestroyCall | AcceptBodyCall | SetPostureCall | AddMemberCall | RemoveMemberCall
)
"""Union of all seventeen typed request records for verbs in :data:`~vfs.ops.WRITE_GATED_OPS`."""

KEYED_CALL_TYPES: Final[dict[Op, type[KeyedStorageCall]]] = {
    "write": WriteCall,
    "edit": EditCall,
    "delete": DeleteCall,
    "restore": RestoreCall,
    "mkdir": MkdirCall,
    "move": MoveCall,
    "copy": CopyCall,
    "mkedge": MkedgeCall,
    "rmedge": RmedgeCall,
    "grant": GrantCall,
    "revoke": RevokeCall,
}
"""Per-op table mapping every keyed verb to its typed request class."""

CHANGING_CALL_TYPES: Final[dict[Op, type[ChangingCall]]] = {
    **KEYED_CALL_TYPES,
    "chmod": ChmodCall,
    "destroy": DestroyCall,
    "accept_body": AcceptBodyCall,
    "set_posture": SetPostureCall,
    "add_member": AddMemberCall,
    "remove_member": RemoveMemberCall,
}
"""Per-op table mapping every changing verb to its typed request class."""


def changing_call(op: Op, arguments: Mapping[str, Any]) -> ChangingCall:
    """Build the typed :data:`ChangingCall` for *op* from *arguments* (stripping ``request_key``)."""
    call_cls = CHANGING_CALL_TYPES.get(op)
    if call_cls is None:
        msg = f"admits judges a changing verb; {op} is not one"
        raise ValueError(msg)
    cleaned = {key: value for key, value in arguments.items() if key != "request_key"}
    return call_cls(**cleaned)


def keyed_call(op: Op, arguments: Mapping[str, Any]) -> KeyedStorageCall:
    """Build the typed :data:`KeyedStorageCall` for *op* from *arguments* (stripping ``request_key``)."""
    call_cls = KEYED_CALL_TYPES.get(op)
    if call_cls is None:
        msg = f"lookup_replay checks a keyed verb; {op} is not one"
        raise ValueError(msg)
    cleaned = {key: value for key, value in arguments.items() if key != "request_key"}
    return call_cls(**cleaned)
