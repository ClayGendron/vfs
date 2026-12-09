"""The builtins vfs runs itself inside a line, each a call or two of public verbs as the caller.

Each is a builtin of the shell, at no path: ``type grep`` prints ``grep is a shell builtin``,
``command -v grep`` prints ``grep``, and ``which grep`` prints nothing and exits 1.

Two families share one table, :data:`PROGRAMS`. ``grep`` and ``find`` keep GNU's names and
GNU's output, and are served from the indexed verbs (:mod:`vfs.shell.served`). The verbs with no
Unix name are builtins in the shape of a GNU tool, and live here: ``glob``, ``search``,
``traverse``, ``grant``, ``revoke``, ``grants``, ``edit``, ``mkedge`` and ``rmedge``. Each takes
its options as getopt takes them, prints ``--help``, answers a misuse with its reason, a usage
line and status 2, prints a refusal as ``name: path: reason`` with status 1, and is one call of
its verb. The query programs print absolute paths one a line and exit 0 when they found
something, 1 when they found nothing and 2 on trouble, as ``grep`` does.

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

from typing import TYPE_CHECKING, Final, NamedTuple

from vfs.ops import RUNGS, TRAVERSE_DEPTH_DEFAULT, TRAVERSE_LIMIT_DEFAULT, TRAVERSE_METHODS
from vfs.results.versions import format_diff_stats, format_iso_utc
from vfs.shell.invocation import FILES_FROM, Out, Ran, Reads, absolute, cut_short, named_paths, quoted, report
from vfs.shell.served import find, grep

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping

    from vfs.ops import Rung
    from vfs.paths import ObjectKind
    from vfs.results import Outcome
    from vfs.shell.invocation import Caller, Invocation

USAGE: Final[dict[str, str]] = {
    "glob": "Usage: glob [-t f|d] [-n MAX] [--files-from=FILE] PATTERN [PATH]...\n",
    "search": "Usage: search [-n LIMIT] [--files-from=FILE] QUERY [PATH]...\n",
    "traverse": "Usage: traverse [-e] [-m] [-d DEPTH|all] [-t TYPE]... [-T TYPE]... [-n LIMIT] "
    "[--files-from=FILE] METHOD [START]...\n",
    "grant": "Usage: grant PATH PRINCIPAL LEVEL\n",
    "revoke": "Usage: revoke PATH PRINCIPAL\n",
    "grants": "Usage: grants PATH\n",
    "versions": "Usage: versions [-n LIMIT] [--after=KEY] PATH\n",
    "edit": "Usage: edit [-a] PATH OLD NEW\n",
    "mkedge": "Usage: mkedge -t TYPE SOURCE TARGET\n",
    "rmedge": "Usage: rmedge -t TYPE SOURCE TARGET\n",
}
"""Each verb program's usage line, the first line of its ``--help`` and of a misuse."""

_HELP: Final[dict[str, str]] = {
    "glob": "Print the paths whose names or paths match PATTERN beneath each PATH, or every mount.\n"
    "  -t, --type=f|d       only files, or only directories\n"
    "  -n, --max-count=MAX  print at most MAX paths\n"
    "      --files-from=FILE  read more PATHs from FILE, one a line; - is standard input\n",
    "search": "Print the paths that best match QUERY beneath each PATH, or every mount, best first.\n"
    "  -n, --limit=LIMIT    print at most LIMIT paths (10)\n"
    "      --files-from=FILE  read more PATHs from FILE, one a line; - is standard input\n",
    "traverse": "Walk the edges from each START by METHOD: inbound, outbound, neighborhood or meet.\n"
    "  -d, --depth=DEPTH    hops from the nearest start, or all (1)\n"
    "  -t, --type=TYPE      follow edges of TYPE\n"
    "  -T, --exclude-type=TYPE  leave edges of TYPE out\n"
    "  -n, --limit=LIMIT    at most LIMIT nodes from each storage (128)\n"
    "  -m, --minimal        a meet keeps only the nodes that hold the starts together\n"
    "  -e, --edges          print SOURCE TYPE TARGET for each edge, not the nodes\n"
    "      --files-from=FILE  read more STARTs from FILE, one a line; - is standard input\n",
    "grant": "Give PRINCIPAL the level LEVEL at PATH and beneath: list, read, add, contribute or read_write.\n",
    "revoke": "Remove the grant of PRINCIPAL at exactly PATH.\n",
    "grants": "Print PATH PRINCIPAL LEVEL for each grant that decides access at PATH.\n",
    "versions": "Print version history for PATH newest first: VERSION DATE ACTOR DIFF SIZE.\n"
    "  -n, --limit=LIMIT  print at most LIMIT versions (100)\n"
    "      --after=KEY    resume after the continuation key from a previous page\n",
    "edit": "Replace the first OLD in PATH with NEW.\n  -a, --all            replace every OLD\n",
    "mkedge": "Make an edge of TYPE from SOURCE to TARGET, or refresh it.\n  -t, --type=TYPE      the edge's type\n",
    "rmedge": "Remove the edge of TYPE from SOURCE to TARGET.\n  -t, --type=TYPE      the edge's type\n",
}

UNREAD_INPUT: Final = "standard input was not read; add --files-from=- to read paths from it"
"""What a finding program prints for a pipe it was handed and not told to read; it exits 2."""

_LEVELS: Final = frozenset(rung for rung in RUNGS if rung != "none")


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
    if count is False:
        return _misuse("glob", f"invalid count: {quoted(_last(options, 'n') or '')}")
    out = Out("glob")
    roots = await _roots(caller, out, asked, options, operands[1:])
    if not isinstance(roots, _Roots):
        return roots
    result = await caller.fs.glob(
        operands[0], paths=tuple(roots.named) or None, kind=kind, max_count=count, authority=caller.authority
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
    if limit is False:
        return _misuse("search", f"invalid limit: {quoted(_last(options, 'n') or '')}")
    out = Out("search")
    roots = await _roots(caller, out, asked, options, operands[1:])
    if not isinstance(roots, _Roots):
        return roots
    result = await caller.fs.search(
        operands[0],
        limit=10 if limit is None else limit,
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
        hops = _count(_last(options, "d"), zero=True)
        if _last(options, "d") == "all":
            depth = None
        elif isinstance(hops, bool) or hops is None:
            return _misuse("traverse", f"invalid depth: {quoted(_last(options, 'd') or '')}")
        else:
            depth = hops
    limit = _count(_last(options, "n"))
    if limit is False:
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
        limit=TRAVERSE_LIMIT_DEFAULT if limit is None else limit,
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
    if limit is False:
        return _misuse("versions", f"invalid limit: {quoted(_last(options, 'n') or '')}")
    after = _last(options, "after") if "after" in options else None
    (path,) = named
    target = absolute(asked.cwd, path)
    result = await caller.fs.versions(target, after=after, limit=limit, authority=caller.authority)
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
    """Options and operands as GNU getopt reads them, permuted; ``--help`` or a misuse as its ``Ran``.

    Each option maps to its values in order, an empty string for each use of a flag. A long option
    of ``named`` has no letter and requires a value; it is kept under its own name.
    """
    longs = longs or {}
    options: dict[str, list[str]] = {}
    operands: list[str] = []
    index = 0
    while index < len(words):
        word = words[index]
        index += 1
        if word == "--":
            operands.extend(words[index:])
            break
        if word == "--help":
            return Ran(((1, (USAGE[name] + _HELP[name]).encode()),), 0)
        if not word.startswith("-") or word == "-":
            operands.append(word)
            continue
        pairs: list[tuple[str, str | None]] = []
        if word.startswith("--"):
            long, equals, value = word[2:].partition("=")
            letter = long if long in named else longs.get(long)
            if letter is None:
                return _misuse(name, f"unrecognized option '{word}'")
            takes = long in named or letter in values
            if takes and not equals:
                if index >= len(words):
                    return _misuse(name, f"option '--{long}' requires an argument")
                value, index = words[index], index + 1
            elif not takes and equals:
                return _misuse(name, f"option '--{long}' doesn't allow an argument")
            pairs.append((letter, value if takes else None))
        else:
            at = 1
            while at < len(word):
                letter = word[at]
                at += 1
                if letter in values:
                    value = word[at:]
                    if not value:
                        if index >= len(words):
                            return _misuse(name, f"option requires an argument -- '{letter}'")
                        value, index = words[index], index + 1
                    pairs.append((letter, value))
                    break
                if letter not in flags:
                    return _misuse(name, f"invalid option -- '{letter}'")
                pairs.append((letter, None))
        for letter, value in pairs:
            options.setdefault(letter, []).append(value or "")
    return options, operands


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


def _count(value: str | None, *, zero: bool = False) -> int | None | bool:
    """A count option's value: ``None`` when not given, ``False`` when it is no count."""
    if value is None:
        return None
    if not (value.isascii() and value.isdigit()) or (int(value) == 0 and not zero):
        return False
    return int(value)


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
    verb = caller.fs.mkedge if name == "mkedge" else caller.fs.rmedge
    result = await verb(
        source=absolute(cwd, source), target=absolute(cwd, target), edge_type=edge_type, authority=caller.authority
    )
    return _acted(caller, name, result, typed)


def _acted(caller: Caller, name: str, result: Outcome, typed: dict[str, str]) -> Ran:
    """An action program's end: silent and 0 when the verb acted, its refusal and 1 when not."""
    out = Out(name)
    return out.done(1 if report(caller, out, name, result, typed) else 0)


class _Roots(NamedTuple):
    """The roots or starts a line names: each canonical path with the spelling that first named it,
    typed operands first, and whether the path gate refused one, which the program has printed."""

    named: dict[str, str]
    refused: bool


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
    refused = False
    for one in named:
        if one.path is None:
            out.err(f"{name}: {one.written}: {one.refusal}\n")
            refused = True
        else:
            admitted.setdefault(one.path, one.written)
    if not admitted and (named or source is not None):
        return out.done(2 if refused else 1)
    return _Roots(admitted, refused)
