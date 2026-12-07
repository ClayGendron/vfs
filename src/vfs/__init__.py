from importlib.metadata import version

from vfs import embedding, permissions, rendering, rerank
from vfs.authority import Authority, Narrowing, Principal, PrincipalKind, Provenance, authority_from_token
from vfs.base import AsyncVirtualFileSystem
from vfs.exceptions import (
    MountError,
    NotFoundError,
    UnauthenticatedError,
    ValidationError,
    VFSError,
    WriteConflictError,
)
from vfs.models import (
    Change,
    ChangeStatus,
    ContentHash,
    Edge,
    EdgeChange,
    Entry,
    EntryRow,
    GrepHit,
    GrepLine,
    Observation,
    RenderStatus,
    Row,
    SearchHit,
    SearchRegion,
    Source,
)
from vfs.mounts import EdgeLocation, Location, Mount, MountPayload
from vfs.ops import ByteRange, CaseMode, GrepOutputMode, Op, Rung, TwoPathOperation
from vfs.paths import ObjectKind, Path
from vfs.pattern_matching import ScopeChannel
from vfs.permissions import PermissionMap, PermissionsPayload
from vfs.results import ErrorKind, Outcome, Ranking, ResultError, RetryClass, Rows, Run, Severity
from vfs.session import AsyncSession
from vfs.storage import RecordPlace, ResolvedPair, StorageBackend, ranking
from vfs.storage.backends.database.backend import DatabaseStorage
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage
from vfs.storage.grants import GrantLevel, Posture
from vfs.storage.replace import EditOperation
from vfs.sync import Session, VirtualFileSystem
from vfs.vid import ABSENT, Vid, VidMint

# The one copy of the number is pyproject.toml; the installed metadata carries it here.
__version__ = version("vfs-py")

__all__ = [
    "ABSENT",
    "AsyncSession",
    "AsyncVirtualFileSystem",
    "Authority",
    "ByteRange",
    "CaseMode",
    "Change",
    "ChangeStatus",
    "ContentHash",
    "DatabaseStorage",
    "Edge",
    "EdgeChange",
    "EdgeLocation",
    "EditOperation",
    "Entry",
    "EntryRow",
    "ErrorKind",
    "GrantLevel",
    "GrepHit",
    "GrepLine",
    "GrepOutputMode",
    "InMemoryStorage",
    "Location",
    "Mount",
    "MountError",
    "MountPayload",
    "Narrowing",
    "NotFoundError",
    "ObjectKind",
    "Observation",
    "Op",
    "Outcome",
    "Path",
    "PermissionMap",
    "PermissionsPayload",
    "PostgresStorage",
    "Posture",
    "Principal",
    "PrincipalKind",
    "Provenance",
    "Ranking",
    "RecordPlace",
    "RenderStatus",
    "ResolvedPair",
    "ResultError",
    "RetryClass",
    "Row",
    "Rows",
    "Run",
    "Rung",
    "SQLiteStorage",
    "ScopeChannel",
    "SearchHit",
    "SearchRegion",
    "Session",
    "Severity",
    "Source",
    "StorageBackend",
    "TwoPathOperation",
    "UnauthenticatedError",
    "VFSError",
    "ValidationError",
    "Vid",
    "VidMint",
    "VirtualFileSystem",
    "WriteConflictError",
    "authority_from_token",
    "embedding",
    "permissions",
    "ranking",
    "rendering",
    "rerank",
]
