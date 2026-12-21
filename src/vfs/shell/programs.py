"""The builtins vfs runs itself inside a line, each a call or two of public verbs as the caller.

Each is a builtin of the shell and listed in ``/bin``: ``type grep`` prints
``grep is a shell builtin``, ``command -v grep`` prints ``grep``, and
``which grep`` prints ``/bin/grep``.

Two families share one table, :data:`PROGRAMS`. ``grep`` and ``find`` keep GNU's names and
GNU's output, and are served from the indexed verbs (:mod:`vfs.shell.served`). The verbs with no
Unix name are builtins in the shape of a GNU tool, and live here: ``glob``, ``search``,
``traverse``, ``grant``, ``revoke``, ``grants``, ``versions``, ``edit``, ``mkedge``, ``rmedge`` and
``skills``. Each takes its options as getopt takes them, prints its manual for ``--help`` and the
shell's version for ``--version``, answers a misuse with its reason, a usage line and status 2,
prints a refusal as ``name: path: reason`` with status 1, and is one call of its verb, but for
``skills``, which lists the skills its caller may read in pages of one ``glob`` and one ``read``.
The query programs print absolute paths one a line and exit 0 when they found something, 1 when
they found nothing and 2 on trouble, as ``grep`` does.

A line finds things in steps: each finding program prints paths one a line, and the next is told
to read them with ``--files-from=FILE``, where ``-`` is standard input. ``glob``, ``search``,
``traverse`` and the served ``grep`` take the option, and each listed path counts as an operand
typed in its place (:func:`~vfs.shell.invocation.listed`). A step with a list is still one call
of its verb. No program guesses that its input is a list: a program reads standard input only
when it answers :data:`~vfs.shell.invocation.READS`, and ``glob``, ``search`` and ``traverse``
refuse a pipe they were not told to read, since the answer that looks at everything would look
right and be wrong.

    $ traverse -d 2 outbound /docs/a.md     # one traverse call
    $ grep -rl TODO /docs | search 'token expiry' --files-from=-    # one grep call, one search call
"""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Final, NamedTuple

from vfs.authority import authored_provenance
from vfs.native import extension
from vfs.offload import call_offloaded, shell_pool
from vfs.ops import RUNGS, TRAVERSE_DEPTH_DEFAULT, TRAVERSE_LIMIT_DEFAULT, TRAVERSE_METHODS
from vfs.params import INT_CEILING
from vfs.paths import Path, beneath_tmp, view_name
from vfs.results import ErrorKind
from vfs.results.versions import format_diff_stats, format_iso_utc
from vfs.shell.invocation import (
    FILES_FROM,
    Out,
    Ran,
    Reads,
    absolute,
    cut_short,
    named_paths,
    quoted,
    reason,
    report,
    report_facts,
)
from vfs.shell.manuals import manual, version
from vfs.shell.served import find, grep
from vfs.skills import (
    SKILL_FRONTMATTER_BYTES,
    SKILL_MANIFEST,
    ManifestFault,
    frontmatter_unclosed,
    manifest_faults,
    manifest_head,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping

    from vfs.models import EntryRow
    from vfs.ops import Rung
    from vfs.paths import ObjectKind
    from vfs.results import Outcome, ResultError
    from vfs.shell.invocation import Caller, Invocation

_VERB_PROGRAMS: Final = (
    "glob",
    "search",
    "traverse",
    "grant",
    "revoke",
    "grants",
    "versions",
    "edit",
    "mkedge",
    "rmedge",
    "skills",
)

USAGE: Final[dict[str, str]] = {name: (manual(name) or "").splitlines(keepends=True)[0] for name in _VERB_PROGRAMS}
"""Each verb program's usage line, derived from its manual."""

UNREAD_INPUT: Final = "standard input was not read; add --files-from=- to read paths from it"
"""What a finding program prints for a pipe it was handed and not told to read; it exits 2."""

_LEVELS: Final = frozenset(rung for rung in RUNGS if rung != "none")

_CEILING_DIGITS: Final = len(str(INT_CEILING))
"""Digits of the largest count a verb takes; a count option with more significant digits is past it."""

SKILL_PAGE: Final = 100
"""The candidates ``skills`` asks ``glob`` for at once, and the manifests one of its ``read`` calls names."""

SKILL_HEAD_BYTES: Final = 8_192
"""The first bytes of a manifest ``skills`` reads; a frontmatter that runs past them is read to its bound."""


# ---------------------------------------------------------------------------
# The programs that find
# ---------------------------------------------------------------------------


async def glob(caller: Caller, asked: Invocation) -> Ran | Reads:
    """``glob [-t f|d] [-n MAX] [--files-from=FILE] PATTERN [PATH]...``: one call of the ``glob`` verb."""
    parsed = _getopt("glob", asked.words, values="tn", longs={"type": "t", "max-count": "n"}, named=(FILES_FROM,))
    if isinstance(parsed, Ran):
        return parsed
    options, operands = parsed
    if not operands:
        return _misuse("glob", "missing pattern")
    kind: ObjectKind | None = None
    if "t" in options:
        if _last(options, "t") not in ("f", "d"):
            return _misuse("glob", f"invalid type: {quoted(_last(options, 't') or '')}")
        kind = "directory" if _last(options, "t") == "d" else "file"
    count = _count(_last(options, "n"))
    if not count.valid:
        return _misuse("glob", f"invalid count: {quoted(_last(options, 'n') or '')}")
    out = Out("glob")
    roots = await _roots(caller, out, asked, options, operands[1:])
    if not isinstance(roots, _Roots):
        return roots
    result = await caller.fs.glob(
        operands[0], paths=tuple(roots.named) or None, kind=kind, max_count=count.value, authority=caller.authority
    )
    trouble = report(caller, out, "glob", result, roots.named)
    rows = sorted(str(row.path) for row in result.rows)
    for row in rows:
        out.out(f"{row}\n")
    return out.done(2 if trouble or roots.refused else 0 if rows else 1)


async def search(caller: Caller, asked: Invocation) -> Ran | Reads:
    """``search [-n LIMIT] [--files-from=FILE] QUERY [PATH]...``: one call of the ``search`` verb, best first."""
    parsed = _getopt("search", asked.words, values="n", longs={"limit": "n"}, named=(FILES_FROM,))
    if isinstance(parsed, Ran):
        return parsed
    options, operands = parsed
    if not operands:
        return _misuse("search", "missing query")
    limit = _count(_last(options, "n"))
    if not limit.valid:
        return _misuse("search", f"invalid limit: {quoted(_last(options, 'n') or '')}")
    out = Out("search")
    roots = await _roots(caller, out, asked, options, operands[1:])
    if not isinstance(roots, _Roots):
        return roots
    result = await caller.fs.search(
        operands[0],
        limit=10 if limit.value is None else limit.value,
        paths=tuple(roots.named) or None,
        authority=caller.authority,
    )
    # A ranking is cut at its recall budgets as a matter of course; only its time budget is trouble.
    trouble = report(caller, out, "search", result, roots.named, cuts="wall")
    for row in result.rows:
        out.out(f"{row.path}\n")
    # Status 1 says nothing is there, which a cut answer with no row cannot say.
    unsure = not result.rows and any(cut_short(fact) for fact in result.errors)
    return out.done(2 if trouble or roots.refused or unsure else 0 if result.rows else 1)


async def traverse(caller: Caller, asked: Invocation) -> Ran | Reads:
    """``traverse [OPTION]... METHOD [START]...``: one call of the ``traverse`` verb, nearest first.

    A start that is not there is no error of the verb's, so the starts absent from the walk's
    nodes are checked with one ``stat``, and each one it refuses is reported.
    """
    parsed = _getopt(
        "traverse",
        asked.words,
        flags="em",
        values="dtTn",
        longs={"depth": "d", "type": "t", "exclude-type": "T", "limit": "n", "minimal": "m", "edges": "e"},
        named=(FILES_FROM,),
    )
    if isinstance(parsed, Ran):
        return parsed
    options, operands = parsed
    if not operands:
        return _misuse("traverse", "missing method")
    method, starts = operands[0], operands[1:]
    if method not in TRAVERSE_METHODS:
        return _misuse("traverse", f"invalid method: {quoted(method)}")
    if not starts and FILES_FROM not in options:
        return _misuse("traverse", "missing start")
    depth: int | None = TRAVERSE_DEPTH_DEFAULT
    if "d" in options:
        raw_depth = _last(options, "d")
        hops = _count(raw_depth, zero=True)
        if raw_depth == "all":
            depth = None
        elif not hops.valid or hops.value is None:
            return _misuse("traverse", f"invalid depth: {quoted(raw_depth or '')}")
        else:
            depth = hops.value
    limit = _count(_last(options, "n"))
    if not limit.valid:
        return _misuse("traverse", f"invalid limit: {quoted(_last(options, 'n') or '')}")
    out = Out("traverse")
    roots = await _roots(caller, out, asked, options, starts)
    if not isinstance(roots, _Roots):
        return roots
    starting = list(roots.named)
    result = await caller.fs.traverse(
        method,
        None,
        starting,
        depth=depth,
        edge_types=tuple(options.get("t", ())),
        edge_types_not=tuple(options.get("T", ())),
        minimal="m" in options,
        limit=TRAVERSE_LIMIT_DEFAULT if limit.value is None else limit.value,
        authority=caller.authority,
    )
    # The walk's one cut is at the limit its line set, so the nodes are the answer asked for.
    trouble = report(caller, out, "traverse", result, roots.named, cuts="limit") or roots.refused
    nodes = {str(node.path) for node in result.nodes}
    absent = [path for path in starting if path not in nodes]
    if absent and result.success:
        there = await caller.fs.stat(None, absent, authority=caller.authority)
        trouble = report(caller, out, "traverse", there, roots.named) or trouble
    if "e" in options:
        lines = [f"{edge.source}\t{edge.type}\t{edge.target}\n" for edge in result.edges]
    else:
        lines = [f"{node.path}\n" for node in result.nodes]
    for line in lines:
        out.out(line)
    return out.done(2 if trouble else 0 if lines else 1)


# ---------------------------------------------------------------------------
# The programs that act
# ---------------------------------------------------------------------------


async def grant(caller: Caller, asked: Invocation) -> Ran:
    """``grant PATH PRINCIPAL LEVEL``: one call of the ``grant`` verb, silent when it is given."""
    parsed = _operands("grant", asked.words, ("path", "principal", "level"))
    if isinstance(parsed, Ran):
        return parsed
    path, principal, level = parsed
    if level not in _LEVELS:
        return _misuse("grant", f"invalid level: {quoted(level)}")
    target = absolute(asked.cwd, path)
    result = await caller.fs.grant(target, principal, _rung(level), authority=caller.authority)
    return _acted(caller, "grant", result, {target: path})


async def revoke(caller: Caller, asked: Invocation) -> Ran:
    """``revoke PATH PRINCIPAL``: one call of the ``revoke`` verb; a grant that is not there is no error."""
    parsed = _operands("revoke", asked.words, ("path", "principal"))
    if isinstance(parsed, Ran):
        return parsed
    path, principal = parsed
    target = absolute(asked.cwd, path)
    result = await caller.fs.revoke(target, principal, authority=caller.authority)
    return _acted(caller, "revoke", result, {target: path})


async def grants(caller: Caller, asked: Invocation) -> Ran:
    """``grants PATH``: one call of the ``grants`` verb, ``PATH PRINCIPAL LEVEL`` a line."""
    parsed = _operands("grants", asked.words, ("path",))
    if isinstance(parsed, Ran):
        return parsed
    (path,) = parsed
    target = absolute(asked.cwd, path)
    result = await caller.fs.grants(target, authority=caller.authority)
    out = Out("grants")
    if report(caller, out, "grants", result, {target: path}):
        return out.done(1)
    for held in result.grants or ():
        out.out(f"{held.path_prefix}\t{held.principal_id}\t{held.level}\n")
    return out.done(0)


async def versions(caller: Caller, asked: Invocation) -> Ran:
    """``versions [-n LIMIT] [--after=KEY] PATH``: headerless Plan 9 TSV newest first."""
    parsed = _getopt("versions", asked.words, values="n", longs={"limit": "n"}, named=("after",))
    if isinstance(parsed, Ran):
        return parsed
    options, operands = parsed
    named = _exactly("versions", operands, ("path",))
    if isinstance(named, Ran):
        return named
    limit = _count(_last(options, "n"))
    if not limit.valid:
        return _misuse("versions", f"invalid limit: {quoted(_last(options, 'n') or '')}")
    after = _last(options, "after") if "after" in options else None
    (path,) = named
    target = absolute(asked.cwd, path)
    result = await caller.fs.versions(target, after=after, limit=limit.value, authority=caller.authority)
    out = Out("versions")
    if report(caller, out, "versions", result, {target: path}):
        return out.done(1)
    for row in result.rows:
        date = format_iso_utc(row.created_at)
        actor = " ".join((row.actor or "-").split()) or "-"
        diff = format_diff_stats(row.lines_added, row.lines_removed)
        size = f"{row.size_bytes}B" if row.size_bytes is not None else "-"
        out.out(f"v{row.version}\t{date}\t{actor}\t{diff}\t{size}\n")
    if next_key := result.next_versions.get(target):
        out.err(f"versions: more: after={next_key}\n")
    return out.done(0)


async def edit(caller: Caller, asked: Invocation) -> Ran:
    """``edit [-a] PATH OLD NEW``: one call of the ``edit`` verb, silent when it applies."""
    parsed = _getopt("edit", asked.words, flags="a", longs={"all": "a"})
    if isinstance(parsed, Ran):
        return parsed
    options, operands = parsed
    named = _exactly("edit", operands, ("path", "text", "replacement"))
    if isinstance(named, Ran):
        return named
    path, old, new = named
    target = absolute(asked.cwd, path)
    result = await caller.fs.edit(target, old, new, replace_all="a" in options, authority=caller.authority)
    return _acted(caller, "edit", result, {target: path})


async def mkedge(caller: Caller, asked: Invocation) -> Ran:
    """``mkedge -t TYPE SOURCE TARGET``: one call of the ``mkedge`` verb, silent when it is made."""
    return await _edge(caller, "mkedge", asked)


async def rmedge(caller: Caller, asked: Invocation) -> Ran:
    """``rmedge -t TYPE SOURCE TARGET``: one call of the ``rmedge`` verb; an edge not there is no error."""
    return await _edge(caller, "rmedge", asked)


# ---------------------------------------------------------------------------
# Skills
# ---------------------------------------------------------------------------

_SKILL_COLUMNS: Final = frozenset({"path", "kind", "source", "size_bytes"})
_TEXT_COLUMNS: Final = frozenset({"path", "content"})

# A read refused for these is a manifest the caller may list and not read, or one deleted since its listing.
_UNSEEN: Final = (ErrorKind.permission_denied, ErrorKind.not_found)

# The embeddings, overrides and isolates that reorder text: a person and a model must be shown the same order.
_DIRECTION_FORMATTING: Final = (*range(0x202A, 0x202F), *range(0x2066, 0x206A))

# A description is one line: each control or direction character is a space before white space is joined.
_CONTROLS: Final = dict.fromkeys((*range(32), *range(127, 160), *_DIRECTION_FORMATTING), " ")


async def skills(caller: Caller, asked: Invocation) -> Ran | Reads:
    """``skills [-n MAX] [--files-from=FILE] [PATH]...``: each skill the caller may read, a page of two calls.

    A skill is a directory that holds a well-formed ``SKILL.md`` whose name is the directory's. Each
    page is one ``glob`` beneath one root and one ``read`` of the candidates' heads, both as the
    caller, and the heads are parsed in one hop to the shell's pool. With ``--check``, each path
    is judged instead, and each rule its manifest breaks is a line (:func:`_check_skills`).
    """
    parsed = _getopt("skills", asked.words, values="n", longs={"max-count": "n", "check": "check"}, named=(FILES_FROM,))
    if isinstance(parsed, Ran):
        return parsed
    options, operands = parsed
    if "check" in options:
        return await _check_skills(caller, asked, options, operands)
    count = _count(_last(options, "n"))
    if not count.valid:
        return _misuse("skills", f"invalid count: {quoted(_last(options, 'n') or '')}")
    out = Out("skills")
    roots = await _roots(caller, out, asked, options, operands)
    if not isinstance(roots, _Roots):
        return roots
    listing = _Listing(caller, out, roots.named, count.value)
    for root in [path for path, _written in roots.given] or [None]:
        if root is not None and _kept_out(root):
            continue
        if not await listing.root(root):
            break
    return out.done(2 if listing.trouble or roots.refused else 0 if listing.printed else 1)


class _Listing:
    """One line's listing of skills: what it has printed, and whether it met trouble."""

    def __init__(self, caller: Caller, out: Out, typed: dict[str, str], most: int | None) -> None:
        self.caller, self.out, self.typed, self.most = caller, out, typed, most
        self.printed = 0
        self.trouble = False

    async def root(self, root: str | None) -> bool:
        """List the skills beneath *root*, or every mount; whether the listing goes on to the next root."""
        after: str | None = None
        while True:
            page = await self.caller.fs.glob(
                SKILL_MANIFEST,
                paths=None if root is None else (root,),
                kind="file",
                after=after,
                limit=SKILL_PAGE,
                columns=_SKILL_COLUMNS,
                authority=self.caller.authority,
            )
            after = None if page.next_after is None else str(page.next_after)
            facts = [fact for fact in page.errors if after is None or not cut_short(fact)]
            if report_facts(self.caller, self.out, "skills", facts, self.typed):
                self.trouble = True
            if not await self._page(page.rows):
                return False
            if any(cut_short(fact) for fact in facts):
                return False
            if after is None:
                return True

    async def _page(self, rows: tuple[EntryRow, ...]) -> bool:
        """Print the skills of one page of candidates; whether the listing goes on."""
        candidates = {str(row.path): row for row in rows if row.source == "text" and not _kept_out(str(row.path))}
        if not candidates:
            return True
        heads = await _read_texts(self.caller, self.out, list(candidates), SKILL_HEAD_BYTES)
        if heads.cut:
            self.trouble = True
        self.trouble = self.trouble or heads.trouble
        longer = [path for path, text in heads.texts.items() if _unclosed_head(text, candidates[path].size_bytes)]
        if longer:
            more = await _read_texts(self.caller, self.out, longer, SKILL_FRONTMATTER_BYTES)
            self.trouble = self.trouble or more.trouble or more.cut
            heads.texts.update(more.texts)
            for path in set(longer) - set(more.texts):
                del heads.texts[path]
        listed = await call_offloaded(shell_pool(), partial(_listed, sorted(heads.texts.items())))
        for directory, description in listed:
            self.out.out(f"{directory}\t{description}\n")
            self.printed += 1
            if self.most is not None and self.printed >= self.most:
                return False
        return not heads.cut


class _Texts(NamedTuple):
    """What a ranged ``read`` of manifests answered: each text by path, whether trouble was printed, and
    the paths cut short when read alone or refused as trouble, whose words were printed."""

    texts: dict[str, str]
    trouble: bool
    cut: frozenset[str]
    refused: frozenset[str]


async def _read_texts(
    caller: Caller, out: Out, paths: list[str], bound: int, *, quiet: tuple[ErrorKind, ...] = _UNSEEN
) -> _Texts:
    """The first *bound* bytes of each of *paths*, each hundred one ``read`` as the caller.

    A path refused for a kind of *quiet* is left out with no word. A ``read`` that a
    budget cut short left paths out: those with no row and no error are read again, and a path cut
    short when read alone is printed as the verb's words. Any other error is printed as trouble.
    """
    texts: dict[str, str] = {}
    trouble = False
    cut: set[str] = set()
    refused: set[str] = set()
    pending, width = list(paths), SKILL_PAGE
    while pending:
        asked, pending, width = pending[:width], pending[width:], SKILL_PAGE
        result = await caller.fs.read(paths=asked, columns=_TEXT_COLUMNS, range=(0, bound), authority=caller.authority)
        texts.update({str(row.path): row.content for row in result.rows if row.content is not None})
        errors = [fact for fact in result.errors if fact.severity == "error"]
        loud = [fact for fact in errors if not _of_kind(fact, quiet)]
        trouble = report_facts(caller, out, "skills", loud, {}) or trouble
        refused.update(str(fact.path) for fact in loud)
        cuts = [fact for fact in result.errors if cut_short(fact)]
        failed = {str(fact.path) for fact in errors}
        left = [path for path in asked if path not in texts and path not in failed]
        if not cuts or not left:
            continue
        if len(asked) == 1:
            out.err(f"skills: {asked[0]}: {reason(cuts[0])}\n")
            cut.add(asked[0])
            continue
        # A read that answered nothing is asked again one path at a time, so every round ends a path.
        pending, width = left + pending, 1 if len(left) == len(asked) else SKILL_PAGE
    return _Texts(texts, trouble, frozenset(cut), frozenset(refused))


async def _check_skills(
    caller: Caller, asked: Invocation, options: dict[str, list[str]], operands: list[str]
) -> Ran | Reads:
    """``skills --check [--files-from=FILE] PATH...``: ``MANIFEST: ok``, or one line a rule it breaks.

    Two ``stat`` calls tell a directory from a manifest and find each directory's ``SKILL.md``, and
    each hundred manifests stored as text are one ``read`` of their frontmatter's bound, all as the
    caller; the texts are judged in one hop to the shell's pool.
    """
    if "n" in options:
        return _misuse("skills", "--check takes no count")
    out = Out("skills")
    roots = await _roots(caller, out, asked, options, operands)
    if not isinstance(roots, _Roots):
        return roots
    if not roots.named:
        return _misuse("skills", "missing path to check")
    check = _Check(caller, out, roots.named)
    await check.run()
    for path, written in roots.given:
        for line in check.lines.get(path, ()):
            out.out(f"{line}\n")
        if path not in check.lines and path not in check.troubled:
            check.trouble = True
            out.err(f"skills: {written}: No such file or directory\n")
    faulted = any(not line.endswith(": ok") for lines in check.lines.values() for line in lines)
    return out.done(2 if check.trouble or roots.refused else 1 if faulted else 0)


class _Check:
    """One line's check of the paths it named: the lines of each path, and the paths that met trouble."""

    def __init__(self, caller: Caller, out: Out, named: dict[str, str]) -> None:
        self.caller, self.out, self.named = caller, out, named
        self.lines: dict[str, list[str]] = {}
        self.troubled: set[str] = set()
        self.trouble = False

    async def run(self) -> None:
        asked: list[str] = []
        for path, written in self.named.items():
            if beneath_tmp(path):
                self.lines[path] = [f"{written}: file: is beneath /tmp, where no skill is kept"]
            elif view_name(Path(path)) is not None:
                self.lines[path] = [f"{written}: file: is not where a skill is kept"]
            else:
                asked.append(path)
        given = await self._stat({path: path for path in asked})
        manifests: dict[str, list[str]] = {}
        for path, row in given.items():
            if row.kind == "file":
                manifests.setdefault(path, []).append(path)
        inside = {str(Path(path) / SKILL_MANIFEST): path for path, row in given.items() if row.kind == "directory"}
        found = await self._stat(inside, quiet=(ErrorKind.not_found,))
        for manifest, path in inside.items():
            row = found.get(manifest)
            if row is not None and row.kind == "file":
                manifests.setdefault(manifest, []).append(path)
            elif path not in self.troubled:
                self.lines[path] = [f"{path}: file: holds no {SKILL_MANIFEST}"]
        rows = {**given, **found}
        text = [manifest for manifest in manifests if rows[manifest].source == "text"]
        judged_lines: dict[str, list[str]] = {}
        for manifest in manifests:
            if not manifest.endswith("/" + SKILL_MANIFEST):
                judged_lines.setdefault(manifest, []).append(f"{manifest}: file: is not named {SKILL_MANIFEST}")
            if manifest not in text:
                judged_lines.setdefault(manifest, []).append(f"{manifest}: file: is not text; write it as text")
        read = await _read_texts(self.caller, self.out, text, SKILL_FRONTMATTER_BYTES, quiet=(ErrorKind.not_found,))
        self.trouble = self.trouble or read.trouble or bool(read.cut)
        judged = [(manifest, read.texts[manifest], rows[manifest].size_bytes) for manifest in read.texts]
        faults = await call_offloaded(shell_pool(), partial(_judged, judged))
        for (manifest, _text, _size), found_faults in zip(judged, faults, strict=True):
            lines = judged_lines.setdefault(manifest, [])
            lines += [f"{manifest}: {fault.field}: {fault.message}" for fault in found_faults]
            if not lines:
                lines.append(f"{manifest}: ok")
        for manifest, lines in judged_lines.items():
            for path in manifests[manifest]:
                self.lines[path] = lines
        for manifest in set(text) - set(read.texts):
            for path in manifests[manifest]:
                if manifest in read.cut or manifest in read.refused:
                    self.troubled.add(path)
                elif path != manifest:
                    self.lines[path] = [f"{path}: file: holds no {SKILL_MANIFEST}"]

    async def _stat(self, paths: dict[str, str], *, quiet: tuple[ErrorKind, ...] = ()) -> dict[str, EntryRow]:
        """One ``stat`` of each of *paths*, which maps it to the path given, as the caller: each row by path.

        An error of a kind not *quiet* is trouble, printed once, and the path given it stands for has no line.
        """
        if not paths:
            return {}
        result = await self.caller.fs.stat(paths=list(paths), columns=_SKILL_COLUMNS, authority=self.caller.authority)
        rows = {str(row.path): row for row in result.rows}
        loud = [fact for fact in result.errors if fact.severity == "error" and not _of_kind(fact, quiet)]
        if loud:
            typed = {path: self.named[given] for path, given in paths.items()}
            self.trouble = report_facts(self.caller, self.out, "skills", loud, typed) or self.trouble
            self.troubled.update(given for path, given in paths.items() if path not in rows)
        return rows


# ---------------------------------------------------------------------------
# The table
# ---------------------------------------------------------------------------

PROGRAMS: Final[dict[str, Callable[[Caller, Invocation], Awaitable[Ran | Reads | None]]]] = {
    "grep": grep,
    "find": find,
    "glob": glob,
    "search": search,
    "traverse": traverse,
    "grant": grant,
    "revoke": revoke,
    "grants": grants,
    "versions": versions,
    "edit": edit,
    "mkedge": mkedge,
    "rmedge": rmedge,
    "skills": skills,
}
"""The programs vfs runs itself, by name. A program that answers ``None`` hands its line to the library,
and one that answers :data:`~vfs.shell.invocation.READS` is called again with its standard input."""


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _getopt(
    name: str,
    words: list[str],
    *,
    flags: str = "",
    values: str = "",
    longs: Mapping[str, str] | None = None,
    named: tuple[str, ...] = (),
) -> tuple[dict[str, list[str]], list[str]] | Ran:
    """Options and operands as GNU getopt reads them, permuted; ``--help``, ``--version`` or a misuse as its ``Ran``.

    Each option maps to its values in order, an empty string for each use of a flag. A long option
    of ``named`` has no letter and requires a value; it is kept under its own name.
    """
    longs = longs or {}
    long_specs = [
        *((long_name, key, key in values) for long_name, key in longs.items()),
        *((long_name, long_name, True) for long_name in named),
    ]
    tag, payload = extension().shell_parse_options(words, flags, values, long_specs)
    if tag == "help":
        return Ran(((1, (manual(name) or "").encode()),), 0)
    if tag == "version":
        return Ran(((1, version(name).encode()),), 0)
    if tag == "misuse":
        return _misuse(name, str(payload))
    pairs, operands = payload
    options: dict[str, list[str]] = {}
    for key, value in pairs:
        options.setdefault(key, []).append(value)
    return options, list(operands)


def _operands(name: str, words: list[str], wanted: tuple[str, ...]) -> list[str] | Ran:
    """A program of operands only: exactly those ``wanted`` names, or its misuse."""
    parsed = _getopt(name, words)
    if isinstance(parsed, Ran):
        return parsed
    return _exactly(name, parsed[1], wanted)


def _exactly(name: str, operands: list[str], wanted: tuple[str, ...]) -> list[str] | Ran:
    """Exactly the operands ``wanted`` names, or the misuse that says which is missing or extra."""
    if len(operands) < len(wanted):
        return _misuse(name, f"missing {wanted[len(operands)]}")
    if len(operands) > len(wanted):
        return _misuse(name, f"extra operand {quoted(operands[len(wanted)])}")
    return operands


def _misuse(name: str, reason: str) -> Ran:
    """A misuse as GNU's tools print one: the reason, the usage, where to read more; status 2."""
    text = f"{name}: {reason}\n{USAGE[name]}Try '{name} --help' for more information.\n"
    return Ran(((2, text.encode()),), 2)


def _last(options: dict[str, list[str]], letter: str) -> str | None:
    """The value an option was given last, as getopt's callers read a repeated option."""
    values = options.get(letter)
    return values[-1] if values else None


class _Count(NamedTuple):
    """Result of parsing an optional positive integer CLI option value."""

    valid: bool
    value: int | None


def _count(value: str | None, *, zero: bool = False) -> _Count:
    """A count option's value: ``_Count(True, None)`` when not given, ``_Count(False, None)`` when invalid.

    The digits are measured before any is converted, so a word of any length is read in its length's time.
    """
    if value is None:
        return _Count(True, None)
    if not (value.isascii() and value.isdigit()):
        return _Count(False, None)
    digits = value.lstrip("0")
    if len(digits) > _CEILING_DIGITS or int(digits or "0") > INT_CEILING or (not digits and not zero):
        return _Count(False, None)
    return _Count(True, int(digits or "0"))


def _rung(level: str) -> Rung:
    """A level the program already checked, as the verb's type names it."""
    return next(rung for rung in RUNGS if rung == level)


async def _edge(caller: Caller, name: str, asked: Invocation) -> Ran:
    parsed = _getopt(name, asked.words, values="t", longs={"type": "t"})
    if isinstance(parsed, Ran):
        return parsed
    options, operands = parsed
    if "t" not in options:
        return _misuse(name, "missing edge type; name it with -t")
    edge_type = _last(options, "t") or ""
    named = _exactly(name, operands, ("source", "target"))
    if isinstance(named, Ran):
        return named
    source, target = named
    cwd = asked.cwd
    typed = {absolute(cwd, source): source, absolute(cwd, target): target}
    if name == "mkedge":
        result = await caller.fs.mkedge(
            source=absolute(cwd, source),
            target=absolute(cwd, target),
            edge_type=edge_type,
            provenance=authored_provenance(caller.authority),
            authority=caller.authority,
        )
    else:
        result = await caller.fs.rmedge(
            source=absolute(cwd, source),
            target=absolute(cwd, target),
            edge_type=edge_type,
            authority=caller.authority,
        )
    return _acted(caller, name, result, typed)


def _acted(caller: Caller, name: str, result: Outcome, typed: dict[str, str]) -> Ran:
    """An action program's end: silent and 0 when the verb acted, its refusal and 1 when not."""
    out = Out(name)
    return out.done(1 if report(caller, out, name, result, typed) else 0)


class _Roots(NamedTuple):
    """The roots or starts a line names: each canonical path with the spelling that first named it,
    typed operands first, and whether the path gate refused one, which the program has printed; and
    each path with its spelling as given, a path named twice twice, for a program that answers each."""

    named: dict[str, str]
    refused: bool
    given: tuple[tuple[str, str], ...] = ()


async def _roots(
    caller: Caller, out: Out, asked: Invocation, options: dict[str, list[str]], typed: list[str]
) -> _Roots | Ran | Reads:
    """The paths a finding program looks at: its typed operands, then the paths of its list.

    A pipe the line handed the program and did not tell it to read is refused. A line that named
    paths and is left with none ends here, status 1 for an empty list and 2 for refused paths, and
    calls no verb. A line that named none has no root, and its program asks the verb for every mount.
    """
    name = out.name
    given = options.get(FILES_FROM, [])
    if len(given) > 1:
        return _misuse(name, f"option '--{FILES_FROM}' given more than once")
    source = given[0] if given else None
    if asked.piped and source != "-":
        return Ran(((2, f"{name}: {UNREAD_INPUT}\n".encode()),), 2)
    named = await named_paths(caller, name, asked, typed, source)
    if isinstance(named, (Ran, Reads)):
        return named
    admitted: dict[str, str] = {}
    given: list[tuple[str, str]] = []
    refused = False
    for one in named:
        if one.path is None:
            out.err(f"{name}: {one.written}: {one.refusal}\n")
            refused = True
        else:
            admitted.setdefault(one.path, one.written)
            given.append((one.path, one.written))
    if not admitted and (named or source is not None):
        return out.done(2 if refused else 1)
    return _Roots(admitted, refused, tuple(given))


def _kept_out(path: str) -> bool:
    """Whether *path* is where no skill is kept: at or beneath a view of the root, or beneath ``/tmp``."""
    return beneath_tmp(path) or view_name(Path(path)) is not None


def _of_kind(fact: ResultError, kinds: tuple[ErrorKind, ...]) -> bool:
    """Whether *fact* is of one of *kinds* or of a kind beneath one."""
    kind = str(fact.kind)
    return any(kind == str(each) or kind.startswith(f"{each}.") for each in kinds)


def _unclosed_head(text: str, size: int | None) -> bool:
    """Whether a head opens a frontmatter it holds no closing line of, and the body runs on past it."""
    return size is not None and size > len(text.encode()) and frontmatter_unclosed(text)


def _listed(heads: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Each manifest that makes its directory a skill, as the directory and its description on one line."""
    listed: list[tuple[str, str]] = []
    for path, text in heads:
        head = manifest_head(text)
        directory = Path(path).parent_dir
        if head is not None and directory.name and head.name == directory.name:
            listed.append((str(directory), " ".join(head.description.translate(_CONTROLS).split())))
    return listed


def _judged(texts: list[tuple[str, str, int | None]]) -> list[tuple[ManifestFault, ...]]:
    """Every fault of each manifest's text, judged against its directory and the size of its whole body."""
    judged: list[tuple[ManifestFault, ...]] = []
    for path, text, size in texts:
        judged.append(manifest_faults(text, directory=Path(path).parent_dir.name, size_bytes=size))
    return judged
