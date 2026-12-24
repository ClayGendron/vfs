"""Immutable server snapshots, peer-text cleaning, manuals, and resource index for connected MCP servers.

This module never imports the optional ``mcp`` SDK so snapshot construction,
manual rendering, and directory reads stay usable even without the ``mcp``
extra installed.

This module is not public.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final

from vfs.binding import BindingTable
from vfs.manual_search import IndexCell, ManualFacts, build_term_index, manual_facts
from vfs.paths import MAX_SEGMENT_LENGTH, Path, byte_length, resolve_path, seam_address, validate_segment
from vfs.storage.request_keys import canonical_json, digest

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping, Sequence

    from vfs.results import ErrorKind

# ---------------------------------------------------------------------------
# Constants and peer-text cleaning ranges
# ---------------------------------------------------------------------------

# Default floor between two walks of one server, in milliseconds.
MCP_LIST_FLOOR_MS: Final = 30_000
# Default total compact JSON descriptor ceiling across one walk (16 MiB).
MCP_CATALOGUE_BYTES: Final = 16 * 1024 * 1024
# Default decoded resource body byte ceiling (16 MiB).
MCP_RESOURCE_BYTES: Final = 16 * 1024 * 1024
# Default concurrent in-flight caller-awaited requests per connected server.
MCP_IN_FLIGHT: Final = 16
# Time limit for connecting and completing one walk, in milliseconds.
MCP_CONNECT_MS: Final = 30_000
# Guard against infinite pagination loops on one server list.
MCP_LIST_PAGES: Final = 4_096
# Single-descriptor compact JSON byte ceiling (256 KiB).
MCP_DESCRIPTOR_BYTES: Final = 262_144
# Total walk descriptor threshold at or above which snapshot building offloads to the process pool.
MCP_SNAPSHOT_OFFLOAD_BYTES: Final = 262_144
# Default HTTP SSE event size ceiling (24 MiB), holding a 16 MiB base64 body plus envelope.
MCP_FRAME_BYTES: Final = 25_165_824
# Upper clamp for server-advertised list TTL hints (24 hours in ms).
MCP_MAX_TTL_MS: Final = 86_400_000
# Maximum cleaned characters shown for any peer description or title.
MANIFEST_DESCRIPTION_BUDGET: Final = 2_000
# Maximum cleaned characters shown for any peer table cell or cleaned metadata token.
MANIFEST_CELL_BUDGET: Final = 255

# Connected server name grammar: one safe path/shell word of at most 64 ASCII characters.
MCP_SERVER_NAME_RE: Final = re.compile(r"\A[A-Za-z0-9_][A-Za-z0-9._-]{0,63}\Z")
# The three fixed subdirectories under /mcp/<server>, in byte order.
SERVER_SUBDIRS: Final[tuple[str, ...]] = ("prompts", "resources", "tools")

# Explicit control, bidi, surrogate, and Default_Ignorable_Code_Point ranges
# (written out so no running interpreter's Unicode tables decide the strip set).
REMOVED_CODE_POINT_RANGES: Final[tuple[tuple[int, int], ...]] = (
    (0x0000, 0x0008),
    (0x000B, 0x001F),
    (0x007F, 0x009F),
    (0x00AD, 0x00AD),
    (0x034F, 0x034F),
    (0x061C, 0x061C),
    (0x115F, 0x1160),
    (0x17B4, 0x17B5),
    (0x180B, 0x180F),
    (0x200B, 0x200F),
    (0x2028, 0x202E),
    (0x2060, 0x206F),
    (0x3164, 0x3164),
    (0xD800, 0xDFFF),
    (0xFE00, 0xFE0F),
    (0xFEFF, 0xFEFF),
    (0xFFA0, 0xFFA0),
    (0xFFF0, 0xFFFB),
    (0x1BCA0, 0x1BCA3),
    (0x1D173, 0x1D17A),
    (0xE0000, 0xE0FFF),
)

_REMOVED_RE: Final = re.compile(
    "[" + "".join(f"{re.escape(chr(low))}-{re.escape(chr(high))}" for low, high in REMOVED_CODE_POINT_RANGES) + "]"
)


# ---------------------------------------------------------------------------
# Snapshot records
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DescriptorJson:
    """Each list's descriptors already serialised by :func:`compact_descriptor_json`, in list order.

    A walk serialises each descriptor once to count its bytes and hands the text here, so
    :func:`build_snapshot` reuses it rather than serialising every descriptor again.
    """

    tools: Sequence[str]
    resources: Sequence[str]
    templates: Sequence[str]
    prompts: Sequence[str]


@dataclass(frozen=True, slots=True)
class DroppedCounts:
    """Count of entries omitted from one server walk per list category."""

    tools: int = 0
    resources: int = 0
    templates: int = 0
    prompts: int = 0

    @property
    def any(self) -> bool:
        """Whether at least one entry was dropped during the walk."""
        return bool(self.tools or self.resources or self.templates or self.prompts)


@dataclass(frozen=True, slots=True)
class ToolEntry:
    """One validated MCP tool, its canonical descriptor digest, schema binding, and UTF-8 manual."""

    name: str
    face: Path
    seam: Path
    descriptor_json: str
    descriptor_digest: str
    manual: str
    manual_bytes: bytes
    binding: BindingTable
    required: tuple[str, ...]
    forbid_additional: bool
    declared_properties: frozenset[str]
    facts: ManualFacts


@dataclass(frozen=True, slots=True)
class PromptEntry:
    """One validated MCP prompt and its pre-rendered UTF-8 manual."""

    name: str
    face: Path
    seam: Path
    descriptor_json: str
    manual: str
    manual_bytes: bytes


@dataclass(frozen=True, slots=True)
class ResourceEntry:
    """One validated MCP resource listed at ``/mcp/<server>/resources/<id>``."""

    resource_id: str
    uri: str
    face: Path
    seam: Path
    name: str
    mime_type: str | None
    size_bytes: int | None
    description: str | None


@dataclass(frozen=True, slots=True)
class ResourceTemplateEntry:
    """One validated MCP resource template shown only in ``resources/index``."""

    uri_template: str
    name: str
    description: str | None


@dataclass(frozen=True, slots=True)
class ResourceReadResult:
    """Outcome of one live ``resources/read`` request against a connected MCP server."""

    text: str | None = None
    data: bytes | None = None
    mime_type: str | None = None
    size_bytes: int | None = None
    error_kind: ErrorKind | None = None
    detail: str | None = None
    # Set where the server answered 401 to this read's own credential on a connection that acts as its caller.
    credential_refused: bool = False


@dataclass(frozen=True, slots=True)
class ServerSnapshot:
    """Immutable point-in-time listing of one connected MCP server."""

    server: str
    server_dir: Path
    server_seam: Path
    prompts_dir: Path
    prompts_seam: Path
    resources_dir: Path
    resources_seam: Path
    tools_dir: Path
    tools_seam: Path
    index_face: Path
    index_seam: Path
    index_text: str
    index_bytes: bytes
    tools: Mapping[str, ToolEntry]
    tool_names: tuple[str, ...]
    prompts: Mapping[str, PromptEntry]
    prompt_names: tuple[str, ...]
    resources: Mapping[str, ResourceEntry]
    resource_ids: tuple[str, ...]
    resources_order: tuple[str, ...]
    templates: tuple[ResourceTemplateEntry, ...]
    tools_leaf_seams: tuple[Path, ...]
    prompts_leaf_seams: tuple[Path, ...]
    resources_leaf_seams: tuple[Path, ...]
    all_leaf_seams: tuple[Path, ...]
    taken_at: float
    min_ttl_ms: int
    dropped: DroppedCounts
    search_index: IndexCell = field(default_factory=IndexCell, compare=False, repr=False)

    def dir_seams(self) -> tuple[Path, Path, Path, Path]:
        """Return the four directory seam paths of this server (server root and three subdirs)."""
        return (self.server_seam, self.prompts_seam, self.resources_seam, self.tools_seam)

    def subdir_seam(self, subdir: str) -> Path:
        """Return the seam address for one fixed subdirectory (``prompts``, ``resources``, or ``tools``)."""
        if subdir == "prompts":
            return self.prompts_seam
        if subdir == "resources":
            return self.resources_seam
        return self.tools_seam

    def subdir_dir(self, subdir: str) -> Path:
        """Return the face path for one fixed subdirectory (``prompts``, ``resources``, or ``tools``)."""
        if subdir == "prompts":
            return self.prompts_dir
        if subdir == "resources":
            return self.resources_dir
        return self.tools_dir

    def subdir_leaf_seams(self, subdir: str) -> tuple[Path, ...]:
        """Return the sorted leaf seam paths inside one fixed subdirectory."""
        if subdir == "prompts":
            return self.prompts_leaf_seams
        if subdir == "resources":
            return self.resources_leaf_seams
        return self.tools_leaf_seams


# ---------------------------------------------------------------------------
# Cleaning, rendering, and snapshot construction
# ---------------------------------------------------------------------------


def resource_id_of(uri: str) -> str:
    """Return the stable 16-hex-character resource file name derived from *uri*'s UTF-8 SHA-256."""
    return hashlib.sha256(uri.encode("utf-8")).hexdigest()[:16]


def compact_descriptor_json(descriptor: Mapping[str, Any]) -> str:
    """Return *descriptor* as compact JSON, keeping the server's key order and non-ASCII text as is."""
    return json.dumps(descriptor, separators=(",", ":"), ensure_ascii=False)


def descriptor_bytes(descriptor: Mapping[str, Any]) -> int:
    """Return the UTF-8 byte length of *descriptor* serialized as compact JSON."""
    return len(compact_descriptor_json(descriptor).encode("utf-8"))


def clean_peer_text(text: str, *, allow_breaks: bool) -> str:
    """Remove disallowed invisible/control characters from *text*; collapse LF/TAB to spaces unless *allow_breaks*."""
    cleaned = _REMOVED_RE.sub("", text)
    if allow_breaks:
        return cleaned
    return cleaned.replace("\n", " ").replace("\t", " ")


def clean_peer_cell(text: str) -> str:
    """Clean *text* to a single line with disallowed code points stripped and cut to :data:`MANIFEST_CELL_BUDGET`."""
    return _cut(clean_peer_text(text, allow_breaks=False), MANIFEST_CELL_BUDGET)


def render_tool_manual(descriptor: Mapping[str, Any], server: str) -> str:
    """Render a server tool's UTF-8 manual with host headings at column 0 and indented peer lines."""
    parts = [f"{descriptor['name']}\nruns on {server}\n"]
    raw_title = descriptor.get("title")
    if isinstance(raw_title, str) and raw_title:
        cleaned_title = _cut(clean_peer_text(raw_title, allow_breaks=False), MANIFEST_DESCRIPTION_BUDGET)
        if cleaned_title:
            parts.append(_block("Title:", [cleaned_title]))
    raw_desc = descriptor.get("description")
    if isinstance(raw_desc, str) and raw_desc:
        cleaned_desc = _cut(clean_peer_text(raw_desc, allow_breaks=True), MANIFEST_DESCRIPTION_BUDGET)
        if cleaned_desc:
            parts.append(_block("Description:", cleaned_desc.split("\n")))

    raw_schema = descriptor.get("inputSchema")
    schema: Mapping[str, Any] = raw_schema if isinstance(raw_schema, dict) else {}
    raw_props = schema.get("properties")
    properties: Mapping[str, Any] = raw_props if isinstance(raw_props, dict) else {}
    raw_required = schema.get("required")
    required = {item for item in raw_required if isinstance(item, str)} if isinstance(raw_required, list) else set()

    rows: list[str] = []
    for prop_name, prop in properties.items():
        cells = [clean_peer_cell(prop_name), _type_word(prop)]
        if prop_name in required:
            cells.append("required")
        elif isinstance(prop, dict) and "default" in prop:
            cells.append(clean_peer_cell("default " + canonical_json(prop["default"])))
        else:
            cells.append("optional")
        if isinstance(prop, dict) and isinstance(prop.get("description"), str) and prop["description"]:
            prop_desc = _cut(clean_peer_text(prop["description"], allow_breaks=False), MANIFEST_DESCRIPTION_BUDGET)
            if prop_desc:
                cells.append(prop_desc)
        rows.append("  ".join(cells))
    if rows:
        parts.append(_block("Arguments:", rows))

    parts.append(_block("Input schema:", [canonical_json(schema)]))
    output_schema = descriptor.get("outputSchema")
    if output_schema is not None:
        parts.append(_block("Output schema:", [canonical_json(output_schema)]))
    return "\n".join(parts)


def render_prompt_manual(descriptor: Mapping[str, Any], server: str) -> str:
    """Render a server prompt's UTF-8 manual with host headings at column 0 and indented peer lines."""
    parts = [f"{descriptor['name']}\nruns on {server}\n"]
    raw_title = descriptor.get("title")
    if isinstance(raw_title, str) and raw_title:
        cleaned_title = _cut(clean_peer_text(raw_title, allow_breaks=False), MANIFEST_DESCRIPTION_BUDGET)
        if cleaned_title:
            parts.append(_block("Title:", [cleaned_title]))
    raw_desc = descriptor.get("description")
    if isinstance(raw_desc, str) and raw_desc:
        cleaned_desc = _cut(clean_peer_text(raw_desc, allow_breaks=True), MANIFEST_DESCRIPTION_BUDGET)
        if cleaned_desc:
            parts.append(_block("Description:", cleaned_desc.split("\n")))

    raw_args = descriptor.get("arguments")
    rows: list[str] = []
    if isinstance(raw_args, list):
        for arg in raw_args:
            if not isinstance(arg, dict) or not isinstance(arg.get("name"), str):
                continue
            cells = [clean_peer_cell(arg["name"]), "required" if arg.get("required") else "optional"]
            if isinstance(arg.get("description"), str) and arg["description"]:
                arg_desc = _cut(clean_peer_text(arg["description"], allow_breaks=False), MANIFEST_DESCRIPTION_BUDGET)
                if arg_desc:
                    cells.append(arg_desc)
            rows.append("  ".join(cells))
    if rows:
        parts.append(_block("Arguments:", rows))
    return "\n".join(parts)


def render_resources_index(
    server: str,
    resources: Sequence[ResourceEntry],
    templates: Sequence[ResourceTemplateEntry],
) -> str:
    """Render ``/mcp/<server>/resources/index`` as UTF-8 text."""
    parts = [f"resources of {server}\n"]
    if resources:
        res_rows: list[str] = []
        for res in resources:
            mime_cell = clean_peer_cell(res.mime_type) if res.mime_type else "-"
            size_cell = str(res.size_bytes) if res.size_bytes is not None else "-"
            cells = [res.resource_id, clean_peer_cell(res.uri), clean_peer_cell(res.name), mime_cell or "-", size_cell]
            if res.description:
                desc = _cut(clean_peer_text(res.description, allow_breaks=False), MANIFEST_DESCRIPTION_BUDGET)
                if desc:
                    cells.append(desc)
            res_rows.append("  ".join(cells))
        parts.append(_block("Resources:", res_rows))
    if templates:
        tmpl_rows: list[str] = []
        for tmpl in templates:
            cells = [clean_peer_cell(tmpl.uri_template), clean_peer_cell(tmpl.name)]
            if tmpl.description:
                desc = _cut(clean_peer_text(tmpl.description, allow_breaks=False), MANIFEST_DESCRIPTION_BUDGET)
                if desc:
                    cells.append(desc)
            tmpl_rows.append("  ".join(cells))
        parts.append(_block("Templates:", tmpl_rows))
    return "\n".join(parts)


def build_snapshot(
    *,
    server: str,
    tools: Sequence[Mapping[str, Any]],
    resources: Sequence[Mapping[str, Any]],
    templates: Sequence[Mapping[str, Any]],
    prompts: Sequence[Mapping[str, Any]],
    taken_at: float,
    min_ttl_ms: int,
    previous: ServerSnapshot | None = None,
    uri_namer: Callable[[str], str] = resource_id_of,
    descriptor_json: DescriptorJson | None = None,
) -> ServerSnapshot:
    """Filter, validate, and build one immutable :class:`ServerSnapshot`, carrying over unchanged manuals.

    Where *descriptor_json* is given, its text is each descriptor's compact JSON and no
    descriptor is serialised again; without it, each is serialised here.
    """
    server_dir = Path(f"/mcp/{server}")
    prompts_dir = Path(f"/mcp/{server}/prompts")
    resources_dir = Path(f"/mcp/{server}/resources")
    tools_dir = Path(f"/mcp/{server}/tools")
    index_face = Path(f"/mcp/{server}/resources/index")

    kept_tools: dict[str, ToolEntry] = {}
    seen_tool_resolved: set[str] = set()
    dropped_tools = 0
    for desc, raw_json in _with_json(tools, None if descriptor_json is None else descriptor_json.tools):
        if len(raw_json.encode("utf-8")) > MCP_DESCRIPTOR_BYTES:
            dropped_tools += 1
            continue
        face = _valid_leaf_path(server, "tools", desc.get("name"))
        if face is None or str(face) in seen_tool_resolved:
            dropped_tools += 1
            continue
        name = desc["name"]
        seen_tool_resolved.add(str(face))
        prev_tool = previous.tools.get(name) if previous is not None else None
        if prev_tool is not None and prev_tool.descriptor_json == raw_json:
            kept_tools[name] = prev_tool
        else:
            raw_schema = desc.get("inputSchema")
            schema: Mapping[str, Any] = raw_schema if isinstance(raw_schema, dict) else {}
            raw_props = schema.get("properties")
            declared_props = (
                frozenset(k for k in raw_props if isinstance(k, str)) if isinstance(raw_props, dict) else frozenset()
            )
            raw_required = schema.get("required")
            req_list: list[str] = []
            req_seen: set[str] = set()
            if isinstance(raw_required, list):
                for item in raw_required:
                    if isinstance(item, str) and item not in req_seen:
                        req_list.append(item)
                        req_seen.add(item)
            desc_digest = digest(desc)
            manual = render_tool_manual(desc, server)
            kept_tools[name] = ToolEntry(
                name=name,
                face=face,
                seam=seam_address(face),
                descriptor_json=raw_json,
                descriptor_digest=desc_digest,
                manual=manual,
                manual_bytes=manual.encode("utf-8"),
                binding=BindingTable.from_schema(name, schema),
                required=tuple(req_list),
                forbid_additional=schema.get("additionalProperties") is False,
                declared_properties=declared_props,
                facts=manual_facts(manual),
            )

    kept_prompts: dict[str, PromptEntry] = {}
    seen_prompt_resolved: set[str] = set()
    dropped_prompts = 0
    for desc, raw_json in _with_json(prompts, None if descriptor_json is None else descriptor_json.prompts):
        if len(raw_json.encode("utf-8")) > MCP_DESCRIPTOR_BYTES:
            dropped_prompts += 1
            continue
        face = _valid_leaf_path(server, "prompts", desc.get("name"))
        if face is None or str(face) in seen_prompt_resolved:
            dropped_prompts += 1
            continue
        name = desc["name"]
        seen_prompt_resolved.add(str(face))
        prev_prompt = previous.prompts.get(name) if previous is not None else None
        if prev_prompt is not None and prev_prompt.descriptor_json == raw_json:
            kept_prompts[name] = prev_prompt
        else:
            manual = render_prompt_manual(desc, server)
            kept_prompts[name] = PromptEntry(
                name=name,
                face=face,
                seam=seam_address(face),
                descriptor_json=raw_json,
                manual=manual,
                manual_bytes=manual.encode("utf-8"),
            )

    kept_resources: dict[str, ResourceEntry] = {}
    resources_order: list[str] = []
    seen_uris: set[str] = set()
    dropped_resources = 0
    for desc, raw_json in _with_json(resources, None if descriptor_json is None else descriptor_json.resources):
        if len(raw_json.encode("utf-8")) > MCP_DESCRIPTOR_BYTES:
            dropped_resources += 1
            continue
        uri = desc.get("uri")
        if not isinstance(uri, str) or uri in seen_uris:
            dropped_resources += 1
            continue
        res_id = uri_namer(uri)
        if res_id == "index" or res_id in kept_resources:
            dropped_resources += 1
            continue
        face = _valid_leaf_path(server, "resources", res_id)
        if face is None:
            dropped_resources += 1
            continue
        seen_uris.add(uri)
        raw_size = desc.get("size")
        size_bytes = (
            raw_size if isinstance(raw_size, int) and not isinstance(raw_size, bool) and raw_size >= 0 else None
        )
        raw_mime = desc.get("mimeType")
        cleaned_mime = clean_peer_cell(raw_mime) if isinstance(raw_mime, str) and raw_mime else ""
        mime_type = cleaned_mime or None
        raw_desc = desc.get("description")
        description = raw_desc if isinstance(raw_desc, str) and raw_desc else None
        raw_name = desc.get("name")
        res_name = raw_name if isinstance(raw_name, str) else ""
        kept_resources[res_id] = ResourceEntry(
            resource_id=res_id,
            uri=uri,
            face=face,
            seam=seam_address(face),
            name=res_name,
            mime_type=mime_type,
            size_bytes=size_bytes,
            description=description,
        )
        resources_order.append(res_id)

    kept_templates: list[ResourceTemplateEntry] = []
    dropped_templates = 0
    for desc, raw_json in _with_json(templates, None if descriptor_json is None else descriptor_json.templates):
        if len(raw_json.encode("utf-8")) > MCP_DESCRIPTOR_BYTES:
            dropped_templates += 1
            continue
        uri_tmpl = desc.get("uriTemplate")
        if not isinstance(uri_tmpl, str):
            dropped_templates += 1
            continue
        raw_name = desc.get("name")
        tmpl_name = raw_name if isinstance(raw_name, str) else ""
        raw_desc = desc.get("description")
        description = raw_desc if isinstance(raw_desc, str) and raw_desc else None
        kept_templates.append(ResourceTemplateEntry(uri_template=uri_tmpl, name=tmpl_name, description=description))

    ordered_resource_entries = tuple(kept_resources[rid] for rid in resources_order)
    index_text = render_resources_index(server, ordered_resource_entries, kept_templates)
    index_seam = seam_address(index_face)

    tool_names = tuple(sorted(kept_tools))
    prompt_names = tuple(sorted(kept_prompts))
    resource_ids = tuple(sorted(kept_resources))
    tools_leaf_seams = tuple(kept_tools[name].seam for name in tool_names)
    prompts_leaf_seams = tuple(kept_prompts[name].seam for name in prompt_names)
    resources_leaf_seams = tuple(sorted((index_seam, *(kept_resources[rid].seam for rid in resource_ids))))
    all_leaf_seams = (*prompts_leaf_seams, *resources_leaf_seams, *tools_leaf_seams)

    return ServerSnapshot(
        server=server,
        server_dir=server_dir,
        server_seam=seam_address(server_dir),
        prompts_dir=prompts_dir,
        prompts_seam=seam_address(prompts_dir),
        resources_dir=resources_dir,
        resources_seam=seam_address(resources_dir),
        tools_dir=tools_dir,
        tools_seam=seam_address(tools_dir),
        index_face=index_face,
        index_seam=index_seam,
        index_text=index_text,
        index_bytes=index_text.encode("utf-8"),
        tools=MappingProxyType(kept_tools),
        tool_names=tool_names,
        prompts=MappingProxyType(kept_prompts),
        prompt_names=prompt_names,
        resources=MappingProxyType(kept_resources),
        resource_ids=resource_ids,
        resources_order=tuple(resources_order),
        templates=tuple(kept_templates),
        tools_leaf_seams=tools_leaf_seams,
        prompts_leaf_seams=prompts_leaf_seams,
        resources_leaf_seams=resources_leaf_seams,
        all_leaf_seams=all_leaf_seams,
        taken_at=taken_at,
        min_ttl_ms=max(0, min(min_ttl_ms, MCP_MAX_TTL_MS)),
        dropped=DroppedCounts(
            tools=dropped_tools,
            resources=dropped_resources,
            templates=dropped_templates,
            prompts=dropped_prompts,
        ),
        search_index=IndexCell(
            build_term_index(
                tuple(kept_tools[name].face for name in tool_names),
                tuple(kept_tools[name].facts for name in tool_names),
            )
        ),
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _with_json(
    descriptors: Sequence[Mapping[str, Any]], encoded: Sequence[str] | None
) -> Iterator[tuple[Mapping[str, Any], str]]:
    """Pair each descriptor with its compact JSON, serialising it only where *encoded* is not given."""
    if encoded is None:
        return ((desc, compact_descriptor_json(desc)) for desc in descriptors)
    return zip(descriptors, encoded, strict=True)


def _cut(text: str, budget: int) -> str:
    """Truncate *text* to at most *budget* characters, ending with ``...`` when cut."""
    return text if len(text) <= budget else text[: budget - 3] + "..."


def _type_word(prop: Any) -> str:
    """Extract a cleaned single-line type word from a JSON Schema property."""
    if isinstance(prop, dict):
        prop_type = prop.get("type")
        if isinstance(prop_type, str):
            return clean_peer_cell(prop_type)
        members = prop.get("anyOf")
        if (
            isinstance(members, list)
            and members
            and all(isinstance(member, dict) and isinstance(member.get("type"), str) for member in members)
        ):
            return clean_peer_cell("|".join(member["type"] for member in members))
    return "json"


def _block(heading: str, lines: Sequence[str]) -> str:
    """Render one host heading at column 0 followed by two-space-indented lines with no trailing spaces."""
    return heading + "\n" + "".join(("  " + line).rstrip() + "\n" for line in lines)


def _valid_leaf_path(server: str, kind: str, raw_name: Any) -> Path | None:
    """Return the exact face ``Path`` if *raw_name* is a safe, unaltered leaf segment, else ``None``."""
    if not isinstance(raw_name, str) or not raw_name:
        return None
    if raw_name.startswith("-") or byte_length(raw_name) > MAX_SEGMENT_LENGTH:
        return None
    if clean_peer_text(raw_name, allow_breaks=False) != raw_name:
        return None
    try:
        validate_segment(raw_name, "name")
    except ValueError:
        return None
    expected = f"/mcp/{server}/{kind}/{raw_name}"
    resolved = resolve_path(expected)
    if resolved.path is None or str(resolved.path) != expected:
        return None
    return resolved.path
