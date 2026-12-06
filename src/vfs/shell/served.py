"""``grep`` and ``find``, served from the indexed verbs where the verbs' answer is GNU's.

The two programs keep GNU's names and GNU's output. The host serves a form from the indexed verbs
when the verbs' answer is the one GNU's program prints: ``grep -r`` is one ``stat`` of its paths
and one call of ``grep``, where the shell's library reads every file beneath its roots, and
``find`` is one call of ``glob`` for each directory it starts from, where the library lists every
directory and stats every file. Any other form, or a form whose answer came back cut short, is
handed back to the library, so a served form prints what the library prints for it and only the
cost differs. The library prints GNU's output for every option it knows; it knows no ``--include``
or ``--exclude``, so a form of those it is handed back ends in GNU's ``unrecognized option``.

A served program holds its whole answer before the line reads a byte of it, so its memory follows
what it matched, not the size of the tree, and ``| head`` does not bound it as it bounds the library.

Two things a served ``grep -r`` cannot print as GNU's would, since no verb tells them apart
without reading every file. A file the caller may list but not read is left out of its matches
without a word, and counted 0 by ``-c``, where GNU prints ``Permission denied`` and exits 2. A
body stored as bytes is never matched, where GNU matches its raw bytes and prints ``Binary file
... matches``.

A served ``grep`` reads a list of paths with ``--files-from=FILE``, which implies ``-r``. The
library reads no list, so a line that names one is never handed back once it is served.

    $ grep -rn TODO /docs | head -3        # one stat, one grep call
    $ find /docs -name '*.md'               # one stat, one glob
    $ search refund | grep -c 30 --files-from=-    # one search call, one stat, one grep call
"""

from __future__ import annotations

from fnmatch import fnmatchcase
from typing import TYPE_CHECKING, Final, NamedTuple

from vfs.models import Observation
from vfs.paths import resolve_path
from vfs.results import ErrorKind
from vfs.shell.invocation import FILES_FROM, Out, Ran, Reads, absolute, quoted, read_list, reason
from vfs.shell.patterns import case_folds_alike, fnmatch_safe, glob_safe, verb_regex

if TYPE_CHECKING:
    from vfs.ops import GrepOutputMode
    from vfs.paths import ObjectKind
    from vfs.results import ResultError
    from vfs.shell.invocation import Caller, Invocation
    from vfs.shell.patterns import Dialect, Translated

GREP_USAGE: Final = "Usage: grep [OPTION]... PATTERNS [FILE]...\n"

_GREP_FLAGS: Final[dict[str, str]] = {
    "E": "extended",
    "F": "fixed",
    "G": "basic",
    "i": "ignore_case",
    "y": "ignore_case",
    "n": "number",
    "l": "files_with",
    "L": "files_without",
    "c": "count",
    "r": "recursive",
    "R": "recursive",
    "h": "no_name",
    "H": "with_name",
    "s": "silent",
    "q": "quiet",
}
"""The short options of ``grep`` a served form may carry, each by what it sets."""

_GREP_LONG: Final[dict[str, str]] = {
    "extended-regexp": "E",
    "fixed-strings": "F",
    "basic-regexp": "G",
    "ignore-case": "i",
    "line-number": "n",
    "files-with-matches": "l",
    "files-without-match": "L",
    "count": "c",
    "recursive": "r",
    "dereference-recursive": "R",
    "no-filename": "h",
    "with-filename": "H",
    "no-messages": "s",
    "quiet": "q",
    "silent": "q",
}

_GREP_IGNORED: Final = frozenset({"color", "colour", "line-buffered"})

_GREP_LIST_TWICE: Final = (
    f"grep: option '--{FILES_FROM}' given more than once\n{GREP_USAGE}Try 'grep --help' for more information.\n"
)

_CUT_SHORT: Final = "the search was cut short by its time budget; narrow the list"
"""What a served ``grep`` over a list prints for an answer its time budget ended."""


# ---------------------------------------------------------------------------
# grep -r from the grep verb
# ---------------------------------------------------------------------------


class _GrepForm(NamedTuple):
    """A served ``grep`` line, read: what it searches for, how, beneath what, and how it prints."""

    patterns: tuple[str, ...]
    dialect: Dialect
    options: frozenset[str]
    with_name: bool | None
    includes: tuple[str, ...]
    excludes: tuple[str, ...]
    operands: tuple[str, ...]
    files_from: str | None


class _GrepRoot(NamedTuple):
    """One root of a served ``grep``: its path, the name its files print under, and its kind."""

    path: str
    shown: str
    directory: bool


async def grep(caller: Caller, asked: Invocation) -> Ran | Reads | None:
    """``grep -r``, or ``grep`` over a list of paths, served by one call of the ``grep`` verb.

    ``None`` hands the line to the library. A line that names a list is never handed back once
    it is served: the library does not read the option, so a verb answer that carries an error
    or a warning prints the matches it holds, then each reason, and exits 2.
    """
    form = _grep_form(asked.words)
    if form is None or isinstance(form, Ran):
        return form
    translated = _grep_pattern(form)
    if translated is None:
        return None
    named = [(absolute(asked.cwd, operand), operand) for operand in form.operands]
    listing = form.files_from is not None
    if form.files_from is not None:
        more = await read_list(caller, "grep", asked, form.files_from)
        if isinstance(more, (Ran, Reads)):
            return more
        typed = {path for path, _ in named}
        named.extend(pair for pair in more if pair[0] not in typed)
        if not named:
            return Ran((), 1)
    out = Out("grep")
    roots, trouble = await _grep_roots(caller, form, out, named or [(absolute(asked.cwd, "."), ".")], bool(named))
    if (form.includes or form.excludes) and not all(root.directory for root in roots):
        if not listing:
            return None
        return Ran(((2, b"grep: --include and --exclude need every listed path to be a directory\n"),), 2)
    quiet = "quiet" in form.options
    without = "files_without" in form.options and "files_with" not in form.options
    mode: GrepOutputMode = "lines"
    if form.options & {"quiet", "files_with", "files_without"}:
        mode = "files"
    elif "count" in form.options:
        mode = "count"
    listed_beneath = mode == "count" or (without and not quiet)
    found: dict[str, Observation] = {}
    every: list[Observation] = []
    facts: list[ResultError] = []
    if roots:
        one = len(form.patterns) == 1 and form.dialect == "fixed"
        result = await caller.fs.grep(
            form.patterns[0] if one else translated.regex,
            paths=tuple(dict.fromkeys(root.path for root in roots)),
            globs=form.includes,
            globs_not=form.excludes,
            case_mode="insensitive" if "ignore_case" in form.options else "sensitive",
            fixed_strings=one,
            output_mode=mode,
            allow_scan=True,
            authority=caller.authority,
        )
        if not listing and (not result.success or result.errors):
            return None
        facts.extend(result.errors)
        found = {str(row.path): row for row in result.observations}
        dirs = tuple(dict.fromkeys(root.path for root in roots if root.directory))
        if listed_beneath and dirs:
            beneath = await caller.fs.glob("*", paths=dirs, kind=None, max_count=None, authority=caller.authority)
            if not listing and (not beneath.success or beneath.errors):
                return None
            facts.extend(beneath.errors)
            every = [row for row in beneath.observations if row.kind != "directory"]
    selected = _grep_print(out, form, roots, mode, found, every if listed_beneath else None)
    if quiet and selected:
        return out.done(0)
    shown_as = {root.path: root.shown for root in roots}
    for fact in facts:
        if fact.severity == "error":
            caller.keep(fact)
        where = shown_as.get(str(fact.path), str(fact.path)) if fact.path is not None else None
        why = _CUT_SHORT if fact.kind == ErrorKind.truncated else reason(fact)
        out.err(f"grep: {where}: {why}\n" if where is not None else f"grep: {why}\n")
    if trouble or facts:
        return out.done(2)
    return out.done(0 if selected else 1)


async def _grep_roots(
    caller: Caller, form: _GrepForm, out: Out, named: list[tuple[str, str]], explicit: bool
) -> tuple[list[_GrepRoot], bool]:
    """The named paths that are there, told apart by one ``stat`` of them all, and whether one was not.

    A path the path gate refuses is not there, as it was when each operand had a ``stat`` of its own.
    """
    gated = [(resolve_path(path).path, written) for path, written in named]
    rows = [Observation(path=path) for path in dict.fromkeys(path for path, _ in gated if path is not None)]
    kinds: dict[str, str | None] = {}
    if rows:
        stat = await caller.fs.stat(None, rows, authority=caller.authority)
        kinds = {str(row.path): row.kind for row in stat.observations}
    roots: list[_GrepRoot] = []
    trouble = False
    for path, written in gated:
        if path is None or str(path) not in kinds:
            if "silent" not in form.options:
                out.err(f"grep: {written}: No such file or directory\n")
            trouble = True
            continue
        directory = kinds[str(path)] == "directory"
        shown = "" if directory and not explicit and written == "." else written
        roots.append(_GrepRoot(str(path), shown, directory))
    return roots, trouble


def _grep_print(
    out: Out,
    form: _GrepForm,
    roots: list[_GrepRoot],
    mode: GrepOutputMode,
    found: dict[str, Observation],
    beneath: list[Observation] | None,
) -> bool:
    """Print what a served ``grep`` found, root by root in the order named; whether a line matched.

    ``beneath`` is every file under the directory roots, for the forms that print a file with no
    match. ``None`` prints a directory's matching files alone.
    """
    quiet = "quiet" in form.options
    without = "files_without" in form.options and "files_with" not in form.options
    show_name = form.with_name if form.with_name is not None else True
    selected = False
    for root in roots:
        files = [(root.path, root.shown)]
        if root.directory:
            rows = list(found.values()) if beneath is None else beneath
            under = (str(row.path) for row in rows if _under(root.path, str(row.path)))
            targets = sorted((_grep_order(root.path, path), path) for path in under)
            files = [(path, _shown_beneath(root.shown, root.path, path)) for _, path in targets]
        for path, name in files:
            row = found.get(path)
            if row is not None:
                selected = True
            if mode == "files":
                if (row is None) == without and not quiet:
                    out.out(f"{name}\n")
            elif mode == "count":
                count = int(row.score or 0) if row is not None else 0
                out.out(f"{name}:{count}\n" if show_name else f"{count}\n")
            elif row is not None:
                prefix = f"{name}:" if show_name else ""
                for match in row.matches or []:
                    number = f"{match.match}:" if "number" in form.options else ""
                    out.out(f"{prefix}{number}{match.content}\n")
    return selected


def _grep_form(words: list[str]) -> _GrepForm | Ran | None:
    """Read a ``grep`` line the way GNU's getopt does: ``None`` when any part is not served, and
    the misuse of a list named twice. A list named with ``--files-from=FILE`` implies ``-r``."""
    options: set[str] = set()
    dialect: Dialect = "basic"
    with_name: bool | None = None
    patterns: list[str] = []
    includes: list[str] = []
    excludes: list[str] = []
    operands: list[str] = []
    files_from: str | None = None
    index = 0
    done = False
    while index < len(words):
        word = words[index]
        index += 1
        if done or not word.startswith("-") or word == "-":
            operands.append(word)
            continue
        if word == "--":
            done = True
            continue
        if word.startswith("--"):
            name, equals, value = word[2:].partition("=")
            if name in _GREP_IGNORED:
                continue
            if name == FILES_FROM:
                if not equals:
                    return None
                if files_from is not None:
                    return Ran(((2, _GREP_LIST_TWICE.encode()),), 2)
                files_from = value
                continue
            if name in ("regexp", "include", "exclude"):
                if not equals:
                    return None
                if name == "regexp":
                    patterns.extend(value.split("\n"))
                elif excludes or name == "exclude":
                    if name == "include":
                        return None
                    excludes.append(value)
                else:
                    includes.append(value)
                continue
            if equals or name not in _GREP_LONG:
                return None
            letters = _GREP_LONG[name]
        else:
            letters = word[1:]
        at = 0
        while at < len(letters):
            letter = letters[at]
            at += 1
            if letter == "e":
                value = letters[at:] if at < len(letters) else (words[index] if index < len(words) else None)
                if value is None:
                    return None
                if at >= len(letters):
                    index += 1
                patterns.extend(value.split("\n"))
                break
            setting = _GREP_FLAGS.get(letter)
            if setting is None:
                return None
            if setting in ("extended", "fixed", "basic"):
                dialect = "fixed" if setting == "fixed" else "extended" if setting == "extended" else "basic"
            elif setting == "no_name":
                with_name = False
            elif setting == "with_name":
                with_name = True
            else:
                options.add(setting)
    if "recursive" not in options and files_from is None:
        return None
    if not patterns:
        if not operands:
            return None
        patterns.extend(operands.pop(0).split("\n"))
    if any(not glob_safe(glob) for glob in (*includes, *excludes)):
        return None
    if (includes or excludes) and "count" in options:
        return None
    if "-" in operands:
        return None
    return _GrepForm(
        tuple(patterns),
        dialect,
        frozenset(options),
        with_name,
        tuple(includes),
        tuple(excludes),
        tuple(operands),
        files_from,
    )


def _grep_pattern(form: _GrepForm) -> Translated | None:
    """The form's patterns as one pattern of the verb's language, or ``None`` when one is not served."""
    parts: list[Translated] = []
    for pattern in form.patterns:
        translated = verb_regex(pattern, form.dialect)
        if translated is None:
            return None
        if "ignore_case" in form.options and not case_folds_alike(pattern):
            return None
        parts.append(translated)
    if len(parts) == 1:
        return parts[0]
    return parts[0]._replace(regex="|".join(f"(?:{part.regex})" for part in parts), literal=None)


def _grep_order(root: str, path: str) -> tuple[tuple[int, str], ...]:
    """The key the library's walk prints in: in each directory its files first, then its directories."""
    segments = _relative(root, path).split("/")
    return (*((1, segment) for segment in segments[:-1]), (0, segments[-1]))


def _shown_beneath(shown: str, root: str, path: str) -> str:
    """A file beneath a ``grep`` root as the library names it: the root as typed, then the rest."""
    rest = _relative(root, path)
    return f"{shown.rstrip('/')}/{rest}" if shown else rest


# ---------------------------------------------------------------------------
# find from the glob verb
# ---------------------------------------------------------------------------


class _FindTest(NamedTuple):
    """One test of a served ``find``: what it reads, the kind it compares, or the pattern it matches.

    A pattern is matched as GNU ``fnmatch`` reads it with no flags. With ``nocase``, both sides are
    first lowered one character at a time, as ``FNM_CASEFOLD`` lowers each with glibc's ``towlower``.
    """

    reads: str
    value: str
    nocase: bool = False


async def find(caller: Caller, asked: Invocation) -> Ran | None:
    """``find`` served by one call of the ``glob`` verb for each directory it starts from, or ``None``."""
    words, cwd = asked.words, asked.cwd
    split = next(
        (at for at, word in enumerate(words) if (word.startswith("-") and len(word) > 1) or word in ("!", "(")),
        len(words),
    )
    starts = words[:split] or ["."]
    read = _find_expression(words[split:])
    if read is None:
        return None
    tests, mindepth, maxdepth = read
    names = [test.value for test in tests if test.reads == "name" and not test.nocase]
    pattern = next((name for name in names if glob_safe(name)), "*")
    kind: ObjectKind | None = "directory" if any(t.reads == "type" and t.value == "d" for t in tests) else None
    out = Out("find")
    status = 0
    for start in starts:
        path = absolute(cwd, start)
        stat = await caller.fs.stat(path, authority=caller.authority)
        if not stat.success:
            out.err(f"find: {quoted(start)}: No such file or directory\n")
            status = 1
            continue
        directory = stat.observations[0].kind == "directory"
        visits = [(start, directory, 0)]
        if directory and (maxdepth is None or maxdepth > 0):
            listing = await caller.fs.glob(
                pattern, paths=(path,), kind=kind, max_count=None, authority=caller.authority
            )
            if not listing.success or listing.errors:
                return None
            beneath = sorted(
                (tuple(_relative(path, str(row.path)).split("/")), row.kind == "directory")
                for row in listing.observations
                if _under(path, str(row.path))
            )
            visits.extend(
                (_join(start, "/".join(segments)), is_dir, len(segments))
                for segments, is_dir in beneath
                if maxdepth is None or len(segments) <= maxdepth
            )
        for shown, is_dir, depth in visits:
            if depth >= mindepth and all(_find_passes(test, shown, is_dir) for test in tests):
                out.out(f"{shown}\n")
    return out.done(status)


def _find_expression(tokens: list[str]) -> tuple[list[_FindTest], int, int | None] | None:
    """A ``find`` expression of tests joined by and, its global depth options first, or ``None``."""
    mindepth, maxdepth = 0, None
    index = 0
    while index < len(tokens) and tokens[index] in ("-maxdepth", "-mindepth"):
        if index + 1 >= len(tokens) or not (tokens[index + 1].isascii() and tokens[index + 1].isdigit()):
            return None
        if tokens[index] == "-maxdepth":
            maxdepth = int(tokens[index + 1])
        else:
            mindepth = int(tokens[index + 1])
        index += 2
    tests: list[_FindTest] = []
    joined = True
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if token in ("-a", "-and"):
            if joined:
                return None
            joined = True
            continue
        if token == "-print" and index == len(tokens):
            break
        if token == "-true":
            joined = False
            continue
        value = tokens[index] if index < len(tokens) else None
        index += 1
        if value is None:
            return None
        if token in ("-name", "-iname", "-path", "-wholename", "-ipath") and fnmatch_safe(value):
            reads = "name" if token.endswith("name") and "whole" not in token else "path"
            tests.append(_FindTest(reads, value, nocase=token.startswith("-i")))
        elif token == "-type" and value in ("f", "d"):
            tests.append(_FindTest("type", value))
        else:
            return None
        joined = False
    if joined and tokens[index - 1 : index] in (["-a"], ["-and"]):
        return None
    return tests, mindepth, maxdepth


def _find_passes(test: _FindTest, shown: str, directory: bool) -> bool:
    """Whether one visit of ``find`` passes one test, read as GNU ``fnmatch`` reads it with no flags."""
    if test.reads == "type":
        return directory == (test.value == "d")
    subject = shown if test.reads == "path" else ("/" if shown == "/" else shown.rstrip("/").rsplit("/", 1)[-1])
    if test.nocase:
        return fnmatchcase(_lowered(subject), _lowered(test.value))
    return fnmatchcase(subject, test.value)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _lowered(text: str) -> str:
    """Each character lowered alone, to one character, as ``towlower`` lowers it: the dotted capital I
    to ``i``, and the long s and the dotless i kept, since neither has a lowercase of its own."""
    return "".join(ch.lower()[:1] for ch in text)


def _under(root: str, path: str) -> bool:
    """Whether ``path`` lies strictly beneath ``root``."""
    return path != root and path.startswith(root.rstrip("/") + "/")


def _relative(root: str, path: str) -> str:
    return path[len(root.rstrip("/")) + 1 :]


def _join(base: str, rest: str) -> str:
    """A start of ``find`` and a path beneath it, as the library joins them."""
    return f"{base}{rest}" if base.endswith("/") else f"{base}/{rest}"
