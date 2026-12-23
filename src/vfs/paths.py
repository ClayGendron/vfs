"""Canonical paths for the VFS namespace.

Every caller-supplied path enters through the gate — :class:`Path` (or
:func:`resolve_path` for a non-raising result) — which normalizes and validates
it into a canonical form safe to route and store. The namespace holds authored
content only — files and directories; derived per-file metadata (chunks,
versions, edges) is entry-scoped and addressed by owning file + discriminator,
never by a path.

The root reserves seven Unix names (:data:`RESERVED_ROOT_NAMES`): ``dev``,
``mcp``, ``proc`` and ``trash`` are views answered by the router and stored in
no storage, while ``bin``, ``home`` and ``tmp`` are held by the root storage.
Inside a mount those names are ordinary. ``/.vfs`` is each storage's own tree
at the seam; :func:`seam_address` and :func:`face_address` map between a view's
face address (``/mcp/...``) and its seam address beneath ``/.vfs``.

Examples:

    /src/auth.py                     file
    /bin/publish                     tool's entry, a file of the root storage
    /mcp/gh/tools/x                  a server's tool in the /mcp view (seam: /.vfs/mcp/gh/tools/x)
    /dev/null                        stream in the /dev view
    /trash/src/auth.py               deleted /src/auth.py in /trash (seam: /.vfs/trash/src/auth.py)
"""

from __future__ import annotations

import hashlib
import posixpath
import unicodedata
from typing import TYPE_CHECKING, Final, Literal, NamedTuple, TypeVar

from pydantic_core import core_schema

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from pydantic import GetCoreSchemaHandler
    from pydantic_core import CoreSchema
    from pydantic_core.core_schema import ValidatorFunctionWrapHandler

_BrandedT = TypeVar("_BrandedT", bound=str)


ObjectKind = Literal["file", "directory"]
"""What an :term:`entry` is, a file or a directory."""

MAX_PATH_LENGTH = 1024  # UTF-8 bytes (BSD/macOS PATH_MAX) — see Path docstring
MAX_SEGMENT_LENGTH = 255  # UTF-8 bytes (POSIX NAME_MAX)

METADATA_ROOT = "/.vfs"

# The trash view's seam address: a deleted row stays at its own path with a
# tombstone, and this head addresses the tombstoned rows beneath ``<rest>``.
TRASH_ROOT = f"{METADATA_ROOT}/trash"
# The trash view's face address at the root of the file system.
TRASH_VIEW = "/trash"
# The longest live path whose trash address (``TRASH_ROOT + stored``) still fits ``MAX_PATH_LENGTH``.
MAX_STORED_PATH_LENGTH = MAX_PATH_LENGTH - len(TRASH_ROOT)  # 1013 UTF-8 bytes
# The mutations that name a deleted row by its trash path; every other refuses a path beneath the head.
TRASH_TARGET_VERBS: frozenset[str] = frozenset({"restore", "destroy"})
# Verbs that place a new live path and must reserve room for ``TRASH_ROOT`` so deletion stays addressable.
_CREATING_VERBS: frozenset[str | None] = frozenset({None, "write", "mkdir"})
# Why destroy refuses an address outside the trash view: it acts only on what is already deleted.
DESTROY_ADDRESS = "destroy acts on the trash: delete the entry, then destroy `/trash/<path>`"

# The seven Unix names reserved as the first segment at the root of a file system, and nowhere else.
RESERVED_ROOT_NAMES: Final[frozenset[str]] = frozenset({"bin", "dev", "home", "mcp", "proc", "tmp", "trash"})
# The four reserved root names that are views answered by the router and stored in no storage.
VIEW_ROOT_NAMES: Final[frozenset[str]] = frozenset({"dev", "mcp", "proc", "trash"})
# The three views listed as bare directories at the root; /proc is held and unlisted until served.
LISTED_VIEW_NAMES: Final[tuple[str, ...]] = ("dev", "mcp", "trash")
# The four shell stream names listed under /dev in byte order.
DEV_STREAMS: Final[tuple[str, ...]] = ("null", "stderr", "stdin", "stdout")
# The views whose root-storage rights and anchors live beneath /.vfs/<name>.
_SEAM_VIEW_NAMES: Final[frozenset[str]] = frozenset({"mcp"})

# The one directory of a root storage that holds every session's folder; no storage is mounted at or beneath it.
TMP_ROOT = "/tmp"
# The one directory of a root storage that holds every caller's home; no storage is mounted at or beneath it.
HOME_ROOT: Final = "/home"
# The characters an owner's segment keeps as they are; every other ASCII character is written %XX.
_KEPT_ASCII: Final = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._@:+")
_DIGEST_LEAD: Final = "="
_ASCII_CEILING: Final = 127

EXTENSIONLESS_FILES = frozenset(
    {
        # Build / CI
        "Makefile",
        "GNUmakefile",
        "BSDmakefile",
        "Kbuild",
        "Dockerfile",
        "Containerfile",
        "Jenkinsfile",
        "Vagrantfile",
        "Procfile",
        "Justfile",
        "Taskfile",
        "Earthfile",
        "Snakefile",
        "Tiltfile",
        "Caddyfile",
        "BUILD",
        "WORKSPACE",
        # Ruby ecosystem
        "Rakefile",
        "Gemfile",
        "Brewfile",
        "Podfile",
        "Fastfile",
        "Appfile",
        "Scanfile",
        "Berksfile",
        "Capfile",
        "Guardfile",
        "Thorfile",
        "Dangerfile",
        "Steepfile",
        "Appraisals",
        # Other language build files
        "Emakefile",
        "Nukefile",
        # Documentation / metadata
        "LICENSE",
        "LICENCE",
        "README",
        "CHANGELOG",
        "CHANGES",
        "CONTRIBUTING",
        "AUTHORS",
        "CONTRIBUTORS",
        "PATENTS",
        "NOTICE",
        "CREDITS",
        "HISTORY",
        "NEWS",
        "THANKS",
        "TODO",
        "COPYING",
        "COPYRIGHT",
        "INSTALL",
        "CODEOWNERS",
        "MAINTAINERS",
        "OWNERS",
        "VERSION",
        "MANIFEST",
        # Git
        ".gitignore",
        ".gitattributes",
        ".gitmodules",
        ".gitkeep",
        ".git-blame-ignore-revs",
        ".mailmap",
        # Container / orchestration
        ".dockerignore",
        ".helmignore",
        # Editor / formatting
        ".editorconfig",
        ".clang-format",
        ".clang-tidy",
        ".dir-locals",
        # JS / Node
        ".eslintignore",
        ".eslintrc",
        ".prettierignore",
        ".prettierrc",
        ".stylelintignore",
        ".stylelintrc",
        ".babelrc",
        ".browserslistrc",
        ".npmignore",
        ".npmrc",
        ".nvmrc",
        ".node-version",
        # Python
        ".python-version",
        ".flaskenv",
        # Ruby / other version managers
        ".ruby-version",
        ".java-version",
        ".tool-versions",
        # Environment
        ".env",
        ".envrc",
        # YAML linting
        ".yamllint",
    }
)

_EXTENSIONLESS_FILES_LOWER = frozenset(name.lower() for name in EXTENSIONLESS_FILES)

_FORBIDDEN_FORMAT_CHARS = frozenset(
    {0x00AD, 0x200B, 0x200E, 0x200F, 0x2028, 0x2029, 0x2060, 0xFEFF}
    | set(range(0x202A, 0x202F))  # bidi embeddings / overrides (LRE…RLO)
    | set(range(0x2066, 0x206A))  # bidi isolates (LRI…PDI)
)

# ---------------------------------------------------------------------------
# Canonical path gate
# ---------------------------------------------------------------------------


class Path(str):
    """A path that has passed the gate: canonical, validated, safe to route.

    A ``str`` subclass — binds into SQL, f-strings, and dict keys unchanged. One
    constructor, ``Path(value)``: it canonicalizes and validates through
    :func:`resolve_path` and raises ``ValueError`` only on a structurally invalid
    path (null byte, control char, over-long segment/path). Non-canonical input is
    *canonicalized*, not rejected: ``Path("/a/../b") == "/b"``.

    Validates if path can exist within VFS based on *structure only*. Whether a path
    is a legal write target is a separate concern in ``resolve_path(mutation=True)``.

    Derived strings (slicing, ``+``, ``.lstrip``) return plain ``str`` — the badge
    is intentionally not inherited. Re-mint via ``parent_dir`` / ``parent_file`` /
    ``joinpath`` / ``resolve_path`` when you need it back.

    **Length is a hard invariant, not an ingress rule.** No ``Path`` ever
    exceeds ``MAX_PATH_LENGTH`` (1024 UTF-8 bytes — the BSD/macOS
    ``PATH_MAX``, the tightest major-OS floor) — including the outputs of
    ``with_mount`` / ``without_mount`` / ``joinpath``. This guarantees every
    path an answer returns is valid input to the next request
    (re-addressability). A rebase that would exceed the limit raises
    ``ValueError`` at the ``Path`` layer; the router's rebase seam
    (``Rows.with_mount``) converts that per row into a classified
    ``ResultError`` — an over-long global path can therefore never be
    observed, raised, or stored anywhere in the system. Byte denomination
    also bounds every engine's index key: a lawful path always fits under
    the tightest declared ``key_byte_budget``.

    Consequence for deep mounts: a child-local path is only reachable through
    a parent if mount prefix and local path fit 1024 bytes together. Content
    written *through* the parent always satisfies this (the ingress gate
    bounds the global path); content written directly to a child that is also
    mounted deeper elsewhere may not — such rows surface as ``invalid``
    errors on the parent's results rather than as rows.
    """

    __slots__ = ()

    def __new__(cls, value: str) -> Path:
        # Validate through the one gate; resolve_path mints the branded instance.
        resolved = resolve_path(value)
        if resolved.path is None:
            raise ValueError(resolved.error)
        return resolved.path

    @classmethod
    def _brand(cls, canonical: str) -> Path:
        """Stamp an already-canonical string as a ``Path`` without re-validating.

        The single unchecked construction site, called only where canonicality
        is proven: :func:`resolve_path` (on a string it has just normalized and
        validated), the path-slicing and rebase helpers (:func:`compute_parent_dir`,
        :func:`split_path`, ``ancestor_chain``, :meth:`with_mount`,
        :meth:`without_mount`, and :func:`local_after`, which slice or join
        branded paths with length checked explicitly), the view-address helpers
        :func:`view_root_of`, :func:`face_address`, and
        :func:`strip_face_trash_head` (stripping or framing a
        known prefix on a branded path), the router's trash-path rewrite
        (``vfs.mounts.gated_rel``, stripping the known ``TRASH_ROOT`` prefix off
        a branded path), branded constants minted from ``TRASH_ROOT``, and
        backend row hydration (a stored path passed the gate at write time, so
        re-gating every read row is pure overhead — among them ``delete_rows``'
        claimed directories and a transfer's mapped path, a stored path rebased
        onto a branded destination), and a session's folder path, which the
        kernel builds from segments it checked. Going through the public ``Path(...)``
        constructor at those sites would recurse back into the gate; every other
        mint runs the full validation.
        """
        return str.__new__(cls, canonical)

    @property
    def parent_dir(self) -> Path:
        """Literal parent directory — same derivation as ``Entry.parent_dir``."""
        return compute_parent_dir(self)

    @property
    def name(self) -> str:
        """Leaf segment (mirrors ``Entry.name``)."""
        return "" if self == ROOT else self[self.rfind("/") + 1 :]

    @property
    def kind(self) -> ObjectKind:
        """Structural kind from path markers (mirrors ``Entry.kind``)."""
        return parse_kind(self)

    @property
    def ext(self) -> str | None:
        """Lowercased trailing extension, else ``None``.

        Derived from the path alone, never kind-gated: a directory named
        ``foo.bar/`` carries ``ext = "bar"`` (POSIX parity).
        """
        return extract_extension(self)

    @property
    def is_meta(self) -> bool:
        """Whether this path is under the reserved ``/.vfs`` tree."""
        return is_meta_path(self)

    @property
    def depth(self) -> int:
        """Segment depth: 0 for the root, else the path's segment count."""
        return 0 if self == "/" else str(self).count("/")

    @property
    def is_mutable_target(self) -> bool:
        """Namespace-grammar half of writability — NOT a permission check.

        ``/``, the ``/.vfs`` root and every path beneath it, the four
        root views (``/dev``, ``/mcp``, ``/proc``, ``/trash``)
        and paths beneath them, and paths longer than
        ``MAX_STORED_PATH_LENGTH`` (which leave no room for ``TRASH_ROOT``)
        are never mutable targets; every other path is. Use
        :func:`check_mutable_path` when the rejection *reason* is needed.
        """
        ok, _ = check_mutable_path(self)
        return ok

    def joinpath(self, *segments: str) -> Path:
        """Combine this path with one or more segments, re-gating the result.

        Mirrors :meth:`pathlib.PurePath.joinpath`: relative segments extend the
        path; an absolute segment resets it. ``str.join`` is left untouched —
        joining is named, not bolted onto the separator method. Also available as
        the ``/`` operator for a single segment.
        """
        return Path(posixpath.join(self, *segments))

    def __truediv__(self, segment: str) -> Path:
        """``path / "sub"`` — pathlib-style sugar for joining one segment."""
        return self.joinpath(segment)

    def with_mount(self, mount: str) -> Path:
        """Re-root this mount-local path under *mount* (local → global).

        The outbound half of routing; inverse of :meth:`without_mount`. *mount*
        is gated first, so ``/mnt/foo/`` and ``mnt/foo`` behave alike; a root
        mount is the identity. Both sides are canonical and canonical-absolute
        concatenation is canonical, so the result is branded directly — except
        length, the one invariant concatenation can break, which is checked
        explicitly. Raises ``ValueError`` on overflow; the router's rebase seam
        converts that into a classified per-row error (see ``Rows.with_mount``).
        """
        mount = Path(mount)
        if rebase_overflows(mount, self):
            msg = (
                f"Rebased path too long (max {MAX_PATH_LENGTH} bytes): "
                f"mount {mount!r} + local path of {byte_length(self)} bytes"
            )
            raise ValueError(msg)
        if mount == "/":
            return self
        if self == "/":
            return mount
        return Path._brand(mount + self)

    def without_mount(self, mount: str) -> Path:
        """Strip the leading *mount* prefix (global → local).

        The inbound half of routing; inverse of :meth:`with_mount`. *mount* is
        gated first; the match is boundary-aware (``/mnt/foo`` is not within
        ``/mnt/foobar``); a root mount is the identity. Raises if this path is
        not under *mount* — that is a routing bug, not a slice. Stripping a
        canonical prefix from a canonical path only shortens it, so the result
        is branded directly — no length guard needed.
        """
        mount = Path(mount)
        if mount == "/":
            return self
        if self == mount:
            return Path._brand("/")
        if not self.startswith(mount + "/"):
            msg = f"Path {self!r} is not within mount {mount!r}"
            raise ValueError(msg)
        return Path._brand(self[len(mount) :])

    @classmethod
    def __get_pydantic_core_schema__(
        cls,
        source_type: type,
        handler: GetCoreSchemaHandler,
    ) -> CoreSchema:
        # A branded instance is canonical by construction and passes through
        # untouched; anything else validates-and-coerces through the one gate.
        return core_schema.no_info_wrap_validator_function(
            _passthrough_or_gate(cls),
            core_schema.str_schema(),
        )


class LocalAfter(NamedTuple):
    """A listing key seen from one mount: where that mount's page starts.

    ``state`` is ``"start"`` when every path in the mount follows the key,
    ``"key"`` when the key lies in the mount, and ``"past"`` when no path
    in the mount follows it. ``key`` is the key in the mount's own
    coordinates, and it is set only in the ``"key"`` state.
    """

    state: Literal["start", "key", "past"]
    key: Path | None


def local_after(after: Path | None, mount: str) -> LocalAfter:
    """Return the listing key ``after`` in the coordinates of the mount at ``mount``.

    Paths sort in byte order, so the paths beneath a mount ``/m`` are one
    run, from ``/m/`` up to ``/m0``, ``0`` being the byte after ``/``. A
    key below that run starts the mount, a key in it is stripped of the
    mount's path, and a key above it means the mount has nothing more to
    give. A key equal to ``/m`` starts the mount, because the row at the
    mount point itself is not inside it. The root mount is the identity.
    """
    if after is None:
        return LocalAfter("start", None)
    if mount == "/":
        return LocalAfter("key", after)
    if after.startswith(mount + "/"):
        return LocalAfter("key", Path._brand(after[len(mount) :]))
    if after < mount + "/":
        return LocalAfter("start", None)
    return LocalAfter("past", None)


def local_after_trash(after: Path | None, mount: str) -> LocalAfter:
    """Return a face trash listing key ``after`` in the seam trash coordinates of the mount at ``mount``.

    A face trash key names ``/trash/<whole>``. When *after* lies outside
    ``/trash``, it starts the mount if it sorts before ``/trash/`` and is
    ``"past"`` otherwise.
    """
    if after is None:
        return LocalAfter("start", None)
    whole = strip_face_trash_head(after)
    if whole is None:
        return LocalAfter("start", None) if after < TRASH_VIEW + "/" else LocalAfter("past", None)
    if mount == "/":
        if whole == "/":
            return LocalAfter("start", None)
        while byte_length(whole) > MAX_STORED_PATH_LENGTH:
            whole = whole.parent_dir
        return LocalAfter("key", Path(trash_path_of(whole)))
    local = local_after(whole, mount)
    if local.state == "key":
        assert local.key is not None
        return LocalAfter("key", Path(trash_path_of(local.key)))
    return local


class ResolvedPath(NamedTuple):
    """Outcome of the path gate: a canonical path, or a rejection reason."""

    path: Path | None
    error: str | None


def resolve_path(path: str, *, mutation: bool = False, verb: str | None = None) -> ResolvedPath:
    """Turn a caller-supplied path into a canonical internal path.

    The single gate every caller-supplied path passes before it reaches
    routing or storage. Normalizes once, then validates the canonical form;
    ``mutation=True`` additionally authorizes the write (rejecting the root,
    the ``/.vfs`` meta root and every path beneath it outside the trash
    view, and the four root views except ``restore`` and ``destroy`` beneath
    ``/trash``) for *verb*, the mutation the path serves:
    only a verb of :data:`TRASH_TARGET_VERBS` may name a path beneath the
    trash view's head, and with no verb none may. Returns the canonical path, or an error
    reason with ``path=None``. Never raises — non-``str`` input is reported as
    a rejection, not a ``TypeError``.

    Idempotent on branded input: a :class:`Path` is canonical and validated by
    construction, so it passes through unchanged (making ``Path(p)`` an
    identity) — only the mutation authorization still runs.
    """
    if isinstance(path, Path):
        if mutation:
            ok, reason = check_mutable_path(path, verb=verb)
            if not ok:
                return ResolvedPath(None, reason)
        return ResolvedPath(path, None)
    if not isinstance(path, str):
        return ResolvedPath(None, f"Path must be a string, got {type(path).__name__}")
    canonical = normalize_path(path)
    valid, reason = validate_path(canonical)
    if not valid:
        return ResolvedPath(None, reason)
    # Stamp the validated string; Path(canonical) would re-enter the gate.
    branded = Path._brand(canonical)
    if mutation:
        ok, reason = check_mutable_path(branded, verb=verb)
        if not ok:
            return ResolvedPath(None, reason)
    return ResolvedPath(branded, None)


# ---------------------------------------------------------------------------
# Relative path gate
# ---------------------------------------------------------------------------


class RelativePath(str):
    """A relative path that has passed the gate: canonical, contained, safe to join.

    The relative counterpart of :class:`Path`. A ``str`` subclass holding a
    forward-slash path with *no* leading slash and *no* ``.``/``..`` segments, so
    joining it onto any absolute :class:`Path` can only descend — it can never
    reset to an absolute root (an absolute right-hand side resets the join) nor
    climb out (``..`` clamps silently). Construction canonicalizes (NFC-folds,
    strips per-segment whitespace, drops ``.`` and empty segments) and raises
    ``ValueError`` on an absolute input, a ``..`` segment, an over-long
    segment/path, or a forbidden character.

    Use it wherever a path is addressed *relative to* a known root — a skill's
    bundled files, an archive member: the badge certifies the value is safe to
    feed to :meth:`Path.joinpath`. Derived strings (slicing, ``+``) return plain
    ``str``; re-mint via the constructor when the badge is needed back.
    """

    __slots__ = ()

    def __new__(cls, value: str) -> RelativePath:
        resolved = resolve_relative_path(value)
        if resolved.path is None:
            raise ValueError(resolved.error)
        return resolved.path

    @classmethod
    def _brand(cls, canonical: str) -> RelativePath:
        """Stamp an already-canonical string as a ``RelativePath`` without re-validating.

        The single unchecked construction site; only :func:`resolve_relative_path`
        calls it, on a string it has just normalized and validated.
        """
        return str.__new__(cls, canonical)

    @property
    def name(self) -> str:
        """Leaf segment (mirrors :attr:`Path.name`)."""
        return posixpath.basename(self)

    @classmethod
    def __get_pydantic_core_schema__(
        cls,
        source_type: type,
        handler: GetCoreSchemaHandler,
    ) -> CoreSchema:
        # A branded instance is canonical by construction and passes through
        # untouched; anything else validates-and-coerces through the one gate.
        return core_schema.no_info_wrap_validator_function(
            _passthrough_or_gate(cls),
            core_schema.str_schema(),
        )


class ResolvedRelativePath(NamedTuple):
    """Outcome of the relative-path gate: a canonical relative path, or a rejection reason."""

    path: RelativePath | None
    error: str | None


def resolve_relative_path(path: str) -> ResolvedRelativePath:
    """Turn a caller-supplied relative path into a canonical, contained path.

    The single gate every relative path passes before it is joined onto a root.
    Normalizes once, then validates the canonical form; an absolute input is a
    category error, rejected up front (it would reset the join and discard the
    root). Returns the canonical relative path, or an error reason with
    ``path=None``. Never raises — non-``str`` input is reported as a rejection,
    not a ``TypeError``.
    """
    if not isinstance(path, str):
        return ResolvedRelativePath(None, f"Path must be a string, got {type(path).__name__}")
    if path.startswith("/"):
        return ResolvedRelativePath(None, f"Relative path must not be absolute: {path!r}")
    canonical = normalize_relative_path(path)
    valid, reason = validate_relative_path(canonical)
    if not valid:
        return ResolvedRelativePath(None, reason)
    return ResolvedRelativePath(RelativePath._brand(canonical), None)


# ---------------------------------------------------------------------------
# Normalization and validation
# ---------------------------------------------------------------------------


def normalize_path(path: str) -> str:
    """Normalize a virtual filesystem path.

    A pure, idempotent, single-pass transform: NFC-folds Unicode, makes the path
    absolute, strips per-segment whitespace, and drops empty/``.`` segments while
    resolving ``..`` (clamped at the root). Surrounding whitespace on a segment is
    insignificant, so ``/a/ b `` and ``/a/b`` collapse to the same canonical path.
    Always returns a normalized path; structural rejection is the separate job of
    :func:`validate_path`.
    """
    if not path:
        return "/"
    resolved: list[str] = []
    for raw in unicodedata.normalize("NFC", path).split("/"):
        segment = raw.strip()
        if not segment or segment == ".":
            continue
        if segment == "..":
            if resolved:
                resolved.pop()
            continue
        resolved.append(segment)
    return "/" + "/".join(resolved)


def byte_length(text: str) -> int:
    """UTF-8 bytes of *text* — the denomination of every path limit."""
    return len(text.encode())


def rebase_overflows(mount: str, local: str) -> bool:
    """True when rebasing *local* under *mount* would exceed the path limit.

    The one owner of the rebase-overflow rule: a root on either side is
    an identity rebase and overflows only if the other side already
    exceeds ``MAX_PATH_LENGTH``; otherwise the concatenation must fit
    ``MAX_PATH_LENGTH`` bytes.
    """
    if mount == "/":
        return byte_length(local) > MAX_PATH_LENGTH
    if local == "/":
        return byte_length(mount) > MAX_PATH_LENGTH
    return byte_length(mount) + byte_length(local) > MAX_PATH_LENGTH


def validate_path(path: str) -> tuple[bool, str]:
    """Check the structural correctness of a path, returning ``(ok, reason)``.

    Rejects null bytes, control characters, lone surrogates, invisible
    bidi/zero-width/format characters, over-length paths, and over-length
    segments. Expects a :func:`normalize_path`-d path so the checks apply to
    the canonical form that gets stored (the gate normalizes before calling).
    """
    reason = _forbidden_char_reason(path)
    if reason is not None:
        return False, f"Path contains {reason}"

    if byte_length(path) > MAX_PATH_LENGTH:
        return False, f"Path too long (max {MAX_PATH_LENGTH} bytes)"

    if path == "/":
        return True, ""

    for segment in path.split("/")[1:]:
        if byte_length(segment) > MAX_SEGMENT_LENGTH:
            return False, f"Path segment too long (max {MAX_SEGMENT_LENGTH} bytes): '{segment[:40]}...'"

    return True, ""


def normalize_relative_path(path: str) -> str:
    """Normalize a relative path.

    A pure, idempotent transform mirroring :func:`normalize_path` without
    absolutizing: NFC-folds Unicode, strips per-segment whitespace, and drops
    empty and ``.`` segments. ``..`` is *preserved* — there is no root to clamp
    it against, so :func:`validate_relative_path` rejects it. The result carries
    no leading slash; structural rejection is the separate job of
    :func:`validate_relative_path`.
    """
    segments = [segment.strip() for segment in unicodedata.normalize("NFC", path).split("/")]
    return "/".join(segment for segment in segments if segment and segment != ".")


def validate_segment(value: str, label: str) -> str:
    """Validate that *value* is a safe, non-empty, single path segment.

    Rejects empties, ``/``, the traversal names ``.``/``..``, and the same
    null/control/surrogate/format characters :func:`validate_path` rejects — so a
    segment a builder embeds can never re-point the path or fail the gate later.
    """
    if not value or not value.strip():
        msg = f"{label} must not be empty"
        raise ValueError(msg)
    if "/" in value:
        msg = f"{label} must not contain '/': {value}"
        raise ValueError(msg)
    if value in {".", ".."}:
        msg = f"{label} must not be '.' or '..': {value}"
        raise ValueError(msg)
    reason = _forbidden_char_reason(value)
    if reason is not None:
        msg = f"{label} contains {reason}"
        raise ValueError(msg)
    return value


def validate_relative_path(path: str) -> tuple[bool, str]:
    """Check the structural correctness of a canonical relative path.

    Rejects the empty path, ``..`` segments (which would climb out of the join
    root), over-length paths and segments, and the same null/control/surrogate/
    format characters :func:`validate_path` rejects. Expects a
    :func:`normalize_relative_path`-d path (the gate normalizes before calling).
    """
    if not path:
        return False, "Relative path must not be empty"
    reason = _forbidden_char_reason(path)
    if reason is not None:
        return False, f"Path contains {reason}"
    if byte_length(path) > MAX_PATH_LENGTH:
        return False, f"Path too long (max {MAX_PATH_LENGTH} bytes)"
    for segment in path.split("/"):
        if segment == "..":
            return False, "Relative path must not contain '..' segments"
        if byte_length(segment) > MAX_SEGMENT_LENGTH:
            return False, f"Path segment too long (max {MAX_SEGMENT_LENGTH} bytes): '{segment[:40]}...'"
    return True, ""


# ---------------------------------------------------------------------------
# Root views and seam addresses
# ---------------------------------------------------------------------------


def _first_segment(canonical: str) -> str | None:
    """Return the first path segment of a canonical leading-slash path, or ``None``."""
    if len(canonical) <= 1 or canonical[0] != "/":
        return None
    return canonical.split("/", 2)[1]


def reserved_root_name(path: Path) -> str | None:
    """Return the reserved root name *path* lies at or beneath, or ``None``.

    Only the first segment from the root of the file system counts, so
    ``/bin/publish`` returns ``"bin"`` while ``/data/bin/publish`` and
    ``/binx`` return ``None``.
    """
    first = _first_segment(path)
    return first if first in RESERVED_ROOT_NAMES else None


def view_name(path: Path) -> str | None:
    """Return the root view name *path* lies at or beneath, or ``None``.

    True only for the four views the router answers (``dev``, ``mcp``, ``proc``,
    ``trash``) at the root of the file system; ``/bin`` is a directory of the root storage.
    """
    first = _first_segment(path)
    return first if first in VIEW_ROOT_NAMES else None


def view_root_of(path: Path) -> Path | None:
    """Return the branded root path of the view *path* lies at or beneath, or ``None``."""
    name = view_name(path)
    return None if name is None else Path._brand(f"/{name}")


def view_write_refusal(name: str) -> str:
    """The one wording of a mutation refused at or beneath the root view *name*, ``"trash"`` for ``/trash``."""
    return f"Cannot write beneath '/{name}': vfs serves what is there"


def resolve_seam_address(path: Path) -> ResolvedPath:
    """Resolve *path* to its root-storage seam address under ``/.vfs`` when it lies in ``/mcp``.

    Non-raising counterpart to :func:`seam_address` for callers that surface
    overlong seam translations as ``invalid`` errors instead of raising.
    """
    if view_name(path) in _SEAM_VIEW_NAMES:
        return resolve_path(METADATA_ROOT + path)
    return ResolvedPath(path=path, error=None)


def seam_address(path: str) -> Path:
    """Map a face address beneath ``/mcp`` to its root-storage seam address beneath ``/.vfs``.

    ``/mcp/gh/tools/x`` maps to ``/.vfs/mcp/gh/tools/x``. Every other path, ``/bin/publish`` among them,
    returns itself unchanged as a :class:`Path`.
    """
    canonical = path if isinstance(path, Path) else Path(path)
    first = view_name(canonical)
    if first in _SEAM_VIEW_NAMES:
        return Path(METADATA_ROOT + canonical)
    return canonical


def face_address(path: str) -> Path:
    """Map a root-storage seam address beneath ``/.vfs/mcp`` back to its face address.

    Inverse of :func:`seam_address`. ``/.vfs/mcp/gh/tools/x`` maps to ``/mcp/gh/tools/x``. Every other
    path, ``/.vfs/trash/...`` among them, returns itself unchanged as a :class:`Path`.
    """
    canonical = path if isinstance(path, Path) else Path(path)
    if not canonical.startswith(METADATA_ROOT + "/"):
        return canonical
    rest = canonical[len(METADATA_ROOT) :]
    if _first_segment(rest) in _SEAM_VIEW_NAMES:
        return Path._brand(rest)
    return canonical


def is_face_trash_path(value: str) -> bool:
    """Whether *value* is the face trash head ``/trash`` or lies beneath it."""
    return value == TRASH_VIEW or value.startswith(TRASH_VIEW + "/")


def strip_face_trash_head(value: Path) -> Path | None:
    """The live path a face trash address names — ``/`` for ``/trash`` — or ``None`` outside ``/trash``."""
    if value == TRASH_VIEW:
        return ROOT
    if value.startswith(TRASH_VIEW + "/"):
        return Path._brand(value[len(TRASH_VIEW) :])
    return None


def face_trash_path_of(whole: str) -> str:
    """The face trash address of a global live path *whole*: ``/data/c.md`` becomes ``/trash/data/c.md``."""
    return TRASH_VIEW if whole == "/" else TRASH_VIEW + whole


def trash_address(seam: str, mount: str = "/") -> Path:
    """Map a mount-local seam trash path on *mount* to its face address beneath ``/trash``.

    Inverse of :func:`seam_trash_address`. ``/.vfs/trash`` on ``/`` maps to
    ``/trash``, ``/.vfs/trash`` on ``/data`` maps to ``/trash/data``, and
    ``/.vfs/trash/c.md`` on ``/data`` maps to ``/trash/data/c.md``. Any path
    outside ``/.vfs/trash`` returns itself unchanged as a :class:`Path`.
    """
    canonical = seam if isinstance(seam, Path) else Path(seam)
    stored = strip_trash_head(canonical)
    if stored is None:
        return canonical
    mount_path = mount if isinstance(mount, Path) else Path(mount)
    whole = Path._brand(stored).with_mount(mount_path)
    return Path(face_trash_path_of(whole))


def seam_trash_address(face: str, mount: str = "/") -> Path:
    """Map a face trash path owned by *mount* to its mount-local seam trash address beneath ``/.vfs/trash``.

    Inverse of :func:`trash_address`. ``/trash`` on ``/`` maps to ``/.vfs/trash``,
    ``/trash/data`` on ``/data`` maps to ``/.vfs/trash``, and ``/trash/data/c.md``
    on ``/data`` maps to ``/.vfs/trash/c.md``. Any path outside ``/trash`` returns
    itself unchanged as a :class:`Path`.
    """
    canonical = face if isinstance(face, Path) else Path(face)
    whole = strip_face_trash_head(canonical)
    if whole is None:
        return canonical
    mount_path = mount if isinstance(mount, Path) else Path(mount)
    local = whole.without_mount(mount_path)
    return Path(trash_path_of(local))


def rebase_face_overflows(mount: Path, local: Path) -> bool:
    """Whether rebasing *local* onto *mount* (mapping seam trash to ``/trash``) overflows the addressable bound.

    For seam trash paths, the global stored path must fit ``MAX_STORED_PATH_LENGTH``
    so face addressing, root-level paging keys, and restore targets all remain
    addressable within ``MAX_PATH_LENGTH``.
    """
    if is_trash_path(local):
        stored = strip_trash_head(local)
        assert stored is not None
        mount_len = 0 if mount == "/" else byte_length(mount)
        stored_len = 0 if stored == "/" else byte_length(stored)
        return mount_len + stored_len > MAX_STORED_PATH_LENGTH
    return rebase_overflows(mount, local)


def is_seam_view_path(value: str) -> bool:
    """Whether *value* is a root-storage seam view address beneath ``/.vfs/mcp``."""
    if not value.startswith(METADATA_ROOT + "/"):
        return False
    return _first_segment(value[len(METADATA_ROOT) :]) in _SEAM_VIEW_NAMES


def rebase_face_path(local: Path, mount: Path) -> Path:
    """Re-root mount-local *local* under *mount*, mapping seam trash and root seam views to face addresses."""
    if is_trash_path(local):
        return trash_address(local, mount)
    if mount == "/":
        return face_address(local)
    return local.with_mount(mount)


def unrebase_face_path(path: Path, mount: Path) -> Path:
    """Strip *mount* from a face *path*, inverting :func:`rebase_face_path` for live and trash paths.

    Root seam-view translation (``/.vfs/mcp/...`` to ``/mcp/...``) is outbound-only so face tool paths stay
    unchanged under ``without_mount("/")``.
    """
    whole = strip_face_trash_head(path)
    if whole is not None and (mount == "/" or whole == mount or whole.startswith(mount + "/")):
        return seam_trash_address(path, mount)
    return path.without_mount(mount)


# ---------------------------------------------------------------------------
# Namespace helpers
# ---------------------------------------------------------------------------


def compute_parent_dir(path: Path) -> Path:
    """Return the literal parent directory used by the projected namespace."""
    if isinstance(path, Path):
        if path == ROOT:
            return ROOT
        sep = path.rfind("/")
        return ROOT if sep == 0 else Path._brand(path[:sep])
    return split_path(path).directory


def parse_kind(path: Path) -> ObjectKind:
    """Detect ``file`` or ``directory`` from a canonical path.

    Structural spots classify ``directory`` outright — the root and the
    ``/.vfs`` meta root — since their dotted names must not fall into the name
    lottery. Everything else, including paths beneath ``/.vfs``, takes the
    ordinary rules: dotted or well-known extensionless leaves are files, the
    rest directories.

    Takes a :class:`Path` (canonical by construction) and does not re-normalize.
    """
    if is_reserved_directory(path):
        return "directory"

    name = "" if path == ROOT else path[path.rfind("/") + 1 :]
    if not name:
        return "directory"

    if name.startswith("."):
        return "file"

    dot = name.rfind(".")
    if dot > 0:
        return "file"

    if name.lower() in _EXTENSIONLESS_FILES_LOWER:
        return "file"

    return "directory"


def is_reserved_directory(path: Path) -> bool:
    """Whether *path* is a structurally-directory reserved spot.

    True for the root and the ``/.vfs`` meta root alone. These classify
    ``directory`` regardless of their leaf's shape, and content aimed at them
    is a caller error rather than a reclassify-to-file.
    """
    return path in {"/", METADATA_ROOT}


def extract_extension(path: Path) -> str | None:
    """Return the lowercased trailing file extension, or ``None``.

    Takes a canonical :class:`Path`; the return is an extension, not a
    path. A leading dot is not an extension marker: a pure dotfile name
    (``.txt``) carries no extension.
    """
    name = "" if path == ROOT else path[path.rfind("/") + 1 :]
    if not name:
        return None
    dot = name.rfind(".")
    if dot <= 0:
        return None
    return normalize_extension(name[dot + 1 :])


def normalize_extension(text: str) -> str | None:
    """The one extension law: lowercased *text*, or ``None`` when empty or >32 chars.

    Every producer of a stored or derived extension value runs through
    here, so comparisons against the ``ext`` column can never drift.
    """
    ext = text.lower()
    if not ext or len(ext) > 32:
        return None
    return ext


def normalize_ext_channel(ext: Iterable[str]) -> frozenset[str]:
    """The ext-channel law: each member dot-stripped, then lowercased.

    Callers spell channel members as ``"py"``, ``".py"``, or ``".PY"``;
    comparisons run against path-derived extensions, so members fold to
    the same case law. Distinct from :func:`normalize_extension`, the
    stored-column law: the channel keeps the empty member — ``("",)``
    and ``(".",)`` select extensionless names — where the column law
    refuses empties.
    """
    return frozenset(member.lstrip(".").lower() for member in ext)


class SplitPath(NamedTuple):
    """A canonical path decomposed into its directory and leaf name."""

    directory: Path
    name: str


def split_path(path: Path) -> SplitPath:
    """Split a path into ``(directory, name)``, the directory re-minted as ``Path``."""
    if path == ROOT:
        return SplitPath(ROOT, "")
    if isinstance(path, Path):
        sep = path.rfind("/")
        return SplitPath(ROOT if sep == 0 else Path._brand(path[:sep]), path[sep + 1 :])
    directory, name = posixpath.split(path)
    return SplitPath(Path(directory), name)


def is_meta_path(path: Path) -> bool:
    """Return whether *path* lies within the reserved ``/.vfs`` tree.

    Takes a canonical :class:`Path` and does not re-normalize.
    """
    return _under_meta_root(path)


def parent_of(path: str) -> str:
    """Return the directory that holds *path*, as plain text. The root is its own parent."""
    return path[: path.rfind("/")] or ROOT


def is_within(path: str, directory: str) -> bool:
    """Whether *path* is *directory* or beneath it, as plain text. ``/d-x`` is not within ``/d``."""
    return path == directory or path.startswith(directory + "/")


def beneath_tmp(path: str) -> bool:
    """Whether *path* addresses ``/tmp`` or a path beneath it; a trash path is judged at the path it addresses.

    ``/.vfs/trash/tmp/ann/s1`` is beneath ``/tmp``. ``/tmp-x`` and ``/tmp0`` are not.
    """
    stored = address_of(path).stored
    return stored == TMP_ROOT or stored.startswith(TMP_ROOT + "/")


def beneath_home(path: str) -> bool:
    """Whether *path* addresses ``/home`` or a path beneath it; a trash path is judged at the path it addresses."""
    stored = address_of(path).stored
    return stored == HOME_ROOT or stored.startswith(HOME_ROOT + "/")


def is_trash_path(value: str) -> bool:
    """Whether a canonical path string is the trash view's head or lies beneath it.

    The view's address space: nothing is stored there. A read through it
    addresses the tombstoned rows at the path under the head; a write
    into it is refused, because there is no trash to write into.
    """
    return value == TRASH_ROOT or value.startswith(TRASH_ROOT + "/")


def strip_trash_head(value: str) -> str | None:
    """The path a trash-view address names — ``/`` for the head itself — or ``None`` outside the view.

    ``/.vfs/trash/d/f.md`` addresses the tombstoned row at ``/d/f.md``;
    ``/.vfs/trash`` addresses every tombstoned root.
    """
    if value == TRASH_ROOT:
        return "/"
    if value.startswith(TRASH_ROOT + "/"):
        return value[len(TRASH_ROOT) :]
    return None


def trash_path_of(stored: str) -> str:
    """The trash path a deleted row stored at *stored* reports: ``/d/f.md`` reports ``/.vfs/trash/d/f.md``."""
    return TRASH_ROOT if stored == "/" else TRASH_ROOT + stored


class Address(NamedTuple):
    """Where a path or pattern's row sits, and which side of the tombstone it addresses.

    The one resolution of the trash view: ``/.vfs/trash/d/f.md`` addresses
    the tombstoned row stored at ``/d/f.md``, every other value the live
    row at itself. ``meta`` is the liveness class's other half — whether
    the stored path lies in the reserved meta subtree.
    """

    stored: str
    trashed: bool

    @property
    def meta(self) -> bool:
        return _under_meta_root(self.stored)

    @property
    def holds_trash_head(self) -> bool:
        """Whether the trash view's head lies at or beneath the addressed path.

        True for the root, for the head itself, and for a live proper
        ancestor of the head (``/.vfs``); a tombstoned path lies beneath
        the head and never holds it. The subtree of such a path is not
        the rows of one side of the tombstone: text joined beneath it
        can enter the view, name the bare head, or leave no remainder at
        all, so a scope reads it joined with each pattern as one
        pattern, never as a root with a remainder judged apart.
        """
        return self.stored == "/" or (not self.trashed and TRASH_ROOT.startswith(self.stored + "/"))


def address_of(value: str) -> Address:
    """A value under the trash head names the tombstoned row at the path beneath it; any other names a live row."""
    rest = strip_trash_head(value)
    return Address(value, False) if rest is None else Address(rest, True)


def check_mutable_path(path: Path, *, verb: str | None = None) -> tuple[bool, str]:
    """Check that *path* is a mutable target, returning ``(ok, reason)``.

    A namespace-grammar check, not a permission check: the root is
    refused, then the reserved-space rules of :func:`check_reserved_path`
    apply, so nothing beneath ``/.vfs`` outside the trash view and nothing
    at or beneath the four root views (except ``restore`` and ``destroy``
    beneath ``/trash``) is a target. Creating verbs (``write``, ``mkdir``,
    and untagged write targets) also require
    ``byte_length(path) <= MAX_STORED_PATH_LENGTH`` so that deleting the
    entry always produces a valid trash path within ``MAX_PATH_LENGTH``.
    Whether the caller *may* mutate is the principal-permission layer's
    concern, not this check's.
    """
    if path == "/":
        return False, "Cannot mutate root path"
    ok, reason = check_reserved_path(path, verb=verb)
    if not ok:
        return False, reason
    if verb in _CREATING_VERBS and byte_length(path) > MAX_STORED_PATH_LENGTH:
        return (
            False,
            f"Path too long to store (max {MAX_STORED_PATH_LENGTH} bytes, reserving room for its trash address)",
        )
    return True, ""


def check_reserved_path(
    path: Path, *, head_ok: bool = True, verb: str | None = None, at_root: bool = True
) -> tuple[bool, str]:
    """The reserved-space half of the mutation grammar, returning ``(ok, reason)``.

    The ``/.vfs`` meta root itself is refused, and so is every path
    beneath it outside the trash view: vfs keeps that tree for what it
    serves, and no verb writes there. Every path beneath the trash
    view's head, a view over deleted rows and never a place a write
    lands, is refused unless *verb* is one of :data:`TRASH_TARGET_VERBS`,
    which name a deleted row by its trash path. A ``restore`` writes a
    live row at the path its trash path names, so one that names a row
    at or beneath ``/.vfs`` (or at or beneath a root view when *at_root*
    holds) is refused as a write there is; a ``destroy`` of the same row
    writes nothing live and passes. The head itself passes only while
    *head_ok* holds — ``destroy`` addresses it, nothing else may.

    When *at_root* is true (a path from the root of the file system),
    each of the four root views (``/dev``, ``/mcp``, ``/proc``, ``/trash``)
    and every path beneath one is refused too, except
    ``restore`` and ``destroy`` beneath ``/trash`` and ``destroy`` at
    ``/trash`` while *head_ok* holds. Inside a mount (*at_root* false),
    those names are ordinary and only ``/.vfs`` is refused.
    """
    if path == METADATA_ROOT:
        return False, "Cannot mutate reserved metadata root '/.vfs'"
    if path == TRASH_ROOT and not head_ok:
        return False, f"Cannot mutate the trash view's head '{TRASH_ROOT}'"
    if path.startswith(TRASH_ROOT + "/") and verb not in TRASH_TARGET_VERBS:
        return False, f"Cannot mutate the trash view beneath '{TRASH_ROOT}'"
    stored = strip_trash_head(path)
    restores_beneath = verb == "restore" and stored is not None and _under_meta_root(stored)
    if restores_beneath or (path.startswith(METADATA_ROOT + "/") and stored is None):
        return False, f"Cannot mutate beneath the reserved tree '{METADATA_ROOT}'"
    if at_root and verb == "restore" and stored is not None and (inner := _first_segment(stored)) in VIEW_ROOT_NAMES:
        return False, view_write_refusal(inner)
    if at_root and (view := view_name(path)) is not None:
        if view == "trash":
            if path == "/trash":
                if verb == "destroy" and head_ok:
                    return True, ""
                return False, view_write_refusal("trash")
            if verb in TRASH_TARGET_VERBS:
                rest = path[len("/trash") :]
                if verb == "restore" and _under_meta_root(rest):
                    return False, f"Cannot mutate beneath the reserved tree '{METADATA_ROOT}'"
                if verb == "restore" and (inner := _first_segment(rest)) in VIEW_ROOT_NAMES:
                    return False, view_write_refusal(inner)
                return True, ""
        return False, view_write_refusal(view)
    return True, ""


def check_target_path(path: Path, *, verb: str, at_root: bool = False) -> tuple[bool, str]:
    """The reserved-space and stored-length rules for *verb*'s target, returning ``(ok, reason)``.

    :func:`check_reserved_path`, the head passing for ``destroy`` alone,
    ``destroy``'s own address (the trash view's head or a trash path
    beneath it, and nothing else, so no address of a live row reaches it),
    and ``MAX_STORED_PATH_LENGTH`` for creating verbs so stored rows stay
    addressable once deleted. *at_root* defaults to ``False`` because most
    callers pass a mount-local path, where the root's view names are ordinary.
    """
    if verb == "destroy" and not is_trash_path(path):
        return False, DESTROY_ADDRESS
    ok, reason = check_reserved_path(path, head_ok=verb == "destroy", verb=verb, at_root=at_root)
    if not ok:
        return False, reason
    if verb in _CREATING_VERBS and byte_length(path) > MAX_STORED_PATH_LENGTH:
        return (
            False,
            f"Path too long to store (max {MAX_STORED_PATH_LENGTH} bytes, reserving room for its trash address)",
        )
    return True, ""


def check_mount_target_path(rel: Path, mount: Path, *, verb: str) -> tuple[bool, str]:
    """Check mount-local *rel* on *mount* for *verb*, wording a refusal at the trash view as the face says it.

    The one owner of face-worded target refusals shared by single-mount gating
    and cross-mount copy gating, so ``'/.vfs/trash'`` never leaks out of a face.
    A mutation refused at a trash view's head or beneath it, every mount's
    head under ``/trash`` included, takes :func:`view_write_refusal`'s words
    for ``/trash``, the words the face's own grammar gives such a path.
    """
    ok, reason = check_target_path(rel, verb=verb, at_root=mount == ROOT)
    if ok or not is_trash_path(rel):
        return ok, reason
    if rel == TRASH_ROOT or verb not in TRASH_TARGET_VERBS:
        return False, view_write_refusal("trash")
    return False, reason


def absolute_from_cwd(cwd: str, path: str) -> str:
    """Resolve *path* against *cwd* into an absolute POSIX path without calling the path gate."""
    return "/" + posixpath.normpath(posixpath.join(cwd, path)).lstrip("/")


# ---------------------------------------------------------------------------
# The owner's segment and a caller's home
# ---------------------------------------------------------------------------


def owner_segment(owner_id: str) -> str:
    """Return ``owner_id`` written as one segment of a path, so that two owner ids never give one segment.

    The rule has three steps, and the first that gives a segment a path keeps byte for byte is
    the answer.

    1. The readable form. An ASCII letter or digit and each of ``-``, ``.``, ``_``, ``@``, ``:``
       and ``+`` is kept, and so is every character above ASCII. A ``.`` in first place is not
       kept. Every other character is written as ``%`` and two upper-case hex digits for each
       byte of its UTF-8 form. ``%`` and ``=`` are never kept.
    2. The plain form, which is the same with no character above ASCII kept.
    3. ``=`` and the 64 hex digits of the SHA-256 of the id's UTF-8 bytes, for an id whose plain
       form is longer than a segment.

    A segment of the first two steps reads back to its id by percent-decoding, and only a segment
    of the third begins with ``=``. So ``ann``, ``audience:42`` and ``ada@example.com`` are their
    own segments, and ``auth0/ada`` is ``auth0%2Fada``. A session's folder and a caller's home
    are both named by it.
    """
    for readable in (True, False):
        made = _escaped(owner_id, readable=readable)
        if _kept_exactly(made):
            return made
    return _DIGEST_LEAD + hashlib.sha256(owner_id.encode("utf-8", "surrogatepass")).hexdigest()


def home_path(subject: str) -> str:
    """Return the home of the one subject *subject*: ``/home`` and its owner's segment (:func:`owner_segment`)."""
    return f"{HOME_ROOT}/{owner_segment(subject)}"


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _escaped(owner_id: str, *, readable: bool) -> str:
    """``owner_id`` with each character that is not kept written as the ``%XX`` of its UTF-8 bytes."""
    out: list[str] = []
    for index, char in enumerate(owner_id):
        kept = char in _KEPT_ASCII and not (char == "." and index == 0)
        if kept or (readable and ord(char) > _ASCII_CEILING):
            out.append(char)
        else:
            out.extend(f"%{byte:02X}" for byte in char.encode("utf-8", "surrogatepass"))
    return "".join(out)


def _kept_exactly(segment: str) -> bool:
    """Whether a path keeps ``segment`` as one segment, byte for byte."""
    if not segment or "/" in segment or len(segment) > MAX_SEGMENT_LENGTH:
        return False
    if len(segment.encode("utf-8", "surrogatepass")) > MAX_SEGMENT_LENGTH:
        return False
    whole = "/" + segment
    return validate_path(whole)[0] and normalize_path(whole) == whole


def _passthrough_or_gate(cls: type[_BrandedT]) -> Callable[[object, ValidatorFunctionWrapHandler], _BrandedT]:
    """The pydantic wrap validator for a branded str class.

    A branded instance carries its own proof of canonicality, so it is
    returned untouched — re-running the gate on every model validation
    is pure overhead. Any other input runs the inner ``str`` schema and
    then the class's full constructor gate.
    """

    def validate(value: object, handler: ValidatorFunctionWrapHandler) -> _BrandedT:
        if isinstance(value, cls):
            return value
        return cls(handler(value))

    return validate


def _forbidden_char_reason(text: str) -> str | None:
    """Return why *text* contains a forbidden code point, or ``None`` if clean.

    Shared by :func:`validate_path` and :func:`_validate_name` so a whole path and
    a single name segment reject the same null/control/surrogate/format characters.
    """
    if "\x00" in text:
        return "null bytes"
    for ch in text:
        code = ord(ch)
        if (0x01 <= code <= 0x1F) or code == 0x7F or (0x80 <= code <= 0x9F):
            return f"control character: U+{code:04X}"
        if 0xD800 <= code <= 0xDFFF:
            return f"lone surrogate: U+{code:04X}"
        if code in _FORBIDDEN_FORMAT_CHARS:
            return f"disallowed format/bidi character: U+{code:04X}"
    return None


def _under_meta_root(value: str) -> bool:
    """Whether a *canonical* string lies in the reserved ``/.vfs`` tree.

    The normalization-free str primitive behind :func:`is_meta_path`.
    """
    return value == METADATA_ROOT or value.startswith(METADATA_ROOT + "/")


# The canonical root instance — minted once, after the gate it runs through.
ROOT = Path("/")
