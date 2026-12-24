"""SDK-free reply decoding, peer-text cleaning, block bounds, and session-folder line rendering.

Every item of an MCP ``tools/call`` reply's ``content`` list is converted into
SDK-free records by the transport/owner layer before reaching this module so
reply rendering, base64 validation, media-type sanitization, and output sizing
stay independent of the optional ``mcp`` extra.

This module is not public.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final

from vfs.mcp_servers.snapshot import clean_peer_text
from vfs.results import ErrorKind, SavedBlock
from vfs.session_folders import block_output_path, new_output_stem
from vfs.tool_input import TOOL_OUTPUT_BYTES

if TYPE_CHECKING:
    from collections.abc import Sequence

MCP_BLOCK_LIMIT: Final = 1_024
"""Maximum number of content blocks accepted from a single connected-server tool reply."""

# Exact media-type grammar (re.fullmatch rejects trailing newlines and parameters).
_MEDIA_TYPE_RE: Final = re.compile(r"[a-z0-9!#$&^_.+-]{1,63}/[a-z0-9!#$&^_.+-]{1,63}")

# Fixed file-extension table for validated binary block media types; all others map to "bin".
_EXTENSION_BY_MEDIA: Final[dict[str, str]] = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/gif": "gif",
    "image/webp": "webp",
    "image/svg+xml": "svg",
    "audio/wav": "wav",
    "audio/mpeg": "mp3",
    "audio/ogg": "ogg",
    "application/pdf": "pdf",
    "application/json": "json",
}

_UNREADABLE_DETAIL: Final = "the server's reply could not be read"


# ---------------------------------------------------------------------------
# SDK-free raw reply records and parsed reply structures
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TextReplyBlock:
    """One text or embedded-text content item from a tool reply."""

    text: str


@dataclass(frozen=True, slots=True)
class BytesReplyBlock:
    """One base64-encoded binary content item (image, audio, or embedded blob resource)."""

    index: int
    media_type: str | None
    data_b64: str


@dataclass(frozen=True, slots=True)
class LinkReplyBlock:
    """One ``ResourceLink`` item from a tool reply (printed only, never fetched)."""

    uri: str
    name: str


@dataclass(frozen=True, slots=True)
class UnknownReplyBlock:
    """Placeholder for an unrecognized block kind that forces refusal of the whole reply."""


ReplyBlock = TextReplyBlock | BytesReplyBlock | LinkReplyBlock | UnknownReplyBlock


@dataclass(frozen=True, slots=True)
class RawToolReply:
    """SDK-free extraction of one ``CallToolResult`` ready for cleaning and rendering."""

    blocks: tuple[ReplyBlock, ...]
    structured_content: Any
    is_error: bool


@dataclass(frozen=True, slots=True)
class PendingBlock:
    """One validated and decoded binary block awaiting optional persistence in a session folder."""

    index: int
    media_type: str
    ext: str
    data: bytes


@dataclass(frozen=True, slots=True)
class ParsedToolReply:
    """Validated reply items in original order: ready text strings and decoded :class:`PendingBlock` items."""

    items: tuple[str | PendingBlock, ...]
    blocks: tuple[PendingBlock, ...]
    decoded_bytes: int
    text_bytes: int
    is_error: bool


@dataclass(frozen=True, slots=True)
class ReplyRefusal:
    """Classification of a reply rejected for malformed data or output-bound overrun."""

    error_kind: ErrorKind
    exit_code: int
    detail: str


@dataclass(frozen=True, slots=True)
class PlannedBlockSave:
    """Pre-computed file paths for every binary block of one reply, sharing one random output stem."""

    paths: tuple[str, ...]
    blocks: tuple[PendingBlock, ...]
    saved_entries: tuple[SavedBlock, ...]


# ---------------------------------------------------------------------------
# Media-type normalization, parsing, and line rendering
# ---------------------------------------------------------------------------


def normalize_media_type(raw: str | None) -> str:
    """Sanitize *raw* to a lowercase ``type/subtype`` token or ``application/octet-stream``.

    Splits on the first ``;`` and strips horizontal spaces/tabs only so a trailing
    line break is rejected by ``re.fullmatch``.
    """
    if not isinstance(raw, str):
        return "application/octet-stream"
    candidate = raw.lower().partition(";")[0].strip(" \t")
    return candidate if _MEDIA_TYPE_RE.fullmatch(candidate) is not None else "application/octet-stream"


def extension_for_media_type(media_type: str) -> str:
    """Return the fixed filename extension for validated *media_type*, defaulting to ``bin``."""
    return _EXTENSION_BY_MEDIA.get(media_type, "bin")


def parse_tool_reply(
    raw: RawToolReply,
    *,
    block_limit: int = MCP_BLOCK_LIMIT,
    output_limit: int = TOOL_OUTPUT_BYTES,
) -> ParsedToolReply | ReplyRefusal:
    """Clean, base64-decode, and bound *raw* without writing any files.

    A binary block whose encoded length already shows that its decoded bytes
    would pass *output_limit* is refused, 137, before it is decoded, so an
    oversized block is never decoded in full only to be dropped; such a block
    answers 137 whether or not its base64 is valid.
    """
    if len(raw.blocks) > block_limit:
        return ReplyRefusal(
            error_kind=ErrorKind.budget_exhausted,
            exit_code=137,
            detail=f"reply exceeds {block_limit} blocks",
        )

    items: list[str | PendingBlock] = []
    blocks: list[PendingBlock] = []
    text_bytes = 0
    decoded_bytes = 0

    if not raw.blocks:
        if raw.structured_content is not None:
            try:
                encoded_json = json.dumps(
                    raw.structured_content,
                    separators=(",", ":"),
                    ensure_ascii=False,
                    allow_nan=False,
                )
            except (TypeError, ValueError):
                return ReplyRefusal(error_kind=ErrorKind.backend_unavailable, exit_code=1, detail=_UNREADABLE_DETAIL)
            cleaned = clean_peer_text(encoded_json, allow_breaks=True) + "\n"
            text_bytes += len(cleaned.encode("utf-8"))
            if text_bytes > output_limit:
                return _over_output_limit(output_limit)
            items.append(cleaned)
        return ParsedToolReply(
            items=tuple(items),
            blocks=(),
            decoded_bytes=0,
            text_bytes=text_bytes,
            is_error=raw.is_error,
        )

    for block in raw.blocks:
        if isinstance(block, TextReplyBlock):
            cleaned = clean_peer_text(block.text, allow_breaks=True)
            if not cleaned.endswith("\n"):
                cleaned += "\n"
            text_bytes += len(cleaned.encode("utf-8"))
            if text_bytes + decoded_bytes > output_limit:
                return _over_output_limit(output_limit)
            items.append(cleaned)
            continue

        if isinstance(block, LinkReplyBlock):
            uri = clean_peer_text(block.uri, allow_breaks=False)
            name = clean_peer_text(block.name, allow_breaks=False)
            line = f"[link: {uri} {name}]\n"
            text_bytes += len(line.encode("utf-8"))
            if text_bytes + decoded_bytes > output_limit:
                return _over_output_limit(output_limit)
            items.append(line)
            continue

        if isinstance(block, BytesReplyBlock):
            media_type = normalize_media_type(block.media_type)
            ext = extension_for_media_type(media_type)
            # Valid base64 of n characters decodes to at least 3n/4 - 2 bytes, so refuse before decoding.
            if text_bytes + decoded_bytes + (len(block.data_b64) * 3) // 4 - 2 > output_limit:
                return _over_output_limit(output_limit)
            try:
                data = base64.b64decode(block.data_b64, validate=True)
            except (binascii.Error, ValueError):
                return ReplyRefusal(error_kind=ErrorKind.backend_unavailable, exit_code=1, detail=_UNREADABLE_DETAIL)
            decoded_bytes += len(data)
            if text_bytes + decoded_bytes > output_limit:
                return _over_output_limit(output_limit)
            pending = PendingBlock(index=block.index, media_type=media_type, ext=ext, data=data)
            items.append(pending)
            blocks.append(pending)
            continue

        return ReplyRefusal(error_kind=ErrorKind.backend_unavailable, exit_code=1, detail=_UNREADABLE_DETAIL)

    return ParsedToolReply(
        items=tuple(items),
        blocks=tuple(blocks),
        decoded_bytes=decoded_bytes,
        text_bytes=text_bytes,
        is_error=raw.is_error,
    )


def plan_block_save(folder: str, blocks: Sequence[PendingBlock]) -> PlannedBlockSave:
    """Allocate one random output stem and compute every binary block's target path and :class:`SavedBlock`."""
    stem = new_output_stem()
    paths: list[str] = []
    entries: list[SavedBlock] = []
    for block in blocks:
        path = block_output_path(folder, stem, block.index, block.ext)
        paths.append(path)
        entries.append(SavedBlock(index=block.index, media_type=block.media_type, bytes=len(block.data), path=path))
    return PlannedBlockSave(paths=tuple(paths), blocks=tuple(blocks), saved_entries=tuple(entries))


def render_reply_stream(
    parsed: ParsedToolReply,
    *,
    saved_paths: Sequence[str] | None,
    save_failed: bool = False,
    output_limit: int = TOOL_OUTPUT_BYTES,
) -> str | ReplyRefusal:
    """Assemble the final reply stream text and verify the combined byte budget including block lines."""
    parts: list[str] = []
    block_pos = 0
    for item in parsed.items:
        if isinstance(item, str):
            parts.append(item)
            continue
        if saved_paths is not None:
            line = f"[{item.media_type}, {len(item.data)} bytes, saved in {saved_paths[block_pos]}]\n"
        elif save_failed:
            line = f"[{item.media_type}, {len(item.data)} bytes, not kept: the save failed]\n"
        else:
            line = f"[{item.media_type}, {len(item.data)} bytes, not kept: this call has no session folder]\n"
        block_pos += 1
        parts.append(line)
    text = "".join(parts)
    if len(text.encode("utf-8")) + parsed.decoded_bytes > output_limit:
        return _over_output_limit(output_limit)
    return text


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _over_output_limit(output_limit: int) -> ReplyRefusal:
    """Build the status-137 ``vfs.budget_exhausted`` refusal for an oversized reply."""
    return ReplyRefusal(
        error_kind=ErrorKind.budget_exhausted,
        exit_code=137,
        detail=f"reply exceeds {output_limit} bytes",
    )
