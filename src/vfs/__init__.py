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
    EdgeRow,
    Entry,
    EntryRow,
    GrepHit,
    GrepLine,
    Node,
    RenderStatus,
    Row,
    SearchHit,
    SearchRegion,
    Source,
    VersionRow,
)
from vfs.mounts import EdgeLocation, Location, Mount, MountPayload
from vfs.ops import ByteRange, CaseMode, GrepOutputMode, Op, Rung, TwoPathOperation
from vfs.paths import ObjectKind, Path
from vfs.pattern_matching import ScopeChannel
from vfs.permissions import PermissionMap, PermissionsPayload
from vfs.results import (
    EmbeddingReport,
    ErrorKind,
    Grant,
    Grants,
    Graph,
    Maintenance,
    Membership,
    Outcome,
    Ranking,
    RelabelReport,
    RenderingReport,
    ResultError,
    RetentionReport,
    RetryClass,
    Rows,
    Run,
    Severity,
    Versions,
)
from vfs.session import AsyncSession
from vfs.storage import PublicVersionTarget, RecordPlace, ResolvedPair, StorageBackend, VersionTarget, ranking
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
    "EdgeRow",
    "EditOperation",
    "EmbeddingReport",
    "Entry",
    "EntryRow",
    "ErrorKind",
    "Grant",
    "GrantLevel",
    "Grants",
    "Graph",
    "GrepHit",
    "GrepLine",
    "GrepOutputMode",
    "InMemoryStorage",
    "Location",
    "Maintenance",
    "Membership",
    "Mount",
    "MountError",
    "MountPayload",
    "Narrowing",
    "Node",
    "NotFoundError",
    "ObjectKind",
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
    "PublicVersionTarget",
    "Ranking",
    "RecordPlace",
    "RelabelReport",
    "RenderStatus",
    "RenderingReport",
    "ResolvedPair",
    "ResultError",
    "RetentionReport",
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
    "VersionRow",
    "VersionTarget",
    "Versions",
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
