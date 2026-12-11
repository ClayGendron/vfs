"""MCP resource discovery and strict, leak-free ``resources/read`` over ``vfs:///`` URIs.

``resources/list`` always returns an empty list (corpora are discovered through
tools, never dumped into resource listings), and ``resources/templates/list``
advertises the canonical :data:`VFS_RESOURCE_TEMPLATE` (``vfs:///{+path}``).

``resources/read`` decodes strict canonical ``vfs:///`` URIs via
:func:`~vfs.mcp.uri.path_from_vfs_uri`, checks read admission and size via one
metadata ``stat`` before fetching the body through
:meth:`~vfs.base.AsyncVirtualFileSystem._read_bounded`, and enforces
:data:`RESOURCE_READ_BYTE_BUDGET` (12 MiB raw) inside the storage query itself.
Missing, hidden, denied, bare-listed, and read-less mount targets all raise the
exact same JSON-RPC ``-32602`` ``"resource not found"`` error so unauthorized
callers learn nothing about hidden paths.
"""

from __future__ import annotations

import base64
from typing import TYPE_CHECKING, Final

try:
    import mcp_types
    from mcp.shared.exceptions import MCPError
except ImportError as exc:
    msg = "vfs.mcp.resources needs the 'mcp' extra: install vfs-py[mcp]"
    raise ImportError(msg) from exc

from vfs.mcp.uri import path_from_vfs_uri, vfs_uri
from vfs.result_errors import ErrorKind

if TYPE_CHECKING:
    from vfs.authority import Authority
    from vfs.base import AsyncVirtualFileSystem

RESOURCE_READ_BYTE_BUDGET: Final[int] = 12 * 1024 * 1024
"""Maximum raw byte size (12 MiB; 16 MiB padded base64) served by ``resources/read``."""

VFS_RESOURCE_TEMPLATE: Final[mcp_types.ResourceTemplate] = mcp_types.ResourceTemplate(
    uri_template="vfs:///{+path}",
    name="vfs path",
)
"""The single canonical resource template advertised by ``resources/templates/list``."""

_STAT_COLUMNS: Final[frozenset[str]] = frozenset({"source", "mime_type", "size_bytes"})
_NOT_FOUND_KINDS: Final[frozenset[ErrorKind]] = frozenset(
    {ErrorKind.not_found, ErrorKind.permission_denied, ErrorKind.unauthenticated}
)


def list_resources() -> mcp_types.ListResourcesResult:
    """Return an empty ``resources/list`` reply with private zero-TTL cache hints."""
    return mcp_types.ListResourcesResult(resources=[], ttl_ms=0, cache_scope="private")


def list_resource_templates() -> mcp_types.ListResourceTemplatesResult:
    """Return the single ``vfs:///{+path}`` template with private zero-TTL cache hints."""
    return mcp_types.ListResourceTemplatesResult(
        resource_templates=[VFS_RESOURCE_TEMPLATE],
        ttl_ms=0,
        cache_scope="private",
    )


def _not_found(uri: str) -> MCPError:
    return MCPError(-32602, "resource not found", {"uri": uri})


def _is_directory(uri: str) -> MCPError:
    return MCPError(-32602, "resource is a directory", {"uri": uri, "reason": "directory"})


def _exceeds_budget(size_bytes: int, byte_budget: int) -> MCPError:
    return MCPError(-32603, "resource exceeds byte budget", {"size_bytes": size_bytes, "budget": byte_budget})


def _unavailable() -> MCPError:
    return MCPError(-32603, "resource unavailable")


async def read_resource(
    fs: AsyncVirtualFileSystem,
    uri: str,
    *,
    authority: Authority,
    byte_budget: int = RESOURCE_READ_BYTE_BUDGET,
) -> mcp_types.ReadResourceResult:
    """Read one ``vfs:///`` resource under *authority* within *byte_budget* raw bytes."""
    if type(byte_budget) is not int or byte_budget < 0:
        msg = "byte_budget must be a non-negative integer"
        raise ValueError(msg)
    try:
        path = path_from_vfs_uri(uri)
    except (ValueError, TypeError) as exc:
        raise MCPError(-32602, "invalid resource URI", {"uri": uri}) from exc

    mounts = {str(mount.path): mount for mount in fs.mounts()}
    if not mounts:
        raise _unavailable()
    try:
        location = await fs.locate(str(path))
    except ValueError as exc:
        raise _unavailable() from exc
    mount = mounts.get(location.mount)
    if mount is None:
        raise _unavailable()
    if "read" not in mount.caps:
        raise _not_found(uri)

    meta = await fs.stat(str(path), columns=_STAT_COLUMNS, authority=authority)
    if not meta.success or not meta.rows:
        first = meta.failures[0] if meta.failures else None
        if first is not None and first.kind in _NOT_FOUND_KINDS:
            raise _not_found(uri)
        raise _unavailable()

    meta_row = meta.rows[0]
    if "size_bytes" not in meta_row.populated:
        raise _not_found(uri)
    if meta_row.kind == "directory":
        raise _is_directory(uri)
    if meta_row.size_bytes is None or meta_row.size_bytes < 0 or meta_row.source not in {"text", "bytes"}:
        raise _unavailable()
    if meta_row.size_bytes > byte_budget:
        raise _exceeds_budget(meta_row.size_bytes, byte_budget)

    fetched = await fs._read_bounded(path, byte_budget=byte_budget, authority=authority)
    if not fetched.success or not fetched.rows:
        first = fetched.failures[0] if fetched.failures else None
        if first is None:
            raise _unavailable()
        if first.kind in _NOT_FOUND_KINDS:
            raise _not_found(uri)
        if first.kind == ErrorKind.wrong_kind:
            raise _is_directory(uri)
        if first.kind == ErrorKind.budget_exhausted:
            actual = (first.data or {}).get("size_bytes")
            if type(actual) is int:
                raise _exceeds_budget(actual, byte_budget)
            raise _unavailable()
        raise _unavailable()

    row = fetched.rows[0]
    canonical_uri = vfs_uri(path)
    item: mcp_types.TextResourceContents | mcp_types.BlobResourceContents
    if row.source == "bytes":
        if row.data is None:
            raise _unavailable()
        item = mcp_types.BlobResourceContents(
            uri=canonical_uri,
            blob=base64.b64encode(row.data).decode("ascii"),
            mime_type=row.mime_type or "application/octet-stream",
        )
    elif row.source == "text":
        if row.content is None:
            raise _unavailable()
        item = mcp_types.TextResourceContents(
            uri=canonical_uri,
            text=row.content,
            mime_type=row.mime_type,
        )
    else:
        raise _unavailable()

    return mcp_types.ReadResourceResult(contents=[item], ttl_ms=0, cache_scope="private")
