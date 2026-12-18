"""The operation vocabulary — every verb a filesystem can answer.

The single source of truth for op names and their dispatch classes. The
router (``vfs.base``), the permission gate (``vfs.permissions``), and the
projection table (``vfs.results.projection``) all import from here; none defines
its own copy. A verb's class decides how it is routed and gated:

    MUTATING_OPS    → write-permission check + mutation path resolution
    TWO_PATH_OPS    → source/target routing (may cross mounts → cross_mount)
    READ_OPS        → routed, no write gate
    EXEC_OPS        → routed, no write gate; executes rather than reads
    GRANT_OPS       → routed to the mount holding the path; the writing
                      ones are write-gated, and none touches a row

``cli`` is deliberately absent: it runs a line of bash whose every effect
re-enters through these ops' public methods, so every gate fires on the
real verb. It spans every mount and no storage answers it, so it is a
front, in ``FRONT_METHODS``, and not an op: it is in no capability set and
no mount can mask it. The answer's ``ops`` still names it, as ``("cli",)``.

The ``traverse`` op routes and reports as one verb: traversal only —
``outbound`` follows each edge from its source to its target, ``inbound``
follows it back, ``neighborhood`` ignores the arrow, and ``meet`` returns
the subgraph that joins the seeds — with its own hierarchical rendering.
Centrality is an index-time background process, not a query-time verb.
The envelope's ``ops`` speaks this same vocabulary; per-method
function names are retired.
"""

from __future__ import annotations

from typing import Final, Literal, NamedTuple, get_args

# One name per verb, typed so an op string is checkable at the seams that
# construct dispatch calls (the router's public methods pass literals).
# Peer-supplied op names stay plain ``str`` — ``capabilities()`` may
# advertise ops this client does not know.
Op = Literal[
    "read",
    "write",
    "edit",
    "delete",
    "restore",
    "destroy",
    "accept_body",
    "stat",
    "versions",
    "mkdir",
    "mkedge",
    "rmedge",
    "move",
    "copy",
    "chmod",
    "ls",
    "tree",
    "glob",
    "grep",
    "search",
    "traverse",
    "exec",
    "grant",
    "revoke",
    "grants",
    "set_posture",
    "add_member",
    "remove_member",
]
"""The name of one verb. A storage may declare a name that is not in this list, so a set of capabilities holds
plain strings."""

MUTATING_OPS: Final[frozenset[Op]] = frozenset(
    {
        "write",
        "edit",
        "delete",
        "restore",
        "destroy",
        "accept_body",
        "mkdir",
        "mkedge",
        "rmedge",
        "move",
        "copy",
        "chmod",
    },
)
"""Ops that mutate the backing store — write-gated at every chokepoint."""

MODE_OPS: Final[frozenset[Op]] = frozenset({"chmod"})
"""The mutations a storage serves only if it keeps a file's executable bit. A subset of ``MUTATING_OPS``."""

ACCEPT_BODY_OPS: Final[frozenset[Op]] = frozenset({"accept_body"})
"""The system-only repair mutation accepting a mismatched stored body as found. A subset of ``MUTATING_OPS``."""

ACCEPT_BODY_SYSTEM_ONLY: Final = "accept_body is reserved to the system actor"
"""Detail reported when any caller other than ``Authority.system()`` invokes ``accept_body``."""

TWO_PATH_OPS: Final[frozenset[Op]] = frozenset({"move", "copy"})
"""Mutations addressing a source and a target, routed as a pair."""


class TwoPathOperation(NamedTuple):
    """A source/destination pair for move or copy — the caller-facing input shape."""

    src: str
    dest: str


class ByteRange(NamedTuple):
    """The bytes ``[offset, offset + length)`` of a body that a ranged read asks for, counted from zero.

    ``read(path, range=ByteRange(0, 4096))`` asks for the first 4,096 bytes; a
    plain pair ``(0, 4096)`` reads the same.
    """

    offset: int
    length: int


READ_OPS: Final[frozenset[Op]] = frozenset(
    {"read", "stat", "versions", "ls", "tree", "glob", "grep", "search", "traverse"},
)
"""Ops that only observe — they must keep working on read-only mounts."""

ListingOp = Literal["ls", "tree", "glob"]
"""The listing ops that support cursor pagination with ``after`` and ``limit``."""

LISTING_OPS: Final[frozenset[ListingOp]] = frozenset(get_args(ListingOp))
"""The listing ops that support cursor pagination (``ls``, ``tree``, ``glob``)."""

EXEC_OPS: Final[frozenset[Op]] = frozenset({"exec"})
"""Ops that execute a capability — not a namespace mutation, not a read."""

GRANT_OPS: Final[frozenset[Op]] = frozenset({"grant", "revoke", "grants", "set_posture", "add_member", "remove_member"})
"""Ops over the grant and membership rows — who may see and write what."""

GRANT_WRITE_OPS: Final[frozenset[Op]] = GRANT_OPS - {"grants"}
"""The grant ops that change a row; ``grants`` only lists."""

WRITE_GATED_OPS: Final[frozenset[Op]] = MUTATING_OPS | GRANT_WRITE_OPS
"""Every op a read-only mount refuses: the mutations and the grant writes."""

DESTRUCTIVE_OPS: Final[frozenset[Op]] = frozenset({"delete", "destroy", "move", "write", "edit", "revoke", "rmedge"})
"""Write-gated verbs that can delete, remove, or overwrite stored state."""

KEYED_OPS: Final[frozenset[Op]] = frozenset(
    {"write", "edit", "mkdir", "delete", "restore", "copy", "move", "mkedge", "rmedge", "grant", "revoke"}
)
"""The verbs a caller may send with a ``request_key``, so that the same call sent again after it committed gets its
first answer back.
Listed, never derived: ``set_posture``, ``run``, ``destroy`` and the membership verbs take no key."""

ReplayShape = Literal["idempotent", "recognisable", "applies_twice"]
"""How a write-gated verb behaves when sent twice without a ``request_key``."""


class ReplayAnswer(NamedTuple):
    """One keyless replay form's expected second-send outcome and exact ``data`` key set."""

    form: str
    status: Literal["created", "updated", "unchanged"] | None = None
    kind: str | None = None
    severity: Literal["error", "warning", "info"] | None = None
    data: frozenset[str] = frozenset()
    applies_twice: bool = False


class Replay(NamedTuple):
    """The keyless replay contract of one write-gated verb across its call forms."""

    shape: ReplayShape
    answers: tuple[ReplayAnswer, ...]


_OCCUPANT_FILE_KEYS: Final[frozenset[str]] = frozenset({"kind", "version", "vid", "content_hash"})
_OCCUPANT_DIR_KEYS: Final[frozenset[str]] = frozenset({"kind", "version", "vid"})

REPLAY: Final[dict[Op, Replay]] = {
    "write": Replay(
        "applies_twice",
        (
            ReplayAnswer("plain", status="unchanged"),
            ReplayAnswer("if_vid", status="unchanged"),
            ReplayAnswer("if_absent", kind="vfs.exists", severity="error", data=_OCCUPANT_FILE_KEYS),
            ReplayAnswer("append", status="updated", applies_twice=True),
        ),
    ),
    "edit": Replay(
        "applies_twice",
        (
            ReplayAnswer("old_gone", kind="vfs.invalid", severity="error", data=frozenset({"new_present"})),
            ReplayAnswer("new_holds_old", status="updated", applies_twice=True),
            ReplayAnswer("if_vid", kind="vfs.conflict", severity="error", data=frozenset({"version", "vid"})),
        ),
    ),
    "mkdir": Replay(
        "recognisable",
        (
            ReplayAnswer("plain", kind="vfs.exists", severity="error", data=_OCCUPANT_DIR_KEYS),
            ReplayAnswer("exist_ok", status="unchanged"),
        ),
    ),
    "delete": Replay(
        "recognisable",
        (
            ReplayAnswer(
                "plain",
                kind="vfs.not_found",
                severity="error",
                data=frozenset({"vfs.trashed", "vfs.deleted_at", "vfs.trash_path"}),
            ),
            ReplayAnswer(
                "if_vid",
                kind="vfs.not_found",
                severity="error",
                data=frozenset({"vfs.trashed", "vfs.deleted_at", "vfs.trash_path"}),
            ),
        ),
    ),
    "restore": Replay(
        "recognisable",
        (ReplayAnswer("plain", kind="vfs.exists", severity="error", data=_OCCUPANT_FILE_KEYS),),
    ),
    "destroy": Replay(
        "idempotent",
        (
            ReplayAnswer("trash_view"),
            ReplayAnswer("path", kind="vfs.not_found", severity="error"),
        ),
    ),
    "accept_body": Replay("idempotent", (ReplayAnswer("plain", status="unchanged"),)),
    "chmod": Replay("idempotent", (ReplayAnswer("plain", status="unchanged"),)),
    "copy": Replay(
        "recognisable",
        (
            ReplayAnswer(
                "plain",
                kind="vfs.exists",
                severity="error",
                data=frozenset({"vfs.target", *_OCCUPANT_FILE_KEYS}),
            ),
            ReplayAnswer("replace", status="unchanged"),
        ),
    ),
    "move": Replay(
        "recognisable",
        (
            ReplayAnswer("plain", kind="vfs.not_found", severity="error", data=frozenset({"vfs.target", "dest"})),
            ReplayAnswer("replace", kind="vfs.not_found", severity="error", data=frozenset({"vfs.target", "dest"})),
        ),
    ),
    "mkedge": Replay("idempotent", (ReplayAnswer("plain", status="updated"),)),
    "rmedge": Replay(
        "idempotent",
        (ReplayAnswer("plain", kind="vfs.not_found", severity="warning", data=frozenset({"edge_type", "vfs.target"})),),
    ),
    "grant": Replay("idempotent", (ReplayAnswer("plain"),)),
    "revoke": Replay(
        "idempotent",
        (ReplayAnswer("plain", kind="vfs.not_found", severity="warning", data=frozenset({"principal_id"})),),
    ),
    "set_posture": Replay("idempotent", (ReplayAnswer("plain"),)),
    "add_member": Replay("idempotent", (ReplayAnswer("plain"),)),
    "remove_member": Replay(
        "idempotent",
        (
            ReplayAnswer(
                "plain", kind="vfs.not_found", severity="warning", data=frozenset({"group_id", "principal_id"})
            ),
        ),
    ),
}
"""Keyless second-send contract for every verb in ``WRITE_GATED_OPS``.

Secondary ``if_vid`` / ``if_dest_vid`` combinations (``copy(replace=True, if_dest_vid=...)``,
``copy(replace=True, if_dest_vids=...)``, and ``write(append=True, if_vids=...)``) answer
``vfs.conflict`` rather than ``unchanged`` or ``updated`` once the first send advances the version.
``destroy(path)`` answers ``vfs.not_found`` when one tombstone stood at that
path; when multiple tombstones share a path, a second send destroys the
next-most-recent tombstone.
"""

IDEMPOTENT_OPS: Final[frozenset[Op]] = frozenset(op for op, row in REPLAY.items() if row.shape == "idempotent")
"""Write-gated verbs whose default keyless form succeeds without applying twice."""

DEVELOPER_OPS: Final[frozenset[Op]] = frozenset(
    {"destroy", "accept_body", "set_posture", "add_member", "remove_member"}
)
"""Developer-plane ops: never registered on any agent-facing tool surface
(MCP serve, CLI) — Python-API only. Destroy removes for good; agents only delete.
Posture and group membership shape a whole mount's policy, so they stay
with the operator too."""

ALL_OPS: Final[frozenset[Op]] = MUTATING_OPS | READ_OPS | EXEC_OPS | GRANT_OPS
"""Every routed op. The drift test pins the router's public surface to this."""

AGENT_OPS: Final[frozenset[Op]] = ALL_OPS - DEVELOPER_OPS
"""Every routed op eligible for an agent-facing MCP tool surface (never ``DEVELOPER_OPS`` and never ``cli``)."""

MANAGEMENT_METHODS: Final[frozenset[str]] = frozenset(
    {
        "add_mount",
        "remove_mount",
        "update_mount",
        "install_extensions",
        "close",
        "locate",
        "locate_edge",
        "open_mounts",
        "session",
        "sessions",
        "remove_session",
        "add_mcp",
        "remove_mcp",
        "remove_tool",
    }
)
"""The router's public coroutines that manage the mount tree, a mount's storage, connected MCP servers, the host's
tools, or sessions, and route no op."""

FRONT_METHODS: Final[frozenset[str]] = frozenset({"cli"})
"""The router's public coroutines that run other ops on a caller's behalf, each through their
public methods; no storage answers one. With the ops and the management methods they are the
router's whole public surface, ``ALL_OPS | MANAGEMENT_METHODS | FRONT_METHODS``, and the sync
facade mirrors all three."""

LINE_METHODS: Final[frozenset[str]] = frozenset({"exec_streams", "exec_takes_input"})
"""Router coroutines called only by a shell line's host: neither ops nor exported verbs, and not mirrored on the
blocking face."""

# ---------------------------------------------------------------------------
# The ladder — the rung each verb needs
# ---------------------------------------------------------------------------

Rung = Literal["none", "list", "read", "add", "contribute", "read_write"]
"""A rung of the permission ladder. Each rung includes every one below it:
``list`` names a row (path and kind), ``read`` reads it, ``add`` creates
beneath a prefix, appends to any file and otherwise alters only one's own
rows, ``contribute`` also overwrites and edits anyone's, ``read_write``
trashes, moves and grants."""

RUNGS: Final[tuple[Rung, ...]] = get_args(Rung)
"""The ladder in order, lowest first — the rank of a rung is its index here."""


class Needs(NamedTuple):
    """The rungs one verb needs: on its target, on a fresh name it mints, on a row it passes, or on a replaced file.

    ``primary`` judges an occupied target (the owner floor riding for a
    mutation); ``create`` judges a fresh name and a directory a creation
    adopts; ``passing`` judges a row the verb reads without changing — a
    copy's source, an edge's target, a walk's node; ``replaced`` judges a
    live file a replacing transfer removes or overwrites at its destination.
    """

    primary: Rung
    create: Rung | None = None
    passing: Rung | None = None
    replaced: Rung | None = None


VERB_RUNGS: Final[dict[Op, Needs]] = {
    "read": Needs("read"),
    "stat": Needs("list"),
    "versions": Needs("read"),
    "ls": Needs("list"),
    "tree": Needs("list"),
    "glob": Needs("list"),
    "grep": Needs("read"),
    "search": Needs("read"),
    "traverse": Needs("read", passing="list"),
    "write": Needs("contribute", create="add"),
    "edit": Needs("contribute"),
    "chmod": Needs("contribute"),
    "mkdir": Needs("contribute", create="add"),
    "delete": Needs("read_write"),
    "restore": Needs("read_write", create="read_write"),
    "move": Needs("read_write", create="add", replaced="read_write"),
    "copy": Needs("read_write", create="add", passing="read", replaced="contribute"),
    "mkedge": Needs("contribute", passing="list"),
    "rmedge": Needs("contribute", passing="list"),
    "grant": Needs("read_write"),
    "revoke": Needs("read_write"),
    "set_posture": Needs("read_write"),
    "grants": Needs("read"),
    "exec": Needs("read"),
    "destroy": Needs("read_write"),
    "accept_body": Needs("read_write"),
    "add_member": Needs("read_write"),
    "remove_member": Needs("read_write"),
}
"""The one verb-to-rung table: every gate and view reads its rung here and carries no literal.

The listing verbs name rows at ``list`` and show each row's fields by
the rung the caller holds on it; ``grep`` and ``search`` search only what
the caller reads; a walk passes nodes at ``list`` and returns contents
at ``read``. A mutation judges a fresh name at ``create`` and an
occupied row at ``primary`` or by the owner floor; a name that holds
only deleted rows is a fresh name. ``grants`` lists at ``read``; the
developer-plane verbs sit at ``read_write``. ``exec`` sits at ``read``,
the floor every kind of thing that runs shares: a storage that serves
``exec`` judges its caller itself, and a tool's rung is its server's.
"""

ADDITIVE_WRITE: Final[Needs] = Needs("add", create="add")
"""The rungs of a write that replaces no stored byte: one that only creates, and one that only appends.

Neither can widen what its caller may destroy, so an occupied target is
judged at ``add``. A create-only write never lands on an occupant, and
its caller hears ``exists``, the true answer, where ``contribute`` would
have refused it with ``permission_denied``. An append adds after the
last byte, and the body it found is kept as a version.
"""

# Grep option vocabularies — shared by the router, the storage protocols,
# and the CLI grammar when it lands.
CaseMode = Literal["sensitive", "insensitive", "smart"]
"""How ``grep`` treats letter case. ``smart`` ignores case unless the pattern has an upper-case letter."""

GrepOutputMode = Literal["lines", "files", "count"]
"""What ``grep`` returns. The matching lines, the files that hold a match, or the number of matches in each file."""

AuthoredProvenance = Literal["user", "agent", "system"]
"""Who ``mkedge`` says made its edges: a person, an agent, or the system. ``extracted`` is reserved to ``rebuild``."""

SCAN_TIER_BUDGET: Final = 25_000
"""The candidate cap shared by the ``grep`` and ``search`` verbs' scan tier and the shell's scan gate."""

# The graph walk's defaults, carried by the verb's signature and by the
# params table alike: the gate never substitutes a schema default.
TRAVERSE_DEPTH_DEFAULT: Final = 1
TRAVERSE_LIMIT_DEFAULT: Final = 128

TRAVERSE_METHODS: Final[frozenset[str]] = frozenset({"inbound", "outbound", "neighborhood", "meet"})
"""Graph traversal vocabulary — the only methods the ``traverse`` verb accepts.

``outbound`` follows each edge from its ``source`` to its ``target`` (the
direction ``mkedge`` was given), ``inbound`` follows it from ``target``
back to ``source``, ``neighborhood`` follows both, and ``meet`` returns the
subgraph that joins the seeds.
"""


LOGGED_TEXT: Final[dict[Op, frozenset[str]]] = {
    "add_member": frozenset({"group", "member"}),
    "glob": frozenset({"pattern", "case_mode", "kind"}),
    "grant": frozenset({"principal", "level"}),
    "grep": frozenset({"pattern", "case_mode", "output_mode"}),
    "mkedge": frozenset({"edge_type", "provenance"}),
    "remove_member": frozenset({"group", "member"}),
    "revoke": frozenset({"principal"}),
    "rmedge": frozenset({"edge_type"}),
    "search": frozenset({"query"}),
    "set_posture": frozenset({"posture"}),
    "traverse": frozenset({"method"}),
}
"""Per-op ``str`` parameters whose values the call log records as bounded text.

Every ``str`` parameter not listed here defaults to being recorded by its
character length alone so an undeclared parameter can never copy a body.
"""

SIZED_TEXT: Final[dict[Op, frozenset[str]]] = {
    "edit": frozenset({"old", "new"}),
    "write": frozenset({"content"}),
}
"""Per-op ``str`` parameters that carry file bodies and are recorded by character length alone."""
