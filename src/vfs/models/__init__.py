"""Domain models: what the VFS stores and observes.

``entry`` holds the namespace ``Entry`` plus the rows an answer holds
(``EntryRow``, ``Change``, ``GrepHit`` with its ``GrepLine``, ``SearchHit``
with its ``SearchRegion``, ``Node``, ``EdgeRow``, ``EdgeChange``);
``chunk``, ``version``, and ``edge`` are the entry-scoped metadata models,
one per table; ``rows``, ``vector``, ``versioning``, ``chunking``, and
``code_grams`` carry the supporting column, embedding, and content machinery.
"""

from vfs.models.chunk import Chunk
from vfs.models.edge import Edge
from vfs.models.entry import (
    CONTENT_KINDS,
    EDGE_ROW_MIRROR_OWNERS,
    ENTRY_OWNED_MIRRORS,
    ENTRY_ROW_MIRROR_FIELDS,
    ENTRY_ROW_MIRROR_OWNERS,
    ENTRY_ROW_QUERY_FIELDS,
    MEASURED_BODY,
    VERSION_ROW_MIRROR_OWNERS,
    Change,
    ChangeStatus,
    ContentHash,
    EdgeChange,
    EdgeRow,
    Entry,
    EntryRow,
    GrepHit,
    GrepLine,
    Node,
    Row,
    SearchHit,
    SearchRegion,
    VersionRow,
    encoded_at_creation,
)
from vfs.models.media import RENDER_STATUSES, RENDERED_STATUSES, SOURCES, RenderStatus, Source, sniff_mime
from vfs.models.version import (
    MEASURE_OFFLOAD_BYTES,
    PAYLOAD_KINDS,
    BodyMetrics,
    PayloadKind,
    Version,
    content_digest,
    line_count,
    measure_body,
    measure_bytes,
    measure_text,
)

__all__ = [
    "CONTENT_KINDS",
    "EDGE_ROW_MIRROR_OWNERS",
    "ENTRY_OWNED_MIRRORS",
    "ENTRY_ROW_MIRROR_FIELDS",
    "ENTRY_ROW_MIRROR_OWNERS",
    "ENTRY_ROW_QUERY_FIELDS",
    "MEASURED_BODY",
    "MEASURE_OFFLOAD_BYTES",
    "PAYLOAD_KINDS",
    "RENDERED_STATUSES",
    "RENDER_STATUSES",
    "SOURCES",
    "VERSION_ROW_MIRROR_OWNERS",
    "BodyMetrics",
    "Change",
    "ChangeStatus",
    "Chunk",
    "ContentHash",
    "Edge",
    "EdgeChange",
    "EdgeRow",
    "Entry",
    "EntryRow",
    "GrepHit",
    "GrepLine",
    "Node",
    "PayloadKind",
    "RenderStatus",
    "Row",
    "SearchHit",
    "SearchRegion",
    "Source",
    "Version",
    "VersionRow",
    "content_digest",
    "encoded_at_creation",
    "line_count",
    "measure_body",
    "measure_bytes",
    "measure_text",
    "sniff_mime",
]
