"""AsyncVirtualFileSystem is the :term:`kernel` of VFS. It sends each call to the storage that holds the path.

The kernel is the file system that a caller holds. It keeps one table of mounts. A :term:`mount` attaches
a storage backend at a path, and never another kernel. The kernel's own storage is the mount at ``/``.
Every path belongs to exactly one mount, the deepest one at or above it. One kernel is one file tree and
one layer of policy. Linux has the same shape, where a mount names a superblock and the VFS layer exists
once.

```python
fs = AsyncVirtualFileSystem()
await fs.add_mount(InMemoryStorage(), "/data")
await fs.write(path="/data/a.txt", content="hello")
```

The shape of the file tree is stored and never made up. A mount point is an ordinary empty directory,
stored by whichever storage holds the path above it. The mount itself lives only in the table. One kernel
joins another only through storage, as a storage backend that wraps a kernel or reaches one over a wire.
This package ships no such backend yet.

Every public verb takes the same steps.

- It checks its arguments.
- It finds the mount that holds the path.
- It asks the gate. The gate is the two checks the kernel makes before a storage is called. The first is
  the mount's capabilities, which are the operations its storage declares, less the ones its mounter
  masked. The second is every permission map from ``/`` down to the mount. A permission map says which
  paths are read-only, and the most restrictive map wins.
- It calls the storage, through one method.
- On the way out it puts the mount's path back in front of each path, and it drops the rows that a deeper
  mount hides. A listing shows the root of the mounted storage at each mount point.

The gate does not know who is calling. The storage decides who may see or change a row, from the authority
the kernel hands it. A call that names no authority runs as the kernel's default authority, or else as the
anonymous caller.

A verb returns a :class:`~vfs.results.Rows` and never raises for a refusal. The refusal is carried on
the result. ``add_mount``, ``remove_mount``, ``update_mount`` and ``close`` manage the table, and they
raise. They are not part of the storage protocol, so no verb that a storage runs can change a mount table.
A mount change still passes the gate, as the write it is at its mount point.

A path enters a public method as a plain ``str``. It is checked once and becomes a
:class:`~vfs.paths.Path`, and everything below carries that type. Any path that a storage method receives
has already been checked.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import threading
from collections import Counter
from collections.abc import Iterable, Mapping
from contextvars import Context, ContextVar, Token
from dataclasses import dataclass, replace
from functools import partial
from typing import TYPE_CHECKING, Any, Final, Generic, Literal, NamedTuple, TypeVar

from pydantic import ValidationError

from vfs import decisions, judging, steps
from vfs.authority import (
    Authority,
    caller_for,
    effective_caller,
    owner_refusal,
    runs_anonymous,
    warn_if_system_default,
)
from vfs.call_ids import current_session, no_session_scope, note_current_mount
from vfs.call_log import LOG_LIFETIME, CallLog, logged_as, logs_calls, validate_log_options
from vfs.caller_rights import shown_rights
from vfs.catalogue import (
    BIN_HEAD,
    Catalogue,
    LeftToolTasks,
    ShippedWord,
    ToolExecRuntime,
    answer_bin_exec,
    answer_bin_takes_stdin,
    callable_by,
    differing,
    shipped_catalogue,
    words_held,
)
from vfs.cursor import Cursor
from vfs.deadline import (
    WALL_TIME_BUDGET,
    Deadline,
    ReadBudget,
    clock_millis,
    current_exec_depth,
    current_read_budget,
    current_row_ceiling,
    current_stored_path_budget,
    current_verb_ceilings,
    exec_depth,
    read_budget,
    stored_path_budget,
)
from vfs.decisions import Policy, PolicySet
from vfs.embedding.provider import EmbeddingProvider
from vfs.exceptions import MountError, VFSError, raise_lone_or_group
from vfs.fanout import (
    ScopePlan,
    merge_scope_skips,
    meta_pattern_path,
    planned_scope,
    scope_argument,
    scope_skips,
    strip_live_meta_residuals,
    trash_scope_plan,
)
from vfs.kernel_store.forks import fork_session
from vfs.kernel_store.rewinds import rewind_turns
from vfs.kernel_store.sessions import (
    SESSION_TOUCH,
    OpenedSession,
    SessionEndings,
    change_audience,
    end_sessions,
    life_of,
    live_lives,
    open_session,
    remove_session,
    sessions_page,
)
from vfs.kernel_store.stamps import STAMP_TRIMS, STAMPS, StampMeter
from vfs.kernel_store.store import KernelStore, KernelStoreUnavailable, store_for_root
from vfs.kernel_store.turns import SESSION_NOT_STORED, keep_line_state, line_state, start_turn, turns_page
from vfs.listing import SCOPED_REFINE_GUIDANCE, MountListing, PathFilters, gather_settled, skip_record
from vfs.manual_search import HeadSearch, ManualVectors, QueryVector, ServerBudget
from vfs.mcp_servers import (
    MCP_HEAD,
    CallerPool,
    McpExecRuntime,
    McpRegistry,
    PlannedBlockSave,
    ServerOwner,
    answer_mcp_batch,
    answer_mcp_exec,
    answer_mcp_fanout,
    answer_mcp_read,
    answer_mcp_search,
    answer_mcp_takes_stdin,
)
from vfs.models import Change, Edge, EdgeChange, Entry, EntryRow, GrepHit
from vfs.mounts import (
    EdgeLocation,
    Kernel,
    Location,
    Mount,
    MountJudgement,
    OpenMount,
    Removals,
    admits_refusal,
    closed_error,
    gated_rel,
    invalid_path_error,
    mount_table_refusal,
    normalize_mount_path,
    open_mount_of,
    replay_lookup,
    replay_refusal,
    require_gate_allows,
    require_judgement_stands,
    require_mount,
    require_mount_rights,
    require_mount_site,
    require_no_deeper_mount,
    require_posture_kept,
    require_storage,
    set_mount_posture,
    transfer_replace_refusal,
    validate_deny_ops,
    validate_posture,
    version_read_refusal,
)
from vfs.offload import TOOL_WORKERS, ToolPlaces, judge_rows, measured_entry, offload_pool, wall_truncation
from vfs.ops import (
    ACCEPT_BODY_SYSTEM_ONLY,
    MUTATING_OPS,
    TRAVERSE_DEPTH_DEFAULT,
    TRAVERSE_LIMIT_DEFAULT,
    VERB_RUNGS,
    AuthoredProvenance,
    ByteRange,
    CaseMode,
    GrepOutputMode,
    TwoPathOperation,
)
from vfs.pairs import coerce_pairs, cross_copy_refusal, plan_two_path, run_cross_groups
from vfs.params import normalize_columns, param_violation
from vfs.paths import (
    DESTROY_ADDRESS,
    MAX_STORED_PATH_LENGTH,
    METADATA_ROOT,
    ROOT,
    TRASH_ROOT,
    TRASH_VIEW,
    VIEW_ROOT_NAMES,
    Path,
    beneath_home,
    byte_length,
    check_mount_target_path,
    is_face_trash_path,
    is_meta_path,
    is_trash_path,
    rebase_face_path,
    reserved_root_name,
    resolve_path,
    resolve_seam_address,
    seam_trash_address,
    strip_face_trash_head,
    strip_trash_head,
    trash_address,
    trash_path_of,
    view_name,
    view_root_of,
)
from vfs.pattern_matching import PatternError, ScopeChannel, compile_gates, expand_channel, folds
from vfs.permissions import (
    Permission,
    PermissionLayer,
    PermissionMap,
    check_writable_composed,
    coerce_permissions,
    reaches_beneath,
)
from vfs.preconditions import Site, required_by_mount, routed_vids, single_or_batch, vids_unissued
from vfs.programs.image import image_path
from vfs.programs.store import downloaded_programs
from vfs.programs.words import run_program, served_words
from vfs.rerank import BM25Rerank, Reranker, fanout_depth, merge_ranked
from vfs.results import (
    ANSWERS,
    A,
    ErrorKind,
    Grants,
    Graph,
    Outcome,
    Ranking,
    ResultError,
    Rows,
    Run,
    Versions,
    as_answer,
    classified,
    kind_family,
    refused,
    validation_message,
)
from vfs.results.execution import (
    REPLY_CHARACTERS,
    STREAMS,
    ExecStreams,
    SavedStream,
    Stream,
    reply_cut,
    run_of,
    stream_hint,
    with_cut,
    writes_from_run,
)
from vfs.results.kinds import Severity
from vfs.rewind import PREVIEW_ALONE, RewindKernel, rewind_files
from vfs.session import AsyncSession
from vfs.session_folders import (
    SESSION_FOLDER_SLICE,
    beneath_tmp,
    new_output_stem,
    output_path,
    session_temp_path,
    with_folder_hint,
)
from vfs.session_guard import SessionGuard
from vfs.session_ids import check_session_id, check_turn_id, new_session_id, session_error
from vfs.session_records import (
    SESSION_LIFETIME,
    AudienceChange,
    EndingByLife,
    EndingByName,
    SessionPage,
    SessionRef,
    audience_refusal,
    check_fork,
    checked_lifetime,
    checked_page,
    checked_removal,
    not_found,
    session_caller,
    system_alone,
    use_window,
)
from vfs.shell.host import (
    SHELL_NAME,
    START_STATE,
    line_refusal,
    refused_line,
    router_lines,
    run_cli,
    run_script_streams,
    run_session_cli,
    run_stored_script_streams,
    start_environment,
)
from vfs.steps import STEPS, Mutation
from vfs.storage import (
    StorageBackend,
    SupportsClose,
    SupportsHolds,
    SupportsHomes,
    SupportsInstallExtensions,
    SupportsRecordPlace,
    SupportsSessionChanges,
    SupportsSessionFolders,
    SupportsToolEntries,
    TransportError,
)
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.dispatch import dispatch_storage
from vfs.storage.replace import EditOperation
from vfs.storage.session_changes import CONFIRM_DEADLINE, REWIND_UNDOES, Filing, records_changes
from vfs.tool_edges import (
    ToolEnd,
    Tools,
    anchor_entries,
    at_face,
    end_in_view,
    prove_seeds,
    prove_tool_ends,
    shown_walk,
    tool_seam,
)
from vfs.tool_input import TOOL_INPUT_BYTES, input_budget_run
from vfs.tools import TOOLS_LOGGER, CompiledTool
from vfs.turns import decode_shell_state, encode_shell_state
from vfs.views import (
    GrepViewOptions,
    answer_view_batch,
    answer_view_fanout,
    answer_view_read,
    row_ceiling_warning,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine, Generator, Sequence
    from collections.abc import Set as AbstractSet
    from datetime import timedelta
    from os import PathLike

    from vfs.call_ids import SessionLabel
    from vfs.credentials import Credential, CredentialStore
    from vfs.kernel_store import Transaction
    from vfs.kernel_store.behind import BehindKind
    from vfs.mounts import AskStorage
    from vfs.ops import Op, Rung
    from vfs.paths import ObjectKind
    from vfs.session_records import Rewind, SessionScope
    from vfs.shell.scripts import FirstLine
    from vfs.storage import FolderLeft
    from vfs.storage.grants import GrantLevel, Posture
    from vfs.tools import Tool
    from vfs.turns import Turn, TurnPage
    from vfs.vid import Vid, VidOrAbsent

_log: Final = logging.getLogger(__name__)

# The kinds that say a storage failed rather than refused, for which a retry may succeed; unavailable's children too.
_STORAGE_FAILURES: Final = frozenset({ErrorKind.timeout, ErrorKind.cancelled, ErrorKind.internal})

TOOLS_START_WAIT_MS: Final = 1000
"""How long a call that can see ``/bin`` waits on its process's start before it is answered from what is stored."""

TOOLS_RETRY_SECONDS: Final = 60
"""How long a start that failed waits before the next call that can see ``/bin`` tries it again."""
# The words of exec at a tool's entry whose function this process does not hold.
_NOT_IN_THIS_PROCESS: Final = "the tool is not available in this process"
# The words of a refusal beneath /bin on a root storage that keeps no tool entries.
_NO_TOOLS_KEPT: Final = "no tool is kept by this file system's root storage"
# What exec asks of a path beneath /bin as its caller: its kind and whether the caller may read it.
_EXEC_SEEN_COLUMNS: Final = frozenset({"kind", "can_read"})

# How many more kernels the current request may enter. One is spent per
# kernel entered and never per mount.
_hop_budget: ContextVar[int | None] = ContextVar("vfs_hop_budget", default=None)

# Single-path mutations whose addressed site the EBUSY guard protects:
# delete removes it, restore lands on it, destroy removes what was deleted there.
_BUSY_GUARDED_OPS: frozenset[Op] = frozenset({"delete", "restore", "destroy"})

# Read verbs that the router answers directly for root views (/dev, /mcp, /proc, /trash).
_VIEW_READ_OPS: Final[frozenset[Op]] = frozenset({"read", "stat", "ls", "tree", "versions", "traverse"})

# The four view roots probed once per root storage for shadowed live rows.
_SHADOWED_VIEW_PATHS: Final[tuple[Path, ...]] = tuple(Path(f"/{name}") for name in sorted(VIEW_ROOT_NAMES))

# The kernel's own storage calls for a mount change (the mount-point check
# and the delete of its directory) run as the system actor, not as any caller.
_ADMIN_AUTHORITY: Final = Authority.system()

# The heads of the root a search reaches from above, in the order their answers are merged.
_SEARCH_HEADS: Final[tuple[Path, ...]] = (MCP_HEAD,)

# The grant verbs that change membership rows: mount-wide, so they carry no path.
_MEMBERSHIP_OPS: frozenset[Op] = frozenset({"add_member", "remove_member"})

T = TypeVar("T")

# How many times ``fs.session`` and the ending of folders run their steps before they give up.
_FOLDER_RUNS: Final = 2

# The kinds that say a storage could not be reached, which stop the ending of folders.
_STORAGE_AWAY: Final = frozenset({ErrorKind.unavailable, ErrorKind.backend_unavailable, ErrorKind.in_doubt})

_REMOVED_WHILE_MAKING: Final = "the session was removed while its folder was being made; call fs.session again"
_FORK_FOLDER_NOT_MADE: Final = "the fork is stored and its folder could not be made; open it with fs.session"

# A change through a session, to a mount whose storage does not declare the record, is refused in these words.
_KEEPS_NO_RECORD: Final = (
    "the storage mounted here keeps no record of what a session changes, so a session cannot change anything there"
)
_CONFIRM_LATE: Final = "the kernel store did not answer the session's confirm in time; call again"
_RECORD_NOT_ENDED: Final = (
    "the record of what sessions changed could not be ended on the mount at %s (%s);"
    " %d sessions keep their markers until it can"
)
_WRITE_GUARD_DETAIL: Final = "write_guard is True or False"
_NO_MOUNT_AT_TMP: Final = "no storage is mounted at or beneath /tmp: every session's folder is kept in the root storage"
_NO_POSTURE_AT_HOME: Final = "a posture at or beneath /home is set by the system alone: a caller shares by a grant"
_NO_RIGHT_AT_TMP: Final = "no right is stored at or beneath /tmp: a session's folder is reached through its session"
# The views no right decides beneath: a grant there would be stored and never asked.
_RIGHTLESS_VIEWS: Final[frozenset[str]] = frozenset({"dev", "proc"})

# A write that states the executable bit, to a mount whose storage keeps none, is refused with these words.
_KEEPS_NO_BIT: Final = "the storage mounted here keeps no executable bit"

# The text a word vfs ships is run on by exec: its name and words arrive as positional words, never parsed.
_WORD_LINE: Final = '"$@"'

# Refusal detail when a running policy re-enters its own kernel as a non-system authority.
_CONSULTING_DETAIL: Final = "a policy calls its file system as the system authority; this call named another"
_SHELL_STATE_DETAIL: Final = (
    "the shell's stored directory and variables could not be read; vfs wrote them, so report this"
)

# The detail of the warning a reply gains when its cut streams could not be saved.
_NOT_SAVED_DETAIL: Final = "the cut output of this call was not saved"

# The verbs of a pair of paths and the verbs of rights. Each group answers with one type, which its name states.
_PairOp = Literal["move", "copy"]
_GrantOp = Literal["grant", "revoke", "grants", "set_posture", "add_member", "remove_member"]


class ResolvedTerminal(NamedTuple):
    """Where a path landed, as the :term:`mount` that holds it and the path inside that mount.

    ``mount`` is the mount that holds the path. ``rel`` is the same path as that mount's storage sees
    it, which is ``without_mount(mount.path)``.
    """

    mount: Mount
    rel: Path

    @property
    def full(self) -> Path:
        """The face path as the kernel sees it, mapping seam trash paths to ``/trash``."""
        return rebase_face_path(self.rel, self.mount.path)


class _HopGrant(NamedTuple):
    """Whether one more hop is allowed. Exactly one of ``token`` and ``refusal`` is set.

    ``token`` gives the caller its budget back on exit, through ``_exit_hop``. ``refusal`` is the
    ``budget_exhausted`` error, which the caller answers with as its own verb's type.
    """

    token: Token[int | None] | None
    refusal: ResultError | None


class _Ranked(NamedTuple):
    """What ``search`` needs to merge several mounts. It holds the query, the caller's limit, and how deep to ask."""

    query: str
    limit: int
    depth: int


class _FanoutPlan(NamedTuple):
    """The plan of one call that reaches several mounts. It is built once and only read.

    ``scoped`` maps a mount's path to the :term:`mount` and the paths the caller named inside it.
    ``unscoped`` holds the mounts that are asked whole. ``skips`` records each mount that cannot answer
    the verb. They are added after the merge, so a skipped mount never lowers another mount's answer.
    ``refusal`` is the only way a failure travels. When it is set, the collections are empty and the
    caller answers with it. ``views`` holds any root-view paths named in ``paths``. ``above`` holds
    each head of the root a ``search`` reaches from ``/`` or by naming no path, and did not name. The
    plan holds results only, and the inputs stay arguments.
    """

    scoped: dict[Path, tuple[Mount, list[Path]]]
    unscoped: dict[Path, Mount]
    skips: list[ResultError]
    refusal: ResultError | None = None
    views: tuple[Path, ...] = ()
    above: tuple[Path, ...] = ()


class _Dispatches(NamedTuple, Generic[A]):
    """The calls built for one ``glob``, ``grep`` or ``search`` over several mounts, each answering the verb's type.

    It holds the probes of the roots, one call for each mount, and the records of the mounts that were skipped.
    ``settle`` takes the answers of the probes and of the mounts, and returns the answers of the probes to merge.
    ``views`` holds the coroutine answering any root-view paths scoped by the caller.
    """

    probes: Sequence[Coroutine[Any, Any, A]]
    branches: Sequence[tuple[Path, Coroutine[Any, Any, A]]]
    skips: list[ResultError]
    settle: Callable[[list[A], list[tuple[Path, A]]], Coroutine[Any, Any, list[A]]] | None = None
    views: Coroutine[Any, Any, A] | None = None


@dataclass(frozen=True, slots=True)
class _PlanSlot:
    """One mount dispatch slot in a verb's plan before admission."""

    mount: Mount
    arguments: Mapping[str, Any]


class _MountPair(NamedTuple):
    """The two mounts of a copy across mounts: the part of a call that no one mount's slot holds."""

    src: Path
    dest: Path


# What names one part of a call: the path of the mount whose slot holds it, or the two mounts of a copy across them.
_PartKey = Path | _MountPair


@dataclass(frozen=True, slots=True)
class _Admitted(Generic[A]):
    """The result of ``_admit``: a whole-call answer (refusal or stored replay), or kept slots plus settled ones.

    ``extra_refusals`` holds, by position, the answer of each extra part of the call its proof of rights refused.
    """

    answer: A | None = None
    kept: tuple[tuple[int, _PlanSlot], ...] = ()
    settled: tuple[tuple[int, A], ...] = ()
    extra_refusals: tuple[tuple[int, A], ...] = ()


@logs_calls
class AsyncVirtualFileSystem(Kernel):
    """The :term:`kernel` of VFS, with calls you ``await``.

    ``VirtualFileSystem`` is the same kernel with plain calls.

    ``storage`` is the storage of the root :term:`mount`. With none, the kernel makes an
    :class:`InMemoryStorage`. The kernel owns its root storage and closes it. ``permissions``,
    ``deny_ops`` and ``no_overlay`` are the policy of the root mount, as :meth:`add_mount` takes them.
    ``name``, ``title`` and ``description`` say what this kernel is, and the kernel only keeps them.
    ``hop_budget`` is how many kernels one call may pass through, and how deeply nested ``exec`` calls
    may run, before the call is refused with ``budget_exhausted``. ``close_timeout`` is how many seconds
    ``close()`` waits for each storage, and for the connections of each :term:`connected server`.
    ``rerankers`` are the stages that ``search`` runs, in order, over the results of several mounts.
    ``default_authority`` is the caller for a call that names none. Without it, the caller is anonymous. If it is
    the system actor, such a call passes every rights check and is shown to no policy, so the kernel logs one warning
    on ``vfs.authority``. ``policies`` are the ordered host policies (each marked with :func:`~vfs.policy`) asked
    before each matching verb runs. ``shell_budgets`` sets by name, above or below its default, each budget of every
    line ``cli`` runs here, and ``lines``, how many run at once (``vfs.shell.host.HOST_BUDGETS``); a ``cli`` call may
    only lower a budget. They bound each program run here too, and a run inside a line is handed the line's ceilings
    afresh. ``program_memory_bytes`` is the memory one run may hold, and ``program_runs`` how many run at once. The
    memory to plan for is ``program_runs`` times the sum of ``program_memory_bytes`` and about 330 MiB, the most vfs
    holds beside one run at the default budgets, and 237 MiB once a process for the image of Python: about 3.5 GiB at
    the defaults. ``log`` turns the call log on or off. With ``log=False`` no call row is written and no kernel
    store is opened on the log's account, while every call still receives a ``call_id`` stamped on versions, trash
    history, and rights history. ``log_text`` keeps bounded arguments, shell lines, stream outputs, and error messages
    in the call log when true, and leaves all five text columns null when false. When ``log=False``, ``log_text`` is
    ignored. ``log_lifetime`` is the minimum time a call-log row is kept before ``destroy`` of the root's trash removes
    it, one year by default, or ``None`` to keep every row until removed by hand. Only ``destroy`` of the root's trash
    removes expired call-log rows, so ``log_lifetime`` is a floor and a host that never calls ``destroy`` keeps every
    row. A root in memory keeps its call log in memory, where it grows until ``destroy`` is called. To bound it, use a
    root on a database, pass ``log=False``, or set a short ``log_lifetime`` and call ``destroy`` on a schedule.
    ``log_lifetime`` does not change any mount's ``history_days``. A host that shortens one sets the other with
    ``set_history_days``.

    ``homes`` gives each named caller a :term:`home`, ``/home/<owner's segment>`` in the root storage, where it may
    always write without a grant: the root storage makes it at the caller's first write beneath it, ``/home`` is
    closed to everyone the first time a home is made unless a host set a posture there, each caller is shown of
    another's home only what was shared with it by a grant, and a line's ``HOME`` names it. A set of subjects, the
    system and a caller with no name have none. It is on by default; ``homes=False``, or a root storage that keeps no
    homes, gives no caller a home, and ``/home`` is then an ordinary directory a host governs by its own grants.

    ``session_lifetime`` is how long a :term:`session` lives after its last use, one year by default, or ``None``
    for a session that never expires for its age. It is this process's value and is stored nowhere, so of two
    processes on one database the shorter wins. It is a floor too: only ``destroy`` of the root's trash ends a
    session past its lifetime, and until one does the session is found and used as any other. Anything but ``None``
    or a ``timedelta`` above zero raises ``ValueError``.

    ``tool_places`` is how many plain tools, the ones written with ``def``, run at once here. It is a whole number
    from 1, and 32 by default. A call of a plain tool runs on a thread and holds one of these places until its
    function returns. A call that finds none free waits for one inside its own deadline, first come first served.
    A tool written with ``async def`` holds no place while it runs, so write one that waits on a network that way.
    To choose the number, multiply the calls that arrive in a second by the seconds one call holds its place, then
    add room for bursts. A line of the shell holds a line turn in the same way, from its start to its end, and
    ``lines`` of ``shell_budgets`` is how many there are. A plain tool's call has one line turn of its own beside
    them, so the line it runs never waits for a line that waits for its place. The places and the turns belong to
    this object, and another over the same database has its own.

    ``tool_embedder`` and ``tool_vectors`` control vector ranking for connected MCP servers' tool manuals under
    ``/mcp`` (by default using the root storage's embedder when ``tool_vectors`` is true); manuals under ``/bin``
    are stored files of the root storage and are embedded by the storage's own index pass.

    ``python_image`` is the file every run of Python starts from, with each bundled package already loaded. Its host
    makes it with the command ``vfs python-image <path>`` as the application is built, by the user the application
    runs as. The path is made absolute now, and the file is read once, by the first run of Python in the process.
    With ``None``, or where the file is refused, that first run makes an image in memory, which takes about ten
    seconds, and a warning on the logger ``vfs.programs.image`` says so.

    A ``storage`` that cannot be read or is a kernel, a reranker with no ``rerank`` method, a ``log`` or ``log_text``
    that is not a ``bool``, a ``log_lifetime`` that is neither a ``timedelta`` nor ``None``, or a ``python_image``
    that is neither a path nor ``None`` raises ``TypeError``. A
    ``deny_ops`` that masks a read operation, a ``shell_budgets`` that names no budget or no count, a ``tool_places``
    that is no whole number from 1, an empty ``python_image`` or a ``log_lifetime`` not above zero raises
    ``ValueError``. A router serves one
    event loop: from a second, a line that waits its turn raises ``RuntimeError``.

    Every verb takes ``authority``, which names the caller. With none, the caller is
    ``default_authority``, or else the anonymous caller. Every verb returns an :class:`Outcome` of its
    own type and never raises for a refusal. The refusal is carried on the answer, with the path it
    concerns. Any verb can be refused in these ways.

    - ``invalid`` means an argument or a path is wrong, and the caller can fix it.
    - ``unsupported`` means the storage of the mount does not declare the verb, or its mounter masked it.
    - ``unauthenticated`` means the mount gives an unnamed caller nothing there, so the call needs an
      authority.
    - ``not_found`` means the path holds nothing, or nothing the caller may see.
    - ``permission_denied`` means the caller is known and may see the path, and may not do this to it.
    - ``backend_unavailable`` means the storage could not be reached, or the kernel is closed.

    A verb that changes something can also be refused with ``read_only``, when a permission map forbids
    the change whoever the caller is.

    Sending a call twice. A :term:`request key` is the caller's name for one call, 1 to 255 characters from ``!`` to
    ``~``, passed as ``request_key``. A mount whose storage declares the ``replay`` trait keeps the answer to a
    keyed call that committed, and the same call sent again with the same key, by the same caller, to the same
    storage, within the time that storage keeps answers, gets the first answer back instead of running again. A
    keyed resend whose storage already holds the committed answer returns that kept answer before rights proofs
    and policies run, so a policy added or a grant revoked after commit does not withdraw the receipt of a change
    that already landed, while a router permission map (``read_only``) still runs first. A
    call that was refused keeps no answer, so sent again it runs again and is judged afresh. A mount whose storage
    does not declare it refuses a keyed call with ``unsupported`` at the mount's path before any storage is called,
    and the call without the key runs as usual. The anonymous caller cannot send a key. A call over several mounts
    sends each mount its own part under the same key, so a resend after one mount committed and another failed gets
    the first mount's answer back and runs the other's part once. Where two mounts keep their answers in the same
    tables, the two parts of one keyed call share its key: where the two parts are the same in the storage's own
    paths, the second gets the first's answer back, which names the same rows, and where they differ, the first to
    claim the key runs and the other is refused ``invalid``. Such a call is sent as one keyed call for each mount.
    """

    def __init__(
        self,
        *,
        name: str | None = None,
        title: str | None = None,
        description: str | None = None,
        storage: StorageBackend | None = None,
        permissions: Permission | PermissionMap = "read_write",
        deny_ops: Iterable[Op] = (),
        no_overlay: bool = False,
        hop_budget: int = 16,
        close_timeout: float = 10.0,
        rerankers: Iterable[Reranker] = (BM25Rerank(),),
        default_authority: Authority | None = None,
        policies: Iterable[Policy] = (),
        shell_budgets: Mapping[str, int] | None = None,
        tool_places: int = TOOL_WORKERS,
        log: bool = True,
        log_text: bool = True,
        log_lifetime: timedelta | None = LOG_LIFETIME,
        session_lifetime: timedelta | None = SESSION_LIFETIME,
        homes: bool = True,
        tool_embedder: EmbeddingProvider | None = None,
        tool_vectors: bool = True,
        python_image: str | PathLike[str] | None = None,
    ) -> None:
        self._python_image = image_path(python_image)
        self._session_lifetime = checked_lifetime(session_lifetime)
        validated_log, validated_text, validated_lifetime = validate_log_options(
            log=log,
            log_text=log_text,
            log_lifetime=log_lifetime,
        )
        self._lines = router_lines(shell_budgets)
        if storage is None:
            storage = InMemoryStorage()
        require_storage(storage)
        self._tool_vectors = _tool_vectors_of(storage, tool_embedder, tool_vectors)
        self._mcp_budgets: dict[str, ServerBudget] = {}
        self._rerankers = tuple(rerankers)
        for stage in self._rerankers:
            if not isinstance(stage, Reranker):
                msg = f"rerankers must implement rerank(query, candidates, *, limit), got {type(stage).__name__}"
                raise TypeError(msg)
        self._policy_lock = threading.Lock()
        self._policies = PolicySet.from_policies(policies)
        self._tool_lock = threading.Lock()
        self._catalogue: Catalogue = shipped_catalogue()
        self._tool_places = ToolPlaces(tool_places)
        self._left_tool_tasks = LeftToolTasks()
        self.name = name
        self.title = title
        self.description = description
        self._hop_budget_default = hop_budget
        self._close_timeout = close_timeout
        self._default_authority = default_authority
        self._mount_lock = asyncio.Lock()
        self._shadowed_lock = asyncio.Lock()
        # The catalogue last stored, the start running and the catalogue whose start failed, with its instant.
        self._tools_stored: Catalogue | None = None
        self._tools_start: tuple[Catalogue, asyncio.Task[None]] | None = None
        # Every start not yet done, and the names a removal in progress is taking out of /bin.
        self._tools_running: set[asyncio.Task[None]] = set()
        self._tools_removing: Counter[str] = Counter()
        self._tools_failed: tuple[Catalogue, int] | None = None
        # The start a call has waited on for the whole bound: no later call waits on that one again.
        self._tools_overrun: asyncio.Task[None] | None = None
        self._tools_clock: Callable[[], int] = clock_millis
        # The programs on this machine, read once at the first start: never here, before a server forks its workers.
        self._downloaded_programs: frozenset[str] | None = None
        # The process that read them, the only one that can run them, and whether another was told so in the log.
        self._programs_pid: int | None = None
        self._programs_elsewhere_logged = False
        self._shadowed_attempts = 0
        self._posture_writes: set[int] = set()
        self._removals = Removals()
        self._stranded_disposals: dict[int, StorageBackend | KernelStore] = {}
        self._mcp = McpRegistry()
        # A root that keeps homes gives each named caller its own directory beneath /home from now on.
        self._homes = False
        if homes and isinstance(storage, SupportsHomes):
            storage.keep_homes()
            self._homes = True
        # A root that keeps tool entries holds every caller but the system at read or below beneath its heads.
        if isinstance(storage, SupportsToolEntries):
            storage.keep_tools()
        root = Mount(
            path=ROOT,
            storage=storage,
            permissions=coerce_permissions(permissions),
            deny_ops=validate_deny_ops(deny_ops),
            no_overlay=no_overlay,
            owned=True,
            declared_caps=frozenset(storage.capabilities()),
        )
        # Only a root database storage can carry rows written under an earlier layout.
        self._shadowed_checked = not (isinstance(storage, SupportsRecordPlace) and "glob" in root.caps)
        self._mounts: dict[Path, Mount] = {ROOT: root}
        self._rebuild_sorted_mounts()
        # The kernel's own records, in the place the root storage names; built with no I/O.
        self._kernel_store = store_for_root(storage, mounted=lambda: [mount.storage for mount in self._mounts.values()])
        self._call_log = CallLog(
            self._kernel_store,
            log=validated_log,
            log_text=validated_text,
            log_lifetime=validated_lifetime,
        )
        # What ends the things a session keeps outside its own row; a later record appends its own.
        self._endings_by_name: list[EndingByName] = []
        self._endings_by_life: list[EndingByLife] = []
        self._session_behind: list[BehindKind] = [SESSION_TOUCH, STAMPS, STAMP_TRIMS]
        for kind in self._session_behind:
            self._kernel_store.register_behind(kind)
        # What each session's stamps have been charged since its last trim, in this process.
        self._stamp_meter = StampMeter()
        # A root that keeps session folders seals ``/tmp`` from now on, and a session's end ends its folder.
        self._folder_keeper: SupportsSessionFolders | None = None
        if isinstance(storage, SupportsSessionFolders):
            storage.keep_session_folders()
            self._folder_keeper = storage
            self._endings_by_name.append(self._end_session_folders)
        self._endings_by_life.append(self._end_session_changes)
        self._class_name = self.__class__.__name__
        warn_if_system_default(default_authority)

    # -------------------------------------------------------------------
    # mount administration
    # -------------------------------------------------------------------

    async def add_mount(
        self,
        storage: StorageBackend,
        path: str | None = None,
        *,
        parents: bool = False,
        permissions: Permission | PermissionMap | None = None,
        posture: Posture | None = None,
        deny_ops: Iterable[Op] = (),
        no_overlay: bool = False,
        owned: bool = True,
        authority: Authority | None = None,
    ) -> None:
        """Attach ``storage`` at ``path`` as a :term:`mount`.

        The mount point is an empty directory in the storage that holds the path above it. If it is
        absent, it is made by the caller's own ``mkdir``, so a caller who may not make the directory may
        not mount there. Its parents must exist unless ``parents`` is true. If it exists and is empty, it
        is used as it is, which is how a mount is added again after a restart. If a removed mount deleted
        it, a new one is made. The mount itself lives only in the kernel's table, and nothing is stored.

        If ``path`` is omitted, the storage's ``name`` names the mount point, so
        ``add_mount(InMemoryStorage(name="data"))`` mounts at ``/data``. ``permissions`` sets rules
        written relative to the mount. ``deny_ops`` masks operations out of the mount's capabilities. An
        operation that changes or runs something can be masked, and a read operation cannot.
        ``no_overlay`` refuses later mounts beneath this one. ``owned`` says that ``close()`` disposes
        this storage.

        ``posture`` is the level that everyone holds at the root of ``storage`` and below, as
        :meth:`set_posture` sets it. If ``posture`` is ``None``, the storage is asked nothing and keeps the
        posture it holds, and a new storage gives everyone ``read_write``. If ``posture`` is given, it is in
        force before the mount can be reached, so no caller meets the mount under another posture. The
        kernel sets it as the caller, who must hold ``read_write`` at the root of the storage, as everyone
        does in a new storage. It first reads the grants at the root, and writes nothing when everyone
        holds ``posture`` there. It writes when the storage holds another level, when it does not declare
        ``grants``, and when the read fails. The postures set deeper in the storage are kept, and so are
        its grants. The mask in ``deny_ops`` and the mount's own ``permissions`` do not stop it. The
        caller gets no grant in the storage. After the storage is asked the mount point is checked again.

        ``authority`` names the caller. With none, the caller is the kernel's default authority, or
        else the anonymous caller. The caller must hold ``read_write`` at the mount point, and the
        storage that holds the mount point says whether it does. A mount is also a write at its mount
        point, so the gate must allow a ``mkdir`` there, even when the directory already exists.

        The call returns nothing. It raises :class:`MountError`, which carries the refusal, in these cases.

        - ``path`` lies at or beneath a :term:`reserved name` at the root (``/bin``, ``/dev``,
          ``/home``, ``/mcp``, ``/proc``, ``/tmp``, ``/trash``). The same names inside a mount are
          ordinary and may be mounted.
        - The caller does not hold ``read_write`` at the mount point.
        - The mount above is read-only there, or its storage or mask does not allow ``mkdir``.
        - The directory cannot be made, or the path holds a file.
        - ``posture`` is given and ``storage`` declares no ``set_posture`` or lacks the grant methods.
          Nothing has been made.
        - The storage refuses the posture, or cannot be reached. The directory stays and the mount is not added.

        It raises ``ValueError`` when the path is empty, the root or uses ``.vfs``, when ``posture`` is not a
        level, when the directory is not empty, when the path already has a mount, when it lies beneath a
        ``no_overlay`` mount, when it would lie above a deeper mount, when ``storage`` is already mounted
        somewhere else, and when another call is mounting the same storage object. One storage object has
        one path. It also raises ``ValueError`` when a mount above was added or removed while rights were checked,
        because they were judged for a place that has changed. Retry in that case. It raises
        ``TypeError`` when ``storage`` cannot be read or is a kernel, before anything is made. If the call fails after
        the directory was made, the directory stays. A plain empty directory is a valid mount point for
        later. If the call fails after the posture was set, the posture stays.
        """
        require_storage(storage)
        mount_name = storage.name if path is None else path
        if path is None and not mount_name:
            msg = "add_mount needs a path or a named storage"
            raise ValueError(msg)
        mount_path = normalize_mount_path(mount_name)
        if (reserved := reserved_root_name(mount_path)) is not None:
            detail = (
                _NO_MOUNT_AT_TMP
                if reserved == "tmp"
                else f"no storage is mounted at or beneath /{reserved}: /{reserved} is a reserved root name"
            )
            at_reserved = classified(ErrorKind.invalid, mount_path, detail=detail)
            refusal = refused("mkdir", at_reserved, answer=Rows[Change])
            raise MountError(f"Cannot mount at {mount_path}: {detail}", result=refusal)
        # Validated before the mkdir, so a rejected mask or posture leaves no directory behind.
        mask = validate_deny_ops(deny_ops)
        posture = validate_posture(posture)
        if posture is not None:
            require_posture_kept(storage, frozenset(storage.capabilities()), mount_path)
        judge = await self._require_mount_rights("mount at", mount_path, authority)

        made = await self.mkdir(str(mount_path), parents=parents, exist_ok=True, authority=authority)
        if not made.success:
            detail = made.error_message or "storage refused the mount-point directory"
            msg = f"Cannot mount at {mount_path}: {detail}"
            raise MountError(msg, result=made)
        await self._attach_mount(
            storage,
            str(mount_path),
            permissions=permissions,
            posture=posture,
            deny_ops=mask,
            no_overlay=no_overlay,
            owned=owned,
            judged=judge,
            authority=authority,
        )

    async def remove_mount(self, path: str, *, authority: Authority | None = None) -> Mount:
        """Detach the :term:`mount` at ``path``, delete its directory, and return the mount.

        The mount is dropped from the kernel's table first. Then the mount-point directory is deleted
        in the storage that holds the path above it. The delete never cascades. The empty directory goes
        to the trash like any deleted row, and retention reclaims it. Removing a mount does not close
        its storage. The returned mount carries the storage, so the caller can close the one it owns.
        A ``close()`` of the kernel while the directory is being deleted closes an owned storage too, and
        the mount returned then carries it closed. A mount at the path, or of the same storage object
        elsewhere, is refused with a retry in that window.

        ``authority`` names the caller, as for :meth:`add_mount`. The caller must hold ``read_write``
        at the mount point. Removing a mount is also a write at its mount point, so the gate must allow
        a ``delete`` there. The mount's own permissions have no say in that.

        The call raises :class:`MountError`, which carries the refusal, when the caller lacks
        ``read_write`` or the gate refuses the ``delete``. Nothing has changed at that point, and the
        mount stays. It raises ``ValueError`` when ``path`` has no mount, and while deeper mounts still
        lie beneath it. Remove the deepest first, as ``umount`` does. It also raises ``ValueError``, and
        the mount stays, when a mount at or above ``path`` changed while the rights were checked. Retry.

        If the directory cannot be deleted, the call raises :class:`MountError` and the mount stays
        removed. This happens when the directory has gained rows that this kernel never saw, on shared
        or persistent storage, and removing a mount must not destroy them. The file tree keeps a plain
        directory, which is easy to see and to recover from.
        """
        mount_path = normalize_mount_path(path)
        require_mount(self._mounts, mount_path)
        judged = await self._require_mount_rights("unmount", mount_path, authority)
        mount = await self._detach_mount(str(mount_path), judged=judged)
        try:
            removed = await self.delete(path=str(mount_path), cascade=False, authority=_ADMIN_AUTHORITY)
        finally:
            self._removals.end(mount_path)
        if not removed.success:
            detail = removed.error_message or "storage refused the delete"
            msg = f"Unmounted {mount_path}, but removing its directory failed: {detail}"
            raise MountError(msg, result=removed)
        return mount

    async def update_mount(
        self,
        path: str,
        *,
        permissions: Permission | PermissionMap | None = None,
        deny_ops: Iterable[Op] | None = None,
        no_overlay: bool | None = None,
        refresh_caps: bool = False,
        authority: Authority | None = None,
    ) -> None:
        """Change the policy of the :term:`mount` at ``path`` in place.

        The mount is replaced with a new one, so at no moment does the path have no mount. The root is
        an ordinary mount, and ``update_mount("/")`` is how the whole file tree is tightened.

        ``None`` means "leave unchanged" for ``permissions``, ``deny_ops`` and ``no_overlay``. So
        ``deny_ops=()`` clears the mask and ``deny_ops=None`` keeps it. A call that changes nothing does
        nothing and is not an error.

        If ``permissions`` loosens the mount, the maps of the mounts above still gate every path beneath
        them and the most restrictive one wins. The call can never allow more than the mounts above
        allow. If ``deny_ops`` is replaced or cleared, the capabilities are computed again from the set
        the storage declared, so operations that were masked come back without asking the storage. If
        ``no_overlay`` is true, the mount is sealed for the future only. The deeper mounts that exist
        stay and keep working, and only new mounts beneath this one are refused. Removing a mount never
        reads the flag, so a sealed subtree can lose mounts and never gain one. If ``refresh_caps`` is
        true, ``storage.capabilities()`` is read again, for a storage whose set changed after it was
        mounted. Apart from the check of the caller's rights, it is the only call made to a storage.

        ``authority`` names the caller, as for :meth:`add_mount`. The caller must hold ``read_write``
        at the mount point. The storage of ``/`` judges for the root mount. The gate is then asked for a
        ``delete`` and a ``mkdir`` at the mount point and for nothing more. That is less than a remove
        and an add would ask, so a mount beneath a ``no_overlay`` mount can be changed in place. The root
        has no mount above it, and the gate is not asked for it.

        The call returns nothing. It raises :class:`MountError`, which carries the refusal, when the
        caller lacks ``read_write`` or the gate refuses. It raises ``ValueError`` when ``path`` has no mount, when
        ``deny_ops`` masks a read operation, and when a mount at or above ``path`` changed while the rights
        were checked or ``refresh_caps`` was reading. Retry in that case. Nothing has changed in any of these cases.
        """
        mount_path = normalize_mount_path(path, allow_root=True)
        mask = None if deny_ops is None else validate_deny_ops(deny_ops)
        new_map = None if permissions is None else coerce_permissions(permissions)
        current = require_mount(self._mounts, mount_path)
        judged = await self._require_mount_rights("update the mount at", mount_path, authority)
        # The one call to the mount's storage, taken before the lock is acquired.
        fresh_caps = frozenset(current.storage.capabilities()) if refresh_caps else None

        async with self._mount_lock:
            mount = require_mount(self._mounts, mount_path)
            if refresh_caps and mount.storage is not current.storage:
                msg = f"Mount at {mount_path} changed while it was being updated. Retry the update."
                raise ValueError(msg)
            require_judgement_stands(judged, "update the mount at", mount_path, self._mounts)
            # The root has no mount above it, so nothing above can refuse a change to it.
            if mount_path != ROOT:
                layers = self._permission_layers(mount_path)
                require_gate_allows(self._mounts, layers, "update the mount at", mount_path, "delete", "mkdir")
            self._mounts[mount_path] = replace(
                mount,
                permissions=mount.permissions if new_map is None else new_map,
                deny_ops=mount.deny_ops if mask is None else mask,
                no_overlay=mount.no_overlay if no_overlay is None else no_overlay,
                declared_caps=mount.declared_caps if fresh_caps is None else fresh_caps,
            )
            self._rebuild_sorted_mounts()

    async def install_extensions(self, path: str, *, authority: Authority | None = None) -> Outcome:
        """Run the extension install of the storage of the :term:`mount` at ``path``, and return its outcome.

        On Postgres the storage installs pgvector, where its role may create extensions, and proves the distance
        function; on SQLite it installs nothing and proves it. First touch never installs, so this is the explicit
        install. ``path`` is a mount point, the root included; a path with no mount, one below a mount point, one
        through ``.vfs`` and a closed file system raise ``ValueError`` before any storage is asked.

        ``authority`` names the caller. Without ``read_write`` at the mount point the call raises :class:`MountError`
        and asks no storage. The mount's ``permissions`` and ``deny_ops`` do not stop the install, which changes a
        database and no file. A mount removed or replaced while the rights were checked raises ``ValueError``. A storage
        with no install succeeds with nothing done. The outcome, a refusal included, names the mount in ``source``.
        """
        mount_path = normalize_mount_path(path, allow_root=True)
        require_mount(self._mounts, mount_path)
        judged = await self._require_mount_rights("install the extensions of", mount_path, authority)
        storage = require_mount(self._mounts, mount_path).storage
        require_judgement_stands(judged, "install the extensions of", mount_path, self._mounts)
        if not isinstance(storage, SupportsInstallExtensions):
            return ANSWERS["install_extensions"](ops=("install_extensions",))
        return (await storage.install_extensions()).with_mount(str(mount_path))

    async def close(self) -> None:
        """Release every resource this process holds for the file tree.

        The mount table is emptied first, so every later verb is refused as closed. Any running
        ``/bin`` tools start is cancelled and waited on for up to ``close_timeout`` seconds before
        storage disposal begins, so no storage is closed under an in-flight start. Each storage that a
        :term:`mount` owns and that has a ``close`` is then closed once, however many mounts hold the
        same object, and so is one whose ``remove_mount`` is still deleting its directory. The storages
        are closed at the same time, each within ``close_timeout`` seconds. A storage lets the
        transactions running in it end first, so a call in the middle of one finishes, and one that
        outlasts ``close_timeout`` makes the close raise ``TimeoutError``. A call that asks a storage for
        more after that is refused as closed, and opens no storage again. A storage that speaks to a
        remote kernel may end its own sessions there, which is a message over the wire. Closing never
        changes the mount table of a remote kernel.

        The call returns nothing. If one storage fails to close, the others are still closed and the
        error is raised at the end. Several errors are raised together as a group. A storage that was
        not closed because the call was cancelled is kept, and ``SupportsClose`` promises that closing
        twice is safe. So a second ``close()`` after a cancelled one finishes the job.

        The threads the programs ran on are ended without a wait. A program still running keeps them until
        it ends.

        The connections of each :term:`connected server` are ended beside the storages, within the same
        ``close_timeout``, a caller's connection that was closed earlier and is still ending included.
        One that has not ended by then raises ``TimeoutError``, and a second ``close()`` waits for it
        again.

        The kernel's own store of records is closed beside the storages, within the same
        ``close_timeout``. It first writes what the file system had not yet written about its sessions
        and jobs, and then releases its connections. When another process holds a SQLite file's
        writer, it tries once and drops what it could not write, with one warning, so the close ends
        within the timeout and raises nothing for it. It starts no transaction after this, and waits
        for the ones in flight for all but one second of the timeout. A transaction still running then
        ends the try it has, starts no other, and closes its own connection. On SQLite the directory
        is then left with the database file and nothing beside it.
        """
        async with self._mount_lock:
            mounts = [*self._mounts.values(), *self._removals.drain()]
            self._mounts = {}
            self._rebuild_sorted_mounts()
            mcp_targets = self._mcp.drain_for_close()
            targets = dict(self._stranded_disposals)
            for mount in mounts:
                if mount.owned and isinstance(mount.storage, SupportsClose):
                    targets.setdefault(id(mount.storage), mount.storage)
            targets.setdefault(id(self._kernel_store), self._kernel_store)
            # Parked before any await so cancellation during shutdown leaves every
            # owned storage reachable for a retry close() instead of leaking engines.
            self._stranded_disposals = targets
        self._left_tool_tasks.cancel_all()
        self._lines.run_threads.close()
        for running in tuple(self._tools_running):
            running.cancel()
        if self._tool_vectors is not None:
            self._tool_vectors.cancel()
        for budget in self._mcp_budgets.values():
            budget.vectors.cancel()
        for owner in mcp_targets.values():
            owner.signal_stop()
        # A cancelled start ends its storage call first, so the storage is closed only after it.
        if self._tools_running:
            await asyncio.wait(tuple(self._tools_running), timeout=self._close_timeout)

        async def _close_one(target: StorageBackend | KernelStore) -> None:
            if isinstance(target, KernelStore):
                await asyncio.wait_for(target.close(within=self._close_timeout), timeout=self._close_timeout)
                return
            assert isinstance(target, SupportsClose)
            await asyncio.wait_for(target.close(), timeout=self._close_timeout)

        async def _close_mcp(owner: ServerOwner | CallerPool[ServerOwner]) -> None:
            await self._mcp.close(owner, timeout=self._close_timeout)

        storage_list = list(targets.values())
        mcp_items = list(mcp_targets.items())
        settled = await asyncio.gather(
            *(_close_one(s) for s in storage_list),
            *(_close_mcp(owner) for _oid, owner in mcp_items),
            return_exceptions=True,
        )
        storage_outcomes = settled[: len(storage_list)]
        mcp_outcomes = settled[len(storage_list) :]
        self._stranded_disposals = {}
        for (oid, _owner), outcome in zip(mcp_items, mcp_outcomes, strict=True):
            if not isinstance(outcome, BaseException):
                self._mcp.mark_closed(oid)
        errors = [item for item in (*storage_outcomes, *mcp_outcomes) if isinstance(item, Exception)]
        for item in (*storage_outcomes, *mcp_outcomes):
            if isinstance(item, BaseException) and not isinstance(item, Exception):
                raise item
        raise_lone_or_group(errors, "errors while closing storages")

    def mounts(self) -> tuple[Mount, ...]:
        """Return every :term:`mount` in the table, in path order.

        The mount at ``/`` comes first. A closed kernel returns ``()``. No storage is asked anything. A
        mount is frozen, so what is returned is what the gate reads, and it cannot go out of step.
        :meth:`Mount.to_payload` gives the JSON-native form of a mount.

        The tuple is enough to build the same table again. Each mount carries its storage and the policy
        its mounter set, which is ``permissions``, ``deny_ops``, ``no_overlay`` and ``owned``. Give the
        root mount's storage to the constructor. Add every other mount bare through :meth:`add_mount`.
        Then set each mount's policy last, through :meth:`update_mount`. A mount that is read-only,
        that masks ``mkdir`` or that is sealed with ``no_overlay`` refuses new mounts beneath it. So a
        table that was tightened after its mounts were added cannot be rebuilt with the policy passed
        to ``add_mount``.
        """
        return tuple(self._mounts[mount_path] for mount_path in sorted(self._mounts))

    async def open_mounts(self) -> tuple[OpenMount, ...]:
        """Return each :term:`mount` that may let anyone write, in path order; ``()`` when none may.

        Each mount's storage is asked for the prefixes whose posture lets everyone add, contribute or
        write, named by their full paths. A mount whose storage keeps no grants, or cannot list its open
        postures, is returned with ``unverified`` saying why. A closed mount is not returned. No caller is
        named: this is the host's question, asked before it serves anyone, and nothing is gated.

        The call raises ``RuntimeError`` naming the mount when a storage fails the inspection, and when
        the mount table changes while it runs, so a mount added meanwhile is never left unasked.
        """
        mounts = self.mounts()
        found = [opened for mount in mounts if (opened := await open_mount_of(mount)) is not None]
        if [(mount.path, id(mount.storage)) for mount in self.mounts()] != [
            (mount.path, id(mount.storage)) for mount in mounts
        ]:
            msg = "mount topology changed while inspecting open postures"
            raise RuntimeError(msg)
        return tuple(sorted(found, key=lambda opened: opened.mount))

    async def locate(self, path: str, *, exists: bool = False, authority: Authority | None = None) -> Location:
        """Return where ``path`` lives, as the :term:`mount` that holds it and the path inside that mount.

        The deepest mount at or above the path holds it, and the root mount holds a path that no deeper
        mount does. A path that is not in its normal form is put into it.

        If ``exists`` is false, no storage is asked anything. Permissions and capabilities are never
        read, so the answer does not depend on who asks. If ``exists`` is true, the storage that holds
        the path is asked to ``stat`` it directly, past the gate, as ``authority``. That is the
        authority a ``stat`` would run as, so a row the caller cannot see reads as absent and nothing
        leaks.

        The call returns a :class:`Location`. With ``exists``, it carries ``exists`` and ``kind``, or
        ``note`` when the storage could not answer. The call raises ``ValueError`` for a path that is
        not valid, as :class:`Path` does, and for a closed kernel.
        """
        terminal = self._locate_terminal(path)
        mount = terminal.mount
        row = Location(
            path=str(terminal.full),
            mount=str(mount.path),
            storage_name=mount.storage.name,
            storage_type=type(mount.storage).__name__,
            storage_path=str(terminal.rel),
        )
        if not exists:
            return row
        return await self._probe_location(terminal, row, caller_for(authority, self._default_authority, op="locate"))

    async def locate_edge(
        self, source: str, target: str, *, exists: bool = False, authority: Authority | None = None
    ) -> EdgeLocation:
        """Return where the two ends of an edge live, and whether one storage holds both.

        This is :meth:`locate` for ``source`` and for ``target``, and the answer ``mkedge`` would reach.
        An edge never crosses from one :term:`mount` to another, so ``same_storage`` says whether the
        two mounts are one.

        The call returns an :class:`EdgeLocation`. Its ``reason`` names the first thing in the way. That
        is the two mounts being different, or with ``exists`` an end that the storage does not hold.
        The result is an answer and never a refusal. The call raises ``ValueError`` as :meth:`locate`
        does.
        """
        src = await self.locate(source, exists=exists, authority=authority)
        tgt = await self.locate(target, exists=exists, authority=authority)
        same = src.mount == tgt.mount
        reason = None
        if not same:
            reason = (
                f"an edge cannot cross a mount boundary; the source lives on {src.mount} and the target on {tgt.mount}"
            )
        elif src.exists is False:
            reason = f"the source does not exist: {src.path}"
        elif tgt.exists is False:
            reason = f"the target does not exist: {tgt.path}"
        return EdgeLocation(source=src, target=tgt, same_storage=same, reason=reason)

    async def session(
        self,
        id: str | None = None,
        *,
        authority: Authority | None = None,
        principal: str | None = None,
        audience: Sequence[str] | None = None,
        actor: str | None = None,
        write_guard: bool = True,
    ) -> AsyncSession:
        """Find the :term:`session` named ``id`` for one principal or an :term:`audience`, or make it, and return it.

        ```python
        one = await fs.session("thread-7", principal="ann", actor="assistant")
        room = await fs.session("thread-42", audience=["ann", "bob"], actor="room-bot")
        ```

        It is the same call on a conversation's first message and on every later one. A session is
        stored under its :term:`owner id` and its id, so two owners that say one id have two sessions.
        ``principal`` is one principal's id. ``audience`` is a list of 1 to 64 principal ids, and
        vfs finds the audience of exactly those people or makes it: a call that names other people
        reaches another session, and is never refused. ``audience=["ann"]`` and ``principal="ann"``
        name the same session. ``actor`` is the id of the program making the calls. It is no part
        of the owner, and it may be left out for one principal, who then acts for itself.
        ``authority`` is an :class:`~vfs.authority.Authority` built elsewhere, given in place of
        the other three. With none of them the caller is the kernel's ``default_authority``. If
        ``id`` is ``None``, vfs makes one that no caller can guess. An id is kept exactly as given.
        It must be one segment of a path, written as a path keeps it, of at most 255 bytes.

        The call reads the kernel's records once, or twice for one principal whose session
        belongs to an audience that shrank to it, and writes only when it makes the session. It
        is the session's use: ``last_used_at`` moves at most once an hour, in the background, and
        no verb through the handle moves it. Every verb of the handle is the same call on the
        :term:`kernel` with the session's authority filled in.

        A session remembers the version of each file a ``read`` through it showed, and of each
        file it changed. With ``write_guard`` true, a change through the handle to a file that
        changed since then is refused as ``vfs.conflict.changed``, and nothing is changed until
        the file is read again. A file the session holds no version of is changed as written.
        With ``write_guard`` false nothing is refused so, and the handle still remembers what it
        read and changed. The setting is the handle's and is stored nowhere, so two handles of
        one session may differ. A change sent with ``request_key`` is sent again through a
        handle of the same setting: the other fills a different precondition, and the storage
        refuses a key reused with other arguments as ``vfs.invalid``.

        Where the root storage keeps them, the session has a :term:`session folder`, and it stands
        when the call returns: ``session.temp_path``, which is ``/tmp``, the owner's segment and
        the id. A call through the handle reads and writes there with no grant, and a line run
        through it finds the path in ``TMPDIR``. No other session, no call made through no session
        and no grant reaches the folder; only the system authority does. A refusal beneath ``/tmp``
        outside the caller's folder ends with the caller's own folder, also under ``temp_path`` in
        the error's ``data``. The folder and everything in it are removed for good when the session
        is. On a call for a session that is there, the folder costs one read of the root storage.

        The call raises ``TypeError`` for an ``authority`` or an ``id`` of the wrong type, and for a
        ``write_guard`` that is not ``True`` or ``False``. It raises
        :class:`~vfs.exceptions.ValidationError`, carrying one ``vfs.invalid`` error, for two of
        ``principal``, ``audience`` and ``authority`` together, an ``audience`` given as a ``str``,
        an unlawful id, several people with no ``actor``, an ``actor`` beside an ``authority``,
        and the anonymous caller, who owns no session. It raises
        :class:`~vfs.exceptions.VFSError` with one ``vfs.unavailable`` error while the session is
        being removed, with the store's own error when the kernel's records cannot be reached, and
        with the root storage's own error when the folder cannot be read or made.
        """
        if not isinstance(write_guard, bool):
            raise TypeError(_WRITE_GUARD_DETAIL)
        caller = session_caller(
            authority=authority, principal=principal, audience=audience, actor=actor, default=self._default_authority
        )
        name = new_session_id() if id is None else check_session_id(id)
        for _run in range(_FOLDER_RUNS):
            handle = await self._handle_of(caller, await self._open_session(caller, name), write_guard=write_guard)
            if handle is not None:
                return handle
        raise session_error(classified(ErrorKind.unavailable, detail=_REMOVED_WHILE_MAKING, retryable=True))

    async def sessions(
        self,
        *,
        owner: str | None = None,
        subject: str | None = None,
        after: str | None = None,
        limit: int | None = None,
        authority: Authority | None = None,
    ) -> SessionPage:
        """List the stored sessions, a page at a time, for the system authority alone.

        With no filter the page walks every session in the order they were made. ``owner`` keeps
        one owner's: ``system``, a principal's id, or an audience's id as a listing shows it.
        ``subject`` keeps one person's: the sessions the person owns alone, and the sessions of
        every audience the person is a member of now. The two are not given together. ``after`` is
        the ``next_after`` of an earlier page, and ``limit`` is 100 unless given. Each row is a
        :class:`~vfs.session_records.SessionInfo`.

        Only the system authority may call it. Any other caller, its own sessions included, is
        refused before any statement is sent, with the class of ``vfs.permission_denied``. The
        call raises :class:`~vfs.exceptions.ValidationError` for an unlawful argument.
        """
        system_alone(caller_for(authority, self._default_authority, op="sessions"), "sessions")
        lawful_owner, lawful_subject, past, size = checked_page(owner, subject, after, limit)
        try:
            return await sessions_page(
                self._kernel_store,
                owner=lawful_owner,
                subject=lawful_subject,
                after=past,
                limit=size,
                lifetime=self._session_lifetime,
            )
        except KernelStoreUnavailable as failure:
            raise session_error(failure.error, op="sessions") from failure

    async def remove_session(self, owner: str, id: str, *, authority: Authority | None = None) -> bool:
        """Remove the session ``id`` of ``owner`` for good, for the system authority alone.

        ``owner`` is an owner id as a listing shows it. The call answers ``True`` when it removed
        a session and ``False`` when no session holds the name. Nothing of the session is left
        when it returns: its row, its turns, what it was shown, the record of what it changed on
        every mount and the files of its folder are removed by that call, with no trash and no
        period in which it can be undone. An audience ends with its last session.

        Only the system authority may call it; any other caller is refused before any statement.
        A session another call or ``destroy`` is removing raises :class:`~vfs.exceptions.VFSError`
        with one retryable ``vfs.unavailable`` error. When a step fails after the session is
        closed, the session is gone, what it kept stands until the next ``destroy``, and the call
        raises and says so.
        """
        system_alone(caller_for(authority, self._default_authority, op="remove_session"), "remove_session")
        lawful_owner, lawful_id = checked_removal(owner, id)
        try:
            return await remove_session(self._kernel_store, lawful_owner, lawful_id, endings=self._session_endings())
        except KernelStoreUnavailable as failure:
            raise session_error(failure.error, op="remove_session") from failure
        finally:
            self._stamp_meter.forget((lawful_owner, lawful_id))

    def _guarded(self, ref: SessionRef, *, write_guard: bool, turn_number: int) -> SessionGuard:
        """The guard of one call through a handle of *ref*'s session: its reads remembered, its changes held."""
        return SessionGuard(
            self, self._kernel_store, ref, self._stamp_meter, write_guard=write_guard, turn_number=turn_number
        )

    async def _start_turn(self, ref: SessionRef, id: str) -> Turn:
        """The turn *id* of *ref*'s session, stored before this returns; the one implementation of a handle's start."""
        lawful = check_turn_id(id)
        try:
            return await start_turn(self._kernel_store, ref, lawful)
        except KernelStoreUnavailable as failure:
            raise session_error(failure.error, op="start_turn") from failure

    async def _rewind(
        self, ref: SessionRef, before_turn: str, *, authority: Authority, files: bool = False, preview: bool = False
    ) -> Rewind:
        """Remove the turn *before_turn* of *ref*'s session and every later one; the one implementation of a rewind.

        With *files*, every entry the session changed in those turns is put back first, as
        *authority*, by :func:`~vfs.rewind.rewind_files`; a *preview* of that changes nothing.
        """
        lawful = check_turn_id(before_turn, op="rewind")
        if preview and not files:
            raise session_error(classified(ErrorKind.invalid, detail=PREVIEW_ALONE), op="rewind")
        store = self._kernel_store
        if files:
            return await rewind_files(self._rewind_kernel(), ref, authority, lawful, preview=preview)
        try:
            return await store.commit(lambda transaction: rewind_turns(store, transaction, ref, lawful))
        except KernelStoreUnavailable as failure:
            raise session_error(failure.error, op="rewind") from failure

    def _rewind_kernel(self) -> RewindKernel:
        """The file system as a rewind that puts files back holds it."""
        return RewindKernel(
            fs=self,
            store=self._kernel_store,
            mounts=self.mounts(),
            policies=self._policies,
            mount_of=self._mount_path_of,
            gate=lambda mount, op, rels: self._gate_entry(mount, op, write_rels=rels, subtree=op != "write"),
            verbs={"write": self.write, "delete": self.delete, "restore": self.restore, "move": self.move},
        )

    async def _fork(
        self,
        parent: AsyncSession,
        ref: SessionRef,
        id: str | None,
        *,
        before_turn: str | None,
        authority: Authority | None,
        principal: str | None,
        audience: Sequence[str] | None,
        actor: str | None,
    ) -> AsyncSession:
        """Fork *ref*'s session and return the fork's handle; the one implementation of a handle's fork.

        Every argument is checked before any statement. The folder is made as ``session`` makes
        one, its step run again when deleted rows stood at the path, but the find-or-make is never
        run again: a fork whose name was removed before its folder stood ends the folder it made
        and raises ``vfs.not_found``, since a session made again under the name would be empty and
        no fork. A fork that still stands with no folder raises ``vfs.unavailable``.
        """
        name = new_session_id() if id is None else check_session_id(id, op="fork")
        cut = None if before_turn is None else check_turn_id(before_turn, op="fork")
        caller = session_caller(
            authority=authority,
            principal=principal,
            audience=audience,
            actor=actor,
            default=parent.authority,
            op="fork",
        )
        check_fork(ref, caller, name)
        try:
            opened = await fork_session(self._kernel_store, ref, caller, name, cut)
        except KernelStoreUnavailable as failure:
            raise session_error(failure.error, op="fork") from failure
        for _run in range(_FOLDER_RUNS):
            handle = await self._handle_of(caller, opened, write_guard=parent.write_guard, op="fork")
            if handle is not None:
                return handle
            if await self._standing_life(opened.ref, op="fork") != opened.life:
                raise not_found(SESSION_NOT_STORED, op="fork")
        raise session_error(classified(ErrorKind.unavailable, detail=_FORK_FOLDER_NOT_MADE), op="fork")

    async def _turns(self, ref: SessionRef, *, after: str | None, limit: int | None) -> TurnPage:
        """One page of the turns of *ref*'s session; the one implementation of a handle's page."""
        try:
            return await turns_page(self._kernel_store, ref, after=after, limit=limit)
        except KernelStoreUnavailable as failure:
            raise session_error(failure.error, op="turns") from failure

    async def _open_session(self, caller: Authority, id: str) -> OpenedSession:
        """Find or make the session *id* of *caller*; a store failure is raised as the answer's error."""
        try:
            return await open_session(self._kernel_store, caller, id, window=use_window(self._session_lifetime))
        except KernelStoreUnavailable as failure:
            raise session_error(failure.error) from failure

    async def _handle_of(
        self, caller: Authority, opened: OpenedSession, *, write_guard: bool, op: str = "session"
    ) -> AsyncSession | None:
        """The handle of *opened* for *caller*, its folder standing where the root keeps them.

        ``None`` when the folder's steps must run again: the session was removed while its folder
        was being made, and the folder this call made is ended, or deleted rows stood at its path
        and were purged. A failure is raised under *op*, the call the caller made.
        """
        if self._folder_keeper is None:
            return AsyncSession(self, caller, opened.ref, write_guard=write_guard)
        folder = session_temp_path(opened.ref.owner_id, opened.ref.id)
        if not await self._folder_stands(self._folder_keeper, opened, folder, op):
            return None
        return AsyncSession(self, caller.in_session(folder), opened.ref, write_guard=write_guard)

    async def _folder_stands(
        self, keeper: SupportsSessionFolders, opened: OpenedSession, folder: str, op: str = "session"
    ) -> bool:
        """Make sure *opened*'s folder stands with its life; false when the steps must run again.

        A folder that carries the session's life is found by one read. A folder of another life
        is ended only after a read of the store finds this session still standing, since a life
        is never made twice and so that folder is no session's. A folder this call made is kept
        only when the session still stands after the make; otherwise the call ends it by its life.
        """
        life = opened.life
        stands = _folder_answer(await keeper.session_folder_life(folder), op)
        if stands == life:
            return True
        if stands is not None:
            if await self._standing_life(opened.ref, op=op) != life:
                return False
            _folder_answer(await self._end_path(keeper, folder, stands), op)
        made = _folder_answer(await keeper.make_session_folder(folder, life=life), op)
        if await self._standing_life(opened.ref, op=op) != life:
            _folder_answer(await self._end_path(keeper, folder, life), op)
            return False
        if made is None:
            _folder_answer(await self._purge_path(keeper, folder, SESSION_FOLDER_SLICE), op)
        return made == life

    async def _standing_life(self, ref: SessionRef, *, op: str = "session") -> str | None:
        """The life of the session that stands under *ref*'s name now, in one read of the kernel's store."""
        store = self._kernel_store
        try:
            return await store.query(lambda transaction: life_of(store, transaction, ref.scope))
        except KernelStoreUnavailable as failure:
            raise session_error(failure.error, op=op) from failure

    async def _end_path(
        self, keeper: SupportsSessionFolders, folder: str, life: str | None
    ) -> FolderLeft | ResultError:
        """Delete the folder at *folder* when it carries *life*, then purge its path; what the purge left."""
        if life is not None:
            deleted = await keeper.delete_session_folder(folder, life=life)
            if not deleted.success:
                return deleted.errors[0]
        return await self._purge_path(keeper, folder, SESSION_FOLDER_SLICE)

    @staticmethod
    async def _purge_path(keeper: SupportsSessionFolders, path: str, limit: int) -> FolderLeft | ResultError:
        """Purge *path* a slice of *limit* rows at a time until no deleted row is left or a live row stands there."""
        while True:
            removed, left = await keeper.purge_session_folder(path, limit=limit)
            if not removed.success:
                return removed.errors[0]
            if left != "deleted_rows":
                return left

    async def _end_session_folders(self, names: Sequence[SessionScope]) -> frozenset[SessionScope]:
        """End the folder of each of *names* for good, and answer the names whose folder it could not end.

        Each folder's life is read first, then one read of the kernel's store says which of the
        names a session stands under now. A folder that carries the life that stands is left: it
        belongs to a session made again under the name. Any other folder is deleted by the life
        read on it and purged a slice at a time, and its owner's directory is removed when that
        leaves it empty. A name whose purge met a live folder, one made after its life was read,
        runs once more. A storage that cannot be reached stops the ending, and every name not yet
        ended is answered; when no name was ended, its error is raised.
        """
        keeper = self._folder_keeper
        assert keeper is not None, "the ending is registered only where the root keeps session folders"
        every = list(dict.fromkeys(names))
        ended: set[SessionScope] = set()
        pending = every
        for _run in range(_FOLDER_RUNS):
            away, pending = await self._end_folders_once(keeper, pending, ended)
            if away is not None:
                if not ended:
                    raise session_error(away, op="remove_session")
                break
            if not pending:
                break
        return frozenset(every) - ended

    async def _end_session_changes(self, lives: Sequence[str]) -> frozenset[str]:
        """End the record of each of *lives* on every mount that keeps one; the lives some mount could not end.

        The mounts are ended one after another, and every life is ended on every one of them,
        whether or not it holds a row there. A mount whose ending raises answers every life it
        was handed. Each mount that could not end a life is named in one ``WARNING``, with the
        fact's code and how many lives it answered, and with no life and no name: a life names a
        session's record, and a log is read by more people than the store. When every life is
        answered by some mount, the first failure is raised.
        """
        every = list(dict.fromkeys(lives))
        kept: set[str] = set()
        first: VFSError | None = None
        for mount in self.mounts():
            storage = mount.storage
            if not (records_changes(storage) and isinstance(storage, SupportsSessionChanges)):
                continue
            try:
                left = await storage.end_session_changes(every)
            except VFSError as failure:
                facts = [] if failure.result is None else failure.result.errors
                code = str(facts[0].kind) if facts else ErrorKind.unavailable.value
                answered, raised = set(every), failure
            else:
                if not left:
                    continue
                fact = next(iter(left.values()))
                code, answered, raised = str(fact.kind), set(left), session_error(fact, op="remove_session")
            _log.warning(_RECORD_NOT_ENDED, mount.path, code, len(answered))
            kept |= answered
            first = first or raised
        if first is not None and len(kept) == len(every):
            raise first
        return frozenset(kept)

    async def _end_folders_once(
        self, keeper: SupportsSessionFolders, names: Sequence[SessionScope], ended: set[SessionScope]
    ) -> tuple[ResultError | None, list[SessionScope]]:
        """One run of the ending: the error that stopped it, and the names to run once more.

        Each name it ended is added to *ended*. A name a step refused for a reason of its own is
        left out of both, and so is answered as not ended.
        """
        store = self._kernel_store
        lives: dict[SessionScope, str | None] = {}
        for name in names:
            found = await keeper.session_folder_life(session_temp_path(*name))
            if not isinstance(found, ResultError):
                lives[name] = found
            elif found.kind in _STORAGE_AWAY:
                return found, []
        with_folder = [name for name, life in lives.items() if life is not None]
        try:
            standing = await store.query(lambda transaction: live_lives(store, transaction, with_folder))
        except KernelStoreUnavailable as failure:
            return failure.error, []
        again: list[SessionScope] = []
        for name, life in lives.items():
            if life is not None and standing.get(name) == life:
                ended.add(name)
                continue
            folder = session_temp_path(*name)
            left = await self._end_path(keeper, folder, life)
            if isinstance(left, ResultError):
                if left.kind in _STORAGE_AWAY:
                    return left, []
            elif left == "live_folder":
                again.append(name)
            else:
                ended.add(name)
                await self._end_owner_directory(keeper, folder.rsplit("/", 1)[0])
        return None, again

    async def _end_owner_directory(self, keeper: SupportsSessionFolders, directory: str) -> None:
        """Remove an owner's directory that holds no folder; one that holds another is left as it is.

        It counts for no session: one left standing is tried again when the owner's next folder ends.
        """
        emptied = await self._call_storage(
            self._mounts[ROOT],
            "delete",
            Rows[Change],
            authority=_ADMIN_AUTHORITY,
            path=Path._brand(directory),
            cascade=False,
        )
        if emptied.success:
            await self._purge_path(keeper, directory, 1)

    async def _change_audience(
        self,
        ref: SessionRef,
        *,
        add: Sequence[str] = (),
        remove: Sequence[str] = (),
        whole: Sequence[str] | None = None,
    ) -> AudienceChange:
        """Change the members of *ref*'s recorded audience; the one implementation a handle's audience calls."""
        audience_refusal(ref)
        try:
            return await change_audience(self._kernel_store, ref, add=add, remove=remove, whole=whole)
        except KernelStoreUnavailable as failure:
            raise session_error(failure.error, op="audience") from failure

    def _session_endings(self) -> SessionEndings:
        return SessionEndings(
            by_name=tuple(self._endings_by_name),
            by_life=tuple(self._endings_by_life),
            behind=tuple(self._session_behind),
        )

    async def _end_sessions(self) -> ResultError | None:
        """The kernel's pass over its sessions, before the store's own; ``None``, or the warning a destroy carries.

        It stores what waits behind, closes and frees every session past ``session_lifetime``,
        reclaims every marker, and ends each audience left with no session. When the rows that
        wait cannot be stored the expiry is skipped, because a use may be among them. A place
        that holds no kernel table has no session to end, and the pass makes no table there.
        """
        store = self._kernel_store
        drained: KernelStoreUnavailable | None = None
        try:
            await store.drain()
        except KernelStoreUnavailable as failure:
            drained = failure
        try:
            if not await store.keeps_records():
                return None
            report = await end_sessions(
                store, lifetime=self._session_lifetime, endings=self._session_endings(), expire=drained is None
            )
        except KernelStoreUnavailable as failure:
            why = failure.error.message
            detail = f"the retention pass ran, and the kernel's sessions were not ended: {why}"
            return classified(ErrorKind.unavailable, severity=Severity.warning, detail=detail)
        why = report.first_failure if drained is None else drained.error.message
        if report.left or drained is not None:
            detail = (
                f"the retention pass ran, and {report.left} sessions past their lifetime or removed "
                f"are not yet ended: {why}"
            )
            return classified(ErrorKind.unavailable, severity=Severity.warning, detail=detail)
        return None

    def capabilities(self) -> frozenset[str]:
        """Return the operations this kernel can answer, which is every capability of every :term:`mount`.

        The set of a mount is what its storage declared when it was mounted, less the operations its
        mounter masked. Nothing is worked out from the methods a storage happens to have. ``exec``
        is also included wherever a mount serves ``read`` and does not mask ``exec`` (which no
        mount's own ``caps`` shows), and while at least one :term:`tool` is registered or a
        :term:`connected server` is attached and the root mount does not mask ``exec``. A storage
        that wraps a kernel, in this process or over a wire, declares the set of the kernel it
        wraps, but must not declare ``exec`` only because the wrapped kernel runs stored files: a
        script run there would act in the wrapped namespace outside the outer mount's permission
        maps and masks.
        """
        caps: set[str] = set()
        for mount in self._mounts.values():
            caps |= mount.caps
            if "read" in mount.caps and "exec" not in mount.deny_ops:
                caps.add("exec")
        root = self._mounts.get(ROOT)
        if root is not None and (self._catalogue.names or self._mcp.names()) and "exec" not in root.deny_ops:
            caps.add("exec")
        return frozenset(caps)

    def add_policy(self, policy: Policy) -> None:
        """Register *policy* at the end of this kernel's policy list.

        Adding an equal policy already present is a no-op. Raises ``TypeError`` if *policy* is not
        a :class:`~vfs.Policy` or covers no step VFS shows a policy, and ``ValueError`` if another
        unequal policy already carries the same name.
        """
        with self._policy_lock:
            self._policies = self._policies.with_added(policy)

    def remove_policy(self, policy: Policy) -> None:
        """Remove *policy* from this kernel's policy list.

        Raises ``TypeError`` if *policy* is not a :class:`~vfs.Policy` and ``ValueError`` if no
        equal policy is registered.
        """
        with self._policy_lock:
            self._policies = self._policies.with_removed(policy)

    def policies(self) -> tuple[Policy, ...]:
        """Return this kernel's registered policies in registration order."""
        return self._policies.items

    def add_tool(self, tool: Tool) -> None:
        """Register *tool* on this kernel so its :term:`manual` is served at ``/bin/<name>``.

        *tool* must be a :class:`~vfs.Tool` created by :func:`~vfs.tool`. Hints are resolved,
        the name is checked against existing tools, the shell's own command tables and every
        :term:`wasiverse word`, downloaded or not, and the Pydantic schema and manual are compiled
        before the catalogue snapshot is swapped, so a failed call leaves the catalogue unchanged.

        ``bytes`` are base64 in a tool's schemas. A Pydantic model runs under its own config, whose
        default is text, so a model with a ``bytes`` field, wherever it stands in a parameter's type
        or in the return's, sets ``val_json_bytes="base64"`` to be read and ``ser_json_bytes="base64"``
        to be written; one that does not is refused with ``TypeError``, naming the model, the field
        and the setting. A plain dataclass and a ``TypedDict`` with no config of their own need neither.
        Pydantic's ``Base64Bytes`` and ``Base64UrlBytes`` decode base64 themselves, so a parameter, or a
        field under those settings, is refused with either type and declares ``bytes`` instead.

        Raises ``TypeError`` as well for a non-``Tool``, an unresolvable annotation, an unsupported
        parameter type, or a default that cannot be written as JSON or is a ``default_factory``;
        raises ``ValueError`` for a closed kernel, a name clash, or a root storage that keeps no tool
        entries, one with no ``write_tools``, naming its class.
        """
        with self._tool_lock:
            if not self._mounts:
                msg = "Cannot add tool: filesystem is closed"
                raise ValueError(msg)
            storage = self._mounts[ROOT].storage
            if not isinstance(storage, SupportsToolEntries):
                msg = f"Cannot add tool: no tool is kept by this file system's root storage, {type(storage).__name__}"
                raise ValueError(msg)
            self._catalogue = self._catalogue.with_added(tool)

    async def remove_tool(self, name: str) -> None:
        """Remove the :term:`tool` named *name*: its entry at ``/bin/<name>`` goes to the trash, then the catalogue.

        The entry is deleted as the system, so it leaves every process's view of the root storage at once;
        an entry never written counts as removed. A root whose permission map or masked operations refuse a
        write at ``/bin`` is sent nothing and the catalogue alone is swapped.
        A delete that fails leaves the catalogue as it was: ``ConnectionError`` where the storage failed
        (unavailable, a timeout, a cancel or an internal failure), since a retry may succeed, and
        ``ValueError`` with the storage's words for a refusal. Raises ``TypeError`` for a name that is not
        a ``str``, and ``ValueError`` when the kernel is closed, the name is shipped with vfs, as a shell's
        word and a program's are, or no tool with *name* is registered, before anything is sent. A removed
        name may be registered again.
        The removal first waits, with no bound, for every start of this process still running, so it waits
        as long as such a start waits on the storage: behind a writer's lock, the length of that writer.
        """
        with self._tool_lock:
            if not self._mounts:
                msg = "Cannot remove tool: filesystem is closed"
                raise ValueError(msg)
            self._catalogue.with_removed(name)
            root = self._mounts[ROOT]
        # A tool is registered only on a root that keeps tool entries, so the name found above narrows it.
        assert isinstance(root.storage, SupportsToolEntries)
        # A start that planned before the name was held as leaving must write before the delete;
        # every start that plans after it leaves the name out, until the catalogue no longer holds it.
        self._tools_removing[name] += 1
        try:
            if running := set(self._tools_running):
                await asyncio.wait(running)
            if not self._root_refuses_tools(root):
                asked = {"path": Path(f"/bin/{name}"), "cascade": False}
                _raise_unless_removed(await dispatch_storage(root.storage, "delete", _ADMIN_AUTHORITY, asked))
            with self._tool_lock:
                self._catalogue = self._catalogue.with_removed(name)
        finally:
            self._tools_removing[name] -= 1
            if not self._tools_removing[name]:
                del self._tools_removing[name]
            # A removal cut short may have deleted the entry of a tool still held, so the next call compares again.
            if name in self._catalogue.entries:
                self._tools_stored = None

    def _root_refuses_tools(self, root: Mount) -> bool:
        """Whether *root*'s permission map or its masked operations refuse a write at ``/bin``, for every caller."""
        return (
            "write" in root.deny_ops or check_writable_composed(self._permission_layers(BIN_HEAD), "write") is not None
        )

    def tools(self) -> tuple[Tool, ...]:
        """Return this kernel's registered :class:`~vfs.Tool` descriptors in name order."""
        return self._catalogue.descriptors()

    async def add_mcp(
        self,
        name: str,
        server: str | Sequence[str],
        *,
        list_floor_ms: int | None = None,
        catalogue_bytes: int | None = None,
        resource_bytes: int | None = None,
        in_flight: int | None = None,
        credentials: Credential | CredentialStore | None = None,
        caller_connections: int | None = None,
        embed: bool | None = None,
    ) -> None:
        """Connect an external MCP server under ``/mcp/<name>`` as a :term:`connected server`.

        ``name`` is one path word matching ``[A-Za-z0-9_][A-Za-z0-9._-]{0,63}``. ``server`` is either
        an ``http`` or ``https`` URL string (with a host and no userinfo, fragment, or controls) for
        Streamable HTTP, or a non-empty list or tuple of strings giving a child-process command and its
        arguments started with no shell and only the inherited host environment variables ``HOME``,
        ``LOGNAME``, ``PATH``, ``SHELL``, ``TERM``, and ``USER``.

        A query in the URL is sent as written, and the ``httpx2`` and ``mcp.client.streamable_http``
        loggers write the whole URL, so a URL that carries a key puts it in the host's logs unless
        both loggers are kept above ``INFO``.

        The four optional bounds default to ``MCP_LIST_FLOOR_MS`` (30,000 ms), ``MCP_CATALOGUE_BYTES``
        (16 MiB), ``MCP_RESOURCE_BYTES`` (16 MiB), and ``MCP_IN_FLIGHT`` (16).

        ``credentials`` is ``None``, a :class:`~vfs.Credential` sent on every request to the server, or
        a :class:`~vfs.CredentialStore` asked for each caller's own. A server connected with a store is
        registered without connecting: each named caller gets a connection of its own, opened by its
        first read or call at or beneath the server, at most ``caller_connections`` of them
        (``MCP_CALLER_CONNECTIONS``, 1,024, by default). A credential is sent only to an ``https`` URL or to ``http`` on
        ``localhost``, ``127.0.0.0/8`` or ``::1``, never to a command, and only to the origin of the
        URL: a request anywhere else, a redirect the SDK would follow to ``https`` included, is stopped
        before a byte. A server that answers 401 to it raises ``ConnectionError`` here, and answers a
        later call or read ``vfs.unavailable.backend`` with its connection broken; a redirect not
        followed answers ``vfs.unavailable.backend``, settled. ``caller_connections`` is given with a
        store alone.

        ``embed`` says whether the server's tool manuals are sent to the file system's tool embedder, so
        ``search`` ranks them by their vectors as well as their words: ``None`` or ``True`` sends each
        tool's first 4,096 bytes, at most ``MCP_EMBED_MANUALS`` (4,096) distinct texts held for the
        server and a tool whose text changed sent again no sooner than ``MCP_EMBED_FLOOR_MS`` (one hour)
        after its name was; ``False`` sends nothing, and the tools are ranked by their words alone.
        Otherwise connects and completes the initial snapshot walk before returning; no mount is created and
        nothing is awaited while holding the mount lock. The wait, leaving the client of a failed
        attempt included, is bounded by ``MCP_CONNECT_MS`` (30,000 ms).

        Raises ``TypeError`` when ``name``, ``server``, ``credentials``, ``embed`` or any bound has an invalid type
        (including a ``bool`` bound, and a bare ``str`` credential); ``ValueError`` when the kernel is
        closed, ``name`` is invalid or already connected or in transition, ``server`` has a disallowed
        URL or unresolvable command, a credential would be sent where it may not, or a bound is out of
        range; ``ImportError`` when the ``mcp`` extra is not installed; and
        ``ConnectionError`` (with a fixed phrase and suppressed cause) when the server cannot be
        started, cannot be reached, does not answer in time, speaks no supported protocol, sends a
        list that is rejected, or refuses the credential it was connected with.
        """
        if embed is not None and not isinstance(embed, bool):
            msg = f"embed must be a bool or None, not {type(embed).__name__}"
            raise TypeError(msg)
        await self._mcp.add(
            lock=self._mount_lock,
            is_open=lambda: bool(self._mounts),
            close_timeout=self._close_timeout,
            name=name,
            server=server,
            list_floor_ms=list_floor_ms,
            catalogue_bytes=catalogue_bytes,
            resource_bytes=resource_bytes,
            in_flight=in_flight,
            credentials=credentials,
            caller_connections=caller_connections,
        )
        if embed is not False and self._tool_vectors is not None:
            self._mcp_budgets[name] = ServerBudget(name, self._tool_vectors.provider)

    async def remove_mcp(self, name: str) -> None:
        """Withdraw the :term:`connected server` named *name* from ``/mcp`` and close its connection.

        The name is withdrawn under the mount lock before teardown starts so later calls immediately
        see ``name`` as unconnected. In-flight requests are cancelled and answered with
        ``backend_unavailable``, any child process is reaped, and the owner task is joined within
        ``close_timeout``. Leaving the client takes at most five seconds; a session ``DELETE`` the
        server holds open past that is abandoned.

        Raises ``TypeError`` when *name* is not a ``str``; ``ValueError`` when the kernel is closed or
        *name* is not currently connected (including a server still connecting); and ``TimeoutError``
        when the owner does not finish within ``close_timeout`` (leaving it reachable to :meth:`close`).
        A caller's connection that was closed before the removal and is still ending raises nothing
        here and does not keep *name* taken; :meth:`close` waits for it.
        """
        try:
            await self._mcp.remove(
                lock=self._mount_lock,
                is_open=lambda: bool(self._mounts),
                close_timeout=self._close_timeout,
                name=name,
            )
        finally:
            # The name is withdrawn even where its close timed out or was cancelled, and its vectors go with it.
            budget = self._mcp_budgets.pop(name, None)
            if budget is not None:
                budget.vectors.cancel()

    def mcp_servers(self) -> tuple[str, ...]:
        """Return the names of this kernel's :term:`connected server` instances in name order."""
        return self._mcp.names()

    async def _shell_words_held(self, *, authority: Authority) -> frozenset[str] | list[ResultError]:
        """The words vfs ships that *authority* holds at ``read``, by one rights question, or its errors."""
        root = self._mounts.get(ROOT)
        if root is None:
            return [closed_error()]
        return await words_held(root, authority)

    async def _callable_tools(self, authority: Authority) -> tuple[Path, ...]:
        """Return face paths of registered and connected-server tools *authority* may call."""
        catalogue = self._catalogue
        # A server that acts as its caller names only the tools of this caller's live connection.
        with self._mcp.view(authority) as servers:
            mcp_snapshots = tuple(owner.snapshot for _name, owner in sorted(servers.items()))
        if not catalogue.names and not mcp_snapshots:
            return ()
        mounts_before = [(mount.path, id(mount.storage)) for mount in self.mounts()]
        root = self._mounts.get(ROOT)
        if root is None:
            msg = "mount topology changed while inspecting open postures"
            raise RuntimeError(msg)
        found = await callable_by(catalogue, root, authority, mcp_snapshots=mcp_snapshots)
        if [(mount.path, id(mount.storage)) for mount in self.mounts()] != mounts_before:
            msg = "mount topology changed while inspecting open postures"
            raise RuntimeError(msg)
        if self._catalogue.descriptors() != catalogue.descriptors():
            msg = "tool catalogue changed while inspecting open postures"
            raise RuntimeError(msg)
        return found

    async def _attach_mount(
        self,
        storage: StorageBackend,
        path: str,
        *,
        permissions: Permission | PermissionMap | None = None,
        posture: Posture | None = None,
        deny_ops: Iterable[Op] = (),
        no_overlay: bool = False,
        owned: bool = True,
        judged: MountJudgement | None = None,
        authority: Authority | None = None,
    ) -> None:
        """Commit a :term:`mount` of ``storage`` at ``path``, on a directory that already exists.

        The mount point must be an empty directory in the storage that holds the path above it. That
        is what lets a mount be added again after a restart on a persistent storage. It also makes a
        mount-point directory that a crash left behind a valid mount point, and not damage.
        :meth:`add_mount` says what is refused and what is raised.

        The gate is asked here and not left to the caller's ``mkdir``, so no way to a mount goes around
        it. The check of the mount point is storage I/O and runs before the mount lock is taken. Under
        the lock the table is checked again, the gate is asked and the mount is committed, with no
        await in between. ``judged`` is what the check of the caller's rights judged. If the mount that
        holds the mount point is no longer the same storage at the same path, the call raises
        ``ValueError`` and the caller retries.

        If ``posture`` is given, it is set as ``authority`` after the check of the mount point and before
        the lock is taken. The table is checked before the grants are read, just before the write, and
        under the lock, and no other call may mount ``storage`` while the write runs. A read or a write
        can take as long as a relabel, so after them the table and the mount point are checked again,
        written or not. The window before the commit is then as narrow as it is with no posture.
        """
        require_storage(storage)
        mount_path = normalize_mount_path(path)
        mask = validate_deny_ops(deny_ops)
        posture = validate_posture(posture)
        seen = self._removals.seen(mount_path)
        await require_mount_site(self._call_storage, self._match_mount(mount_path), mount_path)
        mount = Mount(
            path=mount_path,
            storage=storage,
            permissions=None if permissions is None else coerce_permissions(permissions),
            deny_ops=mask,
            no_overlay=no_overlay,
            owned=owned,
            declared_caps=frozenset(storage.capabilities()),
        )
        if posture is not None:
            require_posture_kept(storage, mount.declared_caps, mount_path)
            # Checked and reserved with no await between, so no other call mounts the storage during the write.
            self._check_mount_table(mount, judged, seen)
            self._posture_writes.add(id(storage))
        try:
            if posture is not None:
                recheck = partial(self._check_mount_table, mount, judged, seen, reserved_here=True)
                await set_mount_posture(self._call_storage, mount, posture, authority, recheck)
                recheck()
                await require_mount_site(self._call_storage, self._match_mount(mount_path), mount_path)
            async with self._mount_lock:
                self._check_mount_table(mount, judged, seen, reserved_here=posture is not None)
                self._mounts[mount_path] = mount
                self._rebuild_sorted_mounts()
        finally:
            if posture is not None:
                self._posture_writes.discard(id(storage))

    async def _detach_mount(self, path: str, *, judged: MountJudgement | None = None) -> Mount:
        """Drop the :term:`mount` at ``path`` from the table, mark the path as being removed, and return it.

        The directory stays, and the caller ends the mark in ``_removals`` once the directory is dealt
        with, so no mount is added there meanwhile. Only the table changes and no storage is asked, so
        the call succeeds even when a storage is dead or stuck. It raises ``ValueError`` when ``path``
        has no mount, while deeper mounts lie beneath it, and when the table no longer holds what
        ``judged`` saw. It raises :class:`MountError` when the gate would refuse a ``delete`` of the
        mount-point directory.
        """
        mount_path = normalize_mount_path(path)
        async with self._mount_lock:
            mount = require_mount(self._mounts, mount_path)
            require_judgement_stands(judged, "unmount", mount_path, self._mounts)
            require_no_deeper_mount(mount_path, self._listing.beneath(mount_path))
            require_gate_allows(self._mounts, self._permission_layers(mount_path), "unmount", mount_path, "delete")
            del self._mounts[mount_path]
            self._removals.begin(mount)
            self._rebuild_sorted_mounts()
            return mount

    def _check_mount_table(
        self, mount: Mount, judged: MountJudgement | None, seen: int, *, reserved_here: bool = False
    ) -> None:
        """Raise unless the table can take ``mount`` now. No storage is asked.

        The call raises ``ValueError`` for a closed kernel, and then for a judgement in ``judged`` that no
        longer stands. It then asks the gate, which raises :class:`MountError`. Last, it raises
        ``ValueError`` when the table cannot take the mount, or when a removal at the path moved the count
        ``seen`` read before the site was checked. A call that breaks two rules meets the first.
        ``reserved_here`` says that this call holds the reservation of the storage object, which then
        does not count against it.
        """
        if not self._mounts:
            msg = f"Cannot mount at {mount.path}: filesystem is closed"
            raise ValueError(msg)
        require_judgement_stands(judged, "mount at", mount.path, self._mounts)
        require_gate_allows(self._mounts, self._permission_layers(mount.path), "mount at", mount.path, "mkdir")
        held = self._posture_writes - {id(mount.storage)} if reserved_here else self._posture_writes
        refusal = mount_table_refusal(self._mounts, self._sorted_mount_paths, mount, held, self._class_name)
        if (refusal := refusal or self._removals.refusal(mount, seen)) is not None:
            raise ValueError(refusal)

    def _rebuild_sorted_mounts(self) -> None:
        """Sort the mount paths again, so that a deeper path comes before a path above it.

        The reverse order of the strings is enough. Only the paths that match one target need an order
        among themselves, and those always lie one above another. The path above sorts lower, so it
        comes later. ``/`` comes last and matches when nothing deeper does. What the listing verbs
        show at the mount points is worked out again, from a copy of the same table.
        """
        self._sorted_mount_paths: list[Path] = sorted(self._mounts.keys(), reverse=True)
        self._listing = MountListing(self._mounts, homes=self._homes, default=self._default_authority)

    def _is_the_roots_trash(self, path: str) -> bool:
        """Whether ``path`` names the root :term:`mount`'s head ``/trash``, whose destroy reclaims kernel records."""
        resolved = resolve_path(path, mutation=True, verb="destroy")
        assert resolved.path is not None, "the destroy's own route refuses a path that does not resolve"
        return bool(self._mounts) and resolved.path == TRASH_VIEW

    # -------------------------------------------------------------------
    # public methods — reads
    # -------------------------------------------------------------------

    async def read(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        columns: AbstractSet[str] | Sequence[str] | None = None,
        authority: Authority | None = None,
        verify: bool = True,
        range: ByteRange | tuple[int, int] | list[int] | None = None,
        version: int | None = None,
    ) -> Rows[EntryRow]:
        """Read one file (``path``) or many (``paths``); never both. Each path routes to its :term:`mount`.

        ``columns`` narrows the returned fields. When omitted, all available metadata and the authoritative
        body column (``content`` for text, ``data`` for bytes) are returned.

        ``verify`` controls hash verification on mounts that declare ``read_check``. By default (``verify=True``),
        every whole body is checked against its recorded hash across two snapshots; a ``mismatch``, ``missing``
        body, or ``unhashed`` row is refused as ``vfs.unavailable.integrity`` (never retryable), while a bytes
        rendering has no hash of its own. With ``verify=False``, a confirmed ``mismatch`` or ``unhashed`` body is
        salvaged alongside an ``integrity`` warning (decoding invalid UTF-8 text with U+FFFD replacement), while
        ``missing`` bodies and broken version chains stay refused. Mounts without ``read_check`` serve bodies
        unchecked regardless of ``verify``.

        ``range=(offset, length)`` reads bytes ``[offset, offset + length)`` with ``columns`` naming one of
        ``content`` or ``data``. Each delivered row stamps ``range_start``, ``range_length``, and
        ``range_verified`` (``True`` when a whole-source hash matched for that version, ``False`` when unverified,
        absent when no body was delivered); text edges snap outward to UTF-8 boundaries. An engine cut reports
        ``missing`` and ``unhashed`` on any range, hashes complete windows, and serves a proper partial slice
        without hashing the whole file (``range_verified=False``, rendered with ``source hash unverified`` in the
        slice marker, distinct from a salvage ``integrity`` warning); a derived checked fallback reads whole first,
        so it can refuse the same prefix. Under ``verify=False``, an undecodable partial UTF-8 source fetches its
        full body to slice U+FFFD replacement text in replacement UTF-8 coordinates. Verifying a caller-assembled
        object requires pieces from one version hashed whole in order.

        ``version`` reads one file at version ``N`` (resolving to the newest stored body at or below ``N``,
        carrying that stored row's own ``version`` and ``vid``) with neither ``paths`` nor ``range``.

        Returns :class:`Rows`; missing or hidden paths answer ``not_found``, directories answer ``wrong_kind``.
        """
        call: dict[str, object] = {
            "path": path,
            "paths": paths,
            "columns": columns,
            "authority": authority,
            "range": range,
            "verify": verify,
            "version": version,
        }
        if (wrong := self._gate_params("read", **call)) is not None:
            return refused("read", wrong)
        columns = normalize_columns(columns)
        call["columns"] = columns
        byte_range = None if range is None else ByteRange(*range)
        asked: dict[str, Any] = {"columns": columns, "authority": authority, "range": byte_range}
        if not verify:
            asked["verify"] = False
        if version is not None:
            asked["version"] = version
        byte_cap = current_verb_ceilings().read_bytes
        wants_body = columns is None or "content" in columns or "data" in columns
        if paths is not None and len(paths) > 1 and byte_cap is not None and wants_body:
            with read_budget(byte_cap):
                return await self._route_single("read", Rows[EntryRow], path, paths, call=call, **asked)
        return await self._route_single("read", Rows[EntryRow], path, paths, call=call, **asked)

    async def stat(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        columns: AbstractSet[str] | Sequence[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[EntryRow]:
        """Return what is stored about one :term:`entry`, or about each entry in ``paths``.

        The arguments are those of :meth:`read`. The call returns a :class:`Rows` with one
        row for each entry. A path that holds nothing, or nothing the caller may see, is
        refused with ``not_found``. A directory that lies above a :term:`mount` is never refused so.
        A caller who holds nothing on it gets a bare row, with only ``path`` and ``kind``. The call is
        refused with ``budget_exhausted`` when it has passed through more kernels than ``hop_budget``
        allows, as :meth:`ls` and :meth:`tree` are.
        """
        call: dict[str, object] = {"path": path, "paths": paths, "columns": columns, "authority": authority}
        wrong = self._gate_params("stat", **call)
        if wrong is not None:
            return refused("stat", wrong)
        columns = normalize_columns(columns)
        call["columns"] = columns
        stated = await self._route_single(
            "stat", Rows[EntryRow], path, paths, call=call, columns=columns, authority=authority
        )
        return shown_rights(stated, columns, self._listing)

    async def versions(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        authority: Authority | None = None,
    ) -> Versions:
        """List body-start versions newest first for one file (``path``) or each file in ``paths``; never both.

        Each returned :class:`~vfs.models.VersionRow` carries the version's ``version``, ``vid``, ``content_hash``,
        ``size_bytes``, ``source``, ``created_at``, write attribution (``actor``, ``provenance``,
        ``source_identity``, ``subjects``, ``grant_revision``), line diff sizes (``lines_added``, ``lines_removed``
        for text), and ``accepted_as_version`` when replaced by ``accept_body``. Body payloads are never returned
        here; read a version's body with :meth:`read` passing ``version=N``.

        ``limit`` caps how many versions are returned per file (default 50). For a single ``path``, ``after``
        resumes strictly older than a prior page's ``next_versions`` version key (``<version>.<vid>``). A batch in
        ``paths`` takes no ``after``; each file's versions appear newest first in the order ``paths`` named it,
        with ``next_versions`` mapping each truncated path to its continuation key.

        Returns :class:`Versions`; missing, trashed, or hidden paths answer ``not_found``, directories answer
        ``wrong_kind``, and mounts without version history answer ``unsupported``. A batch cut short by the
        time budget returns the rows collected in time with a ``truncated`` warning.
        """
        call: dict[str, object] = {
            "path": path,
            "paths": paths,
            "after": after,
            "limit": limit,
            "authority": authority,
        }
        if (wrong := self._gate_params("versions", **call)) is not None:
            return refused("versions", wrong, answer=Versions)
        if (cap := current_verb_ceilings().versions_limit) is not None and limit is not None and limit > cap:
            return refused(
                "versions", classified(ErrorKind.invalid, detail=f"versions.limit: must be <= {cap}"), answer=Versions
            )
        ans = await self._route_single(
            "versions", Versions, path, paths, call=call, after=after, limit=limit, authority=authority
        )
        if paths is not None and ans.rows:
            ordered = [r.path for p in paths if (r := resolve_path(p)).path is not None]
            return ans.reorder_by_paths(ordered)
        return ans

    async def ls(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: AbstractSet[str] | Sequence[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[EntryRow]:
        """List what is directly inside one directory, or inside each directory in ``paths``.

        The arguments are those of :meth:`read`. The call returns a :class:`Rows` with one
        row for each :term:`entry` in the directory that the caller may see. A path that holds
        nothing, or nothing the caller may see, is refused with ``not_found``.

        A :term:`mount` in the directory shows as the root of its storage, which is the row ``stat``
        of its path returns. Its name is never hidden. A caller who holds nothing in the mount sees a
        bare row, with only ``path`` and ``kind``. A mount whose storage fails also shows bare, and a
        warning names it. A directory that leads to a mount always shows, at least as a bare row. A
        directory named in ``paths`` that holds or leads to a mount is listed after the others
        that the same mount holds, once for each time it is named.

        ``limit`` lists one :term:`page` of at most that many rows, in path order, and ``after`` starts
        it strictly after a path, the ``next_after`` of the page before. That key must name a child of
        the directory. A page sets ``next_after`` while rows may follow, and a page can be short and
        still have one. Each page is a read of its own, checked against the caller's rights afresh.
        A batch in ``paths`` takes no page. An unpaged listing runs within a time budget and returns
        the rows collected in time with a ``truncated`` warning when cut short.
        """
        call: dict[str, object] = {
            "path": path,
            "paths": paths,
            "after": after,
            "limit": limit,
            "columns": columns,
            "authority": authority,
        }
        wrong = self._gate_params("ls", **call)
        if wrong is not None:
            return refused("ls", wrong)
        columns = normalize_columns(columns)
        call["columns"] = columns
        cursor = Cursor.opened("ls", after, limit)
        listed = await self._route_single(
            "ls", Rows[EntryRow], path, paths, call=call, cursor=cursor, columns=columns, authority=authority
        )
        listed = shown_rights(listed, columns, self._listing)
        return listed if cursor is None else cursor.page(listed)

    async def tree(
        self,
        path: str,
        max_depth: int | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: AbstractSet[str] | Sequence[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[EntryRow]:
        """List every :term:`entry` beneath ``path``, down to ``max_depth`` levels.

        If ``max_depth`` is ``None``, the whole subtree is listed. A :term:`mount` beneath ``path`` is
        listed too, by its own storage, within the depth that is left when the listing reaches it. A
        mount within ``max_depth`` shows as the root of its storage, as in :meth:`ls`, and every
        directory between it and ``path`` shows too. A mount exactly at ``max_depth`` shows its row and
        is not listed. ``columns`` names the fields of a row to return.

        The call returns a :class:`Rows` with one row for each entry. If ``path`` itself
        cannot be listed, the call fails. A mount beneath it that cannot answer ``tree`` is skipped and
        noted on the result. A mount beneath it that fails while others answer is reported as a
        warning. Both still show their row. The call is refused with ``budget_exhausted`` when it has
        passed through more kernels than ``hop_budget`` allows.

        ``after`` and ``limit`` :term:`page` the listing as they page :meth:`ls`, over every mount it reaches,
        and the key must lie strictly beneath ``path``.
        """
        call: dict[str, object] = {
            "path": path,
            "max_depth": max_depth,
            "after": after,
            "limit": limit,
            "columns": columns,
            "authority": authority,
        }
        wrong = self._gate_params("tree", **call)
        if wrong is not None:
            return refused("tree", wrong)
        columns = normalize_columns(columns)
        call["columns"] = columns
        cursor = Cursor.opened("tree", after, limit)
        listed = await self._route_single(
            "tree",
            Rows[EntryRow],
            path,
            None,
            call=call,
            cursor=cursor,
            max_depth=max_depth,
            columns=columns,
            authority=authority,
        )
        return listed if cursor is None else cursor.page(listed)

    # -------------------------------------------------------------------
    # public methods — mutations
    # -------------------------------------------------------------------

    async def write(
        self,
        entries: Iterable[Entry] | None = None,
        *,
        path: str | None = None,
        content: str | None = None,
        data: bytes | None = None,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        if_absent: bool = False,
        append: bool = False,
        parents: bool = False,
        executable: bool | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]:
        """Write one file, or a batch of entries.

        Pass ``entries``, or pass ``path`` with ``content`` or ``data``. ``content`` is a text body and
        ``data`` is a bytes body. The two forms cannot be mixed, and neither can ``content`` and
        ``data``. The single form builds the same :term:`entry` that a batch of one would hold. The
        text of a bytes body is rendered later, by ``rebuild``.

        ``entries`` is any iterable of :class:`Entry`, and it is read once. Each entry goes to the :term:`mount`
        that holds its path. Within a mount a parent is written before its child, so a directory in the batch serves
        the entries beneath it whatever order the caller gave. When two entries name one path, the later one wins.
        Under ``if_absent`` the second meets the first, and the call is refused with ``exists``.

        A write of the body a file already holds changes nothing: its row comes back ``unchanged`` at its version.
        Each file's row carries ``content_hash``, the SHA-256 recorded for the body the file now holds. Overwriting a
        file whose stored body was damaged heals the live row, archives the damaged pre-image in history under its old
        recorded hash, and returns an ``integrity`` warning naming that archived version.

        ``if_vid`` is the :class:`~vfs.vid.Vid` of the file the caller expects to replace, as a read of the file
        returned it. If the row at the path is another file, or the same file at another version, the write is
        refused with ``conflict``, nothing is written, and the error carries the ``version`` and the ``vid`` of what
        is there now. A directory standing where the file was is ``conflict`` too. Use it to read a file, change it
        and write it back without erasing a change made in between, or a file that came to stand at the path. Read
        the file again before sending those values back. A file that is missing or deleted is refused with
        ``not_found``, and is not made. ``if_vids`` is the same for a batch: it maps a path to the vid required
        there. Each key must be the path of a file in ``entries``, no two keys may name one file, and a file with no
        key is replaced as a plain write replaces it. One stale file refuses every entry that goes to the same
        mount. ``ABSENT`` in place of a vid requires that the path holds no live row: that entry only creates, as
        ``if_absent`` does for every entry. A mount whose storage issues no vid refuses a call that requires one
        there with ``unsupported``.

        If ``if_absent`` is true, the write only creates. A path that already holds a file or a directory is refused
        with ``exists``. The error carries the ``version`` and ``vid`` of what is there and, for a file, the
        ``content_hash`` of its body, so a caller that never heard the answer to its own create can tell that it
        landed. An entry that meets another entry of the same call is refused with no ``data``. A deleted file
        counts as absent, and the write makes a new file beside it. ``if_absent`` cannot be given with ``if_vid`` or
        ``if_vids``, because an absent file has no vid.

        If ``append`` is true, the body is added to the end of the file and nothing already in it is changed. It
        takes ``path`` with ``content`` or ``data``, and never ``entries``. The file is read and written inside the
        storage in one step, so callers that append to one file at the same time each keep what they added. A path
        that holds no file is created with the body as its whole contents. A text file stays text while what is
        added is text, and becomes a bytes file when it is not. An append sent twice adds its body twice. Give
        ``if_vid`` with it to add at most once: the second call then finds a later vid and is refused with
        ``conflict``. An append verifies the existing body against its recorded hash first and refuses a damaged base
        with ``integrity`` without writing.

        If ``parents`` is false, every parent directory must already exist. If ``parents`` is true, the
        missing parents are made, as ``mkdir -p`` makes them. ``if_absent`` and ``parents`` apply to
        every entry in the call. Writing with ``parents=True`` or writing a directory :class:`Entry`
        to a :term:`mount` that masks ``mkdir`` is refused with ``unsupported`` before any storage is
        called.

        ``executable`` sets the file's executable bit when ``True`` and clears it when ``False``; in a batch,
        each :class:`Entry` states its own, and ``executable`` with ``entries`` is ``invalid``. A write that
        states nothing keeps the bit the file holds, and a new file starts without it, a first line of ``#!``
        included. A write of the body the file holds that states a bit it does not hold is ``updated`` at the
        next version and keeps no version row. An append states no bit: it keeps the file's, and ``executable``
        with ``append`` is ``invalid``. A write that states the bit, ``True`` or ``False``, to a :term:`mount`
        whose storage keeps no bit, or that masks ``chmod``, is refused with ``unsupported`` before any
        storage is called.

        The call returns a :class:`Rows`. Every entry passes the gate before any storage is called,
        so a path that is not valid, or a mount that is read-only there, refuses the whole call. So does
        an ``owner_id`` that is not a lawful principal name or names a reserved principal (``*``, ``anon``,
        ``system`` or a ``group:`` name). Each mount then writes its own entries, so one mount can succeed
        where another fails. An exception
        that the ``entries`` iterable raises while it is read reaches the caller unchanged, and nothing
        has been written at that point.

        ``request_key`` makes the call safe to send again where the storage keeps answers, as the class says.
        """
        call: dict[str, object] = {
            "entries": entries,
            "path": path,
            "content": content,
            "data": data,
            "if_vid": if_vid,
            "if_vids": if_vids,
            "if_absent": if_absent,
            "append": append,
            "parents": parents,
            "executable": executable,
            "request_key": request_key,
            "authority": authority,
        }
        wrong = self._gate_params("write", **call)
        if wrong is not None:
            return refused("write", wrong)
        if entries is not None:
            return await self._route_entry_batch(
                entries,
                call=call,
                if_vids=if_vids,
                if_absent=if_absent,
                parents=parents,
                request_key=request_key,
                authority=authority,
            )
        if path is None or (content is None and data is None):
            detail = "write requires path and content or data, or entries"
            return refused("write", classified(ErrorKind.invalid, detail=detail))
        resolved = self._resolve_face_path(path, mutation=True)
        if isinstance(resolved, ResultError):
            return refused("write", resolved)
        try:
            entry = await measured_entry(resolved, content, data, executable=executable)
        except ValidationError as exc:
            return refused("write", classified(ErrorKind.invalid, detail=validation_message(exc)))
        required = single_or_batch(path, if_vid, None)
        return await self._route_entry_batch(
            [entry],
            call=call,
            if_vids=required,
            if_absent=if_absent,
            append=append,
            parents=parents,
            request_key=request_key,
            authority=authority,
        )

    async def edit(
        self,
        path: str | None = None,
        old: str | None = None,
        new: str | None = None,
        edits: list[EditOperation] | None = None,
        paths: Sequence[str] | None = None,
        replace_all: bool = False,
        *,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]:
        """Replace text in one file, or in each file in ``paths``.

        Pass ``path`` or ``paths`` for the files, as :meth:`read` takes them. Pass ``edits``, or
        pass ``old`` and ``new``, and never both. ``edits`` is a list of :class:`EditOperation`. The
        edits are applied in order, and each one sees the text that the one before it left. They are
        all or nothing. If one edit finds no match, none is applied. Every storage must keep both
        promises. ``old`` and ``new`` are short for a list of one edit, and ``replace_all`` then
        replaces every match of ``old``.

        ``if_vid`` is the :class:`~vfs.vid.Vid` of the file as the caller read it; ``if_vids`` maps each
        path of ``paths`` that needs one to its vid. A file whose vid is not the one required is
        refused with ``conflict`` before any of its text is matched, and nothing is edited on the mount that holds it;
        the error carries the ``version`` and the ``vid`` of what is there now. An edit that landed and
        is sent again with the same vid meets the vid it moved, and is ``conflict`` too: read the file
        again first. ``ABSENT`` in place of a vid refuses a file that is there with ``conflict``. Each key of
        ``if_vids`` must be a path in ``paths``, and no two keys may name one path. A mount
        whose storage issues no vid refuses a call that requires one there with ``unsupported``.

        The call returns a :class:`Rows`; each edited file's row carries the ``content_hash`` recorded
        for its new text. Every target's stored text is verified against its recorded hash before any edit is applied,
        and a damaged base refuses the mount's batch with ``integrity``. Single-target edits serialize on the
        target's row so concurrent edits of one file all land; multi-target edits take no lock first. An ``edits``
        that is not a list of :class:`EditOperation` is refused with ``invalid``.
        ``request_key`` makes the call safe to send again where the storage keeps answers, as the class says.
        """
        call: dict[str, object] = {
            "path": path,
            "old": old,
            "new": new,
            "edits": edits,
            "paths": paths,
            "replace_all": replace_all,
            "if_vid": if_vid,
            "if_vids": if_vids,
            "request_key": request_key,
            "authority": authority,
        }
        wrong = self._gate_params("edit", **call)
        if wrong is not None:
            return refused("edit", wrong)
        if edits is not None:
            ops = self._as_list(edits)
            if ops is None or not all(isinstance(e, EditOperation) for e in ops):
                detail = "edit edits must be an iterable of EditOperation"
                return refused("edit", classified(ErrorKind.invalid, detail=detail))
            edits = ops
            call["edits"] = ops
        else:
            assert old is not None and new is not None
            edits = [EditOperation(old=old, new=new, replace_all=replace_all)]
        required = single_or_batch(path, if_vid, if_vids)
        return await self._route_single(
            "edit",
            Rows[Change],
            path,
            paths,
            call=call,
            edits=edits,
            required=required,
            request_key=request_key,
            authority=authority,
        )

    async def delete(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        cascade: bool = True,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]:
        """Delete the :term:`entry` at ``path``, or at each path in ``paths``. A delete can be undone.

        A deleted row stays at the path it was deleted at, also when a directory above it is moved, and gives up its
        name. Until it is destroyed, it keeps its body, version rows, and derived rows (chunks, postings, edges) so
        ``grep`` and ``search`` scoped to ``/trash`` remain operational. It reads as absent everywhere else, a
        refusal at its path carries the ``vfs.trashed`` hint, and the unified ``/trash`` view lists the newest deleted
        row at each path from every mount at ``/trash/<path>`` (with ``/trash`` as the head and ``/trash/<mount>`` as
        each mount's head; the seam address ``/.vfs/trash`` is refused at every face). :meth:`restore` brings it back;
        make a moved directory again to restore into it. A ``write`` at its path makes a new file, so a pipeline that
        replaces its files overwrites them: a delete and a rewrite keep every deleted copy until it is destroyed. If
        ``cascade`` is true, a directory is deleted with everything beneath it, and all of it comes back when the
        directory is restored. Only :meth:`destroy` (or the mount's ``rebuild`` retention pass once expired) removes
        entry, body, version, chunk, and edge rows for good; epoch-scoped index rows (trigram and lexical postings)
        for a destroyed file remain in the index tables until a full index build replaces the base epoch and never
        surface in ``grep`` or ``search``.

        The call returns a :class:`Rows` whose rows each report ``deleted_at``. A path that is a mount
        point, or that holds one, is refused with ``busy``, and the :term:`mount` must be removed first. If
        ``cascade`` is false, a directory that is not empty is refused with ``not_empty``.

        ``if_vid``, or ``if_vids`` for the paths of ``paths``, is the :class:`~vfs.vid.Vid` of what the caller
        was shown. A row whose vid is not the one required is refused with ``conflict``, and nothing is deleted on
        the mount that holds it; the error carries the ``version`` and the ``vid`` of what is there now. A
        directory's vid changes when a child is made in it, removed from it or renamed in it, and not when something
        deeper changes. A caller that emptied a directory itself moved its vid by doing so, and deletes it without
        one. ``ABSENT`` in place of a vid refuses a row that is there with ``conflict``. Each key of ``if_vids``
        must be a path in ``paths``, and no two keys may name one path. A mount whose storage
        issues no vid refuses a call that requires one there with ``unsupported``. A path carries no vid:
        only ``if_vid`` and ``if_vids`` require anything.

        ``request_key`` makes the call safe to send again where the storage keeps answers, as the class says.

        Every committed delete records who made it and each claimed root in the mount's trash history, kept for the
        mount's ``history_days`` (365 by default, and never shorter than ``trash_days``).
        """
        call: dict[str, object] = {
            "path": path,
            "paths": paths,
            "cascade": cascade,
            "if_vid": if_vid,
            "if_vids": if_vids,
            "request_key": request_key,
            "authority": authority,
        }
        wrong = self._gate_params("delete", **call)
        if wrong is not None:
            return refused("delete", wrong)
        required = single_or_batch(path, if_vid, if_vids)
        return await self._route_single(
            "delete",
            Rows[Change],
            path,
            paths,
            call=call,
            cascade=cascade,
            required=required,
            request_key=request_key,
            authority=authority,
        )

    async def restore(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        to: str | None = None,
        parents: bool = False,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]:
        """Bring back the newest deleted :term:`entry` at a path, at that path or at ``to``.

        ``path`` is the path the delete reported, or the face trash path ``/trash/<path>`` that the ``/trash`` view
        reports (``/trash`` is the head and ``/trash/<mount>`` is a mount's head; the old ``/.vfs/trash`` address is
        refused with ``invalid``), gated as the live path beneath it. Both a deleted root and an entry deleted inside
        a directory can be restored individually: restoring a file leaves its deleted siblings in trash, and restoring
        a directory brings back only the descendants deleted alongside it. An older deleted row at the same path comes
        back next. Where another caller's deleted row is the newest at a path, a caller still restores its own by the
        row's own path: the trash path names the newer row, and a restore of it is refused. A trash path handed back
        from the trash view names the newest deleted row there when the call runs, and ``if_vids`` holds the restore
        to the row that was listed.

        ``to`` restores a single deleted entry to another path on the same :term:`mount`, preserving its identity,
        version history, edges, owner, and executable bit; ``to`` may not be combined with ``paths``, may not target
        reserved paths or the mount root, and refuses cross-mount destinations with ``cross_mount``.
        ``parents=True`` creates missing live ancestor directories along the destination path (leaving deleted
        directories untouched in trash) and requires ``mkdir`` on the mount (else ``unsupported``); without
        ``parents=True``, a missing ancestor refuses with ``not_found`` blaming that ancestor and hinting how
        to restore or create it. A path that holds a live row is refused with ``exists``: move or delete it,
        or pass ``to`` to restore elsewhere. A storage that keeps no trash refuses with ``unsupported``, and
        a path that is a mount point, holds one, or lies beneath an active submount, with ``busy``.

        ``if_vid``, or ``if_vids`` for the paths of ``paths``, is the vid the trash view reports for the
        deleted row, and guards the row the path reaches: another is ``conflict``, and nothing is restored on its
        mount. The vid a ``delete`` reports is from before the delete. Each key of ``if_vids`` is a path in
        the spelling ``paths`` names it by, and no two keys may name one path. A storage that issues no vid refuses
        a required one with ``unsupported``.

        ``request_key`` makes the call safe to send again where the storage keeps answers, as the class says.

        Every committed restore records who made it and each restored row (including its destination path when moved)
        in the mount's trash history, kept for the mount's ``history_days`` (365 by default, and never shorter than
        ``trash_days``).
        """
        call: dict[str, object] = {
            "path": path,
            "paths": paths,
            "to": to,
            "parents": parents,
            "if_vid": if_vid,
            "if_vids": if_vids,
            "request_key": request_key,
            "authority": authority,
        }
        wrong = self._gate_params("restore", **call)
        if wrong is not None:
            return refused("restore", wrong)
        required = single_or_batch(path, if_vid, if_vids)
        if to is not None:
            assert path is not None
            return await self._route_restore_to(
                path, to, call=call, parents=parents, required=required, request_key=request_key, authority=authority
            )
        return await self._route_single(
            "restore",
            Rows[Change],
            path,
            paths,
            call=call,
            parents=parents,
            required=required,
            request_key=request_key,
            authority=authority,
        )

    async def _route_restore_to(
        self,
        path: str,
        to: str,
        *,
        call: dict[str, object],
        parents: bool,
        required: Mapping[str, VidOrAbsent] | None,
        request_key: str | None,
        authority: Authority | None,
    ) -> Rows[Change]:
        """Route a single-entry ``restore(path, to=...)`` onto one mount after validating both endpoints."""
        if not self._mounts:
            return refused("restore", closed_error())
        if _sees_bin((to,)):
            await self._tools_ready()
        src_full = self._resolve_face_path(path, mutation=True, verb="restore")
        if isinstance(src_full, ResultError):
            return refused("restore", src_full)
        dest_full = self._resolve_face_path(to, mutation=True, verb="write")
        if isinstance(dest_full, ResultError):
            return refused("restore", dest_full)
        src_terminal = self._resolve_terminal(src_full)
        dest_terminal = self._resolve_terminal(dest_full)
        if src_terminal.mount.path != dest_terminal.mount.path:
            detail = "restore to cannot cross mounts"
            return refused("restore", classified(ErrorKind.cross_mount, src_full, target=dest_full, detail=detail))
        gated_src = gated_rel("restore", src_terminal.rel).with_mount(src_terminal.mount.path)
        if (busy := self._busy_guard(gated_src, subtree=True, named=src_full)) is not None:
            return refused("restore", busy)
        if (busy := self._busy_guard(dest_full, subtree=True)) is not None:
            return refused("restore", busy)
        extra_caps: tuple[Op, ...] = ("mkdir",) if parents else ()
        err = self._gate_entry(
            src_terminal.mount,
            "restore",
            write_rels=(src_terminal.rel, dest_terminal.rel),
            subtree=True,
            extra_caps=extra_caps,
        )
        if err is not None:
            return refused("restore", err)
        kwargs: dict[str, object] = {"to": dest_terminal.rel}
        if parents:
            kwargs["parents"] = True
        if required:
            site = {src_full: Site(src_terminal.mount.path, src_terminal.rel)}
            keyed = routed_vids(
                required, site, {src_terminal.mount.path: src_terminal.mount}, noun="the path", verb="restore"
            )
            if isinstance(keyed, ResultError):
                return refused("restore", keyed)
            kwargs["if_vids"] = keyed[src_terminal.mount.path]
        if request_key is not None:
            if (unkept := replay_refusal((src_terminal.mount,))) is not None:
                return refused("restore", unkept)
            kwargs["request_key"] = request_key
        slot = _PlanSlot(src_terminal.mount, {"path": src_terminal.rel, **kwargs})
        admitted = await self._admit("restore", Rows[Change], call, plan=(slot,))
        if admitted.answer is not None:
            return admitted.answer
        return await self._dispatch_read(
            src_terminal.mount,
            "restore",
            Rows[Change],
            None,
            None,
            path=src_terminal.rel,
            authority=authority,
            **kwargs,
        )

    async def destroy(
        self,
        path: str = "/trash",
        *,
        authority: Authority | None = None,
    ) -> Rows[Change]:
        """Remove deleted rows for good: :term:`destroy` them. A destroy cannot be undone.

        ``destroy`` is a developer's verb, meant to be left off the tools an agent is given, and it acts only on
        what is already deleted. At a trash head (``/trash`` for the root mount, or ``/trash/<mount>`` for a mount
        at ``/<mount>``) it runs retention in short serialized transactions (one slice per budget of expired roots
        or orphan keys): every row deleted longer ago than the mount's ``trash_days`` is destroyed with everything
        deleted alongside it, and aged orphaned body and version rows are reclaimed with warnings. A rival delete,
        restore, move, or copy on the mount waits for one slice at most. A pass stopped part way by refusal, failure,
        or cancellation keeps every committed slice, reports committed rows beside the error (``success=False``), and
        continues from what remains on the next call. A ``trash_days`` longer than the representable past expires
        nothing. At a trash path, ``/trash/<path>``, it destroys the newest deleted row there and everything deleted
        with it in one transaction, whatever its age, and a live row at ``<path>`` is untouched. Any other path —
        including the old seam address ``/.vfs/trash`` or ``/<mount>/.vfs/trash`` — is refused with ``invalid``.
        The default path is ``/trash`` (the root :term:`mount`'s head), and ``/trash/<mount>`` is the head of the
        mount at ``/<mount>``. A mount's ``rebuild`` also runs the sliced retention pass automatically; calling
        ``destroy`` twice is safe. Destroyed files lose their entry, body, version, chunk, and edge rows immediately;
        epoch-scoped index rows (trigram and lexical postings) stay in the index tables until a full index build
        replaces the base epoch and never surface in ``grep`` or ``search``.

        Only the system actor destroys a row that everyone does not hold ``read_write`` on; any other caller is
        refused with ``permission_denied`` there, whatever it owns or is granted, and a caller who may not see the
        row is answered as at a path that holds nothing. At a trash view's head any other caller is refused
        wherever a posture of the mount is below ``read_write``, so schedule the retention pass as the system actor.

        A destroy of ``/trash`` (the root's trash head) also removes the kernel's own expired records. It removes
        call-log rows past ``log_lifetime``, jobs past ``job_lifetime``, and sessions past ``session_lifetime`` where
        one is set, once the retention has succeeded, in chunks of their own. A session is ended by this pass and by
        nothing else: until a destroy ends it, a session past its lifetime is found and used as any other, and a use
        renews it. The pass also finishes every removal an earlier call left, and ends each audience whose last
        session is gone. A session it ends leaves nothing, the record of what it changed on every mount included. A
        root that masks ``destroy``, a trash path beneath the head (including another mount's head), and a refused
        caller remove none of them.

        The call returns a :class:`Rows` whose rows have status ``destroyed`` at their face trash paths
        (``/trash/<path>``). A trash path whose live path is a mount point, or holds one, is refused with
        ``busy``; a path that is no trash address is refused with ``invalid`` first, even where a mount stands.
        When the kernel's records could not be removed, the result carries one error of severity ``warning`` and
        the trash's own outcome is kept.

        Every committed destroy and every expired-root retention slice records its caller and destroyed roots in the
        mount's trash history, kept for the mount's ``history_days`` (365 by default, and never shorter than
        ``trash_days``). The retention pass removes older trash-history rows in bounded slices as its final phase.
        Text printed by a shell line or program and kept in ``vfs_calls`` (up to 8,192 characters per stream) is
        not removed when the file is destroyed. Pass ``log_text=False`` to keep no printed text.
        """
        call: dict[str, object] = {"path": path, "authority": authority}
        if (wrong := self._gate_params("destroy", **call)) is not None:
            return refused("destroy", wrong)
        result = await self._route_single("destroy", Rows[Change], path, None, call=call, authority=authority)
        if result.success and self._is_the_roots_trash(path):
            warnings = [] if (left := await self._end_sessions()) is None else [left]
            try:
                await self._kernel_store.destroy_expired()
            except KernelStoreUnavailable as failure:
                why = failure.error.message
                detail = f"the retention pass ran, and the kernel's expired records were not removed: {why}"
                warnings.append(classified(ErrorKind.unavailable, severity=Severity.warning, detail=detail))
            if warnings:
                result = result.model_copy(update={"errors": [*result.errors, *warnings]})
        return result

    async def accept_body(self, path: str, *, authority: Authority | None = None) -> Rows[Change]:
        """Accept a file's stored body as found, advancing its version under the system actor.

        Reserved to ``Authority.system()``; any other caller is refused with pathless ``permission_denied`` before any
        storage work. On a healthy file the call returns ``unchanged`` with no mutation. On a mismatched file it keeps
        the stored bytes, archives the displaced version marked with ``accepted_as_version``, advances the live row,
        invalidates derived index and render state, and returns ``updated`` beside the old integrity warning.
        """
        call: dict[str, object] = {"path": path, "authority": authority}
        if (wrong := self._gate_params("accept_body", **call)) is not None:
            return refused("accept_body", wrong)
        if not self._mounts:
            return refused("accept_body", closed_error())
        if not caller_for(authority, self._default_authority, op="accept_body").is_system:
            return refused("accept_body", classified(ErrorKind.permission_denied, detail=ACCEPT_BODY_SYSTEM_ONLY))
        return await self._route_single("accept_body", Rows[Change], path, None, call=call, authority=authority)

    async def mkdir(
        self,
        path: str,
        *,
        parents: bool = False,
        exist_ok: bool = False,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]:
        """Make a directory at ``path``.

        If ``parents`` is false, every directory above ``path`` must already exist. If ``parents`` is true, the
        missing ones are made. If ``exist_ok`` is true, a directory that is already there is accepted.

        The call returns a :class:`Rows`. A path that already holds something is refused with ``exists``.
        ``exist_ok`` forgives only a directory, so a file there is still refused. A path that holds only deleted
        rows holds nothing, and the directory is made there. Beneath such a path the call is ``not_found`` there,
        with the ``vfs.trashed`` hint, unless ``parents`` makes the missing directory.

        ``request_key`` makes the call safe to send again where the storage keeps answers, as the class says.
        """
        call: dict[str, object] = {
            "path": path,
            "parents": parents,
            "exist_ok": exist_ok,
            "request_key": request_key,
            "authority": authority,
        }
        wrong = self._gate_params("mkdir", **call)
        if wrong is not None:
            return refused("mkdir", wrong)
        return await self._route_single(
            "mkdir",
            Rows[Change],
            path,
            None,
            call=call,
            parents=parents,
            exist_ok=exist_ok,
            request_key=request_key,
            authority=authority,
        )

    async def mkedge(
        self,
        edges: Sequence[Edge] | None = None,
        *,
        source: str | None = None,
        target: str | None = None,
        edge_type: str | None = None,
        provenance: AuthoredProvenance = "system",
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[EdgeChange]:
        """Make typed edges between entries, or refresh the ones that exist.

        Pass ``edges``, or pass ``source``, ``target`` and ``edge_type``, and never both. ``edges`` is a
        sequence of :class:`Edge`, which can also carry a ``weight`` and a ``distance``. The three
        names are short for one edge. ``provenance`` says what kind of author made the edges, and it
        is stamped on every edge in the call. The value ``extracted`` is kept for ``rebuild``.

        The call returns a :class:`Rows`. An edge that already exists is refreshed and reported as
        ``updated``. The two ends of an edge must lie in one :term:`mount`, or the edge is refused with
        ``cross_mount``. The same edge given twice in one call is refused with ``invalid``. The gate
        must allow a write at the path of each end.

        Either end may be a tool's path: ``/bin/<name>``, a file of the root storage for a host's tool,
        a word vfs ships or a builtin of bash, or ``/mcp/<server>/tools/<name>``, a tool a connected
        server lists. A tool belongs to the root mount, so it is linked to a file of the root mount or
        to another tool. A tool end needs what a file end needs in its place: ``contribute`` at the
        tool's path as the source (beneath ``/bin``, only the system holds above ``read``), and
        ``list`` as the target. A name the caller may not list, or one no tool has, is refused with
        ``not_found`` as a file that is not there is, and no other path inside ``/dev``, ``/mcp`` or
        ``/proc`` is an end. An edge to a ``/bin`` tool follows its stored entry; an edge to a
        connected server's tool outlives the tool's listing and returns when the server lists it again.

        ``request_key`` makes the call safe to send again where the storage keeps answers, as the class says.
        """
        call: dict[str, object] = {
            "edges": edges,
            "source": source,
            "target": target,
            "edge_type": edge_type,
            "provenance": provenance,
            "request_key": request_key,
            "authority": authority,
        }
        wrong = self._gate_params("mkedge", **call)
        if wrong is not None:
            return refused("mkedge", wrong)
        return await self._route_edge_batch(
            "mkedge",
            edges,
            call=call,
            source=source,
            target=target,
            edge_type=edge_type,
            authority=authority,
            provenance=provenance,
            request_key=request_key,
        )

    async def rmedge(
        self,
        edges: Sequence[Edge] | None = None,
        *,
        source: str | None = None,
        target: str | None = None,
        edge_type: str | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[EdgeChange]:
        """Remove typed edges, each named exactly as it was made.

        The arguments are those of :meth:`mkedge`, without ``provenance``. The reserved edge type
        ``fs`` cannot be named here, so the edges that mirror the directory tree cannot be removed.

        The call returns a :class:`Rows`. An edge that is not there is a ``not_found`` warning on its
        own row and never fails the call, because the end state is the same. The two ends must lie in
        one :term:`mount`, or the edge is refused with ``cross_mount``. The gate must allow a write at
        the path of each end.

        An end may be a tool's path, as for :meth:`mkedge`. Beneath ``/bin``, ``rmedge`` acts on live
        entries as for any file. Beneath ``/mcp``, the source needs ``contribute`` at the tool's path
        whether or not the server lists the tool now, so an edge that outlived its listing can be
        removed; a target the caller may not list is answered as an edge that is not there.

        ``request_key`` makes the call safe to send again where the storage keeps answers, as the class says.
        """
        call: dict[str, object] = {
            "edges": edges,
            "source": source,
            "target": target,
            "edge_type": edge_type,
            "request_key": request_key,
            "authority": authority,
        }
        wrong = self._gate_params("rmedge", **call)
        if wrong is not None:
            return refused("rmedge", wrong)
        return await self._route_edge_batch(
            "rmedge",
            edges,
            call=call,
            source=source,
            target=target,
            edge_type=edge_type,
            authority=authority,
            request_key=request_key,
        )

    async def move(
        self,
        src: str | None = None,
        dest: str | None = None,
        moves: Sequence[TwoPathOperation | tuple[str, str]] | None = None,
        *,
        replace: bool = False,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        if_dest_vid: Vid | Literal["absent"] | None = None,
        if_dest_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]:
        """Move one :term:`entry`, or each pair in ``moves``, to a new path.

        Pass ``src`` and ``dest``, or pass ``moves``, and never both. ``moves`` is a sequence of pairs, each a
        :class:`TwoPathOperation` or a tuple of two strings. A directory moves with everything beneath it.

        Both paths of a pair must lie in one :term:`mount` (else ``cross_mount``), and a mount point or subtree
        holding one is ``busy``. Every pair is checked before any storage is called. Moved files keep their recorded
        ``content_hash`` (never checked) and executable bit.

        With ``replace=True``, a file may replace an occupied file: the moved file keeps its identity, history, edges,
        owner, and executable bit while the replaced file is soft-deleted into the trash (restorable once the path is
        free), requiring ``read_write`` (or ownership) on the occupant and the ``delete`` capability on the mount
        (else ``unsupported``). Directories never replace (``exists``). Pipelines replacing file bodies at scale
        should prefer :meth:`write` or :meth:`copy` with ``replace=True`` so they do not accumulate deleted rows.

        ``if_vid`` (single form) and ``if_vids`` (batch form) always require each named source to hold its vid.
        ``if_dest_vid`` (single form) and ``if_dest_vids`` (batch form) are lawful only with ``replace=True`` and
        require each named destination to hold its vid or ``ABSENT`` (unkeyed destinations are last-writer-wins).
        Mismatches refuse ``conflict`` (or ``exists`` for an occupied destination under ``ABSENT``, ``not_found`` for
        an absent destination under a specific vid); a mount issuing no vid refuses ``unsupported``. Deleted rows
        beneath a moved directory stay at their own paths. ``request_key`` makes the call safe to resend where the
        storage keeps answers.
        """
        call: dict[str, object] = {
            "src": src,
            "dest": dest,
            "moves": moves,
            "replace": replace,
            "if_vid": if_vid,
            "if_vids": if_vids,
            "if_dest_vid": if_dest_vid,
            "if_dest_vids": if_dest_vids,
            "request_key": request_key,
            "authority": authority,
        }
        wrong = self._gate_params("move", **call)
        if wrong is not None:
            return refused("move", wrong)
        src_required = single_or_batch(src, if_vid, if_vids)
        dest_required = single_or_batch(dest, if_dest_vid, if_dest_vids)
        return await self._route_pairs(
            "move",
            src,
            dest,
            moves,
            call=call,
            replace=replace,
            src_required=src_required,
            dest_required=dest_required,
            request_key=request_key,
            authority=authority,
        )

    async def copy(
        self,
        src: str | None = None,
        dest: str | None = None,
        copies: Sequence[TwoPathOperation | tuple[str, str]] | None = None,
        *,
        replace: bool = False,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        if_dest_vid: Vid | Literal["absent"] | None = None,
        if_dest_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]:
        """Copy one :term:`entry`, or each pair in ``copies``, to a new path.

        Arguments match :meth:`move` with ``copies`` in place of ``moves``. The source is only read, so only ``dest``
        is write-gated and checked for ``busy``. Copying a directory requires the ``mkdir`` capability on the mount
        (else ``unsupported``). Copied files carry their source's recorded hash, raw bytes, and executable bit without
        laundering a damaged source.

        With ``replace=True``, a file may replace an occupied file in place: the destination keeps its identity, owner,
        and executable bit while its displaced body is archived as a version (requiring ``contribute`` or ownership on
        the occupant; an identical healthy body returns ``unchanged``). ``if_vid`` (single form) and ``if_vids``
        (batch form) guard each named source against concurrent changes (with or without ``replace=True``);
        ``if_dest_vid`` and ``if_dest_vids`` (with ``replace=True``) guard each named destination against concurrent
        changes (unkeyed destinations are last-writer-wins). Directories never replace (``exists``). A file ``copy``
        across two mounts runs as a byte-paged verified ``read`` on the source mount and ``write`` on the destination
        mount, returning one ``INFO`` ``cross_mount`` record per mount pair; directory copies and keyed copies across
        mounts stay ``cross_mount``. ``request_key`` makes an in-mount call safe to resend where the storage keeps
        answers.

        A copy across two mounts is proven and run page by page, a page holding the files whose bodies fit 8 MiB
        together, or one larger file alone. Rights are checked on every page: the source mount judges the page's read
        and the destination mount judges the page's write, as that page runs. Before a policy is asked, only the first
        page is proven, with the sizing read of the sources and the destination's judgement of that page's write. A
        later page the destination refuses is therefore found after the policy was asked and after the earlier pages
        landed; those files stay, as they do with no policy, and the answer holds the refusal beside the rows that
        landed.
        """
        call: dict[str, object] = {
            "src": src,
            "dest": dest,
            "copies": copies,
            "replace": replace,
            "if_vid": if_vid,
            "if_vids": if_vids,
            "if_dest_vid": if_dest_vid,
            "if_dest_vids": if_dest_vids,
            "request_key": request_key,
            "authority": authority,
        }
        wrong = self._gate_params("copy", **call)
        if wrong is not None:
            return refused("copy", wrong)
        src_required = single_or_batch(src, if_vid, if_vids)
        dest_required = single_or_batch(dest, if_dest_vid, if_dest_vids)
        return await self._route_pairs(
            "copy",
            src,
            dest,
            copies,
            call=call,
            replace=replace,
            src_required=src_required,
            dest_required=dest_required,
            request_key=request_key,
            authority=authority,
        )

    async def chmod(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        executable: bool,
        authority: Authority | None = None,
    ) -> Rows[Change]:
        """Set or clear the executable bit of the file at ``path``, or of each file in ``paths``.

        The bit is the one mode bit a file stores: set, the file is marked as meant to be run by naming
        it; cleared, it is not. It is not a right. Who may read or write a file is decided by grants, and a
        script runs as its caller. ``executable`` is ``True`` to set the bit and ``False`` to clear it, the
        same for every target; a batch whose files want different values is two calls, or a ``write`` of
        entries that each state their own.

        Changing the bit needs the rung of an edit, ``contribute``, and a file's owner may change its own at
        any rung. A ``chmod`` that changes the bit adds one to the file's version and sets ``updated_at``, so
        a vid names the file with its bit, and a write guarded by an older vid is refused with ``conflict``.
        It keeps no version row, since it replaces no body, and the file's body and index state are left as
        they were. A ``chmod`` to the bit the file holds writes nothing: its row comes back ``unchanged`` at
        the version it had, so the call may be sent again and changes nothing the second time.

        The call returns a :class:`Rows` whose rows carry ``path``, ``kind``, ``executable``, ``version``
        and ``vid``, with ``status`` ``updated`` or ``unchanged``. A path that holds no live file the caller
        may see is ``not_found``, with the ``vfs.trashed`` hint where a deleted row stands; a caller below
        the rung is ``permission_denied``; a directory is ``wrong_kind``, since whoever may list a directory
        may enter it; a path beneath ``/.vfs`` or in the trash is ``invalid``; a read-only :term:`mount` is
        ``read_only``; and a mount whose storage keeps no bit, or masks ``chmod``, is ``unsupported``. One
        call on one mount changes every target or none: one refused target refuses the mount's batch.
        """
        call: dict[str, object] = {"path": path, "paths": paths, "executable": executable, "authority": authority}
        wrong = self._gate_params("chmod", **call)
        if wrong is not None:
            return refused("chmod", wrong)
        return await self._route_single(
            "chmod", Rows[Change], path, paths, call=call, executable=executable, authority=authority
        )

    # -------------------------------------------------------------------
    # public methods — find
    # -------------------------------------------------------------------

    async def glob(
        self,
        pattern: str,
        *,
        paths: Sequence[str] | None = None,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        case_mode: CaseMode = "sensitive",
        kind: ObjectKind | None = None,
        max_count: int | None = None,
        after: str | None = None,
        limit: int | None = None,
        columns: AbstractSet[str] | Sequence[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[EntryRow]:
        """Find entries whose path matches ``pattern``. A call that leaves ``paths`` out reaches every :term:`mount`.

        In a pattern, ``*`` matches inside one segment of a path, ``**`` matches across segments, and
        ``{a,b}`` matches either choice. A pattern with choices is first expanded into its
        :term:`arms <arm>`. A pattern with a ``/`` in it is matched from each root in ``paths``, or from
        ``/`` when there is none. A pattern with no ``/`` matches the name of an :term:`entry` at any
        depth.

        An entry is kept when ``pattern`` matches it. It is dropped when a pattern in ``globs_not``
        matches it, when ``ext`` or ``ext_not`` rules its extension out, or when it is not of ``kind``.
        ``case_mode`` says how letter case is treated, as in :meth:`grep`: a folded call matches
        ``pattern`` and ``globs_not`` under grep's fold, while ``paths`` and the ``/trash`` view's
        head are still read exactly. ``paths`` are the roots to search beneath. Each root is checked
        while the search runs. The root's own row is returned when the pattern matches it and nothing
        drops it. A :term:`mount` point that matches is returned as the root of its storage, as in
        :meth:`ls`.

        To look again at what an earlier answer found, pass its ``paths`` as ``paths``. Each is a root:
        a file is looked at alone, and a directory with everything beneath it. An empty ``paths`` is a
        hand-off of nothing: the call looks nowhere and answers no row. Leave ``paths`` out, or pass
        ``None``, to reach every mount.

        ``max_count`` must be at least 1. It limits the answer of each mount and the merged result, so
        the call returns at most ``max_count`` rows. The rows are in merge order. The roots and the
        mount points that match come first, then the mounts that ``paths`` names, and then the other
        mounts in table order.

        ``after`` and ``limit`` page the matches in path order across every mount, as they page :meth:`ls`, and take any
        path as the key. A result that holds live rows and trash entries is ordered in face path order (live paths and
        ``/trash/...`` paths alike), and its pages repeat and lose nothing. A :term:`page` takes no
        ``max_count``. A page cut short by the time budget carries the ``truncated`` warning,
        and its key resumes after the last row it judged; a page that judged no row ends the listing there, with the
        warning.

        The call returns a :class:`Rows`. The set of matches is the same wherever the mounts are placed. The order is
        not, so the first ``max_count`` rows can differ from one layout to another. A root that is not there is an error
        for that root, beside the rows of the roots that are. Each stage that matches rows runs within a time budget. A
        stage that reaches it returns what it finished, with one ``truncated`` warning that says what would shrink the
        search. A pattern that cannot be parsed is refused with ``invalid``.
        """
        call: dict[str, object] = {
            "pattern": pattern,
            "paths": paths,
            "ext": ext,
            "ext_not": ext_not,
            "globs_not": globs_not,
            "case_mode": case_mode,
            "kind": kind,
            "max_count": max_count,
            "after": after,
            "limit": limit,
            "columns": columns,
            "authority": authority,
        }
        wrong = self._gate_params("glob", **call)
        if wrong is not None:
            return refused("glob", wrong)
        columns = normalize_columns(columns)
        call["columns"] = columns
        if max_count is not None and (cap := current_verb_ceilings().glob_max_count) is not None and max_count > cap:
            return refused("glob", classified(ErrorKind.invalid, detail=f"glob.max_count: must be <= {cap}"))
        fold = folds(case_mode, pattern)
        cursor = Cursor.opened("glob", after, limit)
        if cursor is not None and (problem := cursor.refusal()) is not None:
            return refused("glob", classified(ErrorKind.invalid, detail=problem))
        if (
            cursor is not None
            and cursor.after is not None
            and (meta_err := self._meta_root_refusal(cursor.after)) is not None
        ):
            return refused("glob", meta_err)
        try:
            arms = expand_channel("pattern", (pattern,))
            globs_not = expand_channel("globs_not", globs_not)
        except PatternError as exc:
            return refused("glob", classified(ErrorKind.invalid, detail=str(exc)))
        build = partial(
            self._glob_dispatches,
            filters=PathFilters(admissions=arms, exclusions=globs_not, ext=ext, ext_not=ext_not, fold=fold),
            cursor=cursor,
            kind=kind,
            max_count=max_count,
            columns=columns,
            authority=authority,
        )
        found = await self._route_fanout(
            "glob", Rows[EntryRow], build, call=call, paths=paths, patterns=(*arms, *globs_not)
        )
        # The caller's limit is applied again after the merge, so it is not multiplied by the number of mounts.
        return self._cap_rows(found, max_count) if cursor is None else cursor.page(found)

    async def grep(
        self,
        pattern: str,
        *,
        paths: Sequence[str] | None = None,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        case_mode: CaseMode = "sensitive",
        fixed_strings: bool = False,
        word_regexp: bool = False,
        invert_match: bool = False,
        before_context: int = 0,
        after_context: int = 0,
        output_mode: GrepOutputMode = "lines",
        max_count: int | None = None,
        allow_scan: bool = False,
        columns: AbstractSet[str] | Sequence[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[GrepHit]:
        """Search the content of files for ``pattern``. A call that leaves ``paths`` out reaches every :term:`mount`.

        ``pattern`` is a regular expression, or plain text when ``fixed_strings`` is true. It is matched
        against content only and never against a path. ``case_mode`` says how letter case is treated.
        ``word_regexp`` matches whole words only. ``invert_match`` reports the lines that do not match.
        ``before_context`` and ``after_context`` add that many lines around each match. ``output_mode``
        picks what comes back for each file. ``max_count`` limits the matches in each file, as the
        ``-m`` of ripgrep does. It does not limit the rows, and the call returns one row for each file
        that matches.

        ``globs`` and ``globs_not`` choose the files by path, in the pattern language of :meth:`glob`.
        ``ext`` and ``ext_not`` choose them by extension. ``paths`` are the roots to search beneath,
        and each root is checked as :meth:`glob` checks it. A root that is a file is searched too,
        when the globs pass its path.

        A storage with an index refuses a pattern that its index cannot serve. If ``allow_scan`` is
        true, it reads every file for that pattern. A storage that always reads every file ignores
        ``allow_scan``. An index an upgrade has made stale answers ``unavailable`` until ``rebuild`` has run.

        To look inside what an earlier answer found, pass its ``paths`` as ``paths``. An empty ``paths``
        answers no row; ``None`` reaches every mount. A grep hit is not a verified read; call :meth:`read` to verify.

        The call returns a :class:`Rows`. A root that is not there is an error for that root, beside
        the rows of the roots that are. Each stage runs within a time budget. A stage that reaches it
        returns the matches found so far, with one ``truncated`` warning. A pattern in ``globs`` or
        ``globs_not`` that cannot be parsed is refused with ``invalid``.
        """
        call: dict[str, object] = {
            "pattern": pattern,
            "paths": paths,
            "ext": ext,
            "ext_not": ext_not,
            "globs": globs,
            "globs_not": globs_not,
            "case_mode": case_mode,
            "fixed_strings": fixed_strings,
            "word_regexp": word_regexp,
            "invert_match": invert_match,
            "before_context": before_context,
            "after_context": after_context,
            "output_mode": output_mode,
            "max_count": max_count,
            "allow_scan": allow_scan,
            "columns": columns,
            "authority": authority,
        }
        wrong = self._gate_params("grep", **call)
        if wrong is not None:
            return refused("grep", wrong)
        columns = normalize_columns(columns)
        call["columns"] = columns
        try:
            globs = expand_channel("globs", globs)
            globs_not = expand_channel("globs_not", globs_not)
        except PatternError as exc:
            return refused("grep", classified(ErrorKind.invalid, detail=str(exc)))
        grep_opts = GrepViewOptions(
            pattern=pattern,
            case_mode=case_mode,
            fixed_strings=fixed_strings,
            word_regexp=word_regexp,
            invert_match=invert_match,
            before_context=before_context,
            after_context=after_context,
            output_mode=output_mode,
            max_count=max_count,
        )
        build = partial(
            self._grep_dispatches,
            filters=PathFilters(admissions=globs, exclusions=globs_not, ext=ext, ext_not=ext_not),
            op="grep",
            answer=Rows[GrepHit],
            authority=authority,
            grep_options=grep_opts,
            pattern=pattern,
            case_mode=case_mode,
            fixed_strings=fixed_strings,
            word_regexp=word_regexp,
            invert_match=invert_match,
            before_context=before_context,
            after_context=after_context,
            output_mode=output_mode,
            max_count=max_count,
            allow_scan=allow_scan,
            columns=columns,
        )
        byte_cap = (
            current_verb_ceilings().read_bytes
            if output_mode == "lines" and columns is not None and "content" in columns
            else None
        )
        checked_patterns = (*globs, *globs_not)
        if byte_cap is not None:
            with read_budget(byte_cap):
                return await self._route_fanout(
                    "grep", Rows[GrepHit], build, call=call, paths=paths, patterns=checked_patterns
                )
        return await self._route_fanout("grep", Rows[GrepHit], build, call=call, paths=paths, patterns=checked_patterns)

    async def search(
        self,
        query: str,
        *,
        limit: int = 10,
        paths: Sequence[str] | None = None,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        columns: AbstractSet[str] | Sequence[str] | None = None,
        authority: Authority | None = None,
    ) -> Ranking:
        """Search for ``query`` and return one ranked list of entries.

        The caller does not pick how the search is done. Each storage ranks by the signals it keeps,
        which can be vectors, words and links, and joins them as it sees fit. ``limit`` is the most
        rows returned. ``globs``, ``globs_not``, ``ext`` and ``ext_not`` choose the files as they do
        for :meth:`grep`, and ``paths`` are the roots to search beneath, checked as :meth:`glob` checks
        them.

        If one :term:`mount` answers, its order and its scores are the answer, cut to ``limit``. If
        more than one can answer, each is asked for ``min(3 * limit, 256)`` rows and the kernel merges
        them. The merge puts every row on one scale, with one BM25 over the text that came back. It
        never changes the order a mount gave its own rows, so each mount contributes the first rows of
        its own answer. The merged scores are scaled to lie between 0 and 1.

        An answer carries at most ``6 * limit`` regions, whichever rows they are in. Every row keeps its
        best region, and the rest go to the regions with the highest scores in the whole answer, so one
        file may carry many. A mount whose ranker declares a number of chunks for each file cuts every
        file to that number first. An answer merged from several mounts is held to the same total.
        ``region_count`` on a :class:`SearchHit` says how many of the file's regions were ranked.

        To rank only what an earlier answer found, pass its ``paths`` as ``paths``. Each is a root, as
        it is for :meth:`glob`. An empty ``paths`` is a hand-off of nothing, and the call answers no
        row; ``None`` reaches every mount.

        A search also ranks the manuals of the :term:`tools <tool>` the caller may read. Manuals under
        ``/bin`` are files of the root storage, ranked by its index alongside other files — by their
        words as soon as written and by their vectors after the next index pass. Connected MCP servers'
        tools under ``/mcp`` are answered by a router head beside the mounts: a search with no path, or
        rooted at ``/``, reaches both; one rooted at or beneath ``/mcp`` reaches connected servers; one
        rooted beneath another mount reaches neither. A tool's row is at the tool's path, and a
        connected server's tool carries one region, its manual, to its first 4,096 bytes. A tool the
        caller holds below ``read`` is never ranked, and changes no score, count or record. A connected
        server's manual is ranked by its words, and by its vector where the file system holds a tool
        embedder; it is ranked by its words until its vector is made, and no search waits for one.
        ``globs``, ``globs_not``, ``ext`` and ``ext_not`` judge a tool by its path: any ``ext`` leaves
        out every tool of ``/bin``, whose names hold no dot, and ``globs_not=("/bin/**", "/mcp/**")``
        searches the files alone.

        The call returns a :class:`Ranking`. After a merge, its ``legs`` field says how the merge was
        made. A root that is not there is an error for that root, beside the rows of the roots that are.
        A pattern in ``globs`` or ``globs_not`` that cannot be parsed is refused with ``invalid``.
        """
        call: dict[str, object] = {
            "query": query,
            "limit": limit,
            "paths": paths,
            "ext": ext,
            "ext_not": ext_not,
            "globs": globs,
            "globs_not": globs_not,
            "columns": columns,
            "authority": authority,
        }
        wrong = self._gate_params("search", **call)
        if wrong is not None:
            return refused("search", wrong)
        columns = normalize_columns(columns)
        call["columns"] = columns
        if (cap := current_verb_ceilings().search_limit) is not None and limit > cap:
            return refused("search", classified(ErrorKind.invalid, detail=f"search.limit: must be <= {cap}"))
        try:
            globs = expand_channel("globs", globs, verb="search")
            globs_not = expand_channel("globs_not", globs_not)
        except PatternError as exc:
            return refused("search", classified(ErrorKind.invalid, detail=str(exc)))
        ranked = _Ranked(query, limit, fanout_depth(limit))
        build = partial(
            self._grep_dispatches,
            filters=PathFilters(globs, globs_not, ext, ext_not),
            op="search",
            answer=Ranking,
            depth=ranked.depth,
            authority=authority,
            query=query,
            limit=limit,
            columns=columns,
        )
        return await self._route_fanout(
            "search",
            Ranking,
            build,
            partial(self._rank_fanout, ranked),
            call=call,
            paths=paths,
            patterns=(*globs, *globs_not),
        )

    async def traverse(
        self,
        method: str,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        depth: int | None = TRAVERSE_DEPTH_DEFAULT,
        edge_types: tuple[str, ...] = (),
        edge_types_not: tuple[str, ...] = (),
        minimal: bool = False,
        limit: int | None = TRAVERSE_LIMIT_DEFAULT,
        columns: AbstractSet[str] | Sequence[str] | None = None,
        authority: Authority | None = None,
    ) -> Graph:
        """Walk the edges from one or more starting entries.

        ``method`` is ``inbound``, ``outbound`` or ``neighborhood`` to walk, or ``meet`` to find what
        connects the starts. Pass ``path`` for one start, or ``paths`` for several. Each
        :term:`mount` walks its own edges, so a walk never follows an edge out of its storage.

        ``depth`` is the number of hops from the nearest start, and ``None`` walks until nothing new is
        reached. ``edge_types`` names the types to follow. If it is empty, every type that an author
        made is followed, and the ``fs`` type is followed only when it is named. ``edge_types_not``
        names types to leave out. ``limit`` is the most nodes from each storage, nearest first. If
        ``minimal`` is true, a ``meet`` keeps only the nodes that hold the starts together.

        A start may be a tool's path, ``/bin/<name>`` or ``/mcp/<server>/tools/<name>``, and a walk
        passes through a tool as through a file. A tool's node is the tool's own row by the caller's
        rung: its manual's facts at ``read``, a bare row at ``list``. A tool the caller may not list,
        or one a server no longer lists, is in no walk, and neither is anything reached only through
        it, so such a walk can hold fewer nodes than ``limit``. A start the caller may not list, or
        one no tool has, is refused with ``not_found``.

        The call returns a :class:`Graph`. Its ``nodes`` are the entries reached, each with its
        ``depth``, and its ``edges`` are the chosen edges among them, each named by its ``source``,
        ``type`` and ``target``. It names one operation, ``traverse``, whatever the method. A walk
        that ``limit`` or the time budget cut short carries a ``truncated`` warning. A ``method`` that
        is not one of the four is refused with ``invalid`` before any storage is called.
        """
        kwargs: dict[str, Any] = {
            "method": method,
            "depth": depth,
            "edge_types": edge_types,
            "edge_types_not": edge_types_not,
            "minimal": minimal,
            "limit": limit,
            "columns": columns,
        }
        call: dict[str, object] = {"path": path, "paths": paths, "authority": authority, **kwargs}
        wrong = self._gate_params("traverse", **call)
        if wrong is not None:
            return refused("traverse", wrong)
        columns = normalize_columns(columns)
        kwargs["columns"] = columns
        call["columns"] = columns
        ceilings = current_verb_ceilings()
        if ceilings.traverse_depth is not None and (depth is None or depth > ceilings.traverse_depth):
            detail = (
                f"traverse.depth: must be an integer <= {ceilings.traverse_depth} (unbounded depth is not allowed)"
                if depth is None
                else f"traverse.depth: must be <= {ceilings.traverse_depth}"
            )
            return refused("traverse", classified(ErrorKind.invalid, detail=detail))
        if ceilings.traverse_limit is not None and (limit is None or limit > ceilings.traverse_limit):
            detail = (
                f"traverse.limit: must be an integer <= {ceilings.traverse_limit} (unbounded limit is not allowed)"
                if limit is None
                else f"traverse.limit: must be <= {ceilings.traverse_limit}"
            )
            return refused("traverse", classified(ErrorKind.invalid, detail=detail))
        return await self._walk(path, paths, call=call, authority=authority, **kwargs)

    async def _walk(
        self,
        path: str | None,
        paths: Sequence[str] | None,
        *,
        call: dict[str, object],
        authority: Authority | None,
        **kwargs: Any,
    ) -> Graph:
        """Route a walk, a seed at a tool proven first, and show each tool it reached by the caller's rung."""
        if not self._mounts:
            return refused("traverse", closed_error(), answer=Graph)
        who = caller_for(authority, self._default_authority, op="traverse")
        root = self._mounts[ROOT]
        starts: list[Path] = []
        seeds: list[ToolEnd] = []
        for named in (path,) if path is not None else tuple(paths or ()):
            full = self._resolve_face_path(named, verb="traverse")
            if isinstance(full, ResultError):
                # The face's own refusal names the path sent, so nothing of it is put at a face address.
                return await self._route_single(
                    "traverse", Graph, path, paths, call=call, authority=authority, **kwargs
                )
            starts.append(full)
            if (seam := tool_seam(full)) is not None:
                seeds.append(ToolEnd(full, seam, "source"))
        with self._tools(who) as tools:
            proven: dict[Path, Rung] = {}
            if seeds:
                rungs = await prove_seeds(tools, root, seeds, who)
                if isinstance(rungs, list):
                    return await self._refused_seeds(rungs, starts, call=call, authority=authority, **kwargs)
                proven = rungs
            graph = await self._route_single("traverse", Graph, path, paths, call=call, authority=authority, **kwargs)
            return await shown_walk(
                tools,
                root,
                graph,
                seeds=starts,
                proven=proven,
                method=kwargs["method"],
                columns=kwargs.get("columns"),
                who=who,
            )

    async def _refused_seeds(
        self,
        refusals: list[ResultError],
        starts: Sequence[Path],
        *,
        call: dict[str, object],
        authority: Authority | None,
        **kwargs: Any,
    ) -> Graph:
        """The refusal of a walk with a seed at a tool it may not name, beside a view's own refusal of another seed."""
        views = [str(full) for full in starts if tool_seam(full) is None and _is_router_view(full)]
        if views:
            other = await self._route_single("traverse", Graph, None, views, call=call, authority=authority, **kwargs)
            refusals = [*refusals, *(error for error in other.errors if error.is_fatal)]
        once = list({(error.kind, error.path): error for error in refusals}.values())
        order = {full: index for index, full in enumerate(starts)}
        once.sort(key=lambda error: order.get(Path(error.path or ROOT), len(order)))
        return refused("traverse", *once, answer=Graph)

    # -------------------------------------------------------------------
    # public methods — execution
    # -------------------------------------------------------------------

    async def cli(
        self,
        line: str,
        *,
        cwd: str = "/",
        stdin: bytes = b"",
        limits: Mapping[str, int] | None = None,
        authority: Authority | None = None,
    ) -> Run:
        """Run a line of bash as the caller, every file it reads, lists or writes a call of a public verb.

        A line that does not parse, holds a refused word or spends a parse budget fails and changes nothing.
        ``limits`` lowers the kernel's budgets for this line, as ``{"verb_calls": 100}``; any other is ``invalid``.
        A script the line starts, by its path or as ``bash FILE``, has the same ceilings and a count of its own:
        the deadline and ``hop_budget`` bound the line with all it starts.
        A budget spent while the line runs, a program's verb calls counted, ends it with status 137; one spent
        before it starts (``fuel``, ``tokens``, ``depth``, ``source_bytes``, ``memory_bytes``) fails it with status 2.
        A line never runs as the system actor. :mod:`vfs.shell` holds the whole contract.

        A line run through a :term:`session` returns at most 32,768 characters of its two streams.
        A stream past its share keeps its first whole lines and one marker line, and the whole
        stream is saved as a file under ``output/`` in the :term:`session folder` before the call
        returns. The marker names the file, and so does ``saved`` on the result. A line run through
        no session is returned whole and saves nothing.

        A line run through a session is one of the session's calls: a file it shows is remembered,
        and a file it changes is held to the version the session was shown. A line run through
        no session remembers nothing and is not held.
        """
        return await self._run_cli_call(line, cwd=cwd, stdin=stdin, limits=limits, env=None, authority=authority)

    @logged_as("cli")
    async def _tool_cli(
        self,
        line: str,
        *,
        cwd: str = "/",
        stdin: bytes = b"",
        limits: Mapping[str, int] | None = None,
        env: Mapping[str, str] | None = None,
        authority: Authority | None = None,
    ) -> Run:
        """A tool context's ``cli``: starts in *cwd* with the enclosing call's *env* overlaid, logged as ``cli``."""
        return await self._run_cli_call(line, cwd=cwd, stdin=stdin, limits=limits, env=env, authority=authority)

    async def _run_cli_call(
        self,
        line: str,
        *,
        cwd: str,
        stdin: bytes,
        limits: Mapping[str, int] | None,
        env: Mapping[str, str] | None,
        authority: Authority | None,
    ) -> Run:
        """Shared body of :meth:`cli` and :meth:`_tool_cli`."""
        if self in decisions.current_context().consulting:
            return refused_line(classified(ErrorKind.invalid, detail=_CONSULTING_DETAIL))
        if (resolved_cwd := resolve_path(cwd)).path is not None and (
            meta_err := self._meta_root_refusal(resolved_cwd.path)
        ) is not None:
            return refused_line(meta_err)
        who = caller_for(authority, self._default_authority, op="cli")
        run = await run_cli(
            self,
            line,
            who,
            self._lines,
            limits=limits,
            cwd=cwd,
            stdin=stdin,
            env=env,
        )
        return await self._with_saved_output(run, who)

    @logged_as("cli")
    async def _session_cli(
        self,
        router: SessionGuard,
        line: str,
        *,
        cwd: str | None = None,
        stdin: bytes = b"",
        limits: Mapping[str, int] | None = None,
        authority: Authority | None = None,
    ) -> Run:
        """A handle's ``cli``: the line run from its session's shell, the guard its *router*, logged as a ``cli`` call.

        One read finds what the session's shell kept at the call's turn, after every refusal that
        needs no statement. The line runs from it, and when it ran to its end and left another
        state, that state is stored before the reply is cut and returned. A store that cannot be
        read refuses the line, and one that cannot be written leaves the result with a warning.
        """
        if self in decisions.current_context().consulting:
            return refused_line(classified(ErrorKind.invalid, detail=_CONSULTING_DETAIL))
        if (
            cwd is not None
            and (resolved_cwd := resolve_path(cwd)).path is not None
            and (meta_err := self._meta_root_refusal(resolved_cwd.path)) is not None
        ):
            return refused_line(meta_err)
        who = caller_for(authority, self._default_authority, op="cli")
        refusal = line_refusal(who, self._lines, limits)
        if refusal is not None:
            return refusal
        store, ref, number = self._kernel_store, router.ref, router.turn_number
        try:
            stored = await line_state(store, ref, number)
            state = START_STATE if stored is None else decode_shell_state(stored)
        except KernelStoreUnavailable as failure:
            return refused_line(failure.error)
        except ValueError:
            return refused_line(classified(ErrorKind.internal, None, detail=_SHELL_STATE_DETAIL))
        run, end = await run_session_cli(
            router,
            line,
            who,
            self._lines,
            state=state,
            cwd=cwd,
            limits=limits,
            stdin=stdin,
        )
        if end is not None and end != state:
            warning = await keep_line_state(store, ref, number, encode_shell_state(end))
            if warning is not None:
                run = run.model_copy(update={"errors": [*run.errors, warning]})
        return await self._with_saved_output(run, who)

    async def _with_saved_output(self, run: Run, who: Authority) -> Run:
        """*run* as its caller is handed it: cut to the reply, each cut stream saved whole in the session's folder.

        Only the outermost call through a :term:`session` is cut. A call with no session, a call
        made while a line runs, and a call made from inside ``exec`` are returned as they are. The
        save is one ordinary ``write`` by the caller's own authority that only creates. When it is
        refused the reply is still cut, its markers say the streams were not saved, and one warning
        carries the kind.
        """
        folder = who.session_folder
        if folder is None or decisions.current_context().via is not None or current_exec_depth() > 0:
            return run
        if len(run.stdout) + len(run.stderr) <= REPLY_CHARACTERS:
            return run
        op = run.op or ""
        stem = new_output_stem()
        paths: dict[Stream, str] = {stream: output_path(folder, stem, stream) for stream in STREAMS}
        hints = {stream: stream_hint(stream, op=op, path=path) for stream, path in paths.items()}
        cuts = reply_cut(run, budget=REPLY_CHARACTERS, hints=hints)
        try:
            entries = [_output_entry(paths[cut.stream], getattr(run, cut.stream)) for cut in cuts]
        except ValueError:
            # A stream no file can hold, as a lone surrogate a storage's answer carried: the save is refused.
            kind = ErrorKind.invalid
        else:
            written = await self.write(entries, if_absent=True, parents=True, authority=who)
            if written.success:
                saved = tuple(
                    SavedStream(
                        stream=cut.stream,
                        path=paths[cut.stream],
                        characters_removed=cut.characters_removed,
                        rows_remaining=cut.rows_remaining,
                    )
                    for cut in cuts
                )
                return with_cut(run, cuts, saved=saved, refusal=None)
            kind = kind_family(written.failures[0].kind) or ErrorKind.internal
        first = Path(paths[cuts[0].stream])
        # The not-saved hint may be wider than the path, so the cut is worked out again with it.
        cuts = reply_cut(run, budget=REPLY_CHARACTERS, hints={s: stream_hint(s, op=op, refusal=kind) for s in STREAMS})
        refusal = classified(kind, first, detail=_NOT_SAVED_DETAIL, severity=Severity.warning)
        return with_cut(run, cuts, saved=(), refusal=refusal)

    def shell_deadline_ms(self) -> int:
        """The ceiling in milliseconds on the deadline of one shell line, as this file system was built with.

        A caller of :meth:`cli` may ask for a shorter deadline, never a longer one.
        """
        return self._lines.budgets.deadline_ms

    def hop_budget(self) -> int:
        """The ``hop_budget`` this file system was built with, 16 where it was built without one.

        It bounds the kernels one call may pass through and how deeply nested ``exec`` calls may run. A
        line's ``bash FILE`` counts as one of those calls, however the line was started.
        """
        return self._hop_budget_default

    def keeps_homes(self) -> bool:
        """Whether this file system gives each named caller a home beneath ``/home``, as ``homes`` says."""
        return self._homes

    def default_authority(self) -> Authority | None:
        """The ``default_authority`` this file system was built with, or ``None`` when it was built without one.

        A call that names no caller runs as this authority, or as the anonymous caller when it is ``None``.
        """
        return self._default_authority

    async def exec(
        self,
        path: str,
        args: tuple[str, ...] | list[str] = (),
        *,
        arguments: dict[str, Any] | None = None,
        stdin: bytes | None = None,
        cwd: str = "/",
        env: Mapping[str, str] | None = None,
        authority: Authority | None = None,
    ) -> Run:
        """Run the thing at ``path`` with words and input, and return what it printed and how it exited.

        ``path`` is a full path, made absolute from the root as every verb's path is, and it is never
        searched for: ``exec("tool")`` runs ``/tool``. ``args`` are the words handed to the thing,
        without its own name, as a shell hands ``argv``. ``arguments`` is an object for a thing with a
        schema, and is the same call as the words ``--json`` and the object as JSON; words and an
        object are not sent together. ``stdin`` is the input: for a storage or a tool, ``None`` leaves
        it unconnected and ``b""`` connects it empty; for a stored file, both ``None`` and ``b""``
        start the script with no input. ``cwd`` is the directory the thing runs in, a path of the
        whole file system; it never joins ``path``, and whether it exists is not checked before a
        stored script starts. ``env`` is the thing's environment, names to values: ``None`` hands none
        to a storage and starts a stored file with a line's default environment (a mapping gives the
        script exactly those variables with ``PWD`` set to ``cwd``, plus ``TMPDIR`` through a session
        unless named). Every stored script's ``HOME`` is its caller's :term:`home`, or ``/`` for a caller
        with none, whatever ``env`` names. A word, a name or a value that holds a NUL character, a name that is empty or
        holds ``=``, and a ``cwd`` the path check refuses are each ``invalid`` before any storage is
        called.

        A registered :term:`tool` at ``/bin/<name>`` is run by the kernel for any caller who holds
        ``read`` at that path, the rung ``exec`` asks of everything it runs. That right is read once, as the
        call starts: a revoke, a posture or a removal that lands while the call waits for a policy or for a
        thread is seen by the next call. Words are bound to the tool's schema by one table of options,
        operands, and ``@path`` file reads (read as the caller from ``cwd``), or bypassed via
        ``arguments=``, ``["--json", text]``, or ``["--json", "-"]`` reading UTF-8 JSON from
        ``stdin``. Arguments whose errors could take more than 256 MiB of memory to list are refused
        ``budget_exhausted`` (137) before they are checked: that is about 200,000 values in one list, fewer
        under long keys or many levels, and any one text the input budget holds passes. A word for an
        argument that takes a text or a JSON value is counted as JSON where it begins with ``[`` or ``{``,
        so a long text that begins so is sent by ``--json`` or ``arguments=``. Connected
        ``stdin`` on a word call is bound to the host-named ``stdin=`` argument or the sole unset
        required argument whose type accepts input (text, base64, array, or object), or refused with
        status ``2`` when no argument is waiting. ``--help`` as the
        first word prints the tool's :term:`manual` at ``read`` without running host code. A tool's
        own failure (raising :class:`~vfs.ToolError`, another exception, or returning an
        unserializable value or failed verb answer) is returned as exit status 1 with ``success``
        true rather than a kernel refusal. A storage that declares ``exec`` runs paths on its mount
        and judges the caller's rights at the path itself, so the permission maps are not asked.

        A word the shell runs itself is listed at ``/bin/<word>`` (``/bin/grep``, ``/bin/sort``) and
        run by ``exec`` in one new shell as the caller: the word, then each of ``args`` as one word,
        never parsed, expanded or split, with ``stdin``, ``cwd`` and ``env`` as for a stored file. Every
        caller, named or not, needs ``read`` at its path, by the posture and the grants there; a caller
        with no name is answered ``unauthenticated`` (126) below it. ``--help`` as the first word prints its
        manual at ``read`` with no shell started, and the words after it and ``stdin`` are ignored. ``arguments`` is
        refused ``invalid`` (2), since a word has no schema; matching policies judge the
        ``ExecStep``; the system actor is refused ``invalid`` (2); and the input budget and the
        ``exec`` depth are held as for a stored file. The run counts one in the depth of ``exec``,
        and through a session its verbs pass the session's guard.

        A :term:`wasiverse word` (``/bin/jq``, ``/bin/awk``) is run by the same rules where the host downloaded
        its program before the file system's first call. The program runs in place of a shell, over the caller's
        files alone, each file call a verb of the caller's, and within the budgets of a line. One that ended by
        itself is ``success`` whatever its status; a budget that ended it is ``budget_exhausted`` (137) and its
        deadline ``timeout`` (124). Each save, rename and delete refused to it is a warning, since a program
        may lose a save and exit 0; a file it could not open to write is told to the program alone.

        On any other mount that serves ``read`` and does not mask ``exec``, the kernel runs a stored
        file as the caller: in a new shell, or by the word of a program that its ``#!`` line names, such as
        ``#!/usr/bin/env python3`` or ``#!/usr/bin/awk -f``. Proofs run in order: the system actor is refused
        ``invalid`` (2); ``arguments`` is refused ``invalid`` (2); words and an environment whose
        names and values together pass the 64 MiB a tool's input may hold, counted in UTF-8 bytes,
        are refused ``budget_exhausted`` (137) before they are copied; nested ``exec`` depth past
        ``hop_budget`` is refused ``budget_exhausted`` (137); matching policies judge the
        ``ExecStep``; the kernel reads the file as the caller with a bounded range (and a second read
        for ``bytes``-sourced bodies); the executable bit is required (``permission_denied``, 126);
        the body must fit ``source_bytes`` (``budget_exhausted``, 137); binaries and unsupported
        ``#!`` interpreters are refused ``wrong_kind`` (126). A word that the ``#!`` line names is then
        judged and run as ``exec`` of its own entry in ``/bin``, so the caller needs ``read`` there and its
        policies are asked. It is handed the line's one option, the script's full path, then ``args``. A word hidden
        from a named caller answers as an unsupported interpreter does. A missing path or one below ``list``
        answers ``not_found`` (127), a path at ``list`` answers ``permission_denied`` (126), an
        unnamed caller below ``read`` answers ``unauthenticated`` (126), and a directory answers
        ``wrong_kind`` (126). Where neither the catalogue nor a storage serves the path and the
        mount masks ``exec`` or does not serve ``read``, the answer is ``unsupported``, exit status
        126. A call sent twice runs twice: the verb takes no request key.

        Every answer is a :class:`~vfs.results.Run`, refusals included. ``success``
        says the thing was run, and ``exit_code`` says how it fared. A refusal's status is read from its
        error's kind and the kind's dotted parents:

        | Kind | Status |
        |---|---|
        | ``invalid`` and its children | 2 |
        | ``not_found`` | 127 |
        | ``timeout`` | 124 |
        | ``cancelled`` | 130 |
        | ``budget_exhausted.authority`` | 126 |
        | ``budget_exhausted`` and its other children | 137 |
        | every other kind | 126 |

        A connected MCP server's tool at ``/mcp/<server>/tools/<tool>`` is also run by the kernel
        at ``read`` (with ``--help`` printing its manual at ``read`` without calling the server),
        using the same argument spellings, three host-side checks on the JSON object, and matching
        policies. Before sending one ``tools/call`` (never repeated), the kernel commits a claim row
        in ``vfs_call_claims`` and settles it when a reply is read; binary content blocks are saved in
        the :term:`session folder` and named by :class:`~vfs.SavedBlock` entries on ``Run.saved`` at
        any call depth (or named as unkept when no session folder is present).

        An ``exec`` through a :term:`session` is cut and saved as a line is: its reply holds at most
        32,768 characters of its two streams, and a stream past its share is saved whole in the
        :term:`session folder` and named by its marker and by ``saved``. A stored script's read and
        every verb it calls through a session pass the session's guard, so what it reads is remembered
        and what it changes is held and filed under the handle's turn. A storage's own answer never
        names a saved file.
        """
        return await self._exec_call(
            path,
            args,
            arguments=arguments,
            stdin=stdin,
            cwd=cwd,
            env=env,
            authority=authority,
            guard=None,
        )

    @logged_as("exec")
    async def _session_exec(
        self,
        router: SessionGuard,
        path: str,
        args: tuple[str, ...] | list[str] = (),
        *,
        arguments: dict[str, Any] | None = None,
        stdin: bytes | None = None,
        cwd: str = "/",
        env: Mapping[str, str] | None = None,
        authority: Authority | None = None,
    ) -> Run:
        """A handle's ``exec``: passes *router* as the guard for stored scripts, logged as ``exec``."""
        return await self._exec_call(
            path,
            args,
            arguments=arguments,
            stdin=stdin,
            cwd=cwd,
            env=env,
            authority=authority,
            guard=router,
        )

    async def exec_takes_input(
        self,
        path: str,
        args: tuple[str, ...] | list[str] = (),
        /,
        *,
        authority: Authority | None = None,
    ) -> bool:
        """Whether a connected-input call at *path* with *args* should gather standard input before running."""
        root_mount = self._mounts.get(ROOT)
        if root_mount is None:
            return False
        full = self._resolve_face_path(path)
        if isinstance(full, ResultError):
            return False
        if view_name(full) == "mcp":
            words = tuple(args) if isinstance(args, (tuple, list)) else ()
            who = caller_for(authority, self._default_authority, op="exec")
            with self._mcp.view(who) as servers:
                return await answer_mcp_takes_stdin(
                    servers,
                    root_mount,
                    full,
                    who=who,
                    words=words,
                    places=self._tool_places,
                    default_deadline_ms=self.shell_deadline_ms(),
                )
        if full == BIN_HEAD or (full.startswith(f"{BIN_HEAD}/") and "exec" in root_mount.deny_ops):
            return False
        if not full.startswith(f"{BIN_HEAD}/"):
            return True
        found = await self._bin_entry(root_mount, full, authority)
        if isinstance(found, Run):
            return False
        return await answer_bin_takes_stdin(
            found,
            tuple(args) if isinstance(args, (tuple, list)) else (),
            places=self._tool_places,
            default_deadline_ms=self.shell_deadline_ms(),
        )

    @logged_as("exec")
    async def exec_streams(
        self,
        path: str,
        args: tuple[str, ...] | list[str] = (),
        *,
        arguments: dict[str, Any] | None = None,
        stdin: bytes | None = None,
        cwd: str = "/",
        env: Mapping[str, str] | None = None,
        authority: Authority | None = None,
    ) -> ExecStreams:
        """Line-internal ``exec`` entry returning ordered byte writes and the ``Run``, logged as ``exec``."""
        return await self._exec_core(
            path,
            args,
            arguments=arguments,
            stdin=stdin,
            cwd=cwd,
            env=env,
            authority=authority,
            guard=None,
        )

    @logged_as("exec")
    async def _session_exec_streams(
        self,
        router: SessionGuard,
        path: str,
        args: tuple[str, ...] | list[str] = (),
        *,
        arguments: dict[str, Any] | None = None,
        stdin: bytes | None = None,
        cwd: str = "/",
        env: Mapping[str, str] | None = None,
        authority: Authority | None = None,
    ) -> ExecStreams:
        """Session-guarded line-internal ``exec`` entry returning ordered byte writes, logged as ``exec``."""
        return await self._exec_core(
            path,
            args,
            arguments=arguments,
            stdin=stdin,
            cwd=cwd,
            env=env,
            authority=authority,
            guard=router,
        )

    async def _exec_call(
        self,
        path: str,
        args: tuple[str, ...] | list[str],
        *,
        arguments: dict[str, Any] | None,
        stdin: bytes | None,
        cwd: str,
        env: Mapping[str, str] | None,
        authority: Authority | None,
        guard: SessionGuard | None,
    ) -> Run:
        """Shared ``Run`` wrapper for :meth:`exec` and :meth:`_session_exec`."""
        streams = await self._exec_core(
            path,
            args,
            arguments=arguments,
            stdin=stdin,
            cwd=cwd,
            env=env,
            authority=authority,
            guard=guard,
        )
        # Only the kernel names a saved file: route-set entries are dropped before kernel-owned blocks are kept.
        run = streams.run.model_copy(update={"saved": streams.saved})
        if authority is not None and not isinstance(authority, Authority):
            return run
        return await self._with_saved_output(run, effective_caller(authority, self._default_authority))

    async def _exec_core(
        self,
        path: str,
        args: tuple[str, ...] | list[str],
        *,
        arguments: dict[str, Any] | None,
        stdin: bytes | None,
        cwd: str,
        env: Mapping[str, str] | None,
        authority: Authority | None,
        guard: SessionGuard | None,
        interpreter_absent: ResultError | None = None,
    ) -> ExecStreams:
        """Shared dispatch below the call-log wrapper for :meth:`exec` and :meth:`exec_streams`.

        *interpreter_absent* is given where the path is the entry of a word that a script's first line named: it is
        the answer where that entry is not there for the caller, or is a stored file, which no first line runs.
        """
        # The words and the environment are read once, so the storage is handed exactly what the gate judged.
        words = tuple(args) if isinstance(args, (tuple, list)) else args
        environment = dict(env) if isinstance(env, Mapping) else env
        asked: dict[str, Any] = {"args": words, "arguments": arguments, "stdin": stdin, "cwd": cwd, "env": environment}
        call: dict[str, object] = {"path": path, "authority": authority, **asked}
        if (wrong := self._gate_params("exec", **call)) is not None:
            return ExecStreams((), run_of(refused("exec", wrong)))
        directory = resolve_path(cwd, verb="exec")
        if directory.path is None:
            return ExecStreams(
                (), run_of(refused("exec", classified(ErrorKind.invalid, detail=f"exec cwd: {directory.error}")))
            )
        if (meta_err := self._meta_root_refusal(directory.path)) is not None:
            return ExecStreams((), run_of(refused("exec", meta_err)))
        asked["cwd"] = directory.path
        call["cwd"] = directory.path
        root_mount = self._mounts.get(ROOT)
        if root_mount is None:
            return ExecStreams((), run_of(refused("exec", closed_error())))
        full = self._resolve_face_path(path)
        if isinstance(full, ResultError):
            return ExecStreams((), run_of(refused("exec", full)))
        view = view_name(full)
        selected: CompiledTool | ShippedWord | None = None
        ctx = decisions.current_context()
        who = caller_for(authority, self._default_authority, op="exec")
        consulting = self in ctx.consulting and not who.is_system
        if full.startswith(f"{BIN_HEAD}/"):
            # A named call from inside a policy is refused before the entry is read, as every verb's is.
            if consulting:
                return ExecStreams(
                    (), run_of(refused("exec", classified(ErrorKind.invalid, detail=_CONSULTING_DETAIL)))
                )
            found = await self._bin_entry(root_mount, full, authority)
            # The path of the refusal is not compared: beneath a hidden folder it names the folder.
            if interpreter_absent is not None and (
                found is None
                or (isinstance(found, Run) and any(error.kind == ErrorKind.not_found for error in found.failures))
            ):
                return ExecStreams((), run_of(refused("exec", interpreter_absent)))
            if isinstance(found, Run):
                return ExecStreams(writes_from_run(found), found)
            selected = found
        if view == "mcp" or selected is not None:
            if "exec" in root_mount.deny_ops:
                detail = "exec is disabled on this mount"
                return ExecStreams((), run_of(refused("exec", classified(ErrorKind.unsupported, full, detail=detail))))
            if consulting:
                return ExecStreams(
                    (), run_of(refused("exec", classified(ErrorKind.invalid, detail=_CONSULTING_DETAIL)))
                )
            note_current_mount(self, str(ROOT))

            async def _admit_exec(policy_call: Mapping[str, object]) -> Run | None:
                admitted = await self._admit("exec", Run, policy_call, plan=())
                return self._closed_run() if admitted.answer is None else admitted.answer

            async def _stat_file(target: str) -> Rows[EntryRow]:
                return await self.stat(target, authority=who)

            async def _read_file(target: str, byte_range: ByteRange, columns: frozenset[str]) -> Rows[EntryRow]:
                return await self.read(target, range=byte_range, columns=columns, authority=who)

            if selected is None:

                async def _write_blocks(planned: PlannedBlockSave) -> Outcome:
                    entries = [
                        Entry(path=Path(target_path), data=block.data, mime_type=block.media_type)
                        for target_path, block in zip(planned.paths, planned.blocks, strict=True)
                    ]
                    return await self.write(entries, if_absent=True, parents=True, authority=who)

                mcp_runtime = McpExecRuntime(
                    kernel=self,
                    store=self._kernel_store,
                    places=self._tool_places,
                    default_deadline_ms=self.shell_deadline_ms(),
                    hop_budget=self._hop_budget_default,
                    has_exec_policy=lambda: bool(self._matching_policies("exec", who)),
                    admit_exec=_admit_exec,
                    stat_file=_stat_file,
                    read_file=_read_file,
                    write_blocks=_write_blocks,
                )
                with self._mcp.view(who) as servers:
                    return await answer_mcp_exec(
                        servers,
                        root_mount,
                        full,
                        who=who,
                        words=words,
                        arguments=arguments,
                        stdin=stdin,
                        cwd=directory.path,
                        call_template=call,
                        runtime=mcp_runtime,
                    )

            async def _run_word(
                word: ShippedWord,
                word_args: tuple[str, ...],
                word_stdin: bytes | None,
                word_cwd: Path,
                word_env: Mapping[str, str] | None,
            ) -> ExecStreams:
                if (line_refused := line_refusal(who, self._lines, None)) is not None:
                    return ExecStreams((), line_refused.model_copy(update={"ops": ("exec",)}))
                if _script_input_bytes(word_args, word_env) > TOOL_INPUT_BYTES:
                    return ExecStreams((), input_budget_run(word.name, word.face, TOOL_INPUT_BYTES))
                if current_exec_depth() >= self._hop_budget_default:
                    detail = f"exec depth exceeded the budget of {self._hop_budget_default}"
                    depth_error = classified(ErrorKind.budget_exhausted, word.face, detail=detail)
                    return ExecStreams((), run_of(refused("exec", depth_error)))
                router = self if guard is None else guard
                with exec_depth():
                    if word.program is not None:
                        if os.getpid() != self._programs_pid:
                            elsewhere = self._programs_elsewhere(word.face)
                            return ExecStreams(writes_from_run(elsewhere), elsewhere)
                        return await run_program(
                            word,
                            word_args,
                            router=router,
                            windows=None if guard is None else self,
                            who=who,
                            lines=self._lines,
                            left=self._left_tool_tasks,
                            stdin=word_stdin,
                            cwd=word_cwd,
                            env=start_environment(router, who, word_env),
                            python_image=self._python_image,
                        )
                    return await run_script_streams(
                        router,
                        _WORD_LINE,
                        who,
                        self._lines,
                        name=SHELL_NAME,
                        args=(word.name, *word_args),
                        cwd=str(word_cwd),
                        stdin=word_stdin,
                        env=word_env,
                    )

            runtime = ToolExecRuntime(
                fs=self,
                places=self._tool_places,
                turns=self._lines.turns,
                left_tasks=self._left_tool_tasks,
                default_deadline_ms=self.shell_deadline_ms(),
                hop_budget=self._hop_budget_default,
                has_exec_policy=lambda: bool(self._matching_policies("exec", who)),
                admit_exec=_admit_exec,
                stat_file=_stat_file,
                read_file=_read_file,
                run_word=_run_word,
                closed_run=self._closed_run,
            )
            return await answer_bin_exec(
                selected,
                who=who,
                words=words,
                arguments=arguments,
                stdin=stdin,
                cwd=directory.path,
                env=environment,
                call_template=call,
                runtime=runtime,
            )
        terminal = self._resolve_terminal(full)
        if (
            "exec" not in terminal.mount.deny_ops
            and "exec" not in terminal.mount.caps
            and "read" in terminal.mount.caps
        ):
            return await self._exec_script_streams(
                terminal,
                full,
                words=words,
                arguments=arguments,
                stdin=stdin,
                cwd=directory.path,
                environment=environment,
                call=call,
                authority=authority,
                guard=guard,
            )
        # A storage may answer exec with a type of its own, which is lifted, so the route asks for any answer.
        answer = await self._route_single("exec", Outcome, path, None, call=call, authority=authority, **asked)
        run = run_of(answer).model_copy(update={"saved": ()})
        return ExecStreams(writes_from_run(run), run)

    async def _bin_entry(
        self, root_mount: Mount, full: Path, authority: Authority | None
    ) -> CompiledTool | ShippedWord | Run | None:
        """What ``exec`` runs at *full* beneath ``/bin``: a tool, ``None`` for a stored script, or a refusal.

        The caller's ``stat`` of the path is the judgement, and a caller below ``read`` is refused; the
        mark is then read as the system. A marked entry whose function this process does not hold is 126.
        The ``stat`` is the storage's, asked under the exec's own call: no policy is asked and no call is logged.
        A file system closed while either is awaited is refused as closed, so a closed storage is not opened again.
        """
        storage = root_mount.storage
        if not isinstance(storage, SupportsToolEntries):
            return _tool_not_here(full, _NO_TOOLS_KEPT)
        await self._tools_ready()
        if (gated := self._gate_entry(root_mount, "stat")) is not None:
            return run_of(refused("exec", gated))
        seen = await self._dispatch_read(
            root_mount, "stat", Rows[EntryRow], path=full, columns=_EXEC_SEEN_COLUMNS, authority=authority
        )
        seen = shown_rights(seen, _EXEC_SEEN_COLUMNS, self._listing)
        if not seen.success:
            return run_of(refused("exec", *seen.errors))
        row = seen.rows[0]
        if row.kind == "directory":
            return run_of(refused("exec", classified(ErrorKind.wrong_kind, full, detail="is a directory")))
        if not row.can_read:
            who = caller_for(authority, self._default_authority, op="exec")
            kind = ErrorKind.unauthenticated if who.is_anonymous else ErrorKind.permission_denied
            return run_of(refused("exec", classified(kind, full, detail="requires read")))
        if (closed := self._closed_run()) is not None:
            return closed
        try:
            stored = await storage.stored_tools([str(full)])
        except TransportError as exc:
            stored = classified(ErrorKind.backend_unavailable, ROOT, detail=f"the transport failed: {exc}")
        if (closed := self._closed_run()) is not None:
            return closed
        if isinstance(stored, ResultError):
            return run_of(refused("exec", stored))
        entry = stored.get(str(full))
        if entry is None or not entry.tool:
            return None
        found = self._catalogue.entries.get(full[len(BIN_HEAD) + 1 :])
        return _tool_not_here(full, _NOT_IN_THIS_PROCESS) if found is None else found

    def _programs_elsewhere(self, full: Path) -> Run:
        """The refusal of a program in a process forked after the start, told to the host's log once.

        No run is tried, since wasiverse's engine does not survive a fork.
        """
        if not self._programs_elsewhere_logged:
            self._programs_elsewhere_logged = True
            _log.error(
                "programs cannot run in this process, which was forked after the file system's first call; "
                "make that call in the worker"
            )
        return _tool_not_here(full, _NOT_IN_THIS_PROCESS)

    def _closed_run(self) -> Run | None:
        """The refusal an ``exec`` answers once ``close()`` has emptied the mount table, or ``None`` before that."""
        return None if self._mounts else run_of(refused("exec", closed_error()))

    async def _exec_script_streams(
        self,
        terminal: ResolvedTerminal,
        full: Path,
        *,
        words: tuple[str, ...],
        arguments: dict[str, Any] | None,
        stdin: bytes | None,
        cwd: Path,
        environment: dict[str, str] | None,
        call: dict[str, object],
        authority: Authority | None,
        guard: SessionGuard | None,
    ) -> ExecStreams:
        """Run a stored script at *full* as the caller, guarded by *guard* when set.

        It runs in a new shell, or by the word of a program that its first line names (:meth:`_exec_first_line`).
        """
        who = caller_for(authority, self._default_authority, op="exec")
        if (refusal := line_refusal(who, self._lines, None)) is not None:
            return ExecStreams((), refusal.model_copy(update={"ops": ("exec",)}))
        if self in decisions.current_context().consulting:
            return ExecStreams((), run_of(refused("exec", classified(ErrorKind.invalid, detail=_CONSULTING_DETAIL))))
        if arguments is not None:
            detail = "a stored file takes no schema arguments; pass words in args instead"
            return ExecStreams((), run_of(refused("exec", classified(ErrorKind.invalid, full, detail=detail))))
        if _script_input_bytes(words, environment) > TOOL_INPUT_BYTES:
            return ExecStreams((), input_budget_run(str(full), full, TOOL_INPUT_BYTES))
        if current_exec_depth() >= self._hop_budget_default:
            detail = f"exec depth exceeded the budget of {self._hop_budget_default}"
            return ExecStreams((), run_of(refused("exec", classified(ErrorKind.budget_exhausted, full, detail=detail))))
        note_current_mount(self, str(terminal.mount.path))
        admitted = await self._admit("exec", Run, call, plan=())
        if admitted.answer is not None:
            return ExecStreams((), run_of(admitted.answer))
        with exec_depth():
            ran = await run_stored_script_streams(
                self if guard is None else guard,
                full,
                authority=who,
                lines=self._lines,
                args=words,
                cwd=str(cwd),
                stdin=stdin,
                env=environment,
            )
        if isinstance(ran, ExecStreams):
            return ran
        return await self._exec_first_line(
            ran,
            full,
            words=words,
            stdin=stdin,
            cwd=cwd,
            environment=environment,
            authority=authority,
            guard=guard,
        )

    async def _exec_first_line(
        self,
        line: FirstLine,
        script: Path,
        *,
        words: tuple[str, ...],
        stdin: bytes | None,
        cwd: Path,
        environment: dict[str, str] | None,
        authority: Authority | None,
        guard: SessionGuard | None,
    ) -> ExecStreams:
        """Run *script* by the word *line* names, as one more ``exec`` of that word's entry, or refuse the line.

        The entry's own right, policies, bounds and budgets then hold as they do where the caller names it. The word
        is handed the line's option, the script's path and *words*, and reads the script itself.
        """
        await self._tools_ready()
        word = self._catalogue.entries.get(line.word)
        if not isinstance(word, ShippedWord) or word.program is None:
            return ExecStreams((), run_of(refused("exec", line.absent)))
        if line.misuse is not None:
            return ExecStreams((), run_of(refused("exec", line.misuse)))
        option = () if line.option is None else (line.option,)
        return await self._exec_core(
            str(word.face),
            (*option, str(script), *words),
            arguments=None,
            stdin=stdin,
            cwd=str(cwd),
            env=environment,
            authority=authority,
            guard=guard,
            interpreter_absent=line.absent,
        )

    # -------------------------------------------------------------------
    # public methods — grants
    # -------------------------------------------------------------------

    async def grant(
        self,
        path: str,
        principal: str,
        level: GrantLevel,
        *,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Grants:
        """Give ``principal`` the level ``level`` at ``path`` and everything below it.

        ``principal`` is the ``sub`` of a user, or a group id of the form ``group:<name>``. ``level`` is
        one rung of the ladder. ``list`` shows names and kinds. ``read`` reads. ``add`` creates, and
        changes the caller's own rows. ``contribute`` also overwrites and edits the rows of others.
        ``read_write`` also deletes, moves, restores and grants. A grant only adds access, and no grant
        takes access away. A grant replaces the earlier grant of the same principal at the same path.

        The call returns a :class:`Grants` whose ``grants`` holds the grant written. The caller must hold
        ``read_write`` at ``path`` and everywhere beneath it, for every subject it acts for, so nobody
        grants more than it holds. Beneath ``/bin``, where nobody but the system holds more than ``read``,
        a posture of ``read`` or above refuses no grant made above it, and one below ``read`` refuses it,
        because the grant would open what the posture closed. ``/mcp`` has no such limit: a caller that
        holds ``read_write`` there grants beneath it, and a posture there counts, as at any other path. A
        grant at the path of a word the shell runs itself, such as ``/bin/grep``, is taken as one at a
        host's tool is: ``read`` there lets the grantee run the word.
        No right is stored at or beneath ``/dev``, ``/proc``, ``/tmp`` or ``/trash``, where none would ever be
        asked: a grant, a revoke, a posture and the list of grants are each refused there with ``invalid``.

        ``request_key`` makes the call safe to send again where the storage keeps answers, as the class says.
        """
        call: dict[str, object] = {
            "path": path,
            "principal": principal,
            "level": level,
            "request_key": request_key,
            "authority": authority,
        }
        wrong = self._gate_params("grant", **call)
        if wrong is not None:
            return refused("grant", wrong)
        return await self._route_grant(
            "grant", path, call=call, principal=principal, level=level, request_key=request_key, authority=authority
        )

    async def revoke(
        self, path: str, principal: str, *, request_key: str | None = None, authority: Authority | None = None
    ) -> Grants:
        """Remove the grant of ``principal`` at exactly ``path``.

        A grant on a path above is not touched, so revoke a grant at the path where it was given.

        The call returns a :class:`Grants` whose ``grants`` names the grant removed, with no level. The
        caller must hold ``read_write`` at ``path`` and everywhere beneath it, as for :meth:`grant`,
        because the grant reaches that far. No posture beneath ``/bin`` refuses a revoke made above it; one
        beneath ``/mcp`` counts as it does at any other path. A grant that is not there is a warning and not
        a failure. A revoke at the path of a word the shell runs itself, such as ``/bin/grep``, is taken as
        one at a host's tool is.

        ``request_key`` makes the call safe to send again where the storage keeps answers, as the class says.
        """
        call: dict[str, object] = {
            "path": path,
            "principal": principal,
            "request_key": request_key,
            "authority": authority,
        }
        wrong = self._gate_params("revoke", **call)
        if wrong is not None:
            return refused("revoke", wrong)
        return await self._route_grant(
            "revoke", path, call=call, principal=principal, request_key=request_key, authority=authority
        )

    async def grants(self, path: str, *, authority: Authority | None = None) -> Grants:
        """Return the grants that decide access at ``path``, which are the ones on it and on the paths above.

        The call returns a :class:`Grants` whose ``grants`` holds one row for each. A caller that holds
        ``read_write`` at ``path`` sees every row. Any other caller sees its own rows, the rows of its
        groups, and the rows for everyone. A path the caller cannot see is refused with ``not_found``.
        """
        call: dict[str, object] = {"path": path, "authority": authority}
        if (wrong := self._gate_params("grants", **call)) is not None:
            return refused("grants", wrong)
        return await self._route_grant("grants", path, call=call, authority=authority)

    async def set_posture(self, path: str, posture: Posture, *, authority: Authority | None = None) -> Grants:
        """Set the level that everyone holds at ``path`` and below.

        ``posture`` is one rung of the ladder. ``none`` gives everyone nothing, ``list`` the names,
        ``read`` the contents, ``add`` the right to create, ``contribute`` the right to edit the rows
        of others, and ``read_write`` everything. A fresh :term:`mount` starts at ``read_write``, unless
        :meth:`add_mount` set another. Grants still add access on top. The deepest posture that covers a
        path decides what everyone holds there. Only a developer calls this verb, because it changes the
        policy of a whole mount. At ``/bin``, or at the path of a word the shell runs itself such as
        ``/bin/grep``, a posture decides what every caller, named or not, is shown and may run of the
        shell's words: ``list`` shows a word, and ``read`` reads its manual and runs it.

        The call returns a :class:`Grants`. Its ``grants`` holds the grant written for everyone, and its ``relabel``
        what the relabel of the entries beneath did, once that has run. The caller must hold ``read_write`` at ``path``.
        Where the file system keeps homes, a posture at or beneath ``/home`` is set by the system alone, and every
        other caller is refused ``permission_denied`` there with nothing written: an owner shares from its home by
        :meth:`grant`.
        """
        call: dict[str, object] = {"path": path, "posture": posture, "authority": authority}
        wrong = self._gate_params("set_posture", **call)
        if wrong is not None:
            return refused("set_posture", wrong)
        return await self._route_grant("set_posture", path, call=call, posture=posture, authority=authority)

    async def add_member(
        self,
        group: str,
        member: str,
        *,
        path: str = "/",
        authority: Authority | None = None,
    ) -> Grants:
        """Make ``member`` a direct member of ``group``, on the :term:`mount` that holds ``path``.

        ``member`` may itself be a group id, so groups nest, down to a fixed depth. Membership belongs
        to a whole mount, so ``path`` only picks the mount.

        The call returns a :class:`Grants` whose ``members`` holds the membership written. Only the system
        actor may call it. A membership that would make a group a member of itself is refused.
        """
        call: dict[str, object] = {"group": group, "member": member, "path": path, "authority": authority}
        wrong = self._gate_params("add_member", **call)
        if wrong is not None:
            return refused("add_member", wrong)
        return await self._route_grant("add_member", path, call=call, group=group, member=member, authority=authority)

    async def remove_member(
        self,
        group: str,
        member: str,
        *,
        path: str = "/",
        authority: Authority | None = None,
    ) -> Grants:
        """Remove the direct membership of ``member`` in ``group``, on the :term:`mount` that holds ``path``.

        The call returns a :class:`Grants` whose ``members`` names the membership removed. Only the system
        actor may call it. A membership that is not there is a warning and not a failure.
        """
        call: dict[str, object] = {"group": group, "member": member, "path": path, "authority": authority}
        wrong = self._gate_params("remove_member", **call)
        if wrong is not None:
            return refused("remove_member", wrong)
        return await self._route_grant(
            "remove_member", path, call=call, group=group, member=member, authority=authority
        )

    # -------------------------------------------------------------------
    # dispatch shapes — single, fan-out, paired, batch
    # -------------------------------------------------------------------

    @staticmethod
    def _as_list(items: object) -> list[Any] | None:
        """Return a batch argument as a list, or ``None`` when it is not a batch.

        A value that cannot be iterated is not a batch, and neither is a bare ``str`` or ``bytes``.
        Making the list once means such a value is refused and no ``TypeError`` escapes. It also means
        the batch can be read more than once. A generator would otherwise be used up by the checks
        and be empty when the storage is called.
        """
        if isinstance(items, (str, bytes)) or not isinstance(items, Iterable):
            return None
        return list(items)

    def _matching_policies(self, op: Op, who: Authority) -> tuple[Policy, ...]:
        """Policies that apply to *op* for *who* in the current decision context, or ``()`` when skipped."""
        ctx = decisions.current_context()
        if who.is_system or self in ctx.consulting or self in ctx.inner:
            return ()
        return self._policies.for_op(op)

    async def _admit(
        self,
        op: Op,
        answer: type[A],
        call: Mapping[str, object],
        *,
        plan: Sequence[_PlanSlot] = (),
        narrow: Callable[[frozenset[_PartKey]], Mapping[str, object]] | None = None,
        extra: Mapping[_MountPair, Callable[[Authority], Coroutine[Any, Any, A | None]]] | None = None,
    ) -> _Admitted[A]:
        """Prove rights (for mutations) and ask matching host policies before storage dispatch.

        ``plan`` holds the parts of the call that are one verb on one mount, each proven by that mount's own
        judgement. ``extra`` holds a proof for each part that is not, a group of a copy across mounts, under the
        two mounts it crosses: given the caller, it returns that part's refusal, or ``None`` when the part may run.
        A policy is asked only while some part is left to run, and where a part was refused or already answered,
        ``narrow`` gives the call the policy is shown: the batch cut down to the parts left, each named by its
        mount's path or by its two mounts.
        """
        ctx = decisions.current_context()
        authority = call.get("authority")
        assert authority is None or isinstance(authority, Authority)
        who = effective_caller(authority, self._default_authority)
        if self in ctx.consulting and not who.is_system:
            refusal = classified(ErrorKind.invalid, detail=_CONSULTING_DETAIL)
            return _Admitted(answer=refused(op, refusal, answer=answer))
        matched = self._matching_policies(op, who)
        if not matched:
            return _Admitted(kept=tuple(enumerate(plan)))

        request_key = call.get("request_key")
        settled: list[tuple[int, A]] = []
        remaining: list[tuple[int, _PlanSlot]] = list(enumerate(plan))
        if plan and isinstance(request_key, str):
            # Sentinel Outcome lets gather_settled preserve slot order on misses (None).
            sentinel = Outcome(ops=(op,))

            async def _lookup(slot: _PlanSlot) -> Outcome:
                note_current_mount(self, str(slot.mount.path))
                found = await replay_lookup(slot.mount, op, who, request_key, slot.arguments)
                return sentinel if found is None else found

            lookups = await gather_settled(_lookup(slot) for _, slot in remaining)
            missed: list[tuple[int, _PlanSlot]] = []
            for (idx, slot), found in zip(remaining, lookups, strict=True):
                if found is sentinel:
                    missed.append((idx, slot))
                else:
                    settled.append((idx, as_answer(found, answer)))
            if not missed:
                return _Admitted(answer=_combine_answers(op, answer, [r for _, r in settled]))
            remaining = missed

        kept: list[tuple[int, _PlanSlot]] = []
        proof_refusals: list[tuple[int, A]] = []
        if issubclass(STEPS[op], Mutation):

            async def _probe(slot: _PlanSlot) -> Outcome:
                note_current_mount(self, str(slot.mount.path))
                with stored_path_budget(_mount_path_limit(slot.mount.path)):
                    refusal = await admits_refusal(slot.mount, op, who, slot.arguments)
                return Outcome(ops=(op,)) if refusal is None else refusal

            proofs = await gather_settled(_probe(slot) for _, slot in remaining)
            for (idx, slot), proof in zip(remaining, proofs, strict=True):
                if proof.success:
                    kept.append((idx, slot))
                else:
                    # The merge keeps each distinct error once, as the storage's own refusal of the call does.
                    distinct = Outcome.merge([proof], op=op).errors
                    proof_refusals.append((idx, refused(op, *distinct, answer=answer)))
        else:
            kept = remaining

        extras = extra or {}
        extra_refusals = await self._refused_extras(tuple(extras.values()), who)
        prior = sorted([*settled, *proof_refusals], key=lambda item: item[0])
        answered = [*(r for _, r in prior), *(r for _, r in extra_refusals)]
        if (plan or extras) and not kept and len(extra_refusals) == len(extras):
            return _Admitted(answer=_combine_answers(op, answer, answered))

        effective_call = call
        if answered and narrow is not None:
            refused_extras = {position for position, _ in extra_refusals}
            proven = (pair for position, pair in enumerate(extras) if position not in refused_extras)
            effective_call = narrow(frozenset([*(slot.mount.path for _, slot in kept), *proven]))
        step = steps.build(op, effective_call, authority=who, via=ctx.via, mount_of=self._mount_path_of)
        with decisions.consulting(self):
            verdict = await judging.judge(step, matched)
        if verdict.refusals:
            refusal = judging.policy_refusal(op, step, verdict, answer=answer)
            return _Admitted(answer=_combine_answers(op, answer, [refusal, *answered]))
        return _Admitted(kept=tuple(kept), settled=tuple(prior), extra_refusals=tuple(extra_refusals))

    async def _admit_and_dispatch(
        self,
        op: Op,
        answer: type[A],
        call: Mapping[str, object],
        *,
        plan: Sequence[_PlanSlot],
        narrow: Callable[[frozenset[_PartKey]], Mapping[str, object]] | None,
        dispatch: Callable[[_PlanSlot], Coroutine[Any, Any, A]],
        extra: Mapping[_MountPair, Callable[[Authority], Coroutine[Any, Any, A | None]]] | None = None,
        after: Callable[[_Admitted[A]], Coroutine[Any, Any, A]] | None = None,
    ) -> A:
        """The tail every batch route shares: admit *plan*, send each kept slot to *dispatch*, merge in plan order.

        A whole-call answer from :meth:`_admit` is returned as it stands. *after*, when given, is one more part
        that runs beside the kept slots and is merged after them; it reads what admission decided.
        """
        admitted = await self._admit(op, answer, call, plan=plan, narrow=narrow, extra=extra)
        if admitted.answer is not None:
            return admitted.answer
        if op == "read" and (budget := current_read_budget()) is not None:
            budgeted: list[A] = []
            budgeted_indices: list[int] = []
            for index, slot in admitted.kept:
                if budget.truncated:
                    break
                before_used = budget.used
                part = await dispatch(slot)
                if isinstance(part, Rows) and part.rows and budget.used == before_used and not budget.truncated:
                    part = as_answer(_enforce_read_budget(as_answer(part, Rows[EntryRow]), budget), answer)
                budgeted.append(part)
                budgeted_indices.append(index)
            return _merge_slots(op, answer, len(plan), budgeted_indices, budgeted, admitted.settled)
        dispatches = [dispatch(slot) for _, slot in admitted.kept]
        kept_indices = [i for i, _ in admitted.kept]
        slot_count = len(plan)
        if after is not None:
            dispatches.append(after(admitted))
            kept_indices.append(slot_count)
            slot_count += 1
        results = await gather_settled(dispatches)
        return _merge_slots(op, answer, slot_count, kept_indices, results, admitted.settled)

    @staticmethod
    async def _refused_extras(
        extra: Sequence[Callable[[Authority], Coroutine[Any, Any, A | None]]], who: Authority
    ) -> list[tuple[int, A]]:
        """Run each extra part's proof of rights for ``who``, and return the refusals by the part's position.

        The proofs run one after another, as the copy runs its groups. Two proofs at once that reach one
        storage before it has resolved the caller's rights would each read them from the rows, and the
        statements a policy adds would then differ from run to run. In turn, the first proof to reach a
        storage resolves the rights and every later one judges with them.
        """
        refusals: list[tuple[int, A]] = []
        for position, proof in enumerate(extra):
            refusal = await proof(who)
            if refusal is not None:
                refusals.append((position, refusal))
        return refusals

    async def _route_single(
        self,
        op: Op,
        answer: type[A],
        path: str | None,
        paths: Sequence[str] | None,
        *,
        call: dict[str, object],
        cursor: Cursor | None = None,
        required: Mapping[str, VidOrAbsent] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
        **kwargs: Any,
    ) -> A:
        """Send a verb that names one path, or a batch of paths, to the storage that holds it.

        ``answer`` is the type the verb answers with, and every answer of this call, a refusal
        included, is of that type. Exactly one of ``path`` and ``paths`` arrives, because the verb's
        check of its arguments has already refused anything else. With ``paths``, the paths are grouped by
        :term:`mount` and the mounts are asked at the same time. With ``path``, one mount is found and
        the gate is asked. The storage is then called once, unless a listing reaches the mounts beneath
        the path, as :meth:`_dispatch_read` says. A destroy of a path that is no trash address is refused
        with ``invalid`` first. A delete, a restore or a destroy is then refused with ``busy`` when the path
        is a mount point or holds one. A ``cursor`` asks each storage for its
        page, which the verb then cuts to one page of the listing, and a key that cannot resume the
        listing is refused with ``invalid`` before any storage is called. ``required``
        holds the vids the call requires, by path; each storage is handed the keys of its own rows.
        A ``request_key`` goes to the storage once its mount is found to keep answers.
        """
        if _sees_bin((path,) if paths is None else paths):
            await self._tools_ready()
        if not self._mounts:
            return refused(op, closed_error(), answer=answer)
        if paths is not None:
            return await self._dispatch_grouped_paths(
                op, answer, paths, call=call, required=required, request_key=request_key, authority=authority, **kwargs
            )

        assert path is not None
        full = self._resolve_face_path(path, mutation=op in MUTATING_OPS, verb=op)
        if isinstance(full, ResultError):
            return refused(op, full, answer=answer)
        if op == "traverse" and is_face_trash_path(full):
            detail = f"traverse seeds must be live paths outside '{TRASH_VIEW}'"
            return refused(op, classified(ErrorKind.invalid, full, detail=detail), answer=answer)
        if op == "destroy" and not is_face_trash_path(full):
            return refused(op, classified(ErrorKind.invalid, full, detail=DESTROY_ADDRESS), answer=answer)
        terminal = self._resolve_terminal(full)
        if op in _BUSY_GUARDED_OPS:
            gated = gated_rel(op, terminal.rel).with_mount(terminal.mount.path)
            if (busy := self._busy_guard(gated, subtree=True, named=full)) is not None:
                return refused(op, busy, answer=answer)
        subtree = reaches_beneath(op, terminal.rel, kwargs)
        extra_caps: tuple[Op, ...] = ("mkdir",) if op == "restore" and kwargs.get("parents") else ()
        if (
            err := self._gate_entry(
                terminal.mount, op, write_rels=(terminal.rel,), subtree=subtree, extra_caps=extra_caps
            )
        ) is not None:
            return refused(op, err, answer=answer)
        if required:
            site = {full: Site(terminal.mount.path, terminal.rel)}
            keyed = routed_vids(required, site, {terminal.mount.path: terminal.mount}, noun="the path", verb=op)
            if isinstance(keyed, ResultError):
                return refused(op, keyed, answer=answer)
            kwargs["if_vids"] = keyed[terminal.mount.path]
        if request_key is not None:
            if (unkept := replay_refusal((terminal.mount,))) is not None:
                return refused(op, unkept, answer=answer)
            kwargs["request_key"] = request_key
        if kwargs.get("version") is not None and (unversioned := version_read_refusal(terminal.mount)) is not None:
            return refused(op, unversioned, answer=answer)
        listing: MountListing | None = None
        ask = None
        if cursor is not None:
            if cursor.after is not None and (meta_err := self._meta_root_refusal(cursor.after)) is not None:
                return refused(op, meta_err, answer=answer)
            if (problem := cursor.refusal(terminal.mount.path, terminal.rel)) is not None:
                return refused(op, classified(ErrorKind.invalid, detail=problem), answer=answer)
            listing = self._listing
            ask = cursor.asking(self._call_storage, covering=listing.covering_local)
        slot = _PlanSlot(terminal.mount, {"path": terminal.rel, **kwargs})
        admitted = await self._admit(op, answer, call, plan=(slot,))
        if admitted.answer is not None:
            return admitted.answer
        if op in _VIEW_READ_OPS and _is_router_view(full) and not _walks_from_anchor(op, full):
            return await self._dispatch_view_single(
                terminal.mount,
                op,
                answer,
                full,
                columns=kwargs.get("columns"),
                byte_range=kwargs.get("range"),
                version=kwargs.get("version"),
                max_depth=kwargs.get("max_depth"),
                cursor=cursor,
                authority=authority,
            )
        if terminal.mount.path == ROOT and _is_shadowed_root_trash(full):
            return refused(op, classified(ErrorKind.not_found, full), answer=answer)
        return await self._dispatch_read(
            terminal.mount, op, answer, listing, ask, path=terminal.rel, authority=authority, **kwargs
        )

    async def _dispatch_grouped_paths(
        self,
        op: Op,
        answer: type[A],
        paths: Sequence[str],
        *,
        call: dict[str, object],
        required: Mapping[str, VidOrAbsent] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
        **kwargs: object,
    ) -> A:
        """Send a batch of paths to the mounts that hold them, and merge the answers as the type ``answer``.

        Each path is checked once. It finds the :term:`mount`, and is then rewritten as that mount's
        storage sees it. Every path passes the path check, the ``busy`` check and the gate before any
        storage is called, so a batch that the gate refuses is refused whole. A directory is treated
        for a mutation exactly as the same call with ``path`` would treat it. A read answers path by
        path where the storage does so. Each key of ``required`` must be a path of the batch, and goes
        to that path's mount. A batch of no path, with nothing required, is answered empty.
        """
        groups: dict[Path, tuple[Mount, list[Path]]] = {}
        sites: dict[Path, Site] = {}
        item_mounts: list[Path] = []
        for named in paths:
            full = self._resolve_face_path(named, mutation=op in MUTATING_OPS, verb=op)
            if isinstance(full, ResultError):
                return refused(op, full, answer=answer)
            if op == "traverse" and is_face_trash_path(full):
                detail = f"traverse seeds must be live paths outside '{TRASH_VIEW}'"
                return refused(op, classified(ErrorKind.invalid, full, detail=detail), answer=answer)
            terminal = self._resolve_terminal(full)
            mount, local = terminal.mount, terminal.rel
            if op in _BUSY_GUARDED_OPS:
                gated = gated_rel(op, local).with_mount(mount.path)
                if (busy := self._busy_guard(gated, subtree=True, named=full)) is not None:
                    return refused(op, busy, answer=answer)
            groups.setdefault(mount.path, (mount, []))[1].append(local)
            sites[full] = Site(mount.path, local)
            item_mounts.append(mount.path)
        if not groups and not required:
            return answer(ops=(op,))

        # All gates run before any dispatch, so a batch touching a bad
        # entry is rejected whole per the facts visible in this table.
        extra_caps: tuple[Op, ...] = ("mkdir",) if op == "restore" and kwargs.get("parents") else ()
        for mount, group in groups.values():
            subtree = any(reaches_beneath(op, rel, kwargs) for rel in group)
            if (
                err := self._gate_entry(mount, op, write_rels=group, subtree=subtree, extra_caps=extra_caps)
            ) is not None:
                return refused(op, err, answer=answer)

        mounts = {mount.path: mount for mount, _ in groups.values()}
        keyed = routed_vids(required or {}, sites, mounts, noun="one of paths", verb=op)
        if isinstance(keyed, ResultError):
            return refused(op, keyed, answer=answer)
        if request_key is not None and (unkept := replay_refusal(mounts.values())) is not None:
            return refused(op, unkept, answer=answer)
        plan = tuple(
            _PlanSlot(
                mount,
                {
                    "paths": group,
                    **({"if_vids": keyed[mount.path]} if mount.path in keyed else {}),
                    **({"request_key": request_key} if request_key is not None else {}),
                    **kwargs,
                },
            )
            for mount, group in groups.values()
        )
        return await self._admit_and_dispatch(
            op,
            answer,
            call,
            plan=plan,
            narrow=partial(_narrow_batch_call, call, "paths", paths, item_mounts, sites=sites, verb=op),
            dispatch=lambda slot: self._dispatch_grouped_slot(slot, op, answer, authority=authority),
        )

    async def _dispatch_grouped_slot(
        self, slot: _PlanSlot, op: Op, answer: type[A], *, authority: Authority | None
    ) -> A:
        """Dispatch one grouped batch slot, splitting router-served view and shadowed root-trash paths off storage."""
        batch: Sequence[Path] = slot.arguments["paths"]
        split_views = op in _VIEW_READ_OPS
        split_trash = slot.mount.path == ROOT
        view_paths: list[Path] = []
        shadow_trash: list[Path] = []
        stored_paths: list[Path] = []
        first_is_view = False
        if split_views or split_trash:
            for index, p in enumerate(batch):
                full = rebase_face_path(p, slot.mount.path)
                is_view = split_views and _is_router_view(full) and not _walks_from_anchor(op, full)
                is_trash = split_trash and _is_shadowed_root_trash(full)
                if is_view:
                    view_paths.append(full)
                    first_is_view = first_is_view or index == 0
                if is_trash:
                    shadow_trash.append(full)
                if not (is_view or is_trash):
                    stored_paths.append(p)
        if view_paths or shadow_trash:
            parts: list[A] = []
            coros: list[Coroutine[Any, Any, A]] = []
            if stored_paths:
                stored_args = {**slot.arguments, "paths": stored_paths}
                coros.append(
                    self._dispatch_read(slot.mount, op, answer, self._listing, authority=authority, **stored_args)
                )
            if view_paths:
                coros.append(
                    self._dispatch_view_batch(
                        slot.mount,
                        op,
                        answer,
                        view_paths,
                        columns=slot.arguments.get("columns"),
                        byte_range=slot.arguments.get("range"),
                        version=slot.arguments.get("version"),
                        authority=authority,
                    )
                )
            if op == "read" and (budget := current_read_budget()) is not None:
                ordered = list(reversed(coros)) if first_is_view and len(coros) == 2 else coros
                for coro in ordered:
                    if budget.truncated:
                        coro.close()
                        continue
                    before_used = budget.used
                    part = await coro
                    if isinstance(part, Rows) and part.rows and budget.used == before_used and not budget.truncated:
                        part = as_answer(_enforce_read_budget(as_answer(part, Rows[EntryRow]), budget), answer)
                    parts.append(part)
            elif coros:
                parts.extend(await gather_settled(coros))
            if shadow_trash:
                parts.append(
                    refused(op, *(classified(ErrorKind.not_found, full) for full in shadow_trash), answer=answer)
                )
            return parts[0] if len(parts) == 1 else answer.merge(parts, op=op)
        return await self._dispatch_read(slot.mount, op, answer, self._listing, authority=authority, **slot.arguments)

    async def _route_grant(
        self,
        op: _GrantOp,
        path: str,
        *,
        call: dict[str, object],
        request_key: str | None = None,
        authority: Authority | None,
        **kwargs: Any,
    ) -> Grants:
        """Send a grant verb to the :term:`mount` that holds ``path``, and answer with the kernel's own paths.

        A grant verb names a prefix and not a row, so the path rules for a mutation do not apply, and
        the root takes a posture like any other path. A grant verb that writes passes the mount's
        permission maps. The membership verbs use ``path`` only to pick the mount, and are gated at
        the mount's root so a writable carve-out cannot bypass a read-only mount default. The dispatch
        puts the mount's path in front of each grant's prefix, once, as it does for every answer.
        """
        if not self._mounts:
            return refused(op, closed_error())
        full = self._resolve_face_path(path)
        if isinstance(full, ResultError):
            return refused(op, full)
        # A grant at the root names a prefix and reads no entry, so only one at or beneath /bin waits.
        if _at_or_beneath_bin(full):
            await self._tools_ready()
        terminal = self._resolve_terminal(full)
        if (
            self._folder_keeper is not None
            and op not in _MEMBERSHIP_OPS
            and beneath_tmp(terminal.rel if terminal.mount.path == ROOT else full)
        ):
            return refused(op, classified(ErrorKind.invalid, full, detail=_NO_RIGHT_AT_TMP))
        if (
            op == "set_posture"
            and self._homes
            and terminal.mount.path == ROOT
            and beneath_home(terminal.rel)
            and not caller_for(authority, self._default_authority, op=op).is_system
        ):
            return refused(op, classified(ErrorKind.permission_denied, full, detail=_NO_POSTURE_AT_HOME))
        if op not in _MEMBERSHIP_OPS and (live_trash := strip_face_trash_head(full)) is not None:
            detail = (
                f"no right is stored beneath '{TRASH_VIEW}': "
                f"rights on deleted files follow the live path '{live_trash}'"
            )
            return refused(op, classified(ErrorKind.invalid, full, detail=detail))
        if op not in _MEMBERSHIP_OPS and view_name(full) in _RIGHTLESS_VIEWS:
            detail = (
                f"no right is stored beneath '{view_root_of(full)}': the file system answers it and asks none there"
            )
            return refused(op, classified(ErrorKind.invalid, full, detail=detail))
        gated_path = ROOT if op in _MEMBERSHIP_OPS else terminal.rel
        subtree = reaches_beneath(op, terminal.rel, kwargs)
        if (err := self._gate_entry(terminal.mount, op, write_rels=(gated_path,), subtree=subtree)) is not None:
            return refused(op, err)
        if request_key is not None:
            if (unkept := replay_refusal((terminal.mount,))) is not None:
                return refused(op, unkept)
            kwargs["request_key"] = request_key
        if op not in _MEMBERSHIP_OPS:
            if terminal.mount.path == ROOT:
                seam_resolved = resolve_seam_address(full)
                if seam_resolved.path is None:
                    return refused(op, classified(ErrorKind.invalid, full, detail=seam_resolved.error))
                kwargs["path"] = seam_resolved.path
            else:
                kwargs["path"] = terminal.rel
        slot = _PlanSlot(terminal.mount, dict(kwargs))
        admitted = await self._admit(op, Grants, call, plan=(slot,))
        if admitted.answer is not None:
            return admitted.answer
        return await self._dispatch_entry(terminal.mount, op, Grants, authority=authority, **kwargs)

    async def _route_fanout(
        self,
        op: Op,
        answer: type[A],
        build: Callable[[_FanoutPlan, MountListing, tuple[str, ...]], Coroutine[Any, Any, _Dispatches[A] | None]],
        rank: Callable[[list[tuple[Path, A]], A], Coroutine[Any, Any, A]] | None = None,
        *,
        call: dict[str, object],
        paths: Sequence[str] | None = None,
        patterns: Sequence[str] = (),
    ) -> A:
        """Send a search to every mount, or to the mounts under some paths, and answer as the type ``answer``.

        ``build`` makes the calls on the storages from the plan, and is :meth:`_glob_dispatches` or
        :meth:`_grep_dispatches` with the verb's own arguments bound, so each call answers the verb's
        type. ``rank`` is given by ``search`` alone: it orders the merged rows by :meth:`_rank_fanout`,
        from the answers of the mounts asked whole.

        With ``paths``, the roots are grouped by :term:`mount`. A mount that a root names and that
        cannot answer is refused with ``unsupported``, as a call with one path would be. A root with
        mounts beneath it names a region and not one mount. It becomes the mount that holds it,
        searched beneath the root, and every mount beneath it, searched whole. With ``paths`` left as
        ``None``, every mount is asked, in table order. An empty ``paths`` is a hand-off of nothing, and
        is answered empty before any mount is asked. A mount that is asked whole and cannot answer is
        skipped, and a record of severity ``info`` says so. One mount that cannot search must not fail
        the search of a region, and the gap still goes on record.

        The answers of mounts asked whole are merged by ``merge_branches``. A mount that fails among
        mounts that answer becomes a warning, and the call fails only if all of them fail. The answers
        of mounts that the caller named are merged plainly, so a named mount that fails always fails
        the call, whatever the others returned. That holds even when a region also covers a named
        mount. The mount is then asked once, whole, and its answer is still merged plainly. The verb
        applies its own limit or its page to what comes back.

        The call takes one copy of the mount table when it starts, and the plan, the probes, the calls
        on the storages and the merge all read it, so a mount changed meanwhile changes only later calls.
        """
        if paths is None or _sees_bin(paths):
            await self._tools_ready()
        if not self._mounts:
            return refused(op, closed_error(), answer=answer)
        if paths is not None and not paths:
            return answer(ops=(op,))
        roots = () if paths is None else tuple(paths)
        grant = self._enter_hop(op=op)
        if grant.refusal is not None:
            return refused(op, grant.refusal, answer=answer)
        try:
            listing = self._listing
            plan = self._classify_fanout_scopes(op, roots, listing, patterns=patterns)
            if plan.refusal is not None:
                return refused(op, plan.refusal, answer=answer)
            admitted = await self._admit(op, answer, call)
            if admitted.answer is not None:
                return admitted.answer
            built = await build(plan, listing, roots)
            if built is None:
                return refused(op, closed_error(), answer=answer)
            named_coros, branches, skips, settle, view_coro = built
            if not named_coros and not branches and view_coro is None:
                return self._with_skips(answer(ops=(op,)), skips)
            all_coros = [*named_coros, *(coro for _, coro in branches), *(() if view_coro is None else (view_coro,))]
            if op == "grep" and (budget := current_read_budget()) is not None:
                results = await _run_budgeted_grep(all_coros, answer, budget)
            else:
                results = await gather_settled(all_coros)
            view_result = results.pop() if view_coro is not None else None
            named = results[: len(named_coros)]
            branch_results = list(zip((path for path, _ in branches), results[len(named_coros) :], strict=True))
            named = named if settle is None else await settle(named, branch_results)
            if view_result is not None:
                named = [*named, view_result]
            pinned = frozenset(plan.scoped) | frozenset(head for head in _SEARCH_HEADS if head not in plan.above)
            merged = self._merge_fanout(named, branch_results, pinned, op, answer, above=frozenset(plan.above))
            return self._with_skips(merged if rank is None else await rank(branch_results, merged), skips)
        finally:
            self._exit_hop(grant.token)

    def _classify_fanout_scopes(
        self, op: Op, paths: tuple[str, ...], listing: MountListing, *, patterns: Sequence[str] = ()
    ) -> _FanoutPlan:
        """Work out which mounts will answer a search, from the copy ``listing`` of the table, and return the plan.

        With no ``paths``, every :term:`mount` is taken in table order. A mount that can answer is
        asked whole, and one that cannot is recorded as skipped. A path that is the root, or that has
        mounts beneath it (including ``/trash`` and any trash path above a deeper mount), names a
        region. The mount that holds the path answers beneath it, the deeper mounts answer whole, and
        a mount that cannot answer is recorded as skipped. Any other path names one mount, which must
        pass the gate. If the gate refuses it, or the path or any pattern arm targets a mount's meta
        root, the plan carries the refusal and its collections are empty.
        """
        scoped: dict[Path, tuple[Mount, list[Path]]] = {}
        unscoped: dict[Path, Mount] = {}
        skipped: dict[Path, ResultError] = {}
        view_roots: list[Path] = []
        pattern_anchors: list[Path] = []

        has_trash = False
        has_live = False
        reaches_heads = not paths

        if paths:
            for raw in paths:
                full = self._resolve_face_path(raw, listing=listing)
                if isinstance(full, ResultError):
                    return _FanoutPlan({}, {}, [], refusal=full)
                reaches_heads = reaches_heads or full == ROOT
                if is_face_trash_path(full):
                    has_trash = True
                else:
                    has_live = True
                if op in ("grep", "search") and has_trash and has_live:
                    detail = f"a scope under {TRASH_VIEW!r} cannot mix with live paths"
                    return _FanoutPlan({}, {}, [], refusal=classified(ErrorKind.invalid, detail=detail))
                terminal = self._resolve_terminal(full, listing)
                if _is_router_view(full):
                    if (err := self._gate_entry(terminal.mount, op, write_rels=(terminal.rel,))) is not None:
                        return _FanoutPlan({}, {}, [], refusal=err)
                    view_roots.append(full)
                    continue
                live_scope = strip_face_trash_head(full)
                anchor = full if live_scope is None else live_scope
                pattern_anchors.append(anchor)
                beneath = listing.beneath(anchor)
                if anchor == ROOT or beneath:
                    if op not in terminal.mount.caps:
                        skipped.setdefault(terminal.mount.path, skip_record(op, terminal.mount))
                    elif terminal.rel == (TRASH_ROOT if live_scope is not None else ROOT):
                        unscoped.setdefault(terminal.mount.path, terminal.mount)
                    else:
                        _b, rels = scoped.setdefault(terminal.mount.path, (terminal.mount, []))
                        rels.append(terminal.rel)
                    for mount in beneath:
                        if op in mount.caps:
                            unscoped.setdefault(mount.path, mount)
                        else:
                            skipped.setdefault(mount.path, skip_record(op, mount))
                    continue
                if (err := self._gate_entry(terminal.mount, op, write_rels=(terminal.rel,))) is not None:
                    return _FanoutPlan({}, {}, [], refusal=err)
                _b, rels = scoped.setdefault(terminal.mount.path, (terminal.mount, []))
                rels.append(terminal.rel)
        else:
            pattern_anchors.append(ROOT)
            for mount in listing.mounts.values():
                if op in mount.caps:
                    unscoped[mount.path] = mount
                else:
                    skipped.setdefault(mount.path, skip_record(op, mount))

        for anchor in dict.fromkeys(pattern_anchors):
            for pat in patterns:
                if (prefix := meta_pattern_path(anchor, pat)) is not None and (
                    meta_err := self._meta_root_refusal(prefix, listing)
                ) is not None:
                    return _FanoutPlan({}, {}, [], refusal=meta_err)

        views = tuple(dict.fromkeys(view_roots))
        above = (
            tuple(head for head in _SEARCH_HEADS if not any(view_name(root) == view_name(head) for root in views))
            if op == "search" and reaches_heads and self._mcp.names() and "search" in listing.mounts[ROOT].caps
            else ()
        )
        return _FanoutPlan(
            scoped=scoped,
            unscoped=unscoped,
            skips=list(skipped.values()),
            views=views,
            above=above,
        )

    async def _glob_dispatches(
        self,
        plan: _FanoutPlan,
        listing: MountListing,
        paths: tuple[str, ...],
        *,
        filters: PathFilters,
        cursor: Cursor | None,
        kind: ObjectKind | None,
        max_count: int | None,
        columns: frozenset[str] | None,
        authority: Authority | None,
    ) -> _Dispatches[Rows[EntryRow]] | None:
        """Build the calls for one ``glob``. Return ``None`` if the kernel was closed while they were built.

        ``cursor`` pages each storage when given, reading ``listing`` so shadowed paths never leak in a
        cursor key. ``kind``, ``max_count`` and ``columns`` are the caller's, and reach each storage as
        they are.

        The caller's pattern arrives as ``filters.admissions``, already expanded into its
        :term:`arms <arm>`, and ``globs_not`` arrives as ``filters.exclusions``. A row is kept when any
        arm matches it, and dropped when any exclusion does.

        A :term:`mount` receives every root that lies beneath it, beside the arms as they were
        written, in its ``scope=`` argument. Its storage applies the rule itself. A row matches when
        it lies beneath a root and its name, or the rest of its path, matches an arm. Two kinds of
        root are joined to each arm in one pattern instead. A name arm becomes ``root/**/pattern``,
        and a path arm is anchored under the root. The first kind is a root whose joined text must be
        read whole. The second is a root above a nested mount. It reaches that mount, and it never
        reaches the part of a mount above that the nested mount hides. The joined patterns are then
        cut down to the part inside each mount, and the exclusions are joined and cut the same way.
        One root's pattern can therefore never reach beneath another root. Each mount receives its
        whole set, with no repeats, in the same one call. Trash-view roots plan in their live
        coordinates and dispatch separately in each mount's seam ``/.vfs/trash`` coordinates so live
        and trash streams page cleanly in face path order.

        :mod:`vfs.fanout` does that planning, in one hop to the process pool, within its own time
        budget. If it reaches the budget, the roots it has planned are sent whole and the result says
        so.

        The roots are checked by a separate probe that runs at the same time, grouped by the mount
        that holds each root, in :meth:`MountListing.root_probes <vfs.listing.MountListing.root_probes>`.
        No change to the calls above can drop it. It judges a root's own row against the name arms
        alone, because a path arm joined under a root needs one more segment than the root has. It
        applies every filter, so a root's row is never returned past a filter the caller gave.

        :meth:`MountListing.matched <vfs.listing.MountListing.matched>` judges the mount points at the
        same time. ``settle`` drops those whose own directory a storage refused to list, and asks the
        mounted roots of the rest. The whole call reads ``listing``, the copy :meth:`_route_fanout` took.

        A mount whose set of patterns comes out empty is not called, and no skip is recorded for it.
        That is a matter of where the patterns reach, and not of what the mount can do. A skip for a
        mount that cannot ``glob`` is kept only where some arm can reach the rows of that mount.
        """
        arms, exclusions, ext, ext_not, fold = filters
        roots = tuple(
            dict.fromkeys(
                root for raw in paths if (root := resolve_path(raw).path) is not None and not _is_router_view(root)
            )
        )
        capable = {**plan.unscoped, **{key: mount for key, (mount, _rels) in plan.scoped.items()}}
        view_coro = (
            self._dispatch_view_fanout(
                listing.mounts[ROOT],
                "glob",
                Rows[EntryRow],
                plan.views,
                filters=filters,
                kind=kind,
                max_count=max_count,
                cursor=cursor,
                columns=columns,
                authority=authority,
            )
            if plan.views
            else None
        )
        if not capable and not roots and view_coro is not None:
            return _Dispatches[Rows[EntryRow]]([], [], list(plan.skips), None, views=view_coro)
        live_roots = tuple(root for root in roots if not is_face_trash_path(root))
        trash_roots = tuple(root for root in roots if is_face_trash_path(root))
        skip_paths = tuple(skip.path for skip in plan.skips if skip.path is not None)
        name_arms = tuple(arm for arm in arms if "/" not in arm)
        gates = compile_gates(name_arms, exclusions, ext=ext, ext_not=ext_not, fold=fold) if name_arms else None
        live_scope: ScopePlan | None = None
        if not roots or live_roots:
            owners = {root: self._resolve_terminal(root, listing).mount.path for root in live_roots}
            raw_live = await planned_scope(
                owners, tuple(capable), skip_paths, live_roots, arms, exclusions, arms, frozenset(), fold
            )
            live_scope = strip_live_meta_residuals(raw_live)
        trash_scope: ScopePlan | None = None
        if trash_roots:
            trash_live = tuple(live for root in trash_roots if (live := strip_face_trash_head(root)) is not None)
            trash_owners = {root: self._resolve_terminal(root, listing).mount.path for root in trash_live}
            raw_trash = await planned_scope(
                trash_owners, tuple(capable), skip_paths, trash_live, arms, exclusions, arms, frozenset(), fold
            )
            trash_scope = trash_scope_plan(raw_trash)
        if not self._mounts:
            return None  # a close() landed during the hop: no table read, no dispatch
        ask = (
            self._call_storage if cursor is None else cursor.asking(self._call_storage, covering=listing.covering_local)
        )
        probes, unverifiable = listing.root_probes(self._call_storage, roots, gates, kind, columns, authority)
        points = listing.matched(roots, filters, kind, listing.home_rows(ROOT, authority, None))
        branches = [
            (
                key,
                listing.globbed(
                    ask,
                    capable[key],
                    patterns=tuple(sorted(live or ())),
                    globs_not=tuple(sorted(scope.exclusions[key])),
                    case_mode="insensitive" if fold else "sensitive",
                    ext=ext,
                    ext_not=ext_not,
                    authority=authority,
                    **scope_argument(scope, key),
                    kind=kind,
                    max_count=max_count,
                    columns=columns,
                ),
            )
            for scope in (live_scope, trash_scope)
            if scope is not None
            for key, live in scope.members.items()
            if live or key in scope.scopes
        ]
        skips = scope_skips(plan.skips, merge_scope_skips(live_scope, trash_scope), unverifiable)
        settle = partial(listing.shown, self._call_storage, roots, columns, max_count, authority)
        return _Dispatches[Rows[EntryRow]]([*probes, points], branches, skips, settle, views=view_coro)

    async def _plan_grep_side(
        self,
        side_roots: tuple[Path, ...],
        capable_keys: tuple[Path, ...],
        skip_paths: tuple[Path, ...],
        listing: MountListing,
        globs: tuple[str, ...],
        exclusions: tuple[str, ...],
        reach: tuple[str, ...],
        records: list[ResultError],
    ) -> ScopePlan:
        """Judge file-root operands in live coordinates and plan one side (live or trash) of ``grep``/``search``."""
        owners = {root: self._resolve_terminal(root, listing).mount.path for root in side_roots}
        patterns = (globs or ("**",)) if side_roots else globs
        operands = tuple(root for root in side_roots if root != ROOT)
        admitted = operands
        if (globs or exclusions) and operands:
            gates = compile_gates(globs or ("**",), exclusions)
            deadline = Deadline.after(WALL_TIME_BUDGET)
            judged = [(str(root), root.name) for root in operands]
            verdicts, completed = await judge_rows(offload_pool(), gates, judged, deadline=deadline)
            admitted = tuple(
                root for root, verdict in zip(operands, verdicts, strict=True) if gates.admits(verdict, None)
            )
            if not completed:
                records.append(wall_truncation(SCOPED_REFINE_GUIDANCE))
        return await planned_scope(
            owners, capable_keys, skip_paths, side_roots, patterns, exclusions, reach, frozenset(admitted)
        )

    async def _grep_dispatches(
        self,
        plan: _FanoutPlan,
        listing: MountListing,
        paths: tuple[str, ...],
        *,
        filters: PathFilters,
        op: Op,
        answer: type[A],
        depth: int | None = None,
        grep_options: GrepViewOptions | None = None,
        authority: Authority | None,
        **kwargs: object,
    ) -> _Dispatches[A] | None:
        """Build the calls for one ``grep`` or ``search``. Return ``None`` if the kernel was closed meanwhile.

        ``answer`` is the type the verb answers with, and each call answers it. ``kwargs`` reach the
        storage unchanged, with one exception: ``search`` gives ``depth``, which replaces ``limit``
        when more than one mount may answer, since the kernel then merges that many rows of each.

        The calls have the shape that :meth:`_glob_dispatches` gives them, with the filters of ``grep``.
        ``filters.admissions`` is the caller's ``globs``, ``filters.exclusions`` is its ``globs_not``,
        and the ``ext`` channels are passed on as they are. Each root goes to its :term:`mount` in the
        ``scope=`` argument, beside the caller's globs, or beside the one arm ``**`` when the caller
        gave none. The exclusions go beside them, so one root's pattern can never reach beneath
        another root.

        A root that is itself a file must be searched, and only a storage can test content. So a root
        whose path passes the caller's globs and none of its exclusions is added to the ``globs`` of
        its mount as its own exact path, and its row joins the search and not the probe. The roots are
        judged once for the call, all in one hop to the process pool. With neither, every root passes.

        Everything else is as for ``glob``. That is the cutting of patterns to each mount, the skipping
        of a mount whose set comes out empty, the planning, the two kinds of root that are joined to
        the globs, and the probe of the roots. Here the probe returns no rows and only reports errors,
        which :meth:`_reported` carries on an answer of the verb's type. The whole call reads
        ``listing``, as a ``glob`` does.
        """
        globs, exclusions, ext, ext_not, _fold = filters
        roots = tuple(
            dict.fromkeys(
                root for raw in paths if (root := resolve_path(raw).path) is not None and not _is_router_view(root)
            )
        )
        live_roots = tuple(root for root in roots if not is_face_trash_path(root))
        trash_roots = tuple(root for root in roots if is_face_trash_path(root))
        heads = _searched_heads(plan) if op == "search" else ()
        answerers = len({*plan.scoped, *plan.unscoped}) + len(heads)
        if depth is not None and answerers > 1:
            kwargs = {**kwargs, "limit": depth}
        capable = {**plan.unscoped, **{key: mount for key, (mount, _rels) in plan.scoped.items()}}
        raw_columns = kwargs.get("columns")
        view_columns = raw_columns if isinstance(raw_columns, frozenset) else None
        static_views = tuple(root for root in plan.views if not heads or _head_of(root) is None)
        vectors = self._tool_vectors
        shared = QueryVector(vectors.provider, str(kwargs["query"])) if vectors is not None and heads else None
        head_branches = [
            (
                head,
                self._search_head(
                    listing.mounts[ROOT],
                    head,
                    plan,
                    filters,
                    answer,
                    answerers,
                    view_columns,
                    shared,
                    authority,
                    kwargs,
                ),
            )
            for head in heads
        ]
        view_coro = (
            self._dispatch_view_fanout(
                listing.mounts[ROOT],
                op,
                answer,
                static_views,
                filters=filters,
                kind=None,
                max_count=None,
                cursor=None,
                columns=view_columns,
                grep_options=grep_options,
                authority=authority,
            )
            if static_views
            else None
        )
        if not capable and not roots and (view_coro is not None or head_branches):
            return _Dispatches[A]([], head_branches, list(plan.skips), views=view_coro)
        skip_paths = tuple(skip.path for skip in plan.skips if skip.path is not None)
        reach = globs or ("**",)
        records: list[ResultError] = []
        capable_keys = tuple(capable)
        live_scope: ScopePlan | None = None
        if not roots or live_roots:
            raw_live = await self._plan_grep_side(
                live_roots, capable_keys, skip_paths, listing, globs, exclusions, reach, records
            )
            live_scope = strip_live_meta_residuals(raw_live)
        trash_scope: ScopePlan | None = None
        if trash_roots:
            trash_live = tuple(live for root in trash_roots if (live := strip_face_trash_head(root)) is not None)
            raw_trash = await self._plan_grep_side(
                trash_live, capable_keys, skip_paths, listing, globs, exclusions, reach, records
            )
            trash_scope = trash_scope_plan(raw_trash)
        if not self._mounts:
            return None  # a close() landed during a hop: no table read, no dispatch
        branches: list[tuple[Path, Coroutine[Any, Any, A]]] = []
        for scope in (live_scope, trash_scope):
            if scope is None:
                continue
            for key, mount in capable.items():
                if key not in scope.members:
                    continue
                members = scope.members[key]
                if members is not None and not members and key not in scope.scopes:
                    continue
                branches.append(
                    (
                        key,
                        listing.called(
                            self._call_storage,
                            mount,
                            op,
                            answer,
                            globs=tuple(sorted(members)) if members else (),
                            globs_not=tuple(sorted(scope.exclusions[key])),
                            ext=ext,
                            ext_not=ext_not,
                            authority=authority,
                            **scope_argument(scope, key),
                            **kwargs,
                        ),
                    )
                )
        probes, unverifiable = listing.root_probes(self._call_storage, roots, None, None, None, authority)
        reports = [self._reported(probe, answer) for probe in probes]
        return _Dispatches[A](
            reports,
            [*branches, *head_branches],
            scope_skips(plan.skips, merge_scope_skips(live_scope, trash_scope), [*records, *unverifiable]),
            views=view_coro,
        )

    def _search_head(
        self,
        mount: Mount,
        head: Path,
        plan: _FanoutPlan,
        filters: PathFilters,
        answer: type[A],
        answerers: int,
        columns: frozenset[str] | None,
        query_vector: QueryVector | None,
        authority: Authority | None,
        kwargs: Mapping[str, object],
    ) -> Coroutine[Any, Any, A]:
        """The answer of one head of the root to a ``search``: its manuals ranked as one more answerer of the merge."""
        query, limit = kwargs["query"], kwargs["limit"]
        assert isinstance(query, str) and isinstance(limit, int)
        search = HeadSearch(query, limit, answerers > 1, columns, query_vector)
        roots = tuple(root for root in plan.views if _head_of(root) == head)
        # The root mount is asked whole only where the search is rooted at / or names no path.
        above = ROOT in plan.unscoped
        return self._search_mcp(mount, roots, above, filters, search, answer, authority)

    async def _search_mcp(
        self,
        mount: Mount,
        roots: tuple[Path, ...],
        above: bool,
        filters: PathFilters,
        search: HeadSearch,
        answer: type[A],
        authority: Authority | None,
    ) -> A:
        """Rank the manuals of the connected servers' tools for one search, as the caller, from their snapshots."""
        who = caller_for(authority, self._default_authority, op="search")
        with self._mcp.view(who) as servers:
            found = await answer_mcp_search(
                servers,
                mount,
                roots,
                above=above,
                who=who,
                filters=filters,
                search=search,
                budgets=self._mcp_budgets,
            )
        return as_answer(found, answer)

    @staticmethod
    async def _reported(probe: Coroutine[Any, Any, Rows[EntryRow]], answer: type[A]) -> A:
        """Await the probe of a search's roots, and return what it reported as an answer of the type ``answer``.

        The probe of a ``grep`` or a ``search`` returns no row, so its ops and its errors are all it says.
        """
        found = await probe
        return answer(ops=found.ops, errors=found.errors)

    @staticmethod
    def _merge_fanout(
        named: list[A],
        branch_results: list[tuple[Path, A]],
        scoped_keys: frozenset[Path],
        op: Op,
        answer: type[A],
        *,
        above: frozenset[Path] = frozenset(),
    ) -> A:
        """Merge the answers of a search over several mounts, as the type ``answer``.

        A mount that the caller named is merged plainly, even when it was asked whole because a region
        covered it. The caller asked about that mount, so its failure fails the call, whatever the
        others returned. Only the other mounts are merged so that one that fails, among several that
        answer, becomes a warning. A head in ``above`` was reached from above: its failure is always a
        warning, and its answer never makes the failure of every mount a warning.
        """
        pinned = [r for p, r in branch_results if p in scoped_keys]
        demotable = [r for p, r in branch_results if p not in scoped_keys and p not in above]
        heads = [r if r.success else r._demoted() for p, r in branch_results if p in above]
        branches = [answer.merge_branches(demotable, op=op)] if demotable else []
        return answer.merge([*named, *pinned, *branches, *heads], op=op)

    async def _route_pairs(
        self,
        op: _PairOp,
        src: str | None,
        dest: str | None,
        batch: Sequence[TwoPathOperation | tuple[str, str]] | None,
        *,
        call: dict[str, object],
        replace: bool = False,
        src_required: Mapping[str, VidOrAbsent] | None = None,
        dest_required: Mapping[str, VidOrAbsent] | None = None,
        request_key: str | None = None,
        authority: Authority | None,
    ) -> Rows[Change]:
        """Coerce, check, and route move/copy pairs across mounts (in-mount batches and cross-mount file copies)."""
        operations = coerce_pairs(op, src, dest, batch)
        if isinstance(operations, ResultError):
            return refused(op, operations)
        if not self._mounts:
            return refused(op, closed_error())
        ends = [end for pair in operations for end in ((pair.src, pair.dest) if op == "move" else (pair.dest,))]
        found = [path for end in ends if (path := resolve_path(end).path) is not None]
        if barred := [error for path in found if (error := self._no_bin_refusal(path)) is not None]:
            return refused(op, *barred)
        if _sees_bin(end for pair in operations for end in (pair.src, pair.dest)):
            await self._tools_ready()
        if not operations and not src_required and not dest_required:
            return Rows[Change](ops=(op,))

        batch_name = "moves" if op == "move" else "copies"
        if batch is not None:
            call[batch_name] = operations

        plan = plan_two_path(
            op,
            operations,
            replace=replace,
            request_key=request_key,
            resolve_terminal=self._resolve_terminal,
            busy_guard=self._busy_guard,
            gate_entry=self._gate_entry,
            permission_layers=self._permission_layers,
            meta_guard=self._meta_root_refusal,
        )
        if isinstance(plan, ResultError):
            return refused(op, plan)

        sources = {k: Site(*v) for k, v in plan.sources.items()}
        dests = {k: Site(*v) for k, v in plan.dests.items()}
        src_keyed = required_by_mount(
            src_required or {},
            sources,
            noun=f"a source in {batch_name}",
            param="if_vids",
            mutation=op == "move",
            verb=op,
        )
        if isinstance(src_keyed, ResultError):
            return refused(op, src_keyed)
        dest_keyed = required_by_mount(
            dest_required or {}, dests, noun=f"a destination in {batch_name}", param="if_dest_vids"
        )
        if isinstance(dest_keyed, ResultError):
            return refused(op, dest_keyed)

        in_mounts = {mount.path: mount for mount, _ in plan.in_groups.values()}
        vid_mounts = {
            **in_mounts,
            **{grp.src_mount.path: grp.src_mount for grp in plan.cross_groups.values()},
            **{grp.dest_mount.path: grp.dest_mount for grp in plan.cross_groups.values()},
        }
        if (unissued := vids_unissued(src_keyed, vid_mounts) or vids_unissued(dest_keyed, vid_mounts)) is not None:
            return refused(op, unissued)
        if request_key is not None and (unkept := replay_refusal(in_mounts.values())) is not None:
            return refused(op, unkept)
        if replace and (no_replace := transfer_replace_refusal(in_mounts.values())) is not None:
            return refused(op, no_replace)
        if op == "copy":
            for mount, group in plan.in_groups.values():
                if "mkdir" not in mount.caps:
                    if "stat" not in mount.caps:
                        detail = "operation 'mkdir' is not declared by the storage mounted here"
                        return refused("copy", classified(ErrorKind.unsupported, mount.path, detail=detail))
                    srcs = sorted({pair.src for pair in group})
                    probed = await self._call_storage(
                        mount, "stat", Rows[EntryRow], authority=authority, paths=srcs, columns=frozenset({"kind"})
                    )
                    if any(row.kind == "directory" for row in probed.rows):
                        detail = "operation 'mkdir' is not declared by the storage mounted here"
                        return refused("copy", classified(ErrorKind.unsupported, mount.path, detail=detail))
                    fatal = [
                        error
                        for error in probed.with_mount(mount.path).failures
                        if error.kind
                        not in (ErrorKind.not_found, ErrorKind.permission_denied, ErrorKind.unauthenticated)
                    ]
                    if fatal:
                        return refused("copy", *fatal)

        in_slots_list: list[_PlanSlot] = []
        for mount, group in plan.in_groups.values():
            group_srcs = {p.src for p in group}
            group_dests = {p.dest for p in group}
            mount_src_vids = {k: v for k, v in src_keyed.get(mount.path, {}).items() if k in group_srcs}
            mount_dest_vids = {k: v for k, v in dest_keyed.get(mount.path, {}).items() if k in group_dests}
            in_slots_list.append(
                _PlanSlot(
                    mount,
                    {
                        "operations": group,
                        **({"replace": True} if replace else {}),
                        **({"if_vids": mount_src_vids} if mount_src_vids else {}),
                        **({"if_dest_vids": mount_dest_vids} if mount_dest_vids else {}),
                        **({"request_key": request_key} if request_key is not None else {}),
                    },
                )
            )
        in_slots = tuple(in_slots_list)
        narrow: Callable[[frozenset[_PartKey]], Mapping[str, object]] | None = None
        if batch is not None:
            narrow = partial(_narrow_pairs_call, call, batch_name, operations, sources=sources, dests=dests, verb=op)
        cross_groups = list(plan.cross_groups.values())
        cross_proofs = {
            _MountPair(group.src_mount.path, group.dest_mount.path): partial(
                cross_copy_refusal,
                group,
                self._dispatch_entry,
                replace=replace,
                src_vids=src_keyed.get(group.src_mount.path, {}),
                dest_vids=dest_keyed.get(group.dest_mount.path, {}),
                authority=authority,
                note_mount=partial(note_current_mount, self),
            )
            for group in cross_groups
        }

        def across(admitted: _Admitted[Rows[Change]]) -> Coroutine[Any, Any, Rows[Change]]:
            return run_cross_groups(
                cross_groups,
                self._dispatch_entry,
                replace=replace,
                src_keyed=src_keyed,
                dest_keyed=dest_keyed,
                authority=authority,
                refused=dict(admitted.extra_refusals),
            )

        return await self._admit_and_dispatch(
            op,
            Rows[Change],
            call,
            plan=in_slots,
            narrow=narrow,
            dispatch=lambda slot: self._dispatch_entry(
                slot.mount, op, Rows[Change], authority=authority, **slot.arguments
            ),
            extra=cross_proofs,
            after=across if cross_groups else None,
        )

    async def _route_entry_batch(
        self,
        entries: Iterable[Entry],
        *,
        call: dict[str, object],
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        if_absent: bool = False,
        append: bool = False,
        parents: bool = False,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]:
        """Send a batch of entries to the mounts that hold them, after checking every entry.

        Every :term:`entry` has its path checked and passes the gate before any storage is called. Each
        entry is then rewritten as its mount's storage sees it, through :meth:`Entry.without_mount`.

        Each key of ``if_vids`` is checked as an entry's path is, and must be the path of a file in
        the batch, and no two keys may name one path. A mount receives the keys of its own files, as its
        storage sees them, and a mount that receives none is not passed ``if_vids`` at all.

        Each :term:`mount` receives its entries sorted so that a parent comes before its child. A
        storage can then judge the batch as a set, and the caller does not have to order it. A
        directory in the batch serves as the parent of deeper entries in the same batch, whatever
        order the caller gave. Two entries for one path keep the caller's order, and the later one wins.
        Under ``if_absent`` the second meets the first, and the call is refused with ``exists``.
        """
        if not self._mounts:
            return refused("write", closed_error())
        rows = self._as_list(entries)
        if rows is None:
            detail = f"write entries must be an iterable of Entry, got {type(entries).__name__}"
            return refused("write", classified(ErrorKind.invalid, detail=detail))
        if call.get("entries") is not None:
            call["entries"] = rows
        if not rows and not if_vids:
            return Rows[Change](ops=("write",))
        if _sees_bin(entry.path for entry in rows if isinstance(entry, Entry)):
            await self._tools_ready()

        groups: dict[Path, tuple[Mount, list[Entry]]] = {}
        files: dict[Path, Site] = {}
        item_mounts: list[Path] = []
        for entry in rows:
            if not isinstance(entry, Entry):
                detail = f"write entries must be Entry instances, got {type(entry).__name__}"
                return refused("write", classified(ErrorKind.invalid, detail=detail))
            full = self._resolve_face_path(entry.path, mutation=True)
            if isinstance(full, ResultError):
                return refused("write", full)
            if (unowned := owner_refusal(entry.owner_id)) is not None:
                return refused("write", classified(ErrorKind.invalid, path=full, detail=unowned))
            terminal = self._resolve_terminal(full)
            extra_caps = tuple(
                cap
                for cap, needed in (
                    ("mkdir", parents or entry.kind == "directory"),
                    ("chmod", entry.executable is not None),
                )
                if needed
            )
            cap_details: Mapping[Op, str] | None = {"chmod": _KEEPS_NO_BIT} if entry.executable is not None else None
            if (
                err := self._gate_entry(
                    terminal.mount,
                    "write",
                    write_rels=(terminal.rel,),
                    extra_caps=extra_caps,
                    cap_details=cap_details,
                )
            ) is not None:
                return refused("write", err)
            _b, entry_group = groups.setdefault(terminal.mount.path, (terminal.mount, []))
            local = entry.without_mount(terminal.mount.path)
            entry_group.append(local)
            if entry.kind != "directory":
                files[full] = Site(terminal.mount.path, local.path)
            item_mounts.append(terminal.mount.path)

        mounts = {mount.path: mount for mount, _ in groups.values()}
        required = routed_vids(if_vids or {}, files, mounts, noun="a file in entries")
        if isinstance(required, ResultError):
            return refused("write", required)
        if request_key is not None and (unkept := replay_refusal(mounts.values())) is not None:
            return refused("write", unkept)

        plan = tuple(
            _PlanSlot(
                mount,
                {
                    "entries": sorted(group, key=lambda e: e.path.depth),
                    **({"if_vids": required[mount.path]} if mount.path in required else {}),
                    **({"request_key": request_key} if request_key is not None else {}),
                    "if_absent": if_absent,
                    "append": append,
                    "parents": parents,
                },
            )
            for mount, group in groups.values()
        )
        return await self._admit_and_dispatch(
            "write",
            Rows[Change],
            call,
            plan=plan,
            narrow=(
                None
                if call.get("entries") is None
                else partial(_narrow_batch_call, call, "entries", rows, item_mounts, sites=files, verb="write")
            ),
            dispatch=lambda slot: self._dispatch_entry(
                slot.mount, "write", Rows[Change], authority=authority, **slot.arguments
            ),
        )

    async def _route_edge_batch(
        self,
        op: Literal["mkedge", "rmedge"],
        edges: Sequence[Edge] | None,
        *,
        call: dict[str, object],
        source: str | None,
        target: str | None,
        edge_type: str | None,
        authority: Authority | None,
        provenance: str | None = None,
        request_key: str | None = None,
    ) -> Rows[EdgeChange]:
        """Send a batch of edges to the mounts that hold them, after checking every edge.

        Both ends of every edge are checked, and the gate must allow a write at both, before any
        storage is called. The edges reach the storage with both paths as the mount's storage sees
        them. A path that is not valid is refused before the two mounts are compared, so the same bad
        end is refused the same way however the mounts are laid out. The same edge twice in one batch
        is refused with ``invalid``. Letting the later one win would hide a mistake in the caller.
        """
        if not self._mounts:
            return refused(op, closed_error())
        listed: list[Edge] | None = None
        if edges is None:
            assert source is not None and target is not None and edge_type is not None
            rows: list[tuple[str, str, str, float | None, float | None]] = [(source, target, edge_type, None, None)]
        else:
            listed = self._as_list(edges)
            if listed is None or not all(isinstance(edge, Edge) for edge in listed):
                return refused(op, classified(ErrorKind.invalid, detail=f"{op} edges must be an iterable of Edge"))
            if not listed:
                return Rows[EdgeChange](ops=(op,))
            call["edges"] = listed
            rows = [(e.source, e.target, e.edge_type, e.weight, e.distance) for e in listed]
        if _sees_bin(end for edge_source, edge_target, *_ in rows for end in (edge_source, edge_target)):
            await self._tools_ready()

        groups: dict[Path, tuple[Mount, list[Edge]]] = {}
        seen: set[tuple[Path, Path, str]] = set()
        item_mounts: list[Path] = []
        tool_ends: list[ToolEnd] = []
        proven: list[ToolEnd] = []
        for raw_source, raw_target, raw_type, weight, distance in rows:
            src_full = self._resolve_face_path(raw_source)
            if isinstance(src_full, ResultError):
                return refused(op, src_full)
            tgt_full = self._resolve_face_path(raw_target)
            if isinstance(tgt_full, ResultError):
                return refused(op, tgt_full)
            for label, endpoint in (("source", src_full), ("target", tgt_full)):
                if is_face_trash_path(endpoint):
                    detail = f"{label} must not be a trash path beneath '{TRASH_VIEW}': {endpoint}"
                    return refused(op, classified(ErrorKind.invalid, endpoint, detail=detail))
            src_seam = end_in_view(src_full)
            if isinstance(src_seam, ResultError):
                return refused(op, src_seam)
            tgt_seam = end_in_view(tgt_full)
            if isinstance(tgt_seam, ResultError):
                return refused(op, tgt_seam)
            identity = (src_full, tgt_full, raw_type)
            if identity in seen:
                detail = f"duplicate {raw_type} edge in batch"
                return refused(op, classified(ErrorKind.invalid, src_full, target=tgt_full, detail=detail))
            seen.add(identity)
            src_terminal = self._resolve_terminal(src_full)
            tgt_terminal = self._resolve_terminal(tgt_full)
            named = [
                ToolEnd(full, seam, position)
                for full, seam, position in ((src_full, src_seam, "source"), (tgt_full, tgt_seam, "target"))
                if seam is not None
            ]
            tool_ends += named
            proven += [end for end in named if op == "mkedge" or end.position == "source"]
            try:
                edge = Edge(
                    source=src_terminal.rel if src_seam is None else src_seam,
                    target=tgt_terminal.rel if tgt_seam is None else tgt_seam,
                    edge_type=raw_type,
                    weight=weight,
                    distance=distance,
                )
            except ValidationError as exc:
                return refused(op, classified(ErrorKind.invalid, detail=validation_message(exc)))
            if src_terminal.mount.path != tgt_terminal.mount.path:
                detail = "the edge's endpoints resolve to different mounts"
                return refused(op, classified(ErrorKind.cross_mount, src_full, target=tgt_full, detail=detail))
            # An edge write mutates both endpoints' metadata sets, so both must be writable; a tool's by its maps.
            pairs = ((src_terminal.rel, src_seam), (tgt_terminal.rel, tgt_seam))
            file_rels = tuple(rel for rel, seam in pairs if seam is None)
            err = self._gate_entry(src_terminal.mount, op, write_rels=file_rels)
            for end in named:
                if err is None:
                    err = check_writable_composed(self._permission_layers(end.face), op)
            if err is not None:
                return refused(op, err)
            _b, group = groups.setdefault(src_terminal.mount.path, (src_terminal.mount, []))
            group.append(edge)
            item_mounts.append(src_terminal.mount.path)

        mounts = [mount for mount, _ in groups.values()]
        if request_key is not None and (unkept := replay_refusal(mounts)) is not None:
            return refused(op, unkept)
        who = caller_for(authority, self._default_authority, op=op)
        if proven:
            root = self._mounts[ROOT]
            with self._tools(who) as tools:
                refusals = await prove_tool_ends(tools, root, op, proven, who)
            if refusals:
                return refused(op, *refusals)
        extra: dict[str, Any] = {"provenance": provenance} if provenance is not None else {}
        if request_key is not None:
            extra["request_key"] = request_key
        seams = {end.seam for end in tool_ends}
        if op == "mkedge" and seams:
            made = await self._make_anchors(self._mounts[ROOT], seams)
            if made is not None:
                return refused(op, made)
        plan = tuple(_PlanSlot(mount, {"edges": group, **extra}) for mount, group in groups.values())
        return await self._admit_and_dispatch(
            op,
            Rows[EdgeChange],
            call,
            plan=plan,
            narrow=(None if listed is None else partial(_narrow_batch_call, call, "edges", listed, item_mounts)),
            dispatch=lambda slot: self._dispatch_edges(slot, op, tool_ends, authority=authority),
        )

    async def _dispatch_edges(
        self,
        slot: _PlanSlot,
        op: Literal["mkedge", "rmedge"],
        tool_ends: Sequence[ToolEnd],
        *,
        authority: Authority | None,
    ) -> Rows[EdgeChange]:
        """Send one mount's edges to its storage; a tool's seam address in the answer is put back at the face."""
        result = await self._dispatch_entry(slot.mount, op, Rows[EdgeChange], authority=authority, **slot.arguments)
        return at_face(result, tool_ends) if tool_ends and slot.mount.path == ROOT else result

    @contextlib.contextmanager
    def _tools(self, who: Authority) -> Generator[Tools]:
        """Where *who*'s edge end or walk node at a tool is found: the catalogue and the servers *who* reads.

        A server that acts as its caller is *who*'s own live connection, held in use for the block.
        """
        with self._mcp.view(who) as servers:
            yield Tools(servers, self.shell_deadline_ms())

    async def _make_anchors(self, mount: Mount, seams: set[Path]) -> ResultError | None:
        """Write, as the system and outside any session, the anchor of each of *seams* the root storage lacks."""
        system = Authority.system()
        with no_session_scope():
            found = await self._call_storage(mount, "stat", Rows[EntryRow], authority=system, paths=sorted(seams))
            missing = seams - {row.path for row in found.rows}
            if not missing:
                return None
            written = await self._call_storage(
                mount,
                "write",
                Rows[Change],
                authority=system,
                entries=anchor_entries(missing),
                if_absent=True,
                parents=True,
            )
        # A rival call that wrote the same anchor first leaves it made.
        return next((e for e in written.errors if e.is_fatal and e.kind != ErrorKind.exists), None)

    # -------------------------------------------------------------------
    # hop budget — loops survived, not detected
    # -------------------------------------------------------------------

    def _enter_hop(self, *, op: Op) -> _HopGrant:
        """Take one hop from the call's budget, or refuse when none is left.

        The budget belongs to one call and is shared by every :term:`kernel` the call passes through.
        A storage that wraps a kernel enters it in the same context, and one that speaks over a wire
        carries the budget across. A storage is opaque, so a loop of mounts cannot be found. The budget
        makes a call that could go round for ever end with ``budget_exhausted``, where it would hang.

        A search over several mounts takes a hop, and so do ``tree``, ``ls`` and ``stat``. A listing
        asks each mount in it for the row of its root, so those three can reach a loop. ``read`` and
        the verbs that change something take none. Only a verb's own entry takes a hop, so the probe
        of a search's roots, which runs inside the search's hop, takes none.
        """
        budget = _hop_budget.get()
        if budget is None:
            budget = self._hop_budget_default
        if budget <= 0:
            detail = f"the hop budget ran out routing {op!r}: a mount loop, or a composition deeper than the budget"
            return _HopGrant(token=None, refusal=classified(ErrorKind.budget_exhausted, detail=detail))
        return _HopGrant(token=_hop_budget.set(budget - 1), refusal=None)

    @staticmethod
    def _exit_hop(token: Token[int | None] | None) -> None:
        """Give the caller its budget back on the way out of a call."""
        if token is not None:
            _hop_budget.reset(token)

    # -------------------------------------------------------------------
    # resolution — one table, longest prefix
    # -------------------------------------------------------------------

    def _match_mount(self, path: Path, listing: MountListing | None = None) -> Mount | None:
        """Return the deepest :term:`mount` at or above ``path``, or ``None`` when the kernel is closed.

        ``listing`` is the copy of the table to read, and the table as it is now when it is ``None``.
        """
        return (self._listing if listing is None else listing).holder(path)

    def _meta_root_refusal(self, full: Path, listing: MountListing | None = None) -> ResultError | None:
        """Refuse mount meta roots ``/.vfs`` at a face and face trash paths whose stored path exceeds the limit."""
        live = strip_face_trash_head(full)
        checked = full if live is None else live
        mount = self._match_mount(checked, listing)
        if mount is None:
            return None
        local = checked.without_mount(mount.path)
        if is_meta_path(local):
            if live is None and is_trash_path(local):
                face = trash_address(local, mount.path)
                detail = f"the trash of every mount is at /trash; `{full}` is `{face}`"
                return classified(ErrorKind.invalid, full, detail=detail)
            detail = f"the meta root '{METADATA_ROOT}' is internal to each storage and is not addressed at a face"
            return classified(ErrorKind.invalid, full, detail=detail)
        if live is not None and byte_length(live) > MAX_STORED_PATH_LENGTH:
            detail = f"Trash path exceeds storage limit (max {MAX_STORED_PATH_LENGTH} bytes for stored path)"
            return classified(ErrorKind.invalid, full, detail=detail)
        return None

    def _resolve_face_path(
        self,
        raw: str,
        *,
        mutation: bool = False,
        verb: Op | None = None,
        listing: MountListing | None = None,
    ) -> Path | ResultError:
        """Resolve *raw* at a face: validate structure, refuse mount meta roots, then apply mutation grammar."""
        resolved = resolve_path(raw)
        if resolved.path is None:
            return invalid_path_error(resolved, raw)
        if (meta_err := self._meta_root_refusal(resolved.path, listing)) is not None:
            return meta_err
        if mutation:
            checked = resolve_path(resolved.path, mutation=True, verb=verb)
            if checked.path is None:
                return invalid_path_error(checked, raw)
            return self._no_bin_refusal(checked.path) or checked.path
        return resolved.path

    def _no_bin_refusal(self, path: Path) -> ResultError | None:
        """The refusal of a mutation at or beneath ``/bin`` on a root storage that keeps no tool entries."""
        root = self._mounts.get(ROOT)
        if root is None or isinstance(root.storage, SupportsToolEntries) or not _at_or_beneath_bin(path):
            return None
        return classified(ErrorKind.invalid, path, detail=_NO_TOOLS_KEPT)

    def _resolve_terminal(self, path: Path, listing: MountListing | None = None) -> ResolvedTerminal:
        """Return the :term:`mount` that holds ``path`` in ``listing``, and the path inside that mount.

        A face trash path ``/trash/<whole>`` routes by the live path beneath ``/trash`` and lands at
        that mount's seam trash address ``/.vfs/trash/<local>``. One walk up the path is enough.
        The caller checks for a closed kernel first.
        """
        live = strip_face_trash_head(path)
        mount = self._match_mount(path if live is None else live, listing)
        assert mount is not None, "resolve on a closed filesystem"
        rel = path.without_mount(mount.path) if live is None else seam_trash_address(path, mount.path)
        return ResolvedTerminal(mount=mount, rel=rel)

    def _mount_path_of(self, path: Path) -> Path:
        """Return the path of the :term:`mount` that holds ``path``, the route a step reads a trash address by.

        A kernel closed since the call's route holds no mount, and the root's path answers for it.
        """
        live = strip_face_trash_head(path)
        mount = self._match_mount(path if live is None else live)
        return ROOT if mount is None else mount.path

    async def _probe_location(self, terminal: ResolvedTerminal, row: Location, authority: Authority) -> Location:
        """Return ``row`` with what :meth:`MountListing.located <vfs.listing.MountListing.located>` finds."""
        if terminal.mount.path == ROOT and _is_router_view(terminal.full):
            stat = await self._dispatch_view_single(
                terminal.mount,
                "stat",
                Rows[EntryRow],
                terminal.full,
                columns=None,
                byte_range=None,
                version=None,
                authority=authority,
            )
            refusal = next(
                (err for err in stat.errors if err.is_fatal and kind_family(err.kind) is not ErrorKind.not_found),
                None,
            )
            if refusal is not None:
                return row._replace(note=refusal.message or f"could not stat {row.path}")
            found = next((o for o in stat.rows if o.path == terminal.full), None)
            if found is None:
                return row._replace(exists=False)
            return row._replace(exists=True, kind=found.kind)
        return await self._listing.located(self._call_storage, terminal.mount, terminal.rel, row, authority)

    def _locate_terminal(self, path: str) -> ResolvedTerminal:
        """Check a caller's path and return where it lands.

        The call raises ``ValueError`` for a path that is not valid (including a mount meta root
        under ``/.vfs`` or an overlong trash path), and for a closed kernel.
        """
        resolved = resolve_path(path)
        if resolved.path is None:
            raise ValueError(resolved.error)
        if not self._mounts:
            msg = f"Cannot locate {resolved.path}: filesystem is closed"
            raise ValueError(msg)
        if (meta := self._meta_root_refusal(resolved.path)) is not None:
            raise ValueError(meta.message)
        return self._resolve_terminal(resolved.path)

    def _mounts_beneath(self, path: Path) -> list[Mount]:
        """Return the mounts that lie strictly beneath ``path`` in the table as it is now.

        :meth:`MountListing.beneath <vfs.listing.MountListing.beneath>` answers. The ``busy`` check reads it.
        """
        return self._listing.beneath(path)

    # -------------------------------------------------------------------
    # gates — capability snapshot, then composed permissions
    # -------------------------------------------------------------------

    def _gate_params(self, op: Op, /, **params: object) -> ResultError | None:
        """Check the arguments of a verb, and return the error for one that is wrong, or ``None``.

        The verb answers with the error as its own type, by ``refused``. The rules for each verb are
        in the table in ``vfs.params``. A wrong argument is refused with ``invalid``, and the error
        names the argument. This check runs first in every public verb,
        so a wrong argument is reported as ``invalid`` even on a closed kernel or a path that is
        ``busy``. A call that carries a ``request_key`` must name a caller other than the anonymous
        one, and is refused ``invalid`` here when it does not; no other check of the caller is made
        here. A call that names no authority runs as the default authority or as the anonymous
        caller, as ``caller_for`` says, and a mount whose posture wants a name is what refuses it.
        """
        if (problem := param_violation(op, params)) is not None:
            return classified(ErrorKind.invalid, detail=problem)
        authority = params.get("authority")
        assert authority is None or isinstance(authority, Authority)
        if params.get("request_key") is not None and runs_anonymous(authority, self._default_authority):
            detail = f"{op} request_key needs a named caller: the anonymous caller is shared by everyone"
            return classified(ErrorKind.invalid, detail=detail)
        return None

    def _gate_entry(
        self,
        mount: Mount,
        op: Op,
        *,
        write_rels: Sequence[Path] = (),
        read_rels: Sequence[Path] = (),
        subtree: bool = False,
        extra_caps: Sequence[Op] = (),
        cap_details: Mapping[Op, str] | None = None,
    ) -> ResultError | None:
        """Ask the gate whether ``op`` may run on ``mount``, and return the error that refuses it, or ``None``.

        The capability check comes first. If the :term:`mount` does not have ``op`` (or any
        ``extra_caps`` the call also exercises, such as ``delete`` on a replacing move, ``mkdir``
        on directory creation, or ``chmod`` on an executable write) among its capabilities, the
        refusal is ``unsupported`` and names the mount's path. The paths are then taken in turn,
        the read paths first. Under an ``op`` that changes something, each path must stay out of
        the reserved space — ``.vfs`` on every mount and the four root views on the root mount —
        or the refusal is ``invalid`` at the path the caller sent. A written path must then pass
        every permission map from ``/`` down. A trash path is judged at the live path beneath its
        head and refused at the trash address. The first check that fails is the refusal.

        ``write_rels`` holds the paths that the operation writes, each as the mount's storage sees
        it. It is empty when the path is worked out later. ``read_rels`` holds the paths that a
        mutation reads and does not write, such as the source of a copy. They skip the permission
        maps. If ``subtree`` is true, a written path is also refused when a ``read`` rule lies beneath
        it. A verb whose effect reaches beneath its path passes it.

        The order is a promise. A mount that cannot run the operation answers ``unsupported`` and
        never a refusal of permission. Each target path is checked through
        :func:`~vfs.paths.check_mount_target_path`, so a refusal at the trash view says the face's words.
        A read path is checked too, so a copy out of ``/trash`` is ``invalid`` at the path the caller
        sent, and not the storage's ``not_found``. The gate does not ask whether a path exists or
        what kind it is. Only the storage knows that, and it answers when it is called.
        """
        for cap in (op, *extra_caps):
            if cap not in mount.caps:
                detail = (
                    cap_details[cap]
                    if cap_details is not None and cap in cap_details
                    else f"operation {cap!r} is not declared by the storage mounted here"
                )
                return classified(ErrorKind.unsupported, mount.path, detail=detail)
        gated = [(rel, False) for rel in read_rels] + [(rel, True) for rel in write_rels]
        for rel, written in gated:
            full = rebase_face_path(rel, mount.path)
            if op in MUTATING_OPS:
                ok, reason = check_mount_target_path(rel, mount.path, verb=op)
                if not ok:
                    return classified(ErrorKind.invalid, full, detail=reason)
            if not written:
                continue
            gated_path = gated_rel(op, rel)
            stored_target = strip_trash_head(gated_path)
            target_rel = gated_path if stored_target is None else Path._brand(stored_target)
            perm_target = mount.path if target_rel == ROOT else target_rel.with_mount(mount.path)
            layers = self._permission_layers(perm_target)
            err = check_writable_composed(layers, op, subtree=subtree)
            if err is not None:
                return err if target_rel == rel else err.model_copy(update={"path": full})
        return None

    def _permission_layers(self, full: Path) -> list[PermissionLayer]:
        """Return the permission maps that govern ``full`` in the table as it is now, the map of ``/`` first."""
        return self._listing.permission_layers(full)

    async def _require_mount_rights(
        self, change: str, mount_path: Path, authority: Authority | None
    ) -> MountJudgement | None:
        """Raise :class:`MountError` unless the caller holds ``read_write`` at the mount point ``mount_path``."""
        who = caller_for(authority, self._default_authority, op="a mount change")
        return await require_mount_rights(self._mounts, mount_path, who, change)

    def _busy_guard(self, full: Path, *, subtree: bool, named: Path | None = None) -> ResultError | None:
        """Return the ``busy`` error when ``full`` is a mount point or crosses one, or ``None``.

        A path that holds a :term:`mount` may not be deleted, moved, restored, or destroyed out
        from under it. If ``subtree`` is true, neither may a path with a mount anywhere beneath
        it. A mount whose directory is gone or shadowed would be worse than the refusal, so the
        mount must be removed first. The error names ``named``, the address the caller sent,
        when one is given: a trash address is judged at the live path beneath its head and is
        refused at the trash address. It names ``full`` otherwise.
        """
        at_mount = full != ROOT and full in self._mounts
        beneath = self._mounts_beneath(full) if subtree else []
        if at_mount or beneath:
            detail = "a mount point, or contains one; unmount first"
            return classified(ErrorKind.busy, full if named is None else named, detail=detail)
        return None

    # -------------------------------------------------------------------
    # the funnel — one seam from op to storage, one seam back out
    # -------------------------------------------------------------------

    async def _dispatch_entry(
        self, mount: Mount, op: Op, answer: type[A], *, authority: Authority | None = None, **kwargs: Any
    ) -> A:
        """Call ``op`` on the storage of ``mount``, and return its result with the kernel's own paths.

        The result is of the type ``answer``. The mount's path is put back in front of each path in it,
        and the rows that a deeper :term:`mount` hides are dropped. A verb calls a storage here or
        through :meth:`_dispatch_read`, and only ``locate`` and the check of a mount point call it directly.
        """
        return await self._listing.called(self._call_storage, mount, op, answer, authority=authority, **kwargs)

    async def _dispatch_read(
        self,
        mount: Mount,
        op: Op,
        answer: type[A],
        listing: MountListing | None = None,
        ask: AskStorage | None = None,
        /,
        **kwargs: Any,
    ) -> A:
        """Send ``op`` to ``mount`` as :meth:`_dispatch_entry` does, and let the listing verbs read the mount table.

        ``ls``, ``stat`` and ``tree`` show the mounts beneath a directory, so each takes one hop of the
        call's budget and is refused with ``budget_exhausted`` when none is left. ``listing`` is the
        copy of the table to read, and the table as it is now when it is ``None``. ``ask`` is the call
        on a storage, :meth:`_call_storage` unless a cursor pages it. A listing is rows of entries,
        which is the type each of the three verbs was handed, and ``as_answer`` holds it to that.
        """
        listing = self._listing if listing is None else listing
        ask = self._call_storage if ask is None else ask
        if op == "traverse" and mount.path == ROOT:
            kwargs = self._walk_arguments(mount, kwargs)
        if op == "ls" or op == "stat" or op == "tree":
            grant = self._enter_hop(op=op)
            if grant.refusal is not None:
                return refused(op, grant.refusal, answer=answer)
            try:
                return as_answer(await listing.listed(ask, mount, op, **kwargs), answer)
            finally:
                self._exit_hop(grant.token)
        return await listing.called(ask, mount, op, answer, **kwargs)

    def _walk_arguments(self, mount: Mount, kwargs: dict[str, Any]) -> dict[str, Any]:
        """A walk's keywords for the root storage: a seed at a tool at its seam."""
        walked = dict(kwargs)
        if (seed := walked.get("path")) is not None:
            walked["path"] = tool_seam(seed) or seed
        if (seeds := walked.get("paths")) is not None:
            walked["paths"] = [tool_seam(seed) or seed for seed in seeds]
        return walked

    async def _dispatch_view_single(
        self,
        mount: Mount,
        op: Op,
        answer: type[A],
        full: Path,
        *,
        columns: frozenset[str] | None,
        byte_range: ByteRange | None,
        version: int | None,
        max_depth: int | None = None,
        cursor: Cursor | None = None,
        authority: Authority | None,
    ) -> A:
        """Answer a single-path read verb on a root view, enforcing hop budget, shadowed check, and rights."""
        grant = self._enter_hop(op=op) if op in ("ls", "stat", "tree") else None
        if grant is not None and grant.refusal is not None:
            return refused(op, grant.refusal, answer=answer)
        try:
            await self._check_shadowed_views(mount)
            who = caller_for(authority, self._default_authority, op=op)
            if view_name(full) == "mcp":
                with self._mcp.view(who) as servers:
                    return await answer_mcp_read(
                        servers,
                        mount,
                        op,
                        answer,
                        full,
                        who=who,
                        columns=columns,
                        byte_range=byte_range,
                        version=version,
                        max_depth=max_depth,
                        cursor=cursor,
                        default_deadline_ms=self.shell_deadline_ms(),
                    )
            if (barred := await self._anonymous_view_refusal(mount, op, authority, (full,))) is not None:
                return refused(op, *barred, answer=answer)
            return answer_view_read(op, answer, full, columns=columns, byte_range=byte_range, version=version)
        finally:
            if grant is not None:
                self._exit_hop(grant.token)

    async def _dispatch_view_batch(
        self,
        mount: Mount,
        op: Op,
        answer: type[A],
        paths: Sequence[Path],
        *,
        columns: frozenset[str] | None,
        byte_range: ByteRange | None,
        version: int | None,
        authority: Authority | None,
    ) -> A:
        """Answer a batched read verb on one or more root-view paths."""
        grant = self._enter_hop(op=op) if op in ("ls", "stat", "tree") else None
        if grant is not None and grant.refusal is not None:
            return refused(op, grant.refusal, answer=answer)
        try:
            await self._check_shadowed_views(mount)
            who = caller_for(authority, self._default_authority, op=op)
            mcp_paths = [p for p in paths if view_name(p) == "mcp"]
            other_paths = [p for p in paths if view_name(p) != "mcp"]

            async def _run_mcp() -> A:
                with self._mcp.view(who) as servers:
                    return await answer_mcp_batch(
                        servers,
                        mount,
                        op,
                        answer,
                        mcp_paths,
                        who=who,
                        columns=columns,
                        byte_range=byte_range,
                        version=version,
                        default_deadline_ms=self.shell_deadline_ms(),
                    )

            async def _run_other() -> A:
                if (barred := await self._anonymous_view_refusal(mount, op, authority, other_paths)) is not None:
                    return refused(op, *barred, answer=answer)
                return answer_view_batch(
                    op, answer, other_paths, columns=columns, byte_range=byte_range, version=version
                )

            if not mcp_paths:
                return await _run_other()
            if not other_paths:
                return await _run_mcp()

            runners = (_run_mcp, _run_other) if view_name(paths[0]) == "mcp" else (_run_other, _run_mcp)
            if op == "read" and (budget := current_read_budget()) is not None:
                parts: list[A] = []
                for runner in runners:
                    if budget.truncated:
                        break
                    parts.append(await runner())
                return parts[0] if len(parts) == 1 else answer.merge(parts, op=op)

            parts = await gather_settled((runners[0](), runners[1]()))
            merged = answer.merge(parts, op=op)
            if (
                op == "ls"
                and isinstance(merged, Rows)
                and (cap := current_row_ceiling()) is not None
                and len(merged.rows) > cap
            ):
                errors = list(merged.errors)
                if not any(err.kind is ErrorKind.truncated for err in errors):
                    errors.append(row_ceiling_warning("ls", cap))
                return merged.model_copy(update={"rows": merged.rows[:cap], "errors": errors})
            return merged
        finally:
            if grant is not None:
                self._exit_hop(grant.token)

    async def _dispatch_view_fanout(
        self,
        mount: Mount,
        op: Op,
        answer: type[A],
        roots: Sequence[Path],
        *,
        filters: PathFilters,
        kind: ObjectKind | None,
        max_count: int | None,
        cursor: Cursor | None = None,
        columns: frozenset[str] | None = None,
        grep_options: GrepViewOptions | None = None,
        authority: Authority | None,
    ) -> A:
        """Answer a scoped ``glob``, ``grep``, or ``search`` aimed at root views."""
        await self._check_shadowed_views(mount)
        who = caller_for(authority, self._default_authority, op=op)
        mcp_roots = [root for root in roots if view_name(root) == "mcp"]
        other_roots = [root for root in roots if view_name(root) != "mcp"]
        if not mcp_roots:
            return await self._static_view_fanout(mount, op, answer, other_roots, filters, kind, max_count, authority)
        admissions, exclusions, ext, ext_not, fold = filters
        # The view stays open while the fanout runs, so a connection it opens is counted in use.
        with self._mcp.view(who) as servers:
            mcp_coro = answer_mcp_fanout(
                servers,
                mount,
                op,
                answer,
                mcp_roots,
                who=who,
                admissions=admissions,
                exclusions=exclusions,
                ext=ext,
                ext_not=ext_not,
                fold=fold,
                kind=kind,
                max_count=max_count,
                cursor=cursor,
                columns=columns,
                grep_options=grep_options,
                default_deadline_ms=self.shell_deadline_ms(),
            )
            if not other_roots:
                return await mcp_coro
            other_coro = self._static_view_fanout(mount, op, answer, other_roots, filters, kind, max_count, authority)
            ordered = (mcp_coro, other_coro) if view_name(roots[0]) == "mcp" else (other_coro, mcp_coro)
            parts = await gather_settled(ordered)
        merged = answer.merge(parts, op=op)
        if op == "glob" and cursor is None and isinstance(merged, Rows):
            sorted_rows = sorted(merged.rows, key=lambda row: row.path)
            errors = list(merged.errors)
            if max_count is not None:
                sorted_rows = sorted_rows[:max_count]
            elif (cap := current_row_ceiling()) is not None and len(sorted_rows) > cap:
                sorted_rows = sorted_rows[:cap]
                if not any(err.kind is ErrorKind.truncated for err in errors):
                    errors.append(row_ceiling_warning("glob", cap))
            return merged.model_copy(update={"rows": tuple(sorted_rows), "errors": errors})
        return merged

    async def _static_view_fanout(
        self,
        mount: Mount,
        op: Op,
        answer: type[A],
        roots: Sequence[Path],
        filters: PathFilters,
        kind: ObjectKind | None,
        max_count: int | None,
        authority: Authority | None,
    ) -> A:
        """Answer a scoped ``glob``, ``grep`` or ``search`` aimed at the static views, after the anonymous check."""
        if (barred := await self._anonymous_view_refusal(mount, op, authority, roots)) is not None:
            return refused(op, *barred, answer=answer)
        admissions, exclusions, ext, ext_not, fold = filters
        return await answer_view_fanout(
            op,
            answer,
            roots,
            admissions=admissions,
            exclusions=exclusions,
            ext=ext,
            ext_not=ext_not,
            fold=fold,
            kind=kind,
            max_count=max_count,
        )

    async def _anonymous_view_refusal(
        self, mount: Mount, op: Op, authority: Authority | None, targets: Sequence[Path]
    ) -> list[ResultError] | None:
        """Return root-posture refusal errors when an anonymous caller is barred at ``/``, or ``None``."""
        who = caller_for(authority, self._default_authority, op=op)
        if not who.is_anonymous or not isinstance(mount.storage, SupportsHolds):
            return None
        needs = VERB_RUNGS[op]
        rung = needs.passing or needs.primary
        try:
            held = await mount.storage.holds(path=ROOT, level=rung, authority=who)
        except TransportError as exc:
            return [classified(ErrorKind.backend_unavailable, ROOT, detail=f"the transport failed: {exc}")]
        if held.success:
            return None
        return [
            err.model_copy(update={"path": target})
            for err in held.errors
            for target in (dict.fromkeys(targets) if err.kind is ErrorKind.unauthenticated else (err.path,))
        ]

    async def _tools_ready(self) -> None:
        """Await this process's start of its catalogue for at most ``TOOLS_START_WAIT_MS``, then return.

        A start is one task for each catalogue, made by the first caller that finds the catalogue unstored
        and shared by every caller after it; a caller that leaves, by its deadline or a cancel, leaves the
        start running. The start is the file system's own work and no caller's: it runs in a context of its own,
        so the versions it writes carry no call's id and no caller's budget or ceiling binds it.
        The bound is paid once a start: after one call has waited it out, a call that finds the same start
        still running returns at once, and the next start is waited on afresh.
        A start that failed is tried again for a new catalogue or after ``TOOLS_RETRY_SECONDS``.
        A root that keeps no tool entries, and a closed file system, start nothing.

        The first start also reads which programs are downloaded, adds their words to the catalogue, and keeps
        the answer for the file system's life. It is one short look at the program store on the event loop,
        outside the wait above, so the store belongs on a local disk. The read starts wasiverse's engine, which
        no process forked after it can use.
        """
        root = self._mounts.get(ROOT)
        if root is None or not isinstance(root.storage, SupportsToolEntries):
            return
        self._programs_ready()
        catalogue = self._catalogue
        if catalogue is self._tools_stored:
            return
        failed = self._tools_failed
        if (
            failed is not None
            and failed[0] is catalogue
            and self._tools_clock() - failed[1] < TOOLS_RETRY_SECONDS * 1000
        ):
            return
        start = self._tools_start
        if start is None or start[0] is not catalogue or start[1].done():
            stores = self._store_tools(root, root.storage, catalogue)
            start = (catalogue, asyncio.create_task(stores, context=Context()))
            self._tools_start = start
            self._tools_running.add(start[1])
            start[1].add_done_callback(self._tools_running.discard)
        if start[1] is self._tools_overrun:
            return
        _done, running = await asyncio.wait({start[1]}, timeout=TOOLS_START_WAIT_MS / 1000)
        # A call cancelled in its wait never gets here, so only a wait that ran its length is recorded.
        if running:
            self._tools_overrun = start[1]

    def _programs_ready(self) -> None:
        """Read which programs are downloaded, once, and add the words they serve to the catalogue.

        Nothing is awaited, so two first calls add the words once.
        """
        if self._downloaded_programs is not None:
            return
        self._downloaded_programs = downloaded_programs()
        self._programs_pid = os.getpid()
        words = served_words(self._downloaded_programs)
        with self._tool_lock:
            self._catalogue = self._catalogue.with_programs(words)

    async def _store_tools(self, root: Mount, storage: SupportsToolEntries, catalogue: Catalogue) -> None:
        """Write, as the system, the entries of *catalogue* that differ from what the root storage holds.

        Nothing is written where the root's permission map or its masked operations refuse a write at
        ``/bin``. Any failure is logged once on the tools logger and recorded with its instant; no caller sees it.
        """
        # A removal that ends while the read is out may have deleted an entry the read saw.
        removing = frozenset(self._tools_removing)
        try:
            stored = await storage.stored_tools([str(path) for path in catalogue.paths])
            if isinstance(stored, ResultError):
                self._tools_not_stored(catalogue, stored.message, f"{len(catalogue.names)} entries of the catalogue")
                return
            held = self._catalogue.entries
            removing |= frozenset(self._tools_removing)
            leaving = frozenset(name for name in catalogue.names if name in removing or name not in held)
            plan = differing(catalogue, stored, leaving)
            if plan.texts and self._root_refuses_tools(root):
                TOOLS_LOGGER.warning(
                    "the root storage is not written by this file system: %d entries of /bin differ from its tools "
                    "and are answered as stored",
                    len(plan.texts),
                )
                self._tools_stored = catalogue
                return
            if plan.texts:
                written = await storage.write_tools(plan.texts)
                if not written.success:
                    cause = "; ".join(error.message for error in written.errors)
                    self._tools_not_stored(catalogue, cause, f"{len(plan.texts)} entries not written")
                    return
        except Exception as exc:
            self._tools_not_stored(
                catalogue, f"{type(exc).__name__}: {exc}", f"{len(catalogue.names)} entries of the catalogue"
            )
            return
        if plan.over_scripts or plan.directories:
            TOOLS_LOGGER.warning(
                "the tools of /bin were stored over the unmarked files at %s and not at the directories at %s",
                ", ".join(plan.over_scripts) or "no path",
                ", ".join(plan.directories) or "no path",
            )
        # A start that left a name out stored less than its catalogue, so the next call starts again.
        if not leaving:
            self._tools_stored = catalogue

    def _tools_not_stored(self, catalogue: Catalogue, cause: str, counted: str) -> None:
        """Record *catalogue*'s start as failed now, and log its cause and *counted*, the entries it concerns."""
        self._tools_failed = (catalogue, self._tools_clock())
        TOOLS_LOGGER.warning("the tools of /bin were not stored, %s: %s", counted, cause)

    async def _check_shadowed_views(self, mount: Mount) -> None:
        """Warn once per database root storage for each live row stored at a root view's name.

        The question is one glob of the four literal names, each arm an equality on the path key: four keys,
        whatever the size of the storage. An attempt that fails is tried again by the next call; the calls
        that waited on it share its outcome rather than each asking in turn.
        """
        if self._shadowed_checked or mount.path != ROOT:
            return
        # A caller that finds the count moved once it holds the lock waited on an attempt that has ended.
        attempt = self._shadowed_attempts
        async with self._shadowed_lock:
            if self._shadowed_checked or self._shadowed_attempts != attempt:
                return
            try:
                found = await dispatch_storage(
                    mount.storage,
                    "glob",
                    _ADMIN_AUTHORITY,
                    {"patterns": _SHADOWED_VIEW_PATHS, "columns": frozenset({"kind"})},
                )
            finally:
                self._shadowed_attempts += 1
            if not (isinstance(found, Rows) and found.success):
                return
            self._shadowed_checked = True
            for row in found.rows:
                name = view_name(row.path)
                assert name is not None, "shadowed probe only queries root view paths"
                _log.warning(
                    "root storage holds a shadowed entry at /%s; mount this storage beneath the root to read it",
                    name,
                )

    async def _call_storage(
        self,
        mount: Mount,
        op: Op,
        answer: type[A],
        *,
        authority: Authority | None = None,
        **kwargs: Any,
    ) -> A:
        """Call the method of the storage that carries out ``op``, and return its result, of the type ``answer``.

        The code above carries ``op`` as a value, and this is where it meets a typed method. There is
        one branch for each operation and the last is ``assert_never``, so a verb added to ``ops.py``
        fails the type check until it has a branch here. No annotation ties ``op`` to ``answer``, so
        the storage's answer is held to the type when the call runs: a storage that answered a verb
        with another type is at fault, and ``TypeError`` is raised. A storage always receives an authority, which
        is the one ``caller_for`` gives. A storage opens and commits its own transaction inside
        each method, and the kernel never sees one.

        If the storage lacks the family of methods that ``op`` belongs to, the result is
        ``unsupported``. That happens only when a storage declares a capability it does not have, and
        no ``AttributeError`` escapes. A :class:`TransportError`, which is a wire backend whose far
        side is dead, becomes ``backend_unavailable``. Any other exception is a fault in the storage
        and is raised.

        An error made here names the root of the :term:`mount` as the storage sees it. The step that
        restores paths then turns that into the mount's path. Every call on a storage comes here, so
        once ``close()`` has emptied the mount table every verb is refused here, before the storage.
        A changing call through a session carries the session's filing; a call a policy makes for
        itself while it is being asked is not the session's change and carries none.
        A call a close overtook in the storage gets that refusal for any failed answer, rows and all; a success is kept.
        A storage judges an anonymous caller at the stored path a trash address names, and its
        ``unauthenticated`` refusal is put back at the trash address the call sent.
        """
        if not self._mounts:
            return refused(op, closed_error(), answer=answer)
        note_current_mount(self, str(mount.path))
        if not self._shadowed_checked and mount.path == ROOT:
            await self._check_shadowed_views(mount)
        if (
            op in MUTATING_OPS
            and (label := current_session(self)) is not None
            and self not in decisions.current_context().consulting
        ):
            filing = await self._filing(mount, label)
            if isinstance(filing, ResultError):
                return refused(op, filing, answer=answer)
            kwargs["filing"] = filing
        who = caller_for(authority, self._default_authority, op=op)
        with stored_path_budget(_mount_path_limit(mount.path)):
            found = await dispatch_storage(mount.storage, op, who, kwargs)
        result = refused(op, found, answer=answer) if isinstance(found, ResultError) else as_answer(found, answer)
        if not result.success and not self._mounts:
            return refused(op, closed_error(), answer=answer)
        result = _unauthenticated_at_trash_address(result, op, kwargs)
        if self._folder_keeper is not None and mount.path == ROOT:
            return with_folder_hint(result, who)
        return result

    async def _filing(self, mount: Mount, label: SessionLabel) -> Filing | ResultError:
        """Where a change through the session of *label* is recorded on *mount*, or why it may not be made.

        A storage that keeps no record refuses, since the change could not be put back. The
        session's life is then read from the kernel's store, once for this storage call and before
        the storage is called, so its retries hold nothing of the mount; a session that is not
        stored refuses. Once the life is found, ``warm_confirm`` opens and initializes the
        confirm engine's first pooled connection outside the mount's transaction and outside
        ``CONFIRM_DEADLINE`` (a no-op once warmed or on an in-memory store). The filing's
        ``stands`` reads the life again, in one try under ``CONFIRM_DEADLINE``, and the storage
        awaits it inside the change's own transaction: a session removed, or removed and made
        again, between the two reads is refused there. A step of a rewind carries the rows it
        closes, read from ``REWIND_UNDOES``.
        """
        if not records_changes(mount.storage):
            return classified(ErrorKind.unsupported, ROOT, detail=_KEEPS_NO_RECORD)
        store = self._kernel_store
        scope = (label.owner_id, label.id)

        async def standing(transaction: Transaction) -> str | None:
            return await life_of(store, transaction, scope)

        try:
            life = await store.query(standing)
            if life is not None:
                await store.warm_confirm()
        except KernelStoreUnavailable as failure:
            return failure.error
        if life is None:
            return classified(ErrorKind.not_found, detail=SESSION_NOT_STORED)

        async def stands() -> ResultError | None:
            deadline = Deadline.after(CONFIRM_DEADLINE)
            try:
                found = await store.query_once(standing, deadline=deadline)
            except KernelStoreUnavailable as failure:
                if deadline.expired():
                    return classified(ErrorKind.unavailable, retryable=True, detail=_CONFIRM_LATE)
                return failure.error
            return None if found == life else classified(ErrorKind.not_found, detail=SESSION_NOT_STORED)

        return Filing(life, label.turn_number, stands, REWIND_UNDOES.get())

    # -------------------------------------------------------------------
    # merging
    # -------------------------------------------------------------------

    @staticmethod
    def _with_skips(result: A, skips: list[ResultError]) -> A:
        """Return ``result`` with ``skips`` appended after the merge."""
        return result if not skips else result.model_copy(update={"errors": [*result.errors, *skips]})

    async def _rank_fanout(self, ranked: _Ranked, answers: list[tuple[Path, Ranking]], merged: Ranking) -> Ranking:
        """Order the rows of a multi-mount ``search`` and attach merge records and legs."""
        ranking = await merge_ranked(
            ranked.query, answers, limit=ranked.limit, depth=ranked.depth, rerankers=self._rerankers
        )
        update: dict[str, Any] = {"rows": tuple(ranking.rows), "errors": [*merged.errors, *ranking.records]}
        if ranking.legs:
            update["legs"] = ranking.legs
        return merged.model_copy(update=update)

    @staticmethod
    def _cap_rows(result: Rows[EntryRow], row_cap: int | None) -> Rows[EntryRow]:
        """Return ``result`` cut to ``row_cap`` rows in merge order, keeping all errors and warnings."""
        return (
            result
            if row_cap is None or len(result.rows) <= row_cap
            else result.model_copy(update={"rows": result.rows[:row_cap]})
        )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _unauthenticated_at_trash_address(result: A, op: Op, kwargs: Mapping[str, Any]) -> A:
    """*result* with each ``unauthenticated`` refusal of a seam trash address put back at that address.

    A storage judges an anonymous caller at the stored path a seam trash address names, and its
    refusal names that stored path. The refusal is put back at the seam trash address when the call
    addressed that path through the trash: by its exact address, or, for a read that addressed
    nothing live, by any address, since a read's refusals are all judged at addressed paths. A path
    the call also addressed live keeps its refusal there too; any other refusal stands as it is.
    """
    if not any(err.kind is ErrorKind.unauthenticated for err in result.errors):
        return result
    scope = kwargs.get("scope")
    addressed = [
        str(value)
        for key in ("path", "paths", "patterns", "globs", "to")
        for value in _addressed_values(kwargs.get(key))
    ] + ([str(root) for root in scope.roots] if isinstance(scope, ScopeChannel) else [])
    trashed = {stored for value in addressed if (stored := strip_trash_head(value)) is not None}
    if not trashed:
        return result
    live = {value for value in addressed if strip_trash_head(value) is None}
    whole = op not in MUTATING_OPS and not live
    errors: list[ResultError] = []
    for err in result.errors:
        path = err.path
        moved = (
            err.kind is ErrorKind.unauthenticated
            and path is not None
            and not is_trash_path(path)
            and (whole or str(path) in trashed)
        )
        if moved:
            assert path is not None
            errors.append(err.model_copy(update={"path": Path._brand(trash_path_of(path))}))
        if not moved or str(path) in live:
            errors.append(err)
    return result.model_copy(update={"errors": errors})


def _addressed_values(value: object) -> tuple[object, ...]:
    """The values one storage keyword addresses: a lone path, each of a sequence, or none."""
    if isinstance(value, str):
        return (value,)
    return tuple(value) if isinstance(value, (list, tuple)) else ()


def _walks_from_anchor(op: Op, full: Path) -> bool:
    """Whether *full* is a walk's seed at a tool, which the root storage walks from the tool's anchor."""
    return op == "traverse" and tool_seam(full) is not None


def _tool_vectors_of(storage: StorageBackend, embedder: object, wanted: object) -> ManualVectors | None:
    """The manual vectors a file system keeps, made by *embedder* or the root storage's; none if *wanted* is false."""
    if embedder is not None and not isinstance(embedder, EmbeddingProvider):
        msg = f"tool_embedder must be an EmbeddingProvider, got {type(embedder).__name__}"
        raise TypeError(msg)
    if not isinstance(wanted, bool):
        msg = f"tool_vectors must be a bool, got {type(wanted).__name__}"
        raise TypeError(msg)
    provider = embedder if embedder is not None else getattr(storage, "embedder", None)
    if not wanted or not isinstance(provider, EmbeddingProvider):
        return None
    return ManualVectors(provider)


def _head_of(root: Path) -> Path | None:
    """The head of the root a search ranks manuals under that *root* lies at or beneath, or ``None``."""
    return next((head for head in _SEARCH_HEADS if view_name(root) == view_name(head)), None)


def _searched_heads(plan: _FanoutPlan) -> tuple[Path, ...]:
    """The heads a search's *plan* reaches, named or from above, in the order their answers are merged."""
    named = {head for root in plan.views if (head := _head_of(root)) is not None}
    return tuple(head for head in _SEARCH_HEADS if head in named or head in plan.above)


def _tool_not_here(full: Path, detail: str) -> Run:
    """The run of ``exec`` at a tool's entry that this process cannot run: 126, ``unsupported``, with *detail*."""
    run = run_of(refused("exec", classified(ErrorKind.unsupported, full, detail=detail)))
    return run.model_copy(update={"stderr": f"{full[len(BIN_HEAD) + 1 :]}: {detail}\n"})


def _sees_bin(raw: Iterable[str | None]) -> bool:
    """Whether any of *raw* is the root, ``/bin`` or a path beneath it, so its call can see ``/bin``."""
    for value in raw:
        found = resolve_path(value).path if isinstance(value, str) else None
        if found is not None and (found == ROOT or _at_or_beneath_bin(found)):
            return True
    return False


def _at_or_beneath_bin(path: Path) -> bool:
    """Whether *path* is ``/bin`` or a path beneath it."""
    return path == BIN_HEAD or path.startswith(f"{BIN_HEAD}/")


def _is_router_view(full: Path) -> bool:
    """Whether *full* is answered by ``vfs.views`` rather than mount storage."""
    name = view_name(full)
    return name is not None and name != "trash"


def _is_shadowed_root_trash(full: Path) -> bool:
    """Whether *full* is a face trash path naming a root view (shadowed deleted row on root storage)."""
    live = strip_face_trash_head(full)
    return live is not None and view_root_of(live) is not None


def _output_entry(path: str, text: str) -> Entry:
    """The file that holds a cut stream whole: text, or its UTF-8 bytes when it holds U+0000, which text refuses."""
    if "\x00" in text:
        return Entry(path=Path(path), data=text.encode())
    return Entry(path=Path(path), content=text)


def _folder_answer(answer: T | ResultError, op: str = "session") -> T:
    """*answer* of a keeper's call, or the exception the call *op* about a session raises for its failure."""
    if isinstance(answer, ResultError):
        raise session_error(answer, op=op)
    return answer


def _mount_path_limit(mount_path: Path) -> int | None:
    """Mount-local stored-path byte ceiling under *mount_path*, or ``None`` for root."""
    if mount_path == "/":
        return None
    ambient = current_stored_path_budget()
    ceiling = MAX_STORED_PATH_LENGTH if ambient is None else ambient
    return max(0, ceiling - byte_length(mount_path))


def _narrow_batch_call(
    call: Mapping[str, object],
    batch_key: str,
    items: Sequence[Any],
    item_mounts: Sequence[Path],
    admitted_mounts: frozenset[_PartKey],
    *,
    sites: Mapping[Path, Site] | None = None,
    verb: Op | None = None,
) -> dict[str, object]:
    """Filter a multi-mount batch *call* down to *admitted_mounts*, preserving caller order."""
    narrowed = dict(call)
    narrowed[batch_key] = [
        item for item, mount_path in zip(items, item_mounts, strict=True) if mount_path in admitted_mounts
    ]
    raw_vids = call.get("if_vids")
    if isinstance(raw_vids, Mapping) and sites is not None:
        narrowed["if_vids"] = _kept_vids(
            raw_vids, lambda path: sites[path].mount in admitted_mounts, mutation=True, verb=verb
        )
    return narrowed


def _narrow_pairs_call(
    call: Mapping[str, object],
    batch_key: str,
    operations: Sequence[TwoPathOperation],
    left: frozenset[_PartKey],
    *,
    sources: Mapping[Path, Site],
    dests: Mapping[Path, Site],
    verb: Literal["move", "copy"],
) -> dict[str, object]:
    """Filter a ``move`` or ``copy`` batch *call* down to the pairs of the parts *left* to run, in caller order.

    A pair inside one mount belongs to that mount's part, and a pair across two mounts to the part of those two
    mounts. A required vid stays only with a kept pair that names its path. Nothing is resolved until a part
    was refused, so a batch that runs whole pays for none of this.
    """
    kept: list[TwoPathOperation] = []
    kept_srcs: set[Path] = set()
    kept_dests: set[Path] = set()
    for pair in operations:
        src = resolve_path(pair.src, mutation=verb == "move", verb=verb).path
        dest = resolve_path(pair.dest, mutation=True).path
        assert src is not None and dest is not None
        src_mount, dest_mount = sources[src].mount, dests[dest].mount
        part: _PartKey = src_mount if src_mount == dest_mount else _MountPair(src_mount, dest_mount)
        if part in left:
            kept.append(pair)
            kept_srcs.add(src)
            kept_dests.add(dest)
    narrowed = dict(call)
    narrowed[batch_key] = kept
    for param, named, mutation, key_verb in (
        ("if_vids", kept_srcs, verb == "move", verb),
        ("if_dest_vids", kept_dests, True, None),
    ):
        raw_vids = call.get(param)
        if isinstance(raw_vids, Mapping):
            narrowed[param] = _kept_vids(raw_vids, named.__contains__, mutation=mutation, verb=key_verb)
    return narrowed


def _kept_vids(
    raw_vids: Mapping[Any, object], keeps: Callable[[Path], bool], *, mutation: bool, verb: Op | None
) -> dict[str, object] | None:
    """The required vids of *raw_vids* whose path *keeps* accepts, under the caller's own keys; ``None`` for none.

    The one filter of a narrowed call's ``if_vids`` and ``if_dest_vids``: each key is resolved as the
    verb's gate resolved it, and a vid stays only with a path the parts left to run still name.
    """
    kept: dict[str, object] = {}
    for key, vid in raw_vids.items():
        assert isinstance(key, str)
        path = resolve_path(key, mutation=mutation, verb=verb).path
        if path is not None and keeps(path):
            kept[key] = vid
    return kept or None


def _combine_answers(op: Op, answer: type[A], items: Sequence[A]) -> A:
    """Return the lone answer directly, or merge several in order (safe for unmergeable answers like ``Grants``)."""
    return items[0] if len(items) == 1 else answer.merge(items, op=op)


def _merge_slots(
    op: Op,
    answer: type[A],
    plan_len: int,
    kept_indices: Sequence[int],
    dispatched: Sequence[A],
    refusals: Sequence[tuple[int, A]],
) -> A:
    """Reassemble dispatched answers and admission refusals (policy or proof) into plan slot order and merge."""
    slots: list[A | None] = [None] * plan_len
    for idx, res in zip(kept_indices, dispatched, strict=True):
        slots[idx] = res
    for idx, res in refusals:
        slots[idx] = res
    return answer.merge([res for res in slots if res is not None], op=op)


def _enforce_read_budget(result: Rows[EntryRow], budget: ReadBudget) -> Rows[EntryRow]:
    """Apply *budget* to a non-database storage's returned rows when the storage did not debit it itself."""
    kept: list[EntryRow] = []
    for row in result.rows:
        size = (len(row.content.encode("utf-8")) if row.content is not None else 0) + (
            len(row.data) if row.data is not None else 0
        )
        if not budget.charge(size):
            detail = (
                f"batch read reached the {budget.limit}-byte wire ceiling; "
                "read remaining paths in smaller batches or with range"
            )
            warning = classified(
                ErrorKind.truncated, severity=Severity.warning, detail=detail, data={"read_bytes": budget.limit}
            )
            return result.model_copy(update={"rows": tuple(kept), "errors": [*result.errors, warning]})
        kept.append(row)
    return result


async def _run_budgeted_grep(coros: Sequence[Coroutine[Any, Any, A]], answer: type[A], budget: ReadBudget) -> list[A]:
    """Run grep dispatches sequentially under shared *budget*, closing skipped coroutines once exhausted."""
    results: list[A] = []
    pending = list(coros)
    try:
        while pending:
            if budget.truncated:
                break
            coro = pending.pop(0)
            before_used = budget.used
            part = await coro
            if isinstance(part, Rows) and part.rows and budget.used == before_used and not budget.truncated:
                part = as_answer(_enforce_grep_budget(as_answer(part, Rows[GrepHit]), budget), answer)
            results.append(part)
    finally:
        for leftover in pending:
            leftover.close()
    while len(results) < len(coros):
        results.append(answer(ops=("grep",)))
    return results


def _enforce_grep_budget(result: Rows[GrepHit], budget: ReadBudget) -> Rows[GrepHit]:
    """Apply *budget* to a non-database storage's returned grep hits when it did not debit *budget* itself."""
    kept: list[GrepHit] = []
    for row in result.rows:
        size = len(row.content.encode("utf-8")) if row.content is not None else 0
        if not budget.charge(size):
            detail = f"at the {budget.limit}-byte wire ceiling; {SCOPED_REFINE_GUIDANCE}"
            warning = classified(
                ErrorKind.truncated, severity=Severity.warning, detail=detail, data={"read_bytes": budget.limit}
            )
            return result.model_copy(update={"rows": tuple(kept), "errors": [*result.errors, warning]})
        kept.append(row)
    return result


def _script_input_bytes(words: Sequence[str], environment: Mapping[str, str] | None) -> int:
    """Count the UTF-8 bytes of a stored script's words and of its environment's names and values."""
    named = environment or {}
    texts = (*words, *named.keys(), *named.values())
    return sum(len(text) if text.isascii() else len(text.encode("utf-8", "surrogatepass")) for text in texts)


def _raise_unless_removed(deleted: Outcome | ResultError) -> None:
    """Raise for a delete of a tool's entry that failed; an entry that was never written counts as removed."""
    if isinstance(deleted, Outcome) and deleted.success:
        return
    found = [deleted] if isinstance(deleted, ResultError) else deleted.errors
    errors = [error for error in found if kind_family(error.kind) is not ErrorKind.not_found]
    if not errors:
        return
    words = "; ".join(error.message for error in errors)
    if any(_storage_failed(error.kind) for error in errors):
        raise ConnectionError(words)
    raise ValueError(words)


def _storage_failed(kind: ErrorKind | str) -> bool:
    """Whether *kind* says a storage failed: unavailable or beneath it, a timeout, a cancel, an internal failure."""
    family = kind_family(kind) or kind
    return family in _STORAGE_FAILURES or str(family).startswith(ErrorKind.unavailable)
