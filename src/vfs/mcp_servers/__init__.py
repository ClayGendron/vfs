"""Connected MCP servers mounted as directories beneath ``/mcp`` with single-send ``exec``.

This package owns the immutable server snapshots, manual and index rendering,
peer-text cleaning, transport and connection owner task, server lifecycle
registry, single-send tool execution and reply rendering, and router-served
directory and fanout dispatch for connected MCP servers. It sits above
``vfs.caller_rights`` and beneath ``vfs.session_guard``, ``vfs.rewind``, and
``vfs.catalogue``.

This package is not public.
"""

from __future__ import annotations

from vfs.mcp_servers.batch import answer_mcp_batch
from vfs.mcp_servers.call import (
    McpExecRuntime,
    answer_mcp_exec,
    answer_mcp_takes_stdin,
)
from vfs.mcp_servers.directory import (
    MCP_HEAD,
    MCP_SEAM_HEAD,
    answer_mcp_read,
)
from vfs.mcp_servers.fanout import answer_mcp_fanout, answer_mcp_search
from vfs.mcp_servers.owner import (
    CallOutcome,
    ServerOwner,
    ServerSource,
    create_owner,
)
from vfs.mcp_servers.pool import CallerPool
from vfs.mcp_servers.registry import CallerServers, McpRegistry
from vfs.mcp_servers.reply import (
    MCP_BLOCK_LIMIT,
    PlannedBlockSave,
)
from vfs.mcp_servers.snapshot import (
    MANIFEST_CELL_BUDGET,
    MANIFEST_DESCRIPTION_BUDGET,
    MCP_CATALOGUE_BYTES,
    MCP_CONNECT_MS,
    MCP_DESCRIPTOR_BYTES,
    MCP_FRAME_BYTES,
    MCP_IN_FLIGHT,
    MCP_LIST_FLOOR_MS,
    MCP_LIST_PAGES,
    MCP_MAX_TTL_MS,
    MCP_RESOURCE_BYTES,
    MCP_SERVER_NAME_RE,
    MCP_SNAPSHOT_OFFLOAD_BYTES,
    REMOVED_CODE_POINT_RANGES,
    SERVER_SUBDIRS,
    DroppedCounts,
    PromptEntry,
    ResourceEntry,
    ResourceReadResult,
    ResourceTemplateEntry,
    ServerSnapshot,
    ToolEntry,
    build_snapshot,
    clean_peer_cell,
    clean_peer_text,
    descriptor_bytes,
    render_prompt_manual,
    render_resources_index,
    render_tool_manual,
    resource_id_of,
)
from vfs.mcp_servers.transport import (
    HttpTarget,
    ServerTarget,
    StdioTarget,
    require_mcp_sdk,
    resolve_server_target,
    validate_add_mcp_args,
)

__all__ = [
    "MANIFEST_CELL_BUDGET",
    "MANIFEST_DESCRIPTION_BUDGET",
    "MCP_BLOCK_LIMIT",
    "MCP_CATALOGUE_BYTES",
    "MCP_CONNECT_MS",
    "MCP_DESCRIPTOR_BYTES",
    "MCP_FRAME_BYTES",
    "MCP_HEAD",
    "MCP_IN_FLIGHT",
    "MCP_LIST_FLOOR_MS",
    "MCP_LIST_PAGES",
    "MCP_MAX_TTL_MS",
    "MCP_RESOURCE_BYTES",
    "MCP_SEAM_HEAD",
    "MCP_SERVER_NAME_RE",
    "MCP_SNAPSHOT_OFFLOAD_BYTES",
    "REMOVED_CODE_POINT_RANGES",
    "SERVER_SUBDIRS",
    "CallOutcome",
    "CallerPool",
    "CallerServers",
    "DroppedCounts",
    "HttpTarget",
    "McpExecRuntime",
    "McpRegistry",
    "PlannedBlockSave",
    "PromptEntry",
    "ResourceEntry",
    "ResourceReadResult",
    "ResourceTemplateEntry",
    "ServerOwner",
    "ServerSnapshot",
    "ServerSource",
    "ServerTarget",
    "StdioTarget",
    "ToolEntry",
    "answer_mcp_batch",
    "answer_mcp_exec",
    "answer_mcp_fanout",
    "answer_mcp_read",
    "answer_mcp_search",
    "answer_mcp_takes_stdin",
    "build_snapshot",
    "clean_peer_cell",
    "clean_peer_text",
    "create_owner",
    "descriptor_bytes",
    "render_prompt_manual",
    "render_resources_index",
    "render_tool_manual",
    "require_mcp_sdk",
    "resolve_server_target",
    "resource_id_of",
    "validate_add_mcp_args",
]
