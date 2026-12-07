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
from collections.abc import Iterable, Mapping
from contextvars import ContextVar, Token
from dataclasses import replace
from functools import partial
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, assert_never, cast

from pydantic import ValidationError

from vfs.authority import Authority, caller_for, owner_refusal, runs_anonymous, warn_if_system_default
from vfs.chain import admit_rows_in_hand, glob_rows_in_hand, grep_rows_in_hand
from vfs.cursor import Cursor
from vfs.deadline import WALL_TIME_BUDGET, Deadline
from vfs.exceptions import MountError, raise_lone_or_group
from vfs.fanout import planned_scope, scope_argument, scope_skips
from vfs.kernel_store.store import KernelStore, KernelStoreUnavailable, store_for_root
from vfs.listing import SCOPED_REFINE_GUIDANCE, MountListing, PathFilters, gather_settled, skip_record
from vfs.models import (
    Edge,
    Entry,
    Observation,
)
from vfs.mounts import (
    EdgeLocation,
    Kernel,
    Location,
    Mount,
    MountJudgement,
    Removals,
    mount_table_refusal,
    normalize_mount_path,
    rebase_grant_rows,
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
    validate_deny_ops,
    validate_posture,
)
from vfs.offload import judge_rows, measured_entry, offload_pool, wall_truncation
from vfs.ops import (
    MUTATING_OPS,
    TRAVERSE_DEPTH_DEFAULT,
    TRAVERSE_LIMIT_DEFAULT,
    ByteRange,
    CaseMode,
    GrepOutputMode,
    TwoPathOperation,
)
from vfs.params import param_violation
from vfs.paths import (
    ROOT,
    TRASH_ROOT,
    TRASH_TARGET_VERBS,
    Path,
    address_of,
    check_target_path,
    resolve_path,
)
from vfs.pattern_matching import PatternError, compile_gates, expand_channel, folds
from vfs.permissions import (
    Permission,
    PermissionLayer,
    PermissionMap,
    check_writable_composed,
    coerce_permissions,
    reaches_beneath,
)
from vfs.preconditions import Site, routed_vids, single_or_batch
from vfs.rerank import BM25Rerank, Reranker, fanout_depth, merge_ranked
from vfs.results import ErrorKind, ResultError, Rows, Run, classified, refused, validation_message
from vfs.results.execution import run_of
from vfs.results.kinds import Severity
from vfs.session import AsyncSession
from vfs.session_ids import new_session_id
from vfs.shell.host import host_budgets, run_cli
from vfs.storage import (
    ResolvedPair,
    StorageBackend,
    SupportsClose,
    SupportsExec,
    SupportsGrants,
    SupportsInstallExtensions,
    SupportsModes,
    SupportsMutation,
    SupportsPatternSearch,
    SupportsRankedSearch,
    SupportsTraversal,
    TransportError,
)
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.replace import EditOperation
from vfs.storage.slicing import read_through

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine, Sequence

    from vfs.mounts import AskStorage
    from vfs.ops import Op
    from vfs.paths import ObjectKind, ResolvedPath
    from vfs.storage.grants import GrantLevel, Posture
    from vfs.vid import Vid, VidOrAbsent

# How many more kernels the current request may enter. One is spent per
# kernel entered and never per mount.
_hop_budget: ContextVar[int | None] = ContextVar("vfs_hop_budget", default=None)

# Single-path mutations whose addressed site the EBUSY guard protects:
# delete removes it, restore lands on it, destroy removes what was deleted there.
_BUSY_GUARDED_OPS: frozenset[Op] = frozenset({"delete", "restore", "destroy"})

# The kernel's own storage calls for a mount change (the mount-point check
# and the delete of its directory) run as the system actor, not as any caller.
_ADMIN_AUTHORITY: Final = Authority.system()

# The grant verbs that change membership rows: mount-wide, so they carry no path.
_MEMBERSHIP_OPS: frozenset[Op] = frozenset({"add_member", "remove_member"})

# A write that states the executable bit, to a mount whose storage keeps none, is refused with these words.
_KEEPS_NO_BIT: Final = "the storage mounted here keeps no executable bit"


class ResolvedTerminal(NamedTuple):
    """Where a path landed, as the :term:`mount` that holds it and the path inside that mount.

    ``mount`` is the mount that holds the path. ``rel`` is the same path as that mount's storage sees
    it, which is ``without_mount(mount.path)``.
    """

    mount: Mount
    rel: Path

    @property
    def full(self) -> Path:
        """The path as the kernel sees it, with the mount's path in front."""
        return self.rel.with_mount(self.mount.path)


class _HopGrant(NamedTuple):
    """Whether one more hop is allowed. Exactly one of ``token`` and ``refusal`` is set.

    ``token`` gives the caller its budget back on exit, through ``_exit_hop``. ``refusal`` is the
    ``budget_exhausted`` result.
    """

    token: Token[int | None] | None
    refusal: Rows[Observation] | None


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
    caller returns it. The plan holds results only, and the inputs stay arguments.
    """

    scoped: dict[Path, tuple[Mount, list[Path]]]
    unscoped: dict[Path, Mount]
    skips: list[ResultError]
    refusal: Rows[Observation] | None = None


class _Dispatches(NamedTuple):
    """The calls built for one ``glob`` or ``grep`` over several mounts.

    It holds the probes of the roots, one call for each mount, and the records of the mounts that were skipped.
    ``settle`` takes the answers of the probes and of the mounts, and returns the answers of the probes to merge.
    """

    probes: list[Coroutine[Any, Any, Rows[Observation]]]
    branches: list[tuple[Path, Coroutine[Any, Any, Rows[Observation]]]]
    skips: list[ResultError]
    settle: (
        Callable[
            [list[Rows[Observation]], list[tuple[Path, Rows[Observation]]]],
            Coroutine[Any, Any, list[Rows[Observation]]],
        ]
        | None
    ) = None


class AsyncVirtualFileSystem(Kernel):
    """The :term:`kernel` of VFS, with calls you ``await``.

    ``VirtualFileSystem`` is the same kernel with plain calls.

    ``storage`` is the storage of the root :term:`mount`. With none, the kernel makes an
    :class:`InMemoryStorage`. The kernel owns its root storage and closes it. ``permissions``,
    ``deny_ops`` and ``no_overlay`` are the policy of the root mount, as :meth:`add_mount` takes them.
    ``name``, ``title`` and ``description`` say what this kernel is, and the kernel only keeps them.
    ``hop_budget`` is how many kernels one call may pass through before it is refused with
    ``budget_exhausted``. ``close_timeout`` is how many seconds ``close()`` waits for each storage.
    ``rerankers`` are the stages that ``search`` runs, in order, over the results of several mounts.
    ``default_authority`` is the caller for a call that names none. Without it, the caller is anonymous. If it is
    the system actor, such a call passes every rights check, so the kernel logs one warning on ``vfs.authority``.
    ``shell_budgets`` sets by name, above or below its default, each budget of every line ``cli`` runs here
    (``vfs.shell.host.BUDGETS``: ``verb_calls``, ``fuel`` and the rest); a ``cli`` call may only lower one.

    A ``storage`` that cannot be read or is a kernel, or a reranker with no ``rerank`` method, raises ``TypeError``. A
    ``deny_ops`` that masks a read operation, or a ``shell_budgets`` that names no budget or no count, raises
    ``ValueError``.

    Every verb takes ``authority``, which names the caller. With none, the caller is
    ``default_authority``, or else the anonymous caller. Every verb returns a :class:`Rows` and never
    raises for a refusal. The refusal is carried on the result, with the path it concerns. Any verb can
    be refused in these ways.

    - ``invalid`` means an argument or a path is wrong, and the caller can fix it.
    - ``unsupported`` means the storage of the mount does not declare the verb, or its mounter masked it.
    - ``unauthenticated`` means the mount gives an unnamed caller nothing there, so the call needs an
      authority.
    - ``not_found`` means the path holds nothing, or nothing the caller may see.
    - ``permission_denied`` means the caller is known and may see the path, and may not do this to it.
    - ``backend_unavailable`` means the storage could not be reached, or the kernel is closed.

    A verb that changes something can also be refused with ``read_only``, when a permission map forbids
    the change whoever the caller is.

    Sending a call twice. A request key is the caller's name for one call, 1 to 255 characters from ``!`` to
    ``~``, passed as ``request_key``. A mount whose storage declares the ``replay`` trait keeps the answer to a
    keyed call that committed, and the same call sent again with the same key, by the same caller, to the same
    storage, within the time that storage keeps answers, gets the first answer back instead of running again. A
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
        shell_budgets: Mapping[str, int] | None = None,
    ) -> None:
        self._shell_budgets = host_budgets(shell_budgets)
        if storage is None:
            storage = InMemoryStorage()
        require_storage(storage)
        self._rerankers = tuple(rerankers)
        for stage in self._rerankers:
            if not isinstance(stage, Reranker):
                msg = f"rerankers must implement rerank(query, candidates, *, limit), got {type(stage).__name__}"
                raise TypeError(msg)
        self.name = name
        self.title = title
        self.description = description
        self._hop_budget_default = hop_budget
        self._close_timeout = close_timeout
        self._default_authority = default_authority
        self._mount_lock = asyncio.Lock()
        self._posture_writes: set[int] = set()
        self._removals = Removals()
        self._stranded_disposals: dict[int, StorageBackend | KernelStore] = {}
        root = Mount(
            path=ROOT,
            storage=storage,
            permissions=coerce_permissions(permissions),
            deny_ops=validate_deny_ops(deny_ops),
            no_overlay=no_overlay,
            owned=True,
            declared_caps=frozenset(storage.capabilities()),
        )
        self._mounts: dict[Path, Mount] = {ROOT: root}
        self._rebuild_sorted_mounts()
        # The kernel's own records, in the place the root storage names; built with no I/O.
        self._kernel_store = store_for_root(storage, mounted=lambda: [mount.storage for mount in self._mounts.values()])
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

    async def install_extensions(self, path: str, *, authority: Authority | None = None) -> Rows[Observation]:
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
            return Rows[Observation](ops=("install_extensions",))
        return (await storage.install_extensions()).with_mount(str(mount_path))

    async def close(self) -> None:
        """Release every resource this process holds for the file tree.

        The mount table is emptied first, so every later verb is refused as closed. Each storage that a
        :term:`mount` owns and that has a ``close`` is then closed once, however many mounts hold the
        same object, and so is one whose ``remove_mount`` is still deleting its directory. The storages
        are closed at the same time, each within ``close_timeout`` seconds. A storage that speaks to a
        remote kernel may end its own sessions there, which is a message over the wire. Closing never
        changes the mount table of a remote kernel.

        The call returns nothing. If one storage fails to close, the others are still closed and the
        error is raised at the end. Several errors are raised together as a group. A storage that was
        not closed because the call was cancelled is kept, and ``SupportsClose`` promises that closing
        twice is safe. So a second ``close()`` after a cancelled one finishes the job.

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

        targets = dict(self._stranded_disposals)
        for mount in mounts:
            if mount.owned and isinstance(mount.storage, SupportsClose):
                targets.setdefault(id(mount.storage), mount.storage)
        targets.setdefault(id(self._kernel_store), self._kernel_store)
        # Parked before disposal so a cancelled gather leaves the snapshot
        # reachable — the retry drains it instead of leaking the engines.
        self._stranded_disposals = targets

        async def _close_one(target: StorageBackend | KernelStore) -> None:
            if isinstance(target, KernelStore):
                await asyncio.wait_for(target.close(within=self._close_timeout), timeout=self._close_timeout)
                return
            assert isinstance(target, SupportsClose)
            await asyncio.wait_for(target.close(), timeout=self._close_timeout)

        settled = await asyncio.gather(*(_close_one(s) for s in targets.values()), return_exceptions=True)
        self._stranded_disposals = {}
        errors = [item for item in settled if isinstance(item, Exception)]
        for item in settled:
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

    def session(self, authority: Authority | None = None, id: str | None = None) -> AsyncSession:
        """Return a handle to the :term:`session` named ``id``, whose calls are made as ``authority``.

        Every verb of the handle is the same call on the :term:`kernel` with ``authority`` filled in,
        so a result through a handle equals the direct one. The call does no I/O and stores nothing,
        and there is nothing to close. It returns a new :class:`AsyncSession` each time, and the same
        call names the same session whether or not that session has stored anything.

        If ``authority`` is ``None``, the kernel's ``default_authority`` is used, else the anonymous
        caller. If ``id`` is ``None``, vfs makes one that no caller can guess. An id is kept exactly as
        given. It must be one segment of a path, written as a path keeps it, of at most 255 bytes.

        The call raises ``TypeError`` for an ``authority`` or an ``id`` of the wrong type. It raises
        :class:`~vfs.exceptions.ValidationError`, carrying one ``vfs.invalid`` error, for the anonymous
        caller, who owns no session, and for an unlawful id.
        """
        caller = caller_for(authority, self._default_authority, op="session")
        return AsyncSession(self, caller, new_session_id() if id is None else id)

    def capabilities(self) -> frozenset[str]:
        """Return the operations this kernel can answer, which is every capability of every :term:`mount`.

        The set of a mount is what its storage declared when it was mounted, less the operations its
        mounter masked. Nothing is worked out from the methods a storage happens to have. A storage that
        wraps a kernel, in this process or over a wire, declares the set of the kernel it wraps.
        """
        caps: set[str] = set()
        for mount in self._mounts.values():
            caps |= mount.caps
        return frozenset(caps)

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
        self._listing = MountListing(self._mounts)

    def _is_the_roots_trash(self, path: str) -> bool:
        """Whether ``path`` names the root :term:`mount`'s trash view, whose destroy reclaims the kernel's records."""
        resolved = resolve_path(path, mutation=True, verb="destroy")
        assert resolved.path is not None, "the destroy's own route refuses a path that does not resolve"
        # A close since the destroy's route leaves no mount, and no pass.
        mount = self._match_mount(resolved.path)
        return mount is not None and mount.path == ROOT and resolved.path.without_mount(ROOT) == TRASH_ROOT

    # -------------------------------------------------------------------
    # public methods — reads
    # -------------------------------------------------------------------

    async def read(
        self,
        path: str | None = None,
        observations: list[Observation] | None = None,
        *,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
        range: ByteRange | tuple[int, int] | list[int] | None = None,
    ) -> Rows[Observation]:
        """Read the content of one file, or of each file in ``observations``.

        Pass ``path``, or pass ``observations`` from an earlier result, and never both. Each row of
        ``observations`` goes to the :term:`mount` that holds its path, and the mounts are asked at the
        same time. ``columns`` names the fields of an observation to return. With none, the verb's
        usual fields are returned.

        ``range=(offset, length)`` reads only the bytes ``[offset, offset + length)`` of each body, counted
        from zero, and ``columns`` then names exactly one of ``content`` and ``data``. Raw ``data`` is served
        as those bytes, cut short at the end. Text ``content`` is served as the whole UTF-8 characters they
        touch, so each edge moves out by at most three bytes: ``range=(2, 1)`` of ``"a😀z"`` serves ``"😀"``.
        Each served row carries ``range_start`` and ``range_length``, the bytes it holds; a read from past
        the end serves an empty body at ``offset``, and the next page starts at ``range_start + range_length``.
        ``size_bytes``, ``content_hash`` and ``version`` describe the whole body. A storage that cuts in its engine
        moves only the slice, unchecked against the hash; any other serves one whole read, checked, then cut.

        The call returns a :class:`Rows` with an observation for each file that was read. A path that holds
        nothing, or nothing the caller may see, is refused with ``not_found``. A directory is ``wrong_kind``.
        """
        asked: dict[str, Any] = {"columns": columns, "authority": authority, "range": range}
        if (refusal := self._gate_params("read", path=path, observations=observations, **asked)) is not None:
            return refusal
        asked["range"] = None if range is None else ByteRange(*range)
        return await self._route_single("read", path, observations, **asked)

    async def stat(
        self,
        path: str | None = None,
        observations: list[Observation] | None = None,
        *,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        """Return what is stored about one :term:`entry`, or about each row in ``observations``.

        The arguments are those of :meth:`read`. The call returns a :class:`Rows` with one
        observation for each entry. A path that holds nothing, or nothing the caller may see, is
        refused with ``not_found``. A directory that lies above a :term:`mount` is never refused so.
        A caller who holds nothing on it gets a bare row, with only ``path`` and ``kind``. The call is
        refused with ``budget_exhausted`` when it has passed through more kernels than ``hop_budget``
        allows, as :meth:`ls` and :meth:`tree` are.
        """
        refusal = self._gate_params("stat", path=path, observations=observations, columns=columns, authority=authority)
        if refusal is not None:
            return refusal
        return await self._route_single("stat", path, observations, columns=columns, authority=authority)

    async def ls(
        self,
        path: str | None = None,
        observations: list[Observation] | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        """List what is directly inside one directory, or inside each directory in ``observations``.

        The arguments are those of :meth:`read`. The call returns a :class:`Rows` with one
        observation for each :term:`entry` in the directory that the caller may see. A path that holds
        nothing, or nothing the caller may see, is refused with ``not_found``.

        A :term:`mount` in the directory shows as the root of its storage, which is the row ``stat``
        of its path returns. Its name is never hidden. A caller who holds nothing in the mount sees a
        bare row, with only ``path`` and ``kind``. A mount whose storage fails also shows bare, and a
        warning names it. A directory that leads to a mount always shows, at least as a bare row. A
        directory named in ``observations`` that holds or leads to a mount is listed after the others
        that the same mount holds, once for each time it is named.

        ``limit`` lists one :term:`page` of at most that many rows, in path order, and ``after`` starts
        it strictly after a path, the ``next_after`` of the page before. That key must name a child of
        the directory. A page sets ``next_after`` while rows may follow, and a page can be short and
        still have one. Each page is a read of its own, checked against the caller's rights afresh.
        A batch in ``observations`` takes no page.
        """
        refusal = self._gate_params(
            "ls", path=path, observations=observations, after=after, limit=limit, columns=columns, authority=authority
        )
        if refusal is not None:
            return refusal
        cursor = Cursor.opened("ls", after, limit)
        return await self._route_single("ls", path, observations, cursor=cursor, columns=columns, authority=authority)

    async def tree(
        self,
        path: str,
        max_depth: int | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        """List every :term:`entry` beneath ``path``, down to ``max_depth`` levels.

        If ``max_depth`` is ``None``, the whole subtree is listed. A :term:`mount` beneath ``path`` is
        listed too, by its own storage, within the depth that is left when the listing reaches it. A
        mount within ``max_depth`` shows as the root of its storage, as in :meth:`ls`, and every
        directory between it and ``path`` shows too. A mount exactly at ``max_depth`` shows its row and
        is not listed. ``columns`` names the fields of an observation to return.

        The call returns a :class:`Rows` with one observation for each entry. If ``path`` itself
        cannot be listed, the call fails. A mount beneath it that cannot answer ``tree`` is skipped and
        noted on the result. A mount beneath it that fails while others answer is reported as a
        warning. Both still show their row. The call is refused with ``budget_exhausted`` when it has
        passed through more kernels than ``hop_budget`` allows.

        ``after`` and ``limit`` :term:`page` the listing as they page :meth:`ls`, over every mount it reaches,
        and the key must lie strictly beneath ``path``.
        """
        refusal = self._gate_params(
            "tree", path=path, max_depth=max_depth, after=after, limit=limit, columns=columns, authority=authority
        )
        if refusal is not None:
            return refusal
        cursor = Cursor.opened("tree", after, limit)
        return await self._route_single(
            "tree", path, None, cursor=cursor, max_depth=max_depth, columns=columns, authority=authority
        )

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
    ) -> Rows[Observation]:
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
        Each file's row carries ``content_hash``, the SHA-256 recorded for the body the file now holds.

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
        ``conflict``.

        If ``parents`` is false, every parent directory must already exist. If ``parents`` is true, the
        missing parents are made, as ``mkdir -p`` makes them. ``if_absent`` and ``parents`` apply to
        every entry in the call.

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
        an ``owner_id`` that names no one: ``*``, ``anon``, ``system``, a ``group:`` name or a blank. Each
        mount then writes its own entries, so one mount can succeed where another fails. An exception
        that the ``entries`` iterable raises while it is read reaches the caller unchanged, and nothing
        has been written at that point.

        ``request_key`` makes the call safe to send again where the storage keeps answers, as the class says.
        """
        refusal = self._gate_params(
            "write",
            entries=entries,
            path=path,
            content=content,
            data=data,
            if_vid=if_vid,
            if_vids=if_vids,
            if_absent=if_absent,
            append=append,
            parents=parents,
            executable=executable,
            request_key=request_key,
            authority=authority,
        )
        if refusal is not None:
            return refusal
        if entries is not None:
            return await self._route_entry_batch(
                entries,
                if_vids=if_vids,
                if_absent=if_absent,
                parents=parents,
                request_key=request_key,
                authority=authority,
            )
        if path is None or (content is None and data is None):
            return self._error(
                ErrorKind.invalid, op="write", detail="write requires path and content or data, or entries"
            )
        resolved = resolve_path(path, mutation=True)
        if resolved.path is None:
            return self._invalid_path(resolved, path, "write")
        try:
            entry = await measured_entry(resolved.path, content, data, executable=executable)
        except ValidationError as exc:
            return self._error(ErrorKind.invalid, op="write", detail=validation_message(exc))
        required = single_or_batch(path, if_vid, None)
        return await self._route_entry_batch(
            [entry],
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
        observations: list[Observation] | None = None,
        replace_all: bool = False,
        *,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        """Replace text in one file, or in each file in ``observations``.

        Pass ``path`` or ``observations`` for the files, as :meth:`read` takes them. Pass ``edits``, or
        pass ``old`` and ``new``, and never both. ``edits`` is a list of :class:`EditOperation`. The
        edits are applied in order, and each one sees the text that the one before it left. They are
        all or nothing. If one edit finds no match, none is applied. Every storage must keep both
        promises. ``old`` and ``new`` are short for a list of one edit, and ``replace_all`` then
        replaces every match of ``old``.

        ``if_vid`` is the :class:`~vfs.vid.Vid` of the file as the caller read it; ``if_vids`` maps each
        path of ``observations`` that needs one to its vid. A file whose vid is not the one required is
        refused with ``conflict`` before any of its text is matched, and nothing is edited on the mount that holds it;
        the error carries the ``version`` and the ``vid`` of what is there now. An edit that landed and
        is sent again with the same vid meets the vid it moved, and is ``conflict`` too: read the file
        again first. ``ABSENT`` in place of a vid refuses a file that is there with ``conflict``. Each key of
        ``if_vids`` must be the path of a row in ``observations``, and no two keys may name one row. A mount
        whose storage issues no vid refuses a call that requires one there with ``unsupported``.

        The call returns a :class:`Rows`; each edited file's row carries the ``content_hash`` recorded
        for its new text. An ``edits`` that is not a list of :class:`EditOperation` is refused with ``invalid``.
        ``request_key`` makes the call safe to send again where the storage keeps answers, as the class says.
        """
        refusal = self._gate_params(
            "edit",
            path=path,
            old=old,
            new=new,
            edits=edits,
            observations=observations,
            replace_all=replace_all,
            if_vid=if_vid,
            if_vids=if_vids,
            request_key=request_key,
            authority=authority,
        )
        if refusal is not None:
            return refusal
        if edits is not None:
            ops = self._as_list(edits)
            if ops is None or not all(isinstance(e, EditOperation) for e in ops):
                return self._error(
                    ErrorKind.invalid, op="edit", detail="edit edits must be an iterable of EditOperation"
                )
            edits = ops
        else:
            assert old is not None and new is not None
            edits = [EditOperation(old=old, new=new, replace_all=replace_all)]
        required = single_or_batch(path, if_vid, if_vids)
        return await self._route_single(
            "edit", path, observations, edits=edits, required=required, request_key=request_key, authority=authority
        )

    async def delete(
        self,
        path: str | None = None,
        observations: list[Observation] | None = None,
        *,
        cascade: bool = True,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        """Delete the :term:`entry` at ``path``, or each row in ``observations``. A delete can be undone.

        A deleted row stays at the path it was deleted at, also when a directory above it is moved, and gives up its
        name. It reads as absent everywhere, a refusal at its path carries the ``vfs.trashed`` hint, and the
        ``/.vfs/trash`` view lists the newest deleted row at each path, at its trash path. :meth:`restore` brings it
        back; make a moved directory again to restore into it. A ``write`` at its path makes a new file, so a
        pipeline that replaces its files overwrites them: a delete and a rewrite keep every deleted copy until it is
        destroyed. If ``cascade`` is true, a directory is deleted with everything beneath it, and all of it comes back
        when the directory is restored. Only :meth:`destroy` removes for good, and it is a developer's verb.

        The call returns a :class:`Rows` whose rows each report ``deleted_at``. A path that is a mount
        point, or that holds one, is refused with ``busy``, and the :term:`mount` must be removed first. If
        ``cascade`` is false, a directory that is not empty is refused with ``not_empty``.

        ``if_vid``, or ``if_vids`` for the rows of ``observations``, is the :class:`~vfs.vid.Vid` of what the caller
        was shown. A row whose vid is not the one required is refused with ``conflict``, and nothing is deleted on
        the mount that holds it; the error carries the ``version`` and the ``vid`` of what is there now. A
        directory's vid changes when a child is made in it, removed from it or renamed in it, and not when something
        deeper changes. A caller that emptied a directory itself moved its vid by doing so, and deletes it without
        one. ``ABSENT`` in place of a vid refuses a row that is there with ``conflict``. Each key of ``if_vids``
        must be the path of a row in ``observations``, and no two keys may name one path. A mount whose storage
        issues no vid refuses a call that requires one there with ``unsupported``. The vids of the rows passed as
        ``observations`` are not read: only ``if_vid`` and ``if_vids`` require anything.

        ``request_key`` makes the call safe to send again where the storage keeps answers, as the class says.
        """
        refusal = self._gate_params(
            "delete",
            path=path,
            observations=observations,
            cascade=cascade,
            if_vid=if_vid,
            if_vids=if_vids,
            request_key=request_key,
            authority=authority,
        )
        if refusal is not None:
            return refusal
        required = single_or_batch(path, if_vid, if_vids)
        return await self._route_single(
            "delete",
            path,
            observations,
            cascade=cascade,
            required=required,
            request_key=request_key,
            authority=authority,
        )

    async def restore(
        self,
        path: str | None = None,
        observations: list[Observation] | None = None,
        *,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        """Bring back the newest deleted :term:`entry` at a path, at that path.

        ``path`` is the path the delete reported, or the trash path ``/.vfs/trash/<path>`` the trash view reports,
        gated as the path beneath it. Only a row that a delete named can be restored, and everything deleted with it
        comes back too; an older deleted row there comes back next. Where another caller's deleted row is the newest
        at a path, a caller still restores its own by the row's own path: the trash path names the newer row, and a
        restore of it is refused. A row handed back from the trash view names the newest deleted row at its trash
        path when the call runs, and ``if_vids`` holds the restore to the row that was listed.

        A row inside a deleted directory is refused with ``not_found``, naming the directory to restore. A path that
        holds a live row is refused with ``exists``: move or delete it, and restore again. A storage that keeps no
        trash refuses with ``unsupported``, and a path that is a mount point, or holds one, with ``busy``.

        ``if_vid``, or ``if_vids`` for the rows of ``observations``, is the vid the trash view reports for the
        deleted row, and guards the row the path reaches: another is ``conflict``, and nothing is restored on its
        mount. The vid a ``delete`` reports is from before the delete. Each key of ``if_vids`` is a row's path in
        the spelling the row was named by, and no two keys may name one path. A storage that issues no vid refuses a
        required one with ``unsupported``. The vids of the rows passed as ``observations`` are not read.

        ``request_key`` makes the call safe to send again where the storage keeps answers, as the class says.
        """
        refusal = self._gate_params(
            "restore",
            path=path,
            observations=observations,
            if_vid=if_vid,
            if_vids=if_vids,
            request_key=request_key,
            authority=authority,
        )
        if refusal is not None:
            return refusal
        required = single_or_batch(path, if_vid, if_vids)
        return await self._route_single(
            "restore", path, observations, required=required, request_key=request_key, authority=authority
        )

    async def destroy(
        self,
        path: str = "/.vfs/trash",
        *,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        """Remove deleted rows for good: :term:`destroy` them. A destroy cannot be undone.

        ``destroy`` is a developer's verb, meant to be left off the tools an agent is given, and it acts only on
        what is already deleted. At a trash view's head it runs retention: every row deleted longer ago than the
        mount's ``trash_days`` is destroyed, with everything deleted alongside it. At a trash path,
        ``/.vfs/trash/<path>``, it destroys the newest deleted row there and everything deleted with it, whatever its
        age, and a live row at ``<path>`` is untouched. Any other path is refused with ``invalid``: delete first.
        The default path is the root :term:`mount`'s trash, and ``/m/.vfs/trash`` is the trash of the mount at ``/m``.
        Nothing is destroyed until this is called, and calling it twice is safe.

        Only the system actor destroys a row that everyone does not hold ``read_write`` on; any other caller is
        refused with ``permission_denied`` there, whatever it owns or is granted, and a caller who may not see the
        row is answered as at a path that holds nothing. At a trash view's head any other caller is refused
        wherever a posture of the mount is below ``read_write``, so schedule the retention pass as the system actor.

        A destroy of the root's trash also removes the kernel's own expired records: jobs past ``job_lifetime``, and
        sessions past ``session_lifetime`` where one is set, once the retention has succeeded, in chunks of their
        own. A root that masks ``destroy``, a trash path beneath the head and a refused caller remove none of them.

        The call returns a :class:`Rows` whose rows have status ``destroyed`` at their trash paths. A path that is
        a mount point, or holds one, is refused with ``busy``. When the kernel's records could not be removed, the
        result carries one error of severity ``warning`` and the trash's own outcome is kept.
        """
        if (refusal := self._gate_params("destroy", path=path, authority=authority)) is not None:
            return refusal
        result = await self._route_single("destroy", path, None, authority=authority)
        if result.success and self._is_the_roots_trash(path):
            try:
                await self._kernel_store.destroy_expired()
            except KernelStoreUnavailable as failure:
                why = failure.error.message
                detail = f"the retention pass ran, and the kernel's expired records were not removed: {why}"
                warning = classified(ErrorKind.unavailable, severity=Severity.warning, detail=detail)
                result = result.model_copy(update={"errors": [*result.errors, warning]})
        return result

    async def mkdir(
        self,
        path: str,
        *,
        parents: bool = False,
        exist_ok: bool = False,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        """Make a directory at ``path``.

        If ``parents`` is false, every directory above ``path`` must already exist. If ``parents`` is true, the
        missing ones are made. If ``exist_ok`` is true, a directory that is already there is accepted.

        The call returns a :class:`Rows`. A path that already holds something is refused with ``exists``.
        ``exist_ok`` forgives only a directory, so a file there is still refused. A path that holds only deleted
        rows holds nothing, and the directory is made there. Beneath such a path the call is ``not_found`` there,
        with the ``vfs.trashed`` hint, unless ``parents`` makes the missing directory.

        ``request_key`` makes the call safe to send again where the storage keeps answers, as the class says.
        """
        refusal = self._gate_params(
            "mkdir", path=path, parents=parents, exist_ok=exist_ok, request_key=request_key, authority=authority
        )
        if refusal is not None:
            return refusal
        return await self._route_single(
            "mkdir", path, None, parents=parents, exist_ok=exist_ok, request_key=request_key, authority=authority
        )

    async def mkedge(
        self,
        edges: Sequence[Edge] | None = None,
        *,
        source: str | None = None,
        target: str | None = None,
        edge_type: str | None = None,
        provenance: Literal["user", "agent", "system"] = "system",
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        """Make typed edges between entries, or refresh the ones that exist.

        Pass ``edges``, or pass ``source``, ``target`` and ``edge_type``, and never both. ``edges`` is a
        sequence of :class:`Edge`, which can also carry a ``weight`` and a ``distance``. The three
        names are short for one edge. ``provenance`` says what kind of author made the edges, and it
        is stamped on every edge in the call. The value ``extracted`` is kept for ``rebuild``.

        The call returns a :class:`Rows`. An edge that already exists is refreshed and reported as
        ``updated``. The two ends of an edge must lie in one :term:`mount`, or the edge is refused with
        ``cross_mount``. The same edge given twice in one call is refused with ``invalid``. The gate
        must allow a write at the path of each end.

        ``request_key`` makes the call safe to send again where the storage keeps answers, as the class says.
        """
        refusal = self._gate_params(
            "mkedge",
            edges=edges,
            source=source,
            target=target,
            edge_type=edge_type,
            provenance=provenance,
            request_key=request_key,
            authority=authority,
        )
        if refusal is not None:
            return refusal
        return await self._route_edge_batch(
            "mkedge",
            edges,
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
    ) -> Rows[Observation]:
        """Remove typed edges, each named exactly as it was made.

        The arguments are those of :meth:`mkedge`, without ``provenance``. The reserved edge type
        ``fs`` cannot be named here, so the edges that mirror the directory tree cannot be removed.

        The call returns a :class:`Rows`. An edge that is not there is a ``not_found`` warning on its
        own row and never fails the call, because the end state is the same. The two ends must lie in
        one :term:`mount`, or the edge is refused with ``cross_mount``. The gate must allow a write at
        the path of each end.

        ``request_key`` makes the call safe to send again where the storage keeps answers, as the class says.
        """
        refusal = self._gate_params(
            "rmedge",
            edges=edges,
            source=source,
            target=target,
            edge_type=edge_type,
            request_key=request_key,
            authority=authority,
        )
        if refusal is not None:
            return refusal
        return await self._route_edge_batch(
            "rmedge",
            edges,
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
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        """Move one :term:`entry`, or each pair in ``moves``, to a new path.

        Pass ``src`` and ``dest``, or pass ``moves``, and never both. ``moves`` is a sequence of pairs, each a
        :class:`TwoPathOperation` or a tuple of two strings. A directory moves with everything beneath it.

        The call returns a :class:`Rows`. Both paths of a pair must lie in one :term:`mount`, or the pair is
        refused with ``cross_mount``. A move is never turned into a copy and a delete. A path that is a mount point,
        or that holds one, is refused with ``busy``. Every pair is checked before any storage is called, so one bad
        pair refuses the whole call. After that each mount moves its own pairs, so one mount can succeed where
        another fails. A moved file's row carries its recorded ``content_hash``, never checked: a damaged body keeps it.
        It keeps its executable bit too.

        ``if_vid`` is the vid of the row at ``src``, and ``if_vids`` maps each source of ``moves`` that needs one to
        its vid. A source whose vid is not the one required is refused with ``conflict``, and the mount moves none
        of its pairs. The destination takes no vid: a move never replaces what is there, and a destination that
        holds only deleted rows holds nothing. The deleted rows beneath a moved directory stay at their own paths.
        Each key of ``if_vids`` must be the path of a source in ``moves``, and no two keys may name one path. A
        mount whose storage issues no vid refuses a call that requires one there with ``unsupported``.

        ``request_key`` makes the call safe to send again where the storage keeps answers, as the class says.
        """
        refusal = self._gate_params(
            "move",
            src=src,
            dest=dest,
            moves=moves,
            if_vid=if_vid,
            if_vids=if_vids,
            request_key=request_key,
            authority=authority,
        )
        if refusal is not None:
            return refusal
        required = single_or_batch(src, if_vid, if_vids)
        return await self._route_pairs(
            "move", src, dest, moves, required=required, request_key=request_key, authority=authority
        )

    async def copy(
        self,
        src: str | None = None,
        dest: str | None = None,
        copies: Sequence[TwoPathOperation | tuple[str, str]] | None = None,
        *,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        """Copy one :term:`entry`, or each pair in ``copies``, to a new path.

        The arguments are those of :meth:`move`, with ``copies`` in place of ``moves``. The source is
        only read, so the gate must allow a write at ``dest`` alone.

        The call returns a :class:`Rows`, and it is refused as :meth:`move` is. Only a ``dest`` that is a mount
        point, or that holds one, is ``busy``. A copied file's row carries its source's recorded hash and its
        executable bit.

        ``request_key`` makes the call safe to send again where the storage keeps answers, as the class says.
        """
        refusal = self._gate_params(
            "copy", src=src, dest=dest, copies=copies, request_key=request_key, authority=authority
        )
        if refusal is not None:
            return refusal
        return await self._route_pairs("copy", src, dest, copies, request_key=request_key, authority=authority)

    async def chmod(
        self,
        path: str | None = None,
        observations: list[Observation] | None = None,
        *,
        executable: bool,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        """Set or clear the executable bit of the file at ``path``, or of each file in ``observations``.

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
        refusal = self._gate_params(
            "chmod", path=path, observations=observations, executable=executable, authority=authority
        )
        if refusal is not None:
            return refusal
        return await self._route_single("chmod", path, observations, executable=executable, authority=authority)

    # -------------------------------------------------------------------
    # public methods — find
    # -------------------------------------------------------------------

    async def glob(
        self,
        pattern: str,
        *,
        paths: tuple[str, ...] = (),
        observations: list[Observation] | None = None,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        case_mode: CaseMode = "sensitive",
        kind: ObjectKind | None = None,
        max_count: int | None = None,
        after: str | None = None,
        limit: int | None = None,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        """Find entries whose path matches ``pattern``. A call with no ``paths`` reaches every :term:`mount`.

        In a pattern, ``*`` matches inside one segment of a path, ``**`` matches across segments, and
        ``{a,b}`` matches either choice. A pattern with choices is first expanded into its
        :term:`arms <arm>`. A pattern with a ``/`` in it is matched from each root in ``paths``, or from
        ``/`` when there is none. A pattern with no ``/`` matches the name of an :term:`entry` at any
        depth.

        An entry is kept when ``pattern`` matches it. It is dropped when a pattern in ``globs_not``
        matches it, when ``ext`` or ``ext_not`` rules its extension out, or when it is not of ``kind``.
        ``case_mode`` says how letter case is treated, as in :meth:`grep`: a folded call matches
        ``pattern`` and ``globs_not`` under grep's fold, while ``paths``, ``/.vfs`` and the trash view's
        head are still read exactly. ``paths`` are the roots to search beneath. Each root is checked
        while the search runs. The root's own row is returned when the pattern matches it and nothing
        drops it. A :term:`mount` point that matches is returned as the root of its storage, as in
        :meth:`ls`.

        If ``observations`` is given, the call filters those rows and searches nothing. The rows that
        pass come back exactly as they were given, in the order given, however old they are. A storage
        is asked only when ``kind`` is wanted for a row that does not carry it. Those rows are looked
        up in one batch, and a row that cannot be looked up is an error beside the rows that can. To
        get fresh rows, pass the result to ``stat``. To search beneath the rows, pass their paths as
        ``paths``.

        ``max_count`` must be at least 1. It limits the answer of each mount and the merged result, so
        the call returns at most ``max_count`` rows. The rows are in merge order. The roots and the
        mount points that match come first, then the mounts that ``paths`` names, and then the other
        mounts in table order.

        ``after`` and ``limit`` page the matches in path order across every mount, as they page :meth:`ls`, and take any
        path as the key. A result that holds live rows and trash entries is ordered by each row's own path, each trash
        entry right after the live row at its path, and its pages repeat and lose nothing. A :term:`page` takes no
        ``max_count`` and no ``observations``. A page cut short by the time budget carries the ``truncated`` warning,
        and its key resumes after the last row it judged; a page that judged no row ends the listing there, with the
        warning.

        The call returns a :class:`Rows`. The set of matches is the same wherever the mounts are placed. The order is
        not, so the first ``max_count`` rows can differ from one layout to another. A root that is not there is an error
        for that root, beside the rows of the roots that are. Each stage that matches rows runs within a time budget. A
        stage that reaches it returns what it finished, with one ``truncated`` warning that says what would shrink the
        search. A pattern that cannot be parsed is refused with ``invalid``.
        """
        refusal = self._gate_params(
            "glob",
            pattern=pattern,
            paths=paths,
            observations=observations,
            ext=ext,
            ext_not=ext_not,
            globs_not=globs_not,
            case_mode=case_mode,
            kind=kind,
            max_count=max_count,
            after=after,
            limit=limit,
            columns=columns,
            authority=authority,
        )
        if refusal is not None:
            return refusal
        fold = folds(case_mode, pattern)
        cursor = Cursor.opened("glob", after, limit)
        if cursor is not None and (problem := cursor.refusal()) is not None:
            return self._error(ErrorKind.invalid, op="glob", detail=problem)
        try:
            arms = expand_channel("pattern", (pattern,))
            globs_not = expand_channel("globs_not", globs_not)
        except PatternError as exc:
            return self._error(ErrorKind.invalid, op="glob", detail=str(exc))
        if observations is not None:
            if not self._mounts:
                return self._closed_error("glob")
            deadline = Deadline.after(WALL_TIME_BUDGET)
            rows, invalid = self._observation_rows("glob", observations)
            if invalid is not None:
                return invalid
            filtered = await glob_rows_in_hand(
                self,
                rows,
                arms=arms,
                ext=ext,
                ext_not=ext_not,
                globs_not=globs_not,
                kind=kind,
                deadline=deadline,
                authority=authority,
                fold=fold,
            )
            return self._cap_rows(filtered, "glob", max_count)
        return await self._route_fanout(
            "glob",
            paths=paths,
            row_cap=max_count,
            cursor=cursor,
            filters=PathFilters(admissions=arms, exclusions=globs_not, ext=ext, ext_not=ext_not, fold=fold),
            kind=kind,
            max_count=max_count,
            columns=columns,
            authority=authority,
        )

    async def grep(
        self,
        pattern: str,
        *,
        paths: tuple[str, ...] = (),
        observations: list[Observation] | None = None,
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
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        """Search the content of files for ``pattern``. A call with no ``paths`` reaches every :term:`mount`.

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

        If ``observations`` is given, the call filters those rows and uses no index, so ``allow_scan``
        does nothing. The content of a row that lacks it is fetched from the mount that holds the row,
        and a failure to fetch is an error on the result. A row whose kind holds no content never
        matches.

        The call returns a :class:`Rows`. A root that is not there is an error for that root, beside
        the rows of the roots that are. Each stage runs within a time budget. A stage that reaches it
        returns the matches found so far, with one ``truncated`` warning. A pattern in ``globs`` or
        ``globs_not`` that cannot be parsed is refused with ``invalid``.
        """
        refusal = self._gate_params(
            "grep",
            pattern=pattern,
            paths=paths,
            observations=observations,
            ext=ext,
            ext_not=ext_not,
            globs=globs,
            globs_not=globs_not,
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
            authority=authority,
        )
        if refusal is not None:
            return refusal
        try:
            globs = expand_channel("globs", globs)
            globs_not = expand_channel("globs_not", globs_not)
        except PatternError as exc:
            return self._error(ErrorKind.invalid, op="grep", detail=str(exc))
        if observations is not None:
            if not self._mounts:
                return self._closed_error("grep")
            rows, invalid = self._observation_rows("grep", observations)
            if invalid is not None:
                return invalid
            return await grep_rows_in_hand(
                self,
                rows,
                pattern=pattern,
                ext=ext,
                ext_not=ext_not,
                globs=globs,
                globs_not=globs_not,
                case_mode=case_mode,
                fixed_strings=fixed_strings,
                word_regexp=word_regexp,
                invert_match=invert_match,
                before_context=before_context,
                after_context=after_context,
                output_mode=output_mode,
                max_count=max_count,
                columns=columns,
                authority=authority,
            )
        return await self._route_fanout(
            "grep",
            paths=paths,
            filters=PathFilters(admissions=globs, exclusions=globs_not, ext=ext, ext_not=ext_not),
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
            authority=authority,
        )

    async def search(
        self,
        query: str,
        *,
        limit: int = 10,
        paths: tuple[str, ...] = (),
        observations: list[Observation] | None = None,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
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

        If ``observations`` is given, the search is limited to those rows. The four file filters are applied first, to
        the path that each row carries, as :meth:`grep` applies them to rows. Only the rows that pass are sent on, each
        to the mount that holds it, and a mount that holds none of them is not asked. The call then answers as it would
        if only those rows had been given. A row that a filter drops is never ranked, never checked and never reported.
        A row that passes is ranked only if its storage can rank it. An ordinary directory or a path that is not there
        is left out without an error, and so is the row of a mount point, of the root or of the trash view's head.
        A row that passes in a mount that cannot search refuses the call with ``unsupported``.

        The call returns a :class:`Rows`. After a merge, its ``legs`` extra says how the merge was
        made. A root that is not there is an error for that root, beside the rows of the roots that are.
        A pattern in ``globs`` or ``globs_not`` that cannot be parsed is refused with ``invalid``. The
        filtering of ``observations`` runs within a time budget. If it reaches the budget, the rows it has
        not judged are left out, with one ``truncated`` warning.
        """
        refusal = self._gate_params(
            "search",
            query=query,
            limit=limit,
            paths=paths,
            observations=observations,
            ext=ext,
            ext_not=ext_not,
            globs=globs,
            globs_not=globs_not,
            columns=columns,
            authority=authority,
        )
        if refusal is not None:
            return refusal
        if observations is not None:
            try:
                globs = expand_channel("globs", globs)
                globs_not = expand_channel("globs_not", globs_not)
            except PatternError as exc:
                return self._error(ErrorKind.invalid, op="search", detail=str(exc))
            if not self._mounts:
                return self._closed_error("search")
            rows, invalid = self._observation_rows("search", observations)
            if invalid is not None:
                return invalid
            kept, records = await admit_rows_in_hand(rows, globs=globs, globs_not=globs_not, ext=ext, ext_not=ext_not)
            answer = await self._route_fanout(
                "search",
                observations=kept,
                ranked=_Ranked(query, limit, fanout_depth(limit)),
                query=query,
                limit=limit,
                columns=columns,
                authority=authority,
            )
            return self._with_skips(answer, records)
        return await self._route_fanout(
            "search",
            paths=paths,
            ranked=_Ranked(query, limit, fanout_depth(limit)),
            filters=PathFilters(globs, globs_not, ext, ext_not),
            query=query,
            limit=limit,
            columns=columns,
            authority=authority,
        )

    async def traverse(
        self,
        method: str,
        path: str | None = None,
        observations: list[Observation] | None = None,
        *,
        depth: int | None = TRAVERSE_DEPTH_DEFAULT,
        edge_types: tuple[str, ...] = (),
        edge_types_not: tuple[str, ...] = (),
        minimal: bool = False,
        limit: int | None = TRAVERSE_LIMIT_DEFAULT,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        """Walk the edges from one or more starting entries.

        ``method`` is ``inbound``, ``outbound`` or ``neighborhood`` to walk, or ``meet`` to find what
        connects the starts. Pass ``path`` for one start, or ``observations`` for several. Each
        :term:`mount` walks its own edges, so a walk never follows an edge out of its storage.

        ``depth`` is the number of hops from the nearest start, and ``None`` walks until nothing new is
        reached. ``edge_types`` names the types to follow. If it is empty, every type that an author
        made is followed, and the ``fs`` type is followed only when it is named. ``edge_types_not``
        names types to leave out. ``limit`` is the most node rows from each storage, nearest first. If
        ``minimal`` is true, a ``meet`` keeps only the nodes that hold the starts together.

        The call returns a :class:`Rows` with the nodes, each with its ``depth``, and every chosen
        edge among them. The result names one operation, ``traverse``, whatever the method. A walk
        that ``limit`` cut short carries a ``truncated`` warning. A ``method`` that is not one of the
        four is refused with ``invalid`` before any storage is called.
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
        refusal = self._gate_params("traverse", path=path, observations=observations, authority=authority, **kwargs)
        if refusal is not None:
            return refusal
        return await self._route_single("traverse", path, observations, authority=authority, **kwargs)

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
        A budget spent while the line runs, a program's verb calls counted, ends it with status 137; one spent
        before it starts (``fuel``, ``tokens``, ``depth``, ``source_bytes``, ``memory_bytes``) fails it with status 2.
        A line never runs as the system actor. :mod:`vfs.shell` holds the whole contract.
        """
        who = caller_for(authority, self._default_authority, op="cli")
        return await run_cli(self, line, who, self._shell_budgets, limits=limits, cwd=cwd, stdin=stdin)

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
        object are not sent together. ``stdin`` is the input: ``None`` leaves it unconnected and
        ``b""`` connects it empty. ``cwd`` is the directory the thing runs in, a path of the whole
        file system; it never joins ``path``, and whether it exists is the storage's to know. ``env``
        is the thing's environment, names to values, and ``None`` hands none. A word, a name or a
        value that holds a NUL character, a name that is empty or holds ``=``, and a ``cwd`` the path
        check refuses are each ``invalid`` before any storage is called.

        A storage that declares ``exec`` runs the thing, and it judges the caller's rights at the path
        itself, so the permission maps are not asked. Nothing else runs anything in this release:
        where no storage serves the path, the answer is ``unsupported``, exit status 126. A call is
        sent to the storage once, and a call sent twice runs twice: the verb takes no request key.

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
        """
        # The words and the environment are read once, so the storage is handed exactly what the gate judged.
        words = tuple(args) if isinstance(args, (tuple, list)) else args
        environment = dict(env) if isinstance(env, Mapping) else env
        asked: dict[str, Any] = {"args": words, "arguments": arguments, "stdin": stdin, "cwd": cwd, "env": environment}
        if (refusal := self._gate_params("exec", path=path, authority=authority, **asked)) is not None:
            return run_of(refusal)
        directory = resolve_path(cwd, verb="exec")
        if directory.path is None:
            return run_of(self._error(ErrorKind.invalid, op="exec", detail=f"exec cwd: {directory.error}"))
        asked["cwd"] = directory.path
        return run_of(await self._route_single("exec", path, None, authority=authority, **asked))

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
    ) -> Rows[Observation]:
        """Give ``principal`` the level ``level`` at ``path`` and everything below it.

        ``principal`` is the ``sub`` of a user, or a group id of the form ``group:<name>``. ``level`` is
        one rung of the ladder. ``list`` shows names and kinds. ``read`` reads. ``add`` creates, and
        changes the caller's own rows. ``contribute`` also overwrites and edits the rows of others.
        ``read_write`` also deletes, moves, restores and grants. A grant only adds access, and no grant
        takes access away. A grant replaces the earlier grant of the same principal at the same path.

        The call returns a :class:`Rows` that carries the grant as ``grants=``. The caller must hold
        ``read_write`` at ``path`` and everywhere beneath it, for every subject it acts for, so nobody
        grants more than it holds.

        ``request_key`` makes the call safe to send again where the storage keeps answers, as the class says.
        """
        refusal = self._gate_params(
            "grant", path=path, principal=principal, level=level, request_key=request_key, authority=authority
        )
        if refusal is not None:
            return refusal
        return await self._route_grant(
            "grant", path, principal=principal, level=level, request_key=request_key, authority=authority
        )

    async def revoke(
        self, path: str, principal: str, *, request_key: str | None = None, authority: Authority | None = None
    ) -> Rows[Observation]:
        """Remove the grant of ``principal`` at exactly ``path``.

        A grant on a path above is not touched, so revoke a grant at the path where it was given.

        The call returns a :class:`Rows`. The caller must hold ``read_write`` at ``path`` and
        everywhere beneath it, as for :meth:`grant`, because the grant reaches that far. A grant that
        is not there is a warning and not a failure.

        ``request_key`` makes the call safe to send again where the storage keeps answers, as the class says.
        """
        refusal = self._gate_params(
            "revoke", path=path, principal=principal, request_key=request_key, authority=authority
        )
        if refusal is not None:
            return refusal
        return await self._route_grant(
            "revoke", path, principal=principal, request_key=request_key, authority=authority
        )

    async def grants(self, path: str, *, authority: Authority | None = None) -> Rows[Observation]:
        """Return the grants that decide access at ``path``, which are the ones on it and on the paths above.

        The call returns a :class:`Rows` that carries the rows as ``grants=``. A caller that holds
        ``read_write`` at ``path`` sees every row. Any other caller sees its own rows, the rows of its
        groups, and the rows for everyone. A path the caller cannot see is refused with ``not_found``.
        """
        if (refusal := self._gate_params("grants", path=path, authority=authority)) is not None:
            return refusal
        return await self._route_grant("grants", path, authority=authority)

    async def set_posture(
        self, path: str, posture: Posture, *, authority: Authority | None = None
    ) -> Rows[Observation]:
        """Set the level that everyone holds at ``path`` and below.

        ``posture`` is one rung of the ladder. ``none`` gives everyone nothing, ``list`` the names,
        ``read`` the contents, ``add`` the right to create, ``contribute`` the right to edit the rows
        of others, and ``read_write`` everything. A fresh :term:`mount` starts at ``read_write``, unless
        :meth:`add_mount` set another. Grants still add access on top. The deepest posture that covers a
        path decides what everyone holds there. Only a developer calls this verb, because it changes the
        policy of a whole mount.

        The call returns a :class:`Rows`. The caller must hold ``read_write`` at ``path``.
        """
        refusal = self._gate_params("set_posture", path=path, posture=posture, authority=authority)
        if refusal is not None:
            return refusal
        return await self._route_grant("set_posture", path, posture=posture, authority=authority)

    async def add_member(
        self,
        group: str,
        member: str,
        *,
        path: str = "/",
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        """Make ``member`` a direct member of ``group``, on the :term:`mount` that holds ``path``.

        ``member`` may itself be a group id, so groups nest, down to a fixed depth. Membership belongs
        to a whole mount, so ``path`` only picks the mount.

        The call returns a :class:`Rows`. Only the system actor may call it. A membership that would
        make a group a member of itself is refused.
        """
        refusal = self._gate_params("add_member", group=group, member=member, path=path, authority=authority)
        if refusal is not None:
            return refusal
        return await self._route_grant("add_member", path, group=group, member=member, authority=authority)

    async def remove_member(
        self,
        group: str,
        member: str,
        *,
        path: str = "/",
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        """Remove the direct membership of ``member`` in ``group``, on the :term:`mount` that holds ``path``.

        The call returns a :class:`Rows`. Only the system actor may call it. A membership that is
        not there is a warning and not a failure.
        """
        refusal = self._gate_params("remove_member", group=group, member=member, path=path, authority=authority)
        if refusal is not None:
            return refusal
        return await self._route_grant("remove_member", path, group=group, member=member, authority=authority)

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

    async def _route_single(
        self,
        op: Op,
        path: str | None,
        observations: list[Observation] | None,
        *,
        cursor: Cursor | None = None,
        required: Mapping[str, VidOrAbsent] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
        **kwargs: Any,
    ) -> Rows[Observation]:
        """Send a verb that names one path, or a batch of observations, to the storage that holds it.

        Exactly one of ``path`` and ``observations`` arrives, because the verb's check of its arguments
        has already refused anything else. With ``observations``, the rows are grouped by
        :term:`mount` and the mounts are asked at the same time. With ``path``, one mount is found and
        the gate is asked. The storage is then called once, unless a listing reaches the mounts beneath
        the path, as :meth:`_dispatch_read` says. A delete, a restore or a destroy is refused with
        ``busy`` first when the path is a mount point or holds one. A ``cursor`` pages the listing, and
        a key that cannot resume it is refused with ``invalid`` before any storage is called. ``required``
        holds the vids the call requires, by path; each storage is handed the keys of its own rows.
        A ``request_key`` goes to the storage once its mount is found to keep answers.
        """
        if not self._mounts:
            return self._closed_error(op)
        if observations is not None:
            return await self._dispatch_grouped_observations(
                op, observations, required=required, request_key=request_key, authority=authority, **kwargs
            )

        assert path is not None
        resolved = resolve_path(path, mutation=op in MUTATING_OPS, verb=op)
        if resolved.path is None:
            return self._invalid_path(resolved, path, op)
        full = resolved.path
        terminal = self._resolve_terminal(full)
        gated = _gated(op, terminal.rel).with_mount(terminal.mount.path)
        if op in _BUSY_GUARDED_OPS and (busy := self._busy_guard(op, gated, subtree=True)) is not None:
            return busy
        subtree = reaches_beneath(op, terminal.rel, kwargs)
        if (err := self._gate_entry(terminal.mount, op, write_rels=(terminal.rel,), subtree=subtree)) is not None:
            return err
        if required:
            site = {full: Site(terminal.mount.path, terminal.rel)}
            keyed = routed_vids(required, site, {terminal.mount.path: terminal.mount}, noun="the path", verb=op)
            if isinstance(keyed, ResultError):
                return refused(op, keyed)
            kwargs["if_vids"] = keyed[terminal.mount.path]
        if request_key is not None:
            if (unkept := replay_refusal((terminal.mount,))) is not None:
                return refused(op, unkept)
            kwargs["request_key"] = request_key
        if cursor is None:
            return await self._dispatch_read(terminal.mount, op, path=terminal.rel, authority=authority, **kwargs)
        if (problem := cursor.refusal(terminal.mount.path, terminal.rel)) is not None:
            return self._error(ErrorKind.invalid, op=op, detail=problem)
        answer = await self._dispatch_read(
            terminal.mount,
            op,
            None,
            cursor.asking(self._call_storage),
            path=terminal.rel,
            authority=authority,
            **kwargs,
        )
        return cursor.page(answer)

    async def _dispatch_grouped_observations(
        self,
        op: Op,
        observations: list[Observation],
        *,
        ranked: _Ranked | None = None,
        required: Mapping[str, VidOrAbsent] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
        **kwargs: object,
    ) -> Rows[Observation]:
        """Send a batch of observations to the mounts that hold them, and merge the answers.

        Each row is checked once. Its path finds the :term:`mount`, and the row is then rewritten as
        that mount's storage sees it. Every row passes the path check, the ``busy`` check and the gate
        before any storage is called, so a batch that the gate refuses is refused whole. A directory
        row is treated for a mutation exactly as the same call with ``path`` would treat it. A read
        answers row by row where the storage does so. With ``ranked``, each mount is asked for
        ``ranked.depth`` rows when more than one mount answers, and the merged answer is ranked again.
        Each key of ``required`` must be the path of a row of the batch, and goes to that row's mount.
        """
        rows, invalid = self._observation_rows(op, observations)
        if invalid is not None:
            return invalid
        groups: dict[Path, tuple[Mount, list[Observation]]] = {}
        sites: dict[Path, Site] = {}
        for obs in rows:
            resolved = resolve_path(obs.path, mutation=op in MUTATING_OPS, verb=op)
            if resolved.path is None:
                return self._invalid_path(resolved, obs.path, op)
            mount = self._resolve_terminal(resolved.path).mount
            if op in _BUSY_GUARDED_OPS:
                gated = _gated(op, resolved.path.without_mount(mount.path)).with_mount(mount.path)
                if (busy := self._busy_guard(op, gated, subtree=True)) is not None:
                    return busy
            _b, obs_list = groups.setdefault(mount.path, (mount, []))
            obs_list.append(local := obs.without_mount(mount.path))
            sites[resolved.path] = Site(mount.path, local.path)
        if not groups and not required:
            return Rows[Observation](ops=(op,))

        # All gates run before any dispatch, so a batch touching a bad
        # entry is rejected whole per the facts visible in this table.
        for mount, group in groups.values():
            subtree = any(reaches_beneath(op, o.path, kwargs) for o in group)
            err = self._gate_entry(mount, op, write_rels=[o.path for o in group], subtree=subtree)
            if err is not None:
                return err

        mounts = {mount.path: mount for mount, _ in groups.values()}
        keyed = routed_vids(required or {}, sites, mounts, noun="a row in observations", verb=op)
        if isinstance(keyed, ResultError):
            return refused(op, keyed)
        if request_key is not None and (unkept := replay_refusal(mounts.values())) is not None:
            return refused(op, unkept)
        if ranked is not None and len(groups) > 1:
            kwargs = {**kwargs, "limit": ranked.depth}
        results = await gather_settled(
            self._dispatch_read(
                mount,
                op,
                self._listing,
                observations=group,
                authority=authority,
                **({"if_vids": keyed[mount.path]} if mount.path in keyed else {}),
                **({"request_key": request_key} if request_key is not None else {}),
                **kwargs,
            )
            for mount, group in groups.values()
        )
        merged = Rows[Observation].merge(results, op=op)
        if ranked is None:
            return merged
        answers = list(zip((mount.path for mount, _group in groups.values()), results, strict=True))
        return await self._rank_fanout(ranked, answers, merged)

    def _observation_rows(self, op: Op, observations: object) -> tuple[list[Observation], Rows[Observation] | None]:
        """Return ``observations`` as a list with no refusal, or no rows and an ``invalid`` refusal."""
        rows = self._as_list(observations)
        if rows is None:
            detail = f"observations must be an iterable of Observation, got {type(observations).__name__}"
            return [], self._error(ErrorKind.invalid, op=op, detail=detail)
        for obs in rows:
            if not isinstance(obs, Observation):
                detail = f"observations must be Observation instances, got {type(obs).__name__}"
                return [], self._error(ErrorKind.invalid, op=op, detail=detail)
        return rows, None

    async def _route_grant(
        self, op: Op, path: str, *, request_key: str | None = None, authority: Authority | None, **kwargs: Any
    ) -> Rows[Observation]:
        """Send a grant verb to the :term:`mount` that holds ``path``, and restore the paths in its answer.

        A grant verb names a prefix and not a row, so the path rules for a mutation do not apply, and
        the root takes a posture like any other path. A grant verb that writes passes the mount's
        permission maps. The membership verbs use ``path`` only to pick the mount.
        """
        if not self._mounts:
            return self._closed_error(op)
        resolved = resolve_path(path)
        if resolved.path is None:
            return self._invalid_path(resolved, path, op)
        terminal = self._resolve_terminal(resolved.path)
        if (err := self._gate_entry(terminal.mount, op, write_rels=(terminal.rel,))) is not None:
            return err
        if request_key is not None:
            if (unkept := replay_refusal((terminal.mount,))) is not None:
                return refused(op, unkept)
            kwargs["request_key"] = request_key
        if op not in _MEMBERSHIP_OPS:
            kwargs["path"] = terminal.rel
        result = await self._dispatch_entry(terminal.mount, op, authority=authority, **kwargs)
        return rebase_grant_rows(result, terminal.mount.path)

    async def _route_fanout(
        self,
        op: Op,
        *,
        paths: tuple[str, ...] = (),
        observations: list[Observation] | None = None,
        row_cap: int | None = None,
        ranked: _Ranked | None = None,
        filters: PathFilters | None = None,
        cursor: Cursor | None = None,
        authority: Authority | None = None,
        **kwargs: object,
    ) -> Rows[Observation]:
        """Send a search to every mount, to the mounts under some paths, or over a batch of rows.

        ``kwargs`` reach the storage unchanged, with one exception. For ``search``, which sets
        ``ranked``, ``limit`` is replaced by the depth to ask of each mount when more than one mount
        may answer, and the rows are merged by :meth:`_rank_fanout` in place of the row cap.
        ``filters`` is the one typed argument of ``glob`` and ``grep``. The builders of their calls,
        :meth:`_glob_dispatches` and :meth:`_grep_dispatches`, rewrite its two glob channels for each
        root and pass its ``ext`` channels on as they are.

        With ``observations``, the batch is sent as :meth:`_dispatch_grouped_observations` sends it.
        With ``paths``, the roots are grouped by :term:`mount`. A mount that a root names and that
        cannot answer is refused with ``unsupported``, as a call with one path would be. A root with
        mounts beneath it names a region and not one mount. It becomes the mount that holds it,
        searched beneath the root, and every mount beneath it, searched whole. With neither, every
        mount is asked, in table order. A mount that is asked whole and cannot answer is skipped, and
        a record of severity ``info`` says so. One mount that cannot search must not fail the search
        of a region, and the gap still goes on record.

        The answers of mounts asked whole are merged by ``merge_branches``. A mount that fails among
        mounts that answer becomes a warning, and the call fails only if all of them fail. The answers
        of mounts that the caller named are merged plainly, so a named mount that fails always fails
        the call, whatever the others returned. That holds even when a region also covers a named
        mount. The mount is then asked once, whole, and its answer is still merged plainly.
        ``row_cap`` applies the caller's limit again after the merge, in merge order, so the limit is
        not multiplied by the number of mounts. A ``cursor`` asks each mount for its page and cuts the
        merged rows to one page of the whole listing.

        The verb's check of its arguments has already refused ``paths`` together with
        ``observations``, and a ``row_cap`` that is neither ``None`` nor at least 1. The call takes
        one copy of the mount table when it starts, and the plan, the probes, the calls on the
        storages and the merge all read it, so a mount changed meanwhile changes only later calls.
        """
        if not self._mounts:
            return self._closed_error(op)
        if observations is not None:
            merged = await self._dispatch_grouped_observations(
                op, observations, ranked=ranked, required=None, request_key=None, authority=authority, **kwargs
            )
            return merged if ranked is not None else self._cap_rows(merged, op, row_cap)

        grant = self._enter_hop(op=op)
        if grant.refusal is not None:
            return grant.refusal
        try:
            listing = self._listing
            plan = self._classify_fanout_scopes(op, paths, listing)
            if plan.refusal is not None:
                return plan.refusal
            if ranked is not None and len({*plan.scoped, *plan.unscoped}) > 1:
                kwargs = {**kwargs, "limit": ranked.depth}

            if filters is not None:
                if op == "glob":
                    ask = self._call_storage if cursor is None else cursor.asking(self._call_storage)
                    built = await self._glob_dispatches(
                        plan, listing, paths, filters, ask=ask, authority=authority, **kwargs
                    )
                else:
                    built = await self._grep_dispatches(
                        plan, listing, paths, filters, op, authority=authority, **kwargs
                    )
                if built is None:
                    return self._closed_error(op)
                named_coros, branches, skips, settle = built
            else:
                settle, entry = None, partial(listing.called, self._call_storage)
                # Unscoped subsumes a narrower scope into the same entry.
                named_coros = [
                    entry(mount, op, paths=tuple(dict.fromkeys(rels)), authority=authority, **kwargs)
                    for key, (mount, rels) in plan.scoped.items()
                    if key not in plan.unscoped
                ]
                branches = [
                    (mount.path, entry(mount, op, paths=(), authority=authority, **kwargs))
                    for mount in plan.unscoped.values()
                ]
                skips = plan.skips
            if not named_coros and not branches:
                return self._with_skips(Rows[Observation](ops=(op,)), skips)
            results = await gather_settled([*named_coros, *(coro for _, coro in branches)])
            named = results[: len(named_coros)]
            branch_results = list(zip((path for path, _ in branches), results[len(named_coros) :], strict=True))
            named = named if settle is None else await settle(named, branch_results)
            merged = self._merge_fanout(named, branch_results, frozenset(plan.scoped), op)
            if ranked is not None:
                return self._with_skips(await self._rank_fanout(ranked, branch_results, merged), skips)
            merged = self._cap_rows(merged, op, row_cap) if cursor is None else cursor.page(merged)
            return self._with_skips(merged, skips)
        finally:
            self._exit_hop(grant.token)

    def _classify_fanout_scopes(self, op: Op, paths: tuple[str, ...], listing: MountListing) -> _FanoutPlan:
        """Work out which mounts will answer a search, from the copy ``listing`` of the table, and return the plan.

        With no ``paths``, every :term:`mount` is taken in table order. A mount that can answer is
        asked whole, and one that cannot is recorded as skipped. A path that is the root, or that has
        mounts beneath it, names a region. The mount that holds the path answers beneath it, the deeper
        mounts answer whole, and a mount that cannot answer is recorded as skipped. Any other path
        names one mount, which must pass the gate. If the gate refuses it, or the path is not valid,
        the plan carries the refusal and its collections are empty.
        """
        scoped: dict[Path, tuple[Mount, list[Path]]] = {}
        unscoped: dict[Path, Mount] = {}
        skipped: dict[Path, ResultError] = {}

        if paths:
            for raw in paths:
                resolved = resolve_path(raw)
                if resolved.path is None:
                    return _FanoutPlan({}, {}, [], refusal=self._invalid_path(resolved, raw, op))
                full = resolved.path
                terminal = self._resolve_terminal(full, listing)
                beneath = listing.beneath(full)
                if full == ROOT or beneath:
                    if op not in terminal.mount.caps:
                        skipped.setdefault(terminal.mount.path, skip_record(op, terminal.mount))
                    elif terminal.rel == ROOT:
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
            for mount in listing.mounts.values():
                if op in mount.caps:
                    unscoped[mount.path] = mount
                else:
                    skipped.setdefault(mount.path, skip_record(op, mount))

        return _FanoutPlan(scoped=scoped, unscoped=unscoped, skips=list(skipped.values()))

    async def _glob_dispatches(
        self,
        plan: _FanoutPlan,
        listing: MountListing,
        paths: tuple[str, ...],
        filters: PathFilters,
        *,
        ask: AskStorage,
        authority: Authority | None,
        **kwargs: object,
    ) -> _Dispatches | None:
        """Build the calls for one ``glob``. Return ``None`` if the kernel was closed while they were built.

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
        whole set, with no repeats, in the same one call.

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
        roots = tuple(dict.fromkeys(root for raw in paths if (root := resolve_path(raw).path) is not None))
        capable = {**plan.unscoped, **{key: mount for key, (mount, _rels) in plan.scoped.items()}}
        owners = {root: self._resolve_terminal(root, listing).mount.path for root in roots}
        skip_paths = tuple(skip.path for skip in plan.skips if skip.path is not None)
        name_arms = tuple(arm for arm in arms if "/" not in arm)
        gates = compile_gates(name_arms, exclusions, ext=ext, ext_not=ext_not, fold=fold) if name_arms else None
        scope = await planned_scope(
            owners, tuple(capable), skip_paths, roots, arms, exclusions, arms, frozenset(), fold
        )
        if not self._mounts:
            return None  # a close() landed during the hop: no table read, no dispatch
        kind = cast("str | None", kwargs.get("kind"))
        columns = cast("frozenset[str] | None", kwargs.get("columns"))
        cap = cast("int | None", kwargs.get("max_count"))
        probes, unverifiable = listing.root_probes(self._call_storage, roots, gates, kind, columns, authority)
        points = listing.matched(roots, filters, kind)
        branches: list[tuple[Path, Coroutine[Any, Any, Rows[Observation]]]] = [
            (
                key,
                listing.called(
                    ask,
                    capable[key],
                    "glob",
                    patterns=tuple(sorted(live or ())),
                    globs_not=tuple(sorted(scope.exclusions[key])),
                    case_mode="insensitive" if fold else "sensitive",
                    ext=ext,
                    ext_not=ext_not,
                    authority=authority,
                    **scope_argument(scope, key),
                    **kwargs,
                ),
            )
            for key, live in scope.members.items()
            if live or key in scope.scopes
        ]
        skips = scope_skips(plan.skips, scope, unverifiable)
        settle = partial(listing.shown, self._call_storage, roots, columns, cap, authority)
        return _Dispatches([*probes, points], branches, skips, settle)

    async def _grep_dispatches(
        self,
        plan: _FanoutPlan,
        listing: MountListing,
        paths: tuple[str, ...],
        filters: PathFilters,
        op: Op,
        *,
        authority: Authority | None,
        **kwargs: object,
    ) -> _Dispatches | None:
        """Build the calls for one ``grep`` or ``search``. Return ``None`` if the kernel was closed meanwhile.

        The calls have the shape that :meth:`_glob_dispatches` gives them, with the filters of ``grep``.
        ``filters.admissions`` is the caller's ``globs``, ``filters.exclusions`` is its ``globs_not``,
        and the ``ext`` channels are passed on as they are. Each root goes to its :term:`mount` in the
        ``scope=`` argument, beside the caller's globs, or beside the one arm ``**`` when the caller
        gave none. The exclusions go beside them, so one root's pattern can never reach beneath
        another root.

        A root that is itself a file must be searched, and only a storage can test content. So a root
        whose path passes the caller's globs is added to the ``globs`` of its mount as its own exact
        path, and its row joins the search and not the probe. The roots are judged against the globs
        once for the call, all in one hop to the process pool. With no globs, every root passes.

        Everything else is as for ``glob``. That is the cutting of patterns to each mount, the skipping
        of a mount whose set comes out empty, the planning, the two kinds of root that are joined to
        the globs, and the probe of the roots. Here the probe returns no rows and only reports errors.
        The whole call reads ``listing``, as a ``glob`` does.
        """
        globs, exclusions, ext, ext_not, _fold = filters
        roots = tuple(dict.fromkeys(root for raw in paths if (root := resolve_path(raw).path) is not None))
        capable = {**plan.unscoped, **{key: mount for key, (mount, _rels) in plan.scoped.items()}}
        owners = {root: self._resolve_terminal(root, listing).mount.path for root in roots}
        skip_paths = tuple(skip.path for skip in plan.skips if skip.path is not None)
        patterns = (globs or ("**",)) if roots else globs
        operands = tuple(root for root in roots if root != ROOT)
        records: list[ResultError] = []
        admitted = operands
        if globs and operands:
            gates = compile_gates(globs)
            deadline = Deadline.after(WALL_TIME_BUDGET)
            judged = [(str(root), root.name) for root in operands]
            verdicts, completed = await judge_rows(offload_pool(), gates, judged, deadline=deadline)
            admitted = tuple(
                root for root, verdict in zip(operands, verdicts, strict=True) if gates.admits(verdict, None)
            )
            if not completed:
                records.append(wall_truncation(SCOPED_REFINE_GUIDANCE))
        reach = globs or ("**",)
        scope = await planned_scope(
            owners, tuple(capable), skip_paths, roots, patterns, exclusions, reach, frozenset(admitted)
        )
        if not self._mounts:
            return None  # a close() landed during a hop: no table read, no dispatch
        branches: list[tuple[Path, Coroutine[Any, Any, Rows[Observation]]]] = []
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
        return _Dispatches(probes, branches, scope_skips(plan.skips, scope, [*records, *unverifiable]))

    @staticmethod
    def _merge_fanout(
        named: list[Rows[Observation]],
        branch_results: list[tuple[Path, Rows[Observation]]],
        scoped_keys: frozenset[Path],
        op: Op,
    ) -> Rows[Observation]:
        """Merge the answers of a search over several mounts.

        A mount that the caller named is merged plainly, even when it was asked whole because a region
        covered it. The caller asked about that mount, so its failure fails the call, whatever the
        others returned. Only the other mounts are merged so that one that fails, among several that
        answer, becomes a warning.
        """
        pinned = [r for p, r in branch_results if p in scoped_keys]
        demotable = [r for p, r in branch_results if p not in scoped_keys]
        branches = Rows[Observation].merge_branches(demotable, op=op)
        return Rows[Observation].merge([*named, *pinned, branches], op=op)

    async def _route_two_path(
        self,
        op: Op,
        operations: list[TwoPathOperation],
        *,
        required: Mapping[str, VidOrAbsent] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
        **kwargs: object,
    ) -> Rows[Observation]:
        """Send the pairs of a move or a copy to the mounts that hold them, after checking every pair.

        The pairs arrive as :class:`TwoPathOperation` and reach the storage as :class:`ResolvedPair`,
        with both paths as the mount's storage sees them. Both paths of a pair must lie in one
        :term:`mount`. A pair that crosses mounts is refused with ``cross_mount``, and it is never
        turned into a copy and a delete. A pair that would move a mount point, or write over one, is
        refused with ``busy``. A move changes both paths, so the gate must allow a write at both. A
        copy writes only ``dest`` and reads ``src``.

        Every pair is checked before any storage is called, so one bad pair refuses the whole batch.
        Nothing is undone after that. The mounts run at the same time, and a failure in one does not
        undo another.
        """
        if not self._mounts:
            return self._closed_error(op)
        if not operations and not required:
            return Rows[Observation](ops=(op,))

        groups: dict[Path, tuple[Mount, list[ResolvedPair]]] = {}
        sources: dict[Path, Site] = {}
        for pair in operations:
            src = resolve_path(pair.src, mutation=op == "move")
            if src.path is None:
                return self._invalid_path(src, pair.src, op)
            dest = resolve_path(pair.dest, mutation=True)
            if dest.path is None:
                return self._invalid_path(dest, pair.dest, op)
            src_full, dest_full = src.path, dest.path

            if op == "move" and (busy := self._busy_guard(op, src_full, subtree=True)) is not None:
                return busy
            if (busy := self._busy_guard(op, dest_full, subtree=True)) is not None:
                return busy

            src_terminal = self._resolve_terminal(src_full)
            dest_terminal = self._resolve_terminal(dest_full)
            if src_terminal.mount.path != dest_terminal.mount.path:
                return self._error(ErrorKind.cross_mount, op=op, path=src_full, target=dest_full)
            write_rels = (src_terminal.rel, dest_terminal.rel) if op == "move" else (dest_terminal.rel,)
            read_rels = () if op == "move" else (src_terminal.rel,)
            subtree = reaches_beneath(op, dest_terminal.rel, {})
            err = self._gate_entry(src_terminal.mount, op, write_rels=write_rels, read_rels=read_rels, subtree=subtree)
            if err is not None:
                return err

            _b, pairs = groups.setdefault(src_terminal.mount.path, (src_terminal.mount, []))
            pairs.append(ResolvedPair(src=src_terminal.rel, dest=dest_terminal.rel))
            sources[src_full] = Site(src_terminal.mount.path, src_terminal.rel)

        mounts = {mount.path: mount for mount, _ in groups.values()}
        keyed = routed_vids(required or {}, sources, mounts, noun="a source in moves")
        if isinstance(keyed, ResultError):
            return refused(op, keyed)
        if request_key is not None and (unkept := replay_refusal(mounts.values())) is not None:
            return refused(op, unkept)
        results = await gather_settled(
            self._dispatch_entry(
                mount,
                op,
                operations=group,
                authority=authority,
                **({"if_vids": keyed[mount.path]} if mount.path in keyed else {}),
                **({"request_key": request_key} if request_key is not None else {}),
                **kwargs,
            )
            for mount, group in groups.values()
        )
        return Rows[Observation].merge(results, op=op)

    @staticmethod
    def _coerce_two_path(item: object) -> TwoPathOperation | None:
        """Return ``item`` as a :class:`TwoPathOperation`, or ``None`` when it is not a pair of two strings.

        A :class:`TwoPathOperation` is returned as it is, and a tuple or a list of two strings is
        converted. Anything else returns ``None``, so the caller answers ``invalid`` and no
        ``TypeError`` escapes. That covers a pair of the wrong length, a member that is not a string,
        and a bare string, which would otherwise be read letter by letter.
        """
        if isinstance(item, TwoPathOperation):
            return item
        if isinstance(item, (tuple, list)) and len(item) == 2:
            src, dest = item
            if isinstance(src, str) and isinstance(dest, str):
                return TwoPathOperation(src=src, dest=dest)
        return None

    async def _route_pairs(
        self,
        op: Op,
        src: str | None,
        dest: str | None,
        batch: Sequence[TwoPathOperation | tuple[str, str]] | None,
        *,
        required: Mapping[str, VidOrAbsent] | None = None,
        request_key: str | None = None,
        authority: Authority | None,
    ) -> Rows[Observation]:
        """Turn the arguments of a move or a copy into a list of pairs, and send the pairs on.

        The verb's check of its arguments has already made sure that ``src`` and ``dest`` arrived, or
        ``batch``, and not both. Each item of ``batch`` goes through :meth:`_coerce_two_path`, so an
        item that is not a pair is refused with ``invalid`` and raises nothing.
        """
        if batch is not None:
            pairs = self._as_list(batch)
            if pairs is None:
                detail = f"{op} batch must be an iterable of (src, dest) pairs, got {type(batch).__name__}"
                return self._error(ErrorKind.invalid, op=op, detail=detail)
        else:
            assert src is not None and dest is not None
            pairs = [TwoPathOperation(src=src, dest=dest)]
        operations: list[TwoPathOperation] = []
        for item in pairs:
            pair = self._coerce_two_path(item)
            if pair is None:
                return self._error(
                    ErrorKind.invalid, op=op, detail=f"{op} pair must be (src, dest) of two strings: {item!r}"
                )
            operations.append(pair)
        return await self._route_two_path(
            op, operations, required=required, request_key=request_key, authority=authority
        )

    async def _route_entry_batch(
        self,
        entries: Iterable[Entry],
        *,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        if_absent: bool = False,
        append: bool = False,
        parents: bool = False,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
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
            return self._closed_error("write")
        rows = self._as_list(entries)
        if rows is None:
            detail = f"write entries must be an iterable of Entry, got {type(entries).__name__}"
            return self._error(ErrorKind.invalid, op="write", detail=detail)
        if not rows and not if_vids:
            return Rows[Observation](ops=("write",))

        groups: dict[Path, tuple[Mount, list[Entry]]] = {}
        files: dict[Path, Site] = {}
        for entry in rows:
            if not isinstance(entry, Entry):
                detail = f"write entries must be Entry instances, got {type(entry).__name__}"
                return self._error(ErrorKind.invalid, op="write", detail=detail)
            resolved = resolve_path(entry.path, mutation=True)
            if resolved.path is None:
                return self._invalid_path(resolved, entry.path, "write")
            if (unowned := owner_refusal(entry.owner_id)) is not None:
                return self._error(ErrorKind.invalid, op="write", path=resolved.path, detail=unowned)
            terminal = self._resolve_terminal(resolved.path)
            if (err := self._gate_entry(terminal.mount, "write", write_rels=(terminal.rel,))) is not None:
                return err
            if entry.executable is not None and "chmod" not in terminal.mount.caps:
                return self._error(ErrorKind.unsupported, op="write", path=terminal.mount.path, detail=_KEEPS_NO_BIT)
            _b, entry_group = groups.setdefault(terminal.mount.path, (terminal.mount, []))
            local = entry.without_mount(terminal.mount.path)
            entry_group.append(local)
            if entry.kind != "directory":
                files[resolved.path] = Site(terminal.mount.path, local.path)

        mounts = {mount.path: mount for mount, _ in groups.values()}
        required = routed_vids(if_vids or {}, files, mounts, noun="a file in entries")
        if isinstance(required, ResultError):
            return refused("write", required)
        if request_key is not None and (unkept := replay_refusal(mounts.values())) is not None:
            return refused("write", unkept)

        results = await gather_settled(
            self._dispatch_entry(
                mount,
                "write",
                entries=sorted(group, key=lambda e: e.path.depth),
                **({"if_vids": required[mount.path]} if mount.path in required else {}),
                **({"request_key": request_key} if request_key is not None else {}),
                if_absent=if_absent,
                append=append,
                parents=parents,
                authority=authority,
            )
            for mount, group in groups.values()
        )
        return Rows[Observation].merge(results, op="write")

    async def _route_edge_batch(
        self,
        op: Literal["mkedge", "rmedge"],
        edges: Sequence[Edge] | None,
        *,
        source: str | None,
        target: str | None,
        edge_type: str | None,
        authority: Authority | None,
        provenance: str | None = None,
        request_key: str | None = None,
    ) -> Rows[Observation]:
        """Send a batch of edges to the mounts that hold them, after checking every edge.

        Both ends of every edge are checked, and the gate must allow a write at both, before any
        storage is called. The edges reach the storage with both paths as the mount's storage sees
        them. A path that is not valid is refused before the two mounts are compared, so the same bad
        end is refused the same way however the mounts are laid out. The same edge twice in one batch
        is refused with ``invalid``. Letting the later one win would hide a mistake in the caller.
        """
        if not self._mounts:
            return self._closed_error(op)
        if edges is None:
            assert source is not None and target is not None and edge_type is not None
            rows: list[tuple[str, str, str, float | None, float | None]] = [(source, target, edge_type, None, None)]
        else:
            listed = self._as_list(edges)
            if listed is None or not all(isinstance(edge, Edge) for edge in listed):
                return self._error(ErrorKind.invalid, op=op, detail=f"{op} edges must be an iterable of Edge")
            if not listed:
                return Rows[Observation](ops=(op,))
            rows = [(str(e.source), str(e.target), e.edge_type, e.weight, e.distance) for e in listed]

        groups: dict[Path, tuple[Mount, list[Edge]]] = {}
        seen: set[tuple[Path, Path, str]] = set()
        for raw_source, raw_target, raw_type, weight, distance in rows:
            src = resolve_path(raw_source)
            if src.path is None:
                return self._invalid_path(src, raw_source, op)
            tgt = resolve_path(raw_target)
            if tgt.path is None:
                return self._invalid_path(tgt, raw_target, op)
            identity = (src.path, tgt.path, raw_type)
            if identity in seen:
                return self._error(
                    ErrorKind.invalid,
                    op=op,
                    path=src.path,
                    target=tgt.path,
                    detail=f"duplicate {raw_type} edge in batch",
                )
            seen.add(identity)
            src_terminal = self._resolve_terminal(src.path)
            tgt_terminal = self._resolve_terminal(tgt.path)
            try:
                edge = Edge(
                    source=src_terminal.rel,
                    target=tgt_terminal.rel,
                    edge_type=raw_type,
                    weight=weight,
                    distance=distance,
                )
            except ValidationError as exc:
                return self._error(ErrorKind.invalid, op=op, detail=validation_message(exc))
            if src_terminal.mount.path != tgt_terminal.mount.path:
                return self._error(
                    ErrorKind.cross_mount,
                    op=op,
                    path=src.path,
                    target=tgt.path,
                    detail="the edge's endpoints resolve to different mounts",
                )
            # An edge write mutates both endpoints' metadata sets, so
            # both endpoint paths must be writable.
            err = self._gate_entry(src_terminal.mount, op, write_rels=(src_terminal.rel, tgt_terminal.rel))
            if err is not None:
                return err
            _b, group = groups.setdefault(src_terminal.mount.path, (src_terminal.mount, []))
            group.append(edge)

        mounts = [mount for mount, _ in groups.values()]
        if request_key is not None and (unkept := replay_refusal(mounts)) is not None:
            return refused(op, unkept)
        extra = {"provenance": provenance} if provenance is not None else {}
        if request_key is not None:
            extra["request_key"] = request_key
        results = await gather_settled(
            self._dispatch_entry(mount, op, edges=group, authority=authority, **extra)
            for mount, group in groups.values()
        )
        return Rows[Observation].merge(results, op=op)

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
            refusal = self._error(
                ErrorKind.budget_exhausted,
                op=op,
                detail=f"the hop budget ran out routing {op!r}: a mount loop, or a composition deeper than the budget",
            )
            return _HopGrant(token=None, refusal=refusal)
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

    def _resolve_terminal(self, path: Path, listing: MountListing | None = None) -> ResolvedTerminal:
        """Return the :term:`mount` that holds ``path`` in ``listing``, and the path inside that mount.

        One walk up the path is enough. A nested mount is an ordinary deeper row of the same table,
        so there is nothing to descend into. The root mount holds every path that no deeper mount
        does. The caller checks for a closed kernel first.
        """
        mount = self._match_mount(path, listing)
        assert mount is not None, "resolve on a closed filesystem"
        return ResolvedTerminal(mount=mount, rel=path.without_mount(mount.path))

    async def _probe_location(self, terminal: ResolvedTerminal, row: Location, authority: Authority) -> Location:
        """Return ``row`` with what :meth:`MountListing.located <vfs.listing.MountListing.located>` finds."""
        return await self._listing.located(self._call_storage, terminal.mount, terminal.rel, row, authority)

    def _locate_terminal(self, path: str) -> ResolvedTerminal:
        """Check a caller's path and return where it lands.

        The call raises ``ValueError`` for a path that is not valid, and for a closed kernel.
        """
        resolved = resolve_path(path)
        if resolved.path is None:
            raise ValueError(resolved.error)
        mount = self._match_mount(resolved.path)
        if mount is None:
            msg = f"Cannot locate {resolved.path}: filesystem is closed"
            raise ValueError(msg)
        return ResolvedTerminal(mount=mount, rel=resolved.path.without_mount(mount.path))

    def _mounts_beneath(self, path: Path) -> list[Mount]:
        """Return the mounts that lie strictly beneath ``path`` in the table as it is now.

        :meth:`MountListing.beneath <vfs.listing.MountListing.beneath>` answers. The ``busy`` check reads it.
        """
        return self._listing.beneath(path)

    # -------------------------------------------------------------------
    # gates — capability snapshot, then composed permissions
    # -------------------------------------------------------------------

    def _gate_params(self, op: Op, /, **params: object) -> Rows[Observation] | None:
        """Check the arguments of a verb, and return the refusal for one that is wrong, or ``None``.

        The rules for each verb are in the table in ``vfs.params``. A wrong argument is refused with
        ``invalid``, and the refusal names the argument. This check runs first in every public verb,
        so a wrong argument is reported as ``invalid`` even on a closed kernel or a path that is
        ``busy``. A call that carries a ``request_key`` must name a caller other than the anonymous
        one, and is refused ``invalid`` here when it does not; no other check of the caller is made
        here. A call that names no authority runs as the default authority or as the anonymous
        caller, as ``caller_for`` says, and a mount whose posture wants a name is what refuses it.
        """
        if (problem := param_violation(op, params)) is not None:
            return self._error(ErrorKind.invalid, op=op, detail=problem)
        authority = params.get("authority")
        assert authority is None or isinstance(authority, Authority)
        if params.get("request_key") is not None and runs_anonymous(authority, self._default_authority):
            detail = f"{op} request_key needs a named caller: the anonymous caller is shared by everyone"
            return self._error(ErrorKind.invalid, op=op, detail=detail)
        return None

    def _gate_entry(
        self,
        mount: Mount,
        op: Op,
        *,
        write_rels: Sequence[Path] = (),
        read_rels: Sequence[Path] = (),
        subtree: bool = False,
    ) -> Rows[Observation] | None:
        """Ask the gate whether ``op`` may run on ``mount``, and return the refusal, or ``None``.

        The capability check comes first. If the :term:`mount` does not have ``op`` among its
        capabilities, the refusal is ``unsupported`` and names the mount's path. The paths are then
        taken in turn, the read paths first. Under an ``op`` that changes something, each path must
        stay out of the reserved space, which is the ``.vfs`` paths the kernel keeps for itself, or
        the refusal is ``invalid`` at the path the caller sent. A written path must then pass every
        permission map from ``/`` down. The first check that fails is the refusal.

        ``write_rels`` holds the paths that the operation writes, each as the mount's storage sees
        it. It is empty when the path is worked out later. ``read_rels`` holds the paths that a
        mutation reads and does not write, such as the source of a copy. They skip the permission
        maps. If ``subtree`` is true, a written path is also refused when a ``read`` rule lies beneath
        it. A verb whose effect reaches beneath its path passes it.

        The order is a promise. A mount that cannot run the operation answers ``unsupported`` and
        never a refusal of permission. The reserved space is checked on the path inside the mount,
        because a check on the full path cannot see a trash view beneath a mount. A read path is
        checked too, so a copy out of a trash view is ``invalid`` at the path the caller sent, and
        not the storage's ``not_found``. The gate does not ask whether a path exists or what kind it
        is. Only the storage knows that, and it answers when it is called.
        """
        if op not in mount.caps:
            return self._error(
                ErrorKind.unsupported,
                op=op,
                path=mount.path,
                detail=f"operation {op!r} is not declared by the storage mounted here",
            )
        gated = [(rel, False) for rel in read_rels] + [(rel, True) for rel in write_rels]
        for rel, written in gated:
            full = rel.with_mount(mount.path)
            if op in MUTATING_OPS:
                ok, reason = check_target_path(rel, verb=op)
                if not ok:
                    return self._error(ErrorKind.invalid, op=op, path=full, detail=reason)
            if not written:
                continue
            layers = self._permission_layers(_gated(op, rel).with_mount(mount.path))
            err = check_writable_composed(layers, op, subtree=subtree)
            if err is not None:
                return err
        return None

    def _permission_layers(self, full: Path) -> list[PermissionLayer]:
        """Return the permission maps that govern ``full``, with the map of ``/`` first.

        Every :term:`mount` at or above ``full`` that has a map contributes it, with the path as that
        mount's storage sees it. Each map can only tighten what the maps above it allow.
        """
        return [
            PermissionLayer(
                permission_map=mount.permissions, rel=full.without_mount(mount.path), mount_prefix=mount.path
            )
            for mount in self._listing.governing(full)
            if mount.permissions is not None
        ]

    async def _require_mount_rights(
        self, change: str, mount_path: Path, authority: Authority | None
    ) -> MountJudgement | None:
        """Raise :class:`MountError` unless the caller holds ``read_write`` at the mount point ``mount_path``."""
        who = caller_for(authority, self._default_authority, op="a mount change")
        return await require_mount_rights(self._mounts, mount_path, who, change)

    def _busy_guard(self, op: Op, full: Path, *, subtree: bool) -> Rows[Observation] | None:
        """Return a ``busy`` refusal when ``full`` is a mount point, or ``None``.

        A path that holds a :term:`mount` may not be deleted or moved out from under it. If
        ``subtree`` is true, neither may a path with a mount anywhere beneath it. A mount whose
        directory is gone would be worse than the refusal, so the mount must be removed first.
        """
        at_mount = full != ROOT and full in self._mounts
        beneath = self._mounts_beneath(full) if subtree else []
        if not at_mount and not beneath:
            return None
        return self._error(ErrorKind.busy, op=op, path=full, detail="a mount point, or contains one; unmount first")

    # -------------------------------------------------------------------
    # the funnel — one seam from op to storage, one seam back out
    # -------------------------------------------------------------------

    async def _dispatch_entry(
        self, mount: Mount, op: Op, *, authority: Authority | None = None, **kwargs: Any
    ) -> Rows[Observation]:
        """Call ``op`` on the storage of ``mount``, and return its result with the kernel's own paths.

        The storage is called, the mount's path is put back in front of each path in the result, and
        the rows that a deeper :term:`mount` hides are dropped. A verb calls a storage here or through
        :meth:`_dispatch_read`, and only ``locate`` and the check of a mount point call it directly.
        """
        return await self._listing.called(self._call_storage, mount, op, authority=authority, **kwargs)

    async def _dispatch_read(
        self, mount: Mount, op: Op, listing: MountListing | None = None, ask: AskStorage | None = None, /, **kwargs: Any
    ) -> Rows[Observation]:
        """Send ``op`` to ``mount`` as :meth:`_dispatch_entry` does, and let the listing verbs read the mount table.

        ``ls``, ``stat`` and ``tree`` show the mounts beneath a directory, so each takes one hop of the
        call's budget and is refused with ``budget_exhausted`` when none is left. ``listing`` is the
        copy of the table to read, and the table as it is now when it is ``None``. ``ask`` is the call
        on a storage, :meth:`_call_storage` unless a cursor pages it.
        """
        listing = self._listing if listing is None else listing
        ask = self._call_storage if ask is None else ask
        if op == "ls" or op == "stat" or op == "tree":
            grant = self._enter_hop(op=op)
            if grant.refusal is not None:
                return grant.refusal
            try:
                return await listing.listed(ask, mount, op, **kwargs)
            finally:
                self._exit_hop(grant.token)
        return await listing.called(ask, mount, op, **kwargs)

    async def _call_storage(
        self,
        mount: Mount,
        op: Op,
        *,
        authority: Authority | None = None,
        **kwargs: Any,
    ) -> Rows[Observation]:
        """Call the method of the storage that carries out ``op``, and return its result.

        The code above carries ``op`` as a value, and this is where it meets a typed method. There is
        one branch for each operation and the last is ``assert_never``, so a verb added to ``ops.py``
        fails the type check until it has a branch here. A storage always receives an authority, which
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
        A call a close overtook in the storage gets that refusal for any failed answer, rows and all; a success is kept.
        """
        if not self._mounts:
            return self._closed_error(op)
        answer = await self._storage_answer(
            mount.storage, op, caller_for(authority, self._default_authority, op=op), kwargs
        )
        return answer if answer.success or self._mounts else self._closed_error(op)

    async def _storage_answer(
        self, storage: StorageBackend, op: Op, authority: Authority, kwargs: dict[str, Any]
    ) -> Rows[Observation]:
        """Await the method of ``storage`` that carries out ``op``, for :meth:`_call_storage`."""
        try:
            match op:
                case "read":
                    return await read_through(storage, authority, kwargs)
                case "stat":
                    return await storage.stat(authority=authority, **kwargs)
                case "ls":
                    return await storage.ls(authority=authority, **kwargs)
                case "tree":
                    return await storage.tree(authority=authority, **kwargs)
                case "glob":
                    if not isinstance(storage, SupportsPatternSearch):
                        return self._backend_unsupported(op)
                    return await storage.glob(authority=authority, **kwargs)
                case "grep":
                    if not isinstance(storage, SupportsPatternSearch):
                        return self._backend_unsupported(op)
                    return await storage.grep(authority=authority, **kwargs)
                case "search":
                    if not isinstance(storage, SupportsRankedSearch):
                        return self._backend_unsupported(op)
                    return await storage.search(authority=authority, **kwargs)
                case "write":
                    if not isinstance(storage, SupportsMutation):
                        return self._backend_unsupported(op)
                    return await storage.write(authority=authority, **kwargs)
                case "edit":
                    if not isinstance(storage, SupportsMutation):
                        return self._backend_unsupported(op)
                    return await storage.edit(authority=authority, **kwargs)
                case "delete":
                    if not isinstance(storage, SupportsMutation):
                        return self._backend_unsupported(op)
                    return await storage.delete(authority=authority, **kwargs)
                case "restore":
                    if not isinstance(storage, SupportsMutation):
                        return self._backend_unsupported(op)
                    return await storage.restore(authority=authority, **kwargs)
                case "destroy":
                    if not isinstance(storage, SupportsMutation):
                        return self._backend_unsupported(op)
                    return await storage.destroy(authority=authority, **kwargs)
                case "mkdir":
                    if not isinstance(storage, SupportsMutation):
                        return self._backend_unsupported(op)
                    return await storage.mkdir(authority=authority, **kwargs)
                case "move":
                    if not isinstance(storage, SupportsMutation):
                        return self._backend_unsupported(op)
                    return await storage.move(authority=authority, **kwargs)
                case "copy":
                    if not isinstance(storage, SupportsMutation):
                        return self._backend_unsupported(op)
                    return await storage.copy(authority=authority, **kwargs)
                case "chmod":
                    if not isinstance(storage, SupportsModes):
                        return self._backend_unsupported(op)
                    return await storage.chmod(authority=authority, **kwargs)
                case "traverse":
                    if not isinstance(storage, SupportsTraversal):
                        return self._backend_unsupported(op)
                    return await storage.traverse(authority=authority, **kwargs)
                case "mkedge":
                    if not isinstance(storage, SupportsMutation):
                        return self._backend_unsupported(op)
                    return await storage.mkedge(authority=authority, **kwargs)
                case "rmedge":
                    if not isinstance(storage, SupportsMutation):
                        return self._backend_unsupported(op)
                    return await storage.rmedge(authority=authority, **kwargs)
                case "exec":
                    if not isinstance(storage, SupportsExec):
                        return self._backend_unsupported(op)
                    # A Run, which this hop carries untyped until each helper names its answer's type.
                    return cast("Rows[Observation]", await storage.exec(authority=authority, **kwargs))
                case "grant":
                    if not isinstance(storage, SupportsGrants):
                        return self._backend_unsupported(op)
                    return await storage.grant(authority=authority, **kwargs)
                case "revoke":
                    if not isinstance(storage, SupportsGrants):
                        return self._backend_unsupported(op)
                    return await storage.revoke(authority=authority, **kwargs)
                case "grants":
                    if not isinstance(storage, SupportsGrants):
                        return self._backend_unsupported(op)
                    return await storage.grants(authority=authority, **kwargs)
                case "set_posture":
                    if not isinstance(storage, SupportsGrants):
                        return self._backend_unsupported(op)
                    return await storage.set_posture(authority=authority, **kwargs)
                case "add_member":
                    if not isinstance(storage, SupportsGrants):
                        return self._backend_unsupported(op)
                    return await storage.add_member(authority=authority, **kwargs)
                case "remove_member":
                    if not isinstance(storage, SupportsGrants):
                        return self._backend_unsupported(op)
                    return await storage.remove_member(authority=authority, **kwargs)
                case _:
                    assert_never(op)
        except TransportError as exc:
            return self._error(ErrorKind.backend_unavailable, op=op, path=ROOT, detail=f"the transport failed: {exc}")

    def _backend_unsupported(self, op: Op) -> Rows[Observation]:
        """Return the ``unsupported`` refusal for a storage that lacks the methods ``op`` needs.

        The refusal names the root of the mount as the storage sees it, as :meth:`_call_storage`
        says, and the mount's path is put in front of it on the way out.
        """
        return self._error(ErrorKind.unsupported, op=op, path=ROOT, detail=f"the storage does not implement {op!r}")

    # -------------------------------------------------------------------
    # merging
    # -------------------------------------------------------------------

    @staticmethod
    def _with_skips(result: Rows[Observation], skips: list[ResultError]) -> Rows[Observation]:
        """Return ``result`` with the records of skipped mounts added after the merge.

        They are added last, so a skipped mount is never counted as one that failed.
        """
        if not skips:
            return result
        return result.model_copy(update={"errors": [*result.errors, *skips]})

    async def _rank_fanout(
        self, ranked: _Ranked, answers: list[tuple[Path, Rows[Observation]]], merged: Rows[Observation]
    ) -> Rows[Observation]:
        """Order the rows of a ``search``, and return the result that carries them.

        If one :term:`mount` answered, its order is kept. If several did, their rows are merged, and
        the order each mount gave its own rows is never changed. ``answers`` pairs the path of each
        mount with its result, in the order the mounts were called. ``merged`` is the result that
        holds them all. The merged rows replace its rows, the records of the merge are added to its
        errors, and what the merge did is carried as the ``legs`` extra.
        """
        ranking = await merge_ranked(
            ranked.query, answers, limit=ranked.limit, depth=ranked.depth, rerankers=self._rerankers
        )
        update: dict[str, Any] = {"rows": tuple(ranking.observations), "errors": [*merged.errors, *ranking.records]}
        if ranking.legs:
            update["legs"] = ranking.legs
        return merged.model_copy(update=update)

    @staticmethod
    def _cap_rows(result: Rows[Observation], op: Op, row_cap: int | None) -> Rows[Observation]:
        """Return ``result`` cut to the caller's limit of ``row_cap`` rows, after a merge.

        The rows keep merge order, which is the mounts the caller named first and then table order.
        Scores do not change it. ``search`` never comes here, because its merge cuts by its own
        rule. Errors and warnings are never cut.
        """
        if row_cap is None or len(result.rows) <= row_cap:
            return result
        return result.model_copy(update={"rows": result.rows[:row_cap]})

    # -------------------------------------------------------------------
    # errors
    # -------------------------------------------------------------------

    def _error(
        self,
        kind: ErrorKind,
        *,
        op: str,
        path: Path | None = None,
        target: Path | None = None,
        detail: str | None = None,
        severity: Severity = Severity.error,
        data: dict[str, Any] | None = None,
    ) -> Rows[Observation]:
        """Return a failed :class:`Rows` that carries one error.

        A verb never raises for a refusal. It returns a result, and the caller turns that into an
        exception with ``raise_if_failed`` when it wants one. ``kind`` says what went wrong and ``op``
        names the verb, which the :term:`kernel` always knows. ``path`` is where it went wrong,
        ``target`` is the second path when there is one, and ``detail`` adds words that name no path.
        The message is built from the table of error kinds. A caller that already holds a result
        returns that result and does not come here.
        """
        fact = classified(kind, path, target=target, detail=detail, severity=severity, data=data)
        return refused(op, fact)

    def _invalid_path(self, resolved: ResolvedPath, raw: str, op: Op) -> Rows[Observation]:
        """Return the ``invalid`` refusal for a path that did not pass the path check.

        Every such refusal is made here, with the path check's words. ``raw`` is the path as the caller
        wrote it, and the refusal names it at ``path`` whenever it resolves at all, so a batch can tell which
        entry was refused.
        """
        detail, data = resolved.error or "the path did not resolve", {"raw": str(raw)}
        return self._error(ErrorKind.invalid, op=op, path=resolve_path(raw).path, detail=detail, data=data)

    def _closed_error(self, op: Op) -> Rows[Observation]:
        """Return the ``backend_unavailable`` refusal for a verb called after ``close()``."""
        return self._error(ErrorKind.backend_unavailable, op=op, detail="the filesystem is closed")


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _gated(op: Op, rel: Path) -> Path:
    """The path inside a mount the gate judges: a trash path's stored path, for a verb that names one."""
    beneath = str(rel).startswith(TRASH_ROOT + "/") and op in TRASH_TARGET_VERBS
    return Path._brand(address_of(str(rel)).stored) if beneath else rel
