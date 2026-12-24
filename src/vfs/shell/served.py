"""``grep`` and ``find``, served from the indexed verbs where the verbs' answer is GNU's.

The two programs keep GNU's names and GNU's output. Parsing is delegated to the shell crate's own
GNU option and ``find`` expression parsers (:mod:`vfs.native`), and pure planners
(:func:`plan_grep`, :func:`plan_find`) decide whether a line runs from the index, scans under
:data:`SCAN_BOUND`, walks under :data:`WALK_BOUND`, hands back to the library, or refuses up front.

From the index, ``grep -r`` is one ``stat`` of its paths and one call of ``grep``, and ``find`` one
call of ``glob`` for each directory it starts from; the cost follows what matched. A scan, for a
pattern with no run of 3 characters the index can look up and for ``-v``, is one call of ``grep``
that reads every body beneath the roots, at most :data:`SCAN_BOUND` files. A walk hands the line to
the shell's library, which lists every directory and reads every file, at most :data:`WALK_BOUND`
entries. Each bound is counted first by one page of ``glob`` whose ``limit`` stops just past it, so
the count costs the same whatever the tree holds; it is made as the caller, so a caller who sees
part of a root is counted on that part. Over the bound the line is refused in one line that says
what to type, and a count that fails or is cut short refuses it with the verb's words. A
misuse, and a line that names no directory, is never counted. An answer the verb cut short prints
what it holds and says so; it is never handed to the walk. A walked form prints what the library
prints, and the library knows no ``--include`` or ``--exclude``.

A served ``grep -r`` reads ``-v``, ``-w``, ``-x``, ``-m N`` and the context of ``-A``, ``-B``, ``-C``
and ``-NUM``: the verb finds the lines and their context, and the host prints them in GNU's grammar,
``-`` after the name and number of a context line and ``--`` between groups that do not touch.
``-o``, ``-b``, ``-Z``, ``-f`` and ``-m 0`` walk, and so does ``-w`` of a pattern that is not one plain
word.

A served program holds its whole answer before the line reads a byte of it, so its memory follows
what it matched, not the size of the tree, and ``| head`` does not bound it as it bounds the library.

Four things a served ``grep -r`` cannot print as GNU's would; no verb tells the first two apart
without reading every file. A file the caller may list but not read is left out of its matches
without a word, and counted 0 by ``-c``, where GNU prints ``Permission denied`` and exits 2. A
body stored as bytes is never matched, where GNU matches its raw bytes and prints ``Binary file
... matches``. And ``-w`` reads a word as Unicode's ``\\w`` does: a combining mark
beside a match is part of the word and a digit such as ``²`` is not, where GNU, and the library,
read one of the two the other way. And ``-i`` is served for any pattern of ASCII: it folds ``k``
with the Kelvin sign and not ``i`` with the dotless i (U+0131), where GNU does the reverse, so the two
differ only on text that holds one of those two characters.

A served ``grep`` reads a list of paths with ``--files-from=FILE``, which implies ``-r``. The
library reads no list, so a line that names one is never handed back once it is served.

    $ grep -rn TODO /docs | head -3        # one stat, one grep call
    $ find /docs -name '*.md'               # one stat, one glob
    $ search refund | grep -c 30 --files-from=-    # one search call, one stat, one grep call
"""

from __future__ import annotations

import unicodedata
from fnmatch import fnmatchcase
from functools import partial
from typing import TYPE_CHECKING, Final, NamedTuple

from vfs.native import extension
from vfs.ops import SCAN_TIER_BUDGET
from vfs.params import INT_CEILING
from vfs.result_errors import TARGET_KEY, ErrorKind
from vfs.results import classified
from vfs.shell.invocation import (
    FILES_FROM,
    Out,
    Ran,
    Reads,
    absolute,
    gathered,
    host_error_message,
    is_stat_miss,
    named_paths,
    quoted,
    reason,
    report,
    report_facts,
)
from vfs.shell.patterns import case_folds_alike, fnmatch_safe, glob_safe, verb_regex

if TYPE_CHECKING:
    from vfs.models import EntryRow, GrepHit
    from vfs.ops import GrepOutputMode
    from vfs.paths import ObjectKind
    from vfs.results import ResultError
    from vfs.shell.invocation import Caller, Invocation, Named
    from vfs.shell.patterns import Dialect, Translated

GREP_USAGE: Final = "Usage: grep [OPTION]... PATTERNS [FILE]...\n"

_GREP_WALKED_ADVICE: Final[dict[str, str]] = {
    "-o": ", or use -n to print the matching lines",
    "-f": ", or give each pattern with -e",
    "- beside a directory": ", or search the directory and the input apart",
}
"""Advice appended when a library-only ``grep`` option walks over a directory larger than :data:`WALK_BOUND`."""

_LIBRARY_COUNT: Final = 2**32 - 1
"""The largest context the library reads; it reads a larger ``-A``, ``-B`` or ``-C`` as none."""

_LIBRARY_DIGITS: Final = len(str(_LIBRARY_COUNT))
"""Digits of the library's largest count; a count typed with more is past it and the verb's ceiling."""

SCAN_BOUND: Final = SCAN_TIER_BUDGET
"""The most files beneath its roots a ``grep`` may read every body of in one call: the verb's own
scan budget, so a line the verb would cut short is told so before it starts."""

WALK_BOUND: Final = 1_000
"""The most entries beneath its roots a line may hand to the library's walk. A walk is one verb call
for each directory and each file, so this is the number of calls one line may spend to find a few lines."""

_GREP_LIST_TWICE: Final = (
    f"grep: option '--{FILES_FROM}' given more than once\n{GREP_USAGE}Try 'grep --help' for more information.\n"
)


# ---------------------------------------------------------------------------
# Search plan sum types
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
    before: int = 0
    after: int = 0
    max_count: int | None = None


class _FindTest(NamedTuple):
    """One test of a served ``find``: what it reads, the kind it compares, or the pattern it matches.

    A pattern is matched as GNU ``fnmatch`` reads it with no flags. With ``nocase``, both sides are
    first lowered one character at a time, as ``FNM_CASEFOLD`` lowers each with glibc's ``towlower``.
    """

    reads: str
    value: str
    nocase: bool = False


class IndexedGrep(NamedTuple):
    """Plan to serve ``grep`` via the indexed verb (or bounded scan when ``scan_only`` is true)."""

    form: _GrepForm
    translated: Translated
    scan_only: bool


class IndexedFind(NamedTuple):
    """Plan to serve ``find`` via one ``glob`` call per directory start."""

    starts: tuple[str, ...]
    tests: tuple[_FindTest, ...]
    mindepth: int
    maxdepth: int | None


class WalkPlan(NamedTuple):
    """Plan to gate a recursive line against :data:`WALK_BOUND` before handing it to the library."""

    what: str
    advice: str
    operands: tuple[str, ...]


class HandBackPlan(NamedTuple):
    """Plan to hand the invocation straight to the shell's library without counting entries."""

    reason: str


class RefusedPlan(NamedTuple):
    """Plan that stops immediately with a prepared :class:`Ran` misuse response."""

    ran: Ran


class _CountCheck(NamedTuple):
    """Typed outcome of counting entries beneath a directory bound."""

    over: bool
    failed: Ran | None = None


class _GrepRoot(NamedTuple):
    """One root of a served ``grep``: its path, the name its files print under, and its kind."""

    path: str
    shown: str
    directory: bool


# ---------------------------------------------------------------------------
# grep -r from the grep verb
# ---------------------------------------------------------------------------


def plan_grep(words: list[str]) -> IndexedGrep | WalkPlan | HandBackPlan | RefusedPlan:
    """Parse ``grep`` words in Rust and decide how the host serves them."""
    tag, payload = extension().shell_parse_grep(words)
    if tag == "hand_back":
        return HandBackPlan("library")
    if tag == "files_from_twice":
        return RefusedPlan(Ran(((2, _GREP_LIST_TWICE.encode()),), 2))
    if tag == "walk":
        what, operands = payload
        return WalkPlan(what, _GREP_WALKED_ADVICE.get(what, ""), tuple(operands))
    data = payload
    options = frozenset(data["options"])
    includes = tuple(data["includes"])
    excludes = tuple(data["excludes"])
    operands = tuple(data["operands"])
    files_from: str | None = data["files_from"]
    if any(not glob_safe(glob) for glob in (*includes, *excludes)):
        return HandBackPlan("unsafe_glob")
    if (includes or excludes) and "count" in options:
        return HandBackPlan("include_with_count")
    parsed_counts = [(letter, _count(value, context=letter in ("A", "B", "C"))) for letter, value in data["counts"]]
    before, after, max_count = _grep_counts(parsed_counts)
    if before < 0 or after < 0 or (max_count is not None and max_count < 1):
        if files_from is not None or includes or excludes:
            return HandBackPlan("unserved_count_with_host_option")
        what = "-m 0" if max_count == 0 else "a count not written in decimal digits"
        return WalkPlan(what, "", operands)
    form = _GrepForm(
        tuple(data["patterns"]),
        data["dialect"],
        options,
        data["with_name"],
        includes,
        excludes,
        operands,
        files_from,
        before,
        after,
        max_count,
    )
    translated = _grep_pattern(form)
    if isinstance(translated, WalkPlan):
        if form.files_from is not None:
            return HandBackPlan("unserved_pattern_with_files_from")
        return translated
    return IndexedGrep(form, translated, scan_only="invert" in form.options)


async def grep(caller: Caller, asked: Invocation) -> Ran | Reads | None:
    """``grep -r``, or ``grep`` over a list of paths, served by one call of the ``grep`` verb.

    ``None`` hands the line to the library. A line that names a list is never handed back once
    it is served: the library does not read the option, so a verb answer that carries an error
    or a warning prints the matches it holds, then each reason, keeps each as a fact of the line,
    and exits 2. A note of less weight than a warning is neither printed nor counted.
    """
    plan = plan_grep(asked.words)
    if isinstance(plan, HandBackPlan):
        return None
    if isinstance(plan, RefusedPlan):
        return plan.ran
    if isinstance(plan, WalkPlan):
        return await _walk_gate(caller, "grep", asked.cwd, plan)
    form, translated = plan.form, plan.translated
    listing = form.files_from is not None
    named = await named_paths(caller, "grep", asked, form.operands, form.files_from)
    if isinstance(named, (Ran, Reads)):
        return named
    if listing and not named:
        return Ran((), 1)
    out = Out("grep")
    roots, trouble = await _grep_roots(caller, form, out, named or gathered((".",), None, asked.cwd), bool(named))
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
    found: dict[str, GrepHit] = {}
    every: list[EntryRow] = []
    facts: list[ResultError] = []
    dirs = tuple(dict.fromkeys(root.path for root in roots if root.directory))
    names = [root.shown or "." for root in roots if root.directory]
    if roots:
        if plan.scan_only and dirs:
            check = await _over(caller, out, dirs, names, "file", SCAN_BOUND)
            if check.failed is not None:
                return check.failed
            if check.over:
                said = (
                    f"-v reads every file beneath {_held(names, which=True)} more than {SCAN_BOUND:,} files; "
                    "name a smaller directory"
                )
                return _refused(caller, out, said, 2)
        one = len(form.patterns) == 1 and form.dialect == "fixed" and "line" not in form.options
        lines = mode == "lines"
        ask = partial(
            caller.fs.grep,
            form.patterns[0] if one else translated.regex,
            paths=tuple(dict.fromkeys(root.path for root in roots)),
            globs=form.includes,
            globs_not=form.excludes,
            case_mode="insensitive" if "ignore_case" in form.options else "sensitive",
            fixed_strings=one,
            word_regexp="word" in form.options,
            invert_match=plan.scan_only,
            before_context=form.before if lines else 0,
            after_context=form.after if lines else 0,
            output_mode=mode,
            max_count=form.max_count if mode != "files" else None,
            authority=caller.authority,
        )
        result = await ask(allow_scan=plan.scan_only)
        if any(fact.kind == ErrorKind.unindexable_pattern for fact in result.errors):
            check = await _over(caller, out, dirs, names, "file", SCAN_BOUND) if dirs else _CountCheck(False)
            if check.failed is not None:
                return check.failed
            if check.over:
                shown = " ".join(form.patterns)
                said = (
                    f"'{shown}' has no run of 3 characters the index can look up, and {_held(names)} more than "
                    f"{SCAN_BOUND:,} files; add a literal of 3 or more characters, or name a smaller directory"
                )
                return _refused(caller, out, said, 2)
            result = await ask(allow_scan=True)
        facts.extend(fact for fact in result.errors if fact.severity != "info")
        found = {str(row.path): row for row in result.rows}
        if listed_beneath and dirs:
            beneath = await caller.fs.glob(
                "*", paths=dirs, kind="file", limit=SCAN_BOUND + 1, authority=caller.authority
            )
            if len(beneath.rows) > SCAN_BOUND:
                flag = "-c" if mode == "count" else "-L"
                said = (
                    f"{flag} prints a line for every file beneath {_held(names, which=True)} more than "
                    f"{SCAN_BOUND:,} files; "
                    "use -l for the files that match, or name a smaller directory"
                )
                return _refused(caller, out, said, 2)
            facts.extend(fact for fact in beneath.errors if fact.severity != "info")
            every = list(beneath.rows)
    selected = _grep_print(out, form, roots, mode, found, every if listed_beneath else None)
    if quiet and selected:
        return out.done(0)
    shown_as = {root.path: root.shown for root in roots}
    trouble = report_facts(caller, out, "grep", facts, shown_as) or trouble
    if trouble:
        return out.done(2)
    return out.done(0 if selected else 1)


def _stat_error_message(fact: ResultError) -> str:
    """The Unix ``strerror`` text for a refused ``stat`` fact, matching the shell machine."""
    if fact.kind == ErrorKind.wrong_kind:
        return "Is a directory" if (fact.data or {}).get("kind") == "directory" else "Not a directory"
    return host_error_message(fact.kind)


async def _grep_roots(
    caller: Caller, form: _GrepForm, out: Out, named: list[Named], explicit: bool
) -> tuple[list[_GrepRoot], bool]:
    """The named paths that are there, told apart by one ``stat`` of them all, and whether one was not.

    A path the path gate refuses is not there, as it was when each operand had a ``stat`` of its own.
    """
    paths = list(dict.fromkeys(one.path for one in named if one.path is not None))
    kinds: dict[str, str | None] = {}
    errors_by_path: dict[str, ResultError] = {}
    batch_error: ResultError | None = None
    if paths:
        stat = await caller.fs.stat(None, paths, authority=caller.authority)
        kinds = {str(row.path): row.kind for row in stat.rows}
        for fact in stat.failures:
            if not is_stat_miss(fact.kind):
                caller.keep(fact)
            target = (fact.data or {}).get(TARGET_KEY)
            if isinstance(target, str):
                errors_by_path.setdefault(target, fact)
            elif fact.path is None:
                batch_error = batch_error or fact
            else:
                errors_by_path.setdefault(str(fact.path), fact)
    roots: list[_GrepRoot] = []
    trouble = False
    for one in named:
        if one.path is None or one.path not in kinds:
            fact = None if one.path is None else (errors_by_path.get(one.path) or batch_error)
            message = "No such file or directory" if fact is None else _stat_error_message(fact)
            if "silent" not in form.options:
                out.err(f"grep: {one.written}: {message}\n")
            trouble = True
            continue
        directory = kinds[one.path] == "directory"
        shown = "" if directory and not explicit and one.written == "." else one.written
        roots.append(_GrepRoot(one.path, shown, directory))
    return roots, trouble


def _grep_print(
    out: Out,
    form: _GrepForm,
    roots: list[_GrepRoot],
    mode: GrepOutputMode,
    found: dict[str, GrepHit],
    beneath: list[EntryRow] | None,
) -> bool:
    """Print what a served ``grep`` found, root by root in the order named; whether a line matched.

    ``beneath`` is every file under the directory roots, for the forms that print a file with no
    match. ``None`` prints a directory's matching files alone.
    """
    quiet = "quiet" in form.options
    without = "files_without" in form.options and "files_with" not in form.options
    show_name = form.with_name if form.with_name is not None else True
    context = form.before > 0 or form.after > 0
    grouped = False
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
                count = (row.count or 0) if row is not None else 0
                out.out(f"{name}:{count}\n" if show_name else f"{count}\n")
            elif row is not None and row.lines:
                # Under context a separator stands between groups that do not touch, in a file and across files.
                last = None
                for line in row.lines:
                    if context and (grouped if last is None else line.start > last + 1):
                        out.out("--\n")
                    for at, text in enumerate(line.content.split("\n"), start=line.start):
                        mark = ":" if at == line.number else "-"
                        named = f"{name}{mark}" if show_name else ""
                        number = f"{at}{mark}" if "number" in form.options else ""
                        out.out(f"{named}{number}{text}\n")
                    last = line.end
                grouped = True
    return selected


def _grep_unread(pattern: str, operands: tuple[str, ...]) -> WalkPlan:
    """The walk of a pattern the verb's language cannot hold, naming its construct where it is known."""
    if "\\<" in pattern or "\\>" in pattern or "\\b" in pattern:
        return WalkPlan("a word edge such as \\<", ", or use -w", operands)
    if "[[:" in pattern:
        return WalkPlan("a class such as [[:digit:]]", ", or write a bracket range such as [0-9]", operands)
    return WalkPlan(f"the pattern '{pattern}'", "", operands)


def _word_edged(literal: str | None) -> bool:
    """Whether ``-w`` of ``literal`` is served: plain text whose first and last characters are a
    letter, a decimal digit or ``_``, where the verb's word edge and the library's agree but beside
    a mark or a digit like ``²``."""
    if not literal:
        return False
    return all(
        ch == "_" or unicodedata.category(ch)[0] == "L" or unicodedata.category(ch) == "Nd"
        for ch in (literal[0], literal[-1])
    )


def _grep_counts(counts: list[tuple[str, int]]) -> tuple[int, int, int | None]:
    """The context before and after a line and the cap of ``-m``, read in the order typed as the
    library reads them: ``-C`` and ``-NUM`` set both sides, and a later count overrides an earlier."""
    before, after, max_count = 0, 0, None
    for letter, count in counts:
        if letter == "m":
            max_count = count
            continue
        if letter != "B":
            after = count
        if letter != "A":
            before = count
    return before, after, max_count


def _grep_pattern(form: _GrepForm) -> Translated | WalkPlan:
    """The form's patterns as one pattern of the verb's language, or the walk of a pattern not served."""
    if "word" in form.options and ("line" in form.options or len(form.patterns) > 1):
        return WalkPlan("-w with -x or more than one pattern", ", or use -e once", form.operands)
    parts: list[Translated] = []
    for pattern in form.patterns:
        translated = verb_regex(pattern, form.dialect)
        if translated is None:
            return _grep_unread(pattern, form.operands)
        if "ignore_case" in form.options and not case_folds_alike(pattern):
            return WalkPlan(
                f"-i with the pattern '{pattern}'", ", or drop -i and write both cases in brackets", form.operands
            )
        if "word" in form.options and not _word_edged(translated.literal):
            return WalkPlan(f"-w with the pattern '{pattern}'", ", or use -w with a plain word", form.operands)
        if "line" in form.options:
            translated = translated._replace(regex=f"^(?:{translated.regex})$", literal=None)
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


def plan_find(words: list[str]) -> IndexedFind | WalkPlan | HandBackPlan:
    """Parse ``find`` words in Rust and decide whether the index serves them or the library walks."""
    tag, payload = extension().shell_parse_find(words)
    if tag == "hand_back":
        return HandBackPlan("library")
    if tag == "walk":
        starts, token = payload
        return WalkPlan(token, ", or select by -name first", tuple(starts))
    starts, mindepth, maxdepth, raw_tests = payload
    tests: list[_FindTest] = []
    for token, reads, value, nocase in raw_tests:
        if reads in ("name", "path") and not fnmatch_safe(value):
            return WalkPlan(token, ", or select by -name first", tuple(starts))
        tests.append(_FindTest(reads, value, nocase=nocase))
    return IndexedFind(tuple(starts), tuple(tests), mindepth, maxdepth)


async def find(caller: Caller, asked: Invocation) -> Ran | None:
    """``find`` served by one call of the ``glob`` verb for each directory it starts from, or ``None``."""
    plan = plan_find(asked.words)
    if isinstance(plan, HandBackPlan):
        return None
    if isinstance(plan, WalkPlan):
        return await _walk_gate(caller, "find", asked.cwd, plan)
    starts, tests, mindepth, maxdepth = plan.starts, plan.tests, plan.mindepth, plan.maxdepth
    names = [test.value for test in tests if test.reads == "name" and not test.nocase]
    pattern = next((name for name in names if glob_safe(name)), "*")
    kind: ObjectKind | None = "directory" if any(t.reads == "type" and t.value == "d" for t in tests) else None
    out = Out("find")
    status = 0
    for start in starts:
        path = absolute(asked.cwd, start)
        stat = await caller.fs.stat(path, authority=caller.authority)
        if not stat.success:
            fact = stat.failures[0]
            if not is_stat_miss(fact.kind):
                caller.keep(fact)
            out.err(f"find: {quoted(start)}: {_stat_error_message(fact)}\n")
            status = 1
            continue
        directory = stat.rows[0].kind == "directory"
        visits = [(start, directory, 0)]
        if directory and (maxdepth is None or maxdepth > 0):
            listing = await caller.fs.glob(
                pattern, paths=(path,), kind=kind, max_count=None, authority=caller.authority
            )
            if not listing.success:
                report(caller, out, "find", listing, {path: start})
                status = 1
                continue
            if listing.errors:
                report(caller, out, "find", listing, {path: start})
                status = 1
            beneath = sorted(
                (tuple(_relative(path, str(row.path)).split("/")), row.kind == "directory")
                for row in listing.rows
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


async def _walk_gate(caller: Caller, program: str, cwd: str, walks: WalkPlan) -> Ran | None:
    """``None`` hands a recursive line to the library's walk when its roots hold at most
    :data:`WALK_BOUND` entries; over it, the line is refused in words that say what to type."""
    typed = walks.operands or (".",)
    paths = tuple(dict.fromkeys(absolute(cwd, one) for one in typed))
    out = Out(program)
    status = 2 if program == "grep" else 1
    check = await _over(caller, out, paths, list(typed), None, WALK_BOUND, status=status)
    if check.failed is not None:
        return check.failed
    if not check.over:
        return None
    said = (
        f"{walks.what} is not served from the index, and {_held(list(typed))} more than {WALK_BOUND:,} "
        f"entries; name a smaller directory{walks.advice}"
    )
    return _refused(caller, out, said, status)


async def _over(
    caller: Caller,
    out: Out,
    roots: tuple[str, ...],
    names: list[str],
    kind: ObjectKind | None,
    bound: int,
    *,
    status: int = 2,
) -> _CountCheck:
    """Whether more than ``bound`` entries of ``kind`` lie beneath ``roots``: one page of ``glob``
    whose ``limit`` stops the fetch just past the bound, as the caller, so a caller who sees part
    of a root is counted on that part. A count that failed or was cut short refuses the line."""
    found = await caller.fs.glob("*", paths=roots, kind=kind, limit=bound + 1 + len(roots), authority=caller.authority)
    fact = next((one for one in found.errors if one.severity != "info" and one.kind != ErrorKind.not_found), None)
    if fact is not None:
        caller.keep(fact)
        what = "files" if kind == "file" else "entries"
        out.err(
            f"{out.name}: could not count the {what} beneath {', '.join(names)}: {reason(fact)}; "
            "name a smaller directory\n"
        )
        return _CountCheck(False, out.done(status))
    return _CountCheck(sum(1 for row in found.rows if any(_under(root, str(row.path)) for root in roots)) > bound)


def _refused(caller: Caller, out: Out, said: str, status: int) -> Ran:
    """A line refused before it reads, kept as a fact of the line and said on one line after what
    the line has written."""
    caller.keep(classified(ErrorKind.budget_exhausted, detail=said))
    out.err(f"{out.name}: {said}\n")
    return out.done(status)


def _held(names: list[str], *, which: bool = False) -> str:
    """The roots a refusal names, with the verb that agrees with them: ``ROOT holds``, or ``ROOT, which holds``."""
    joined = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
    verb = "holds" if len(names) == 1 else "hold"
    return f"{joined}, which {verb}" if which else f"{joined} {verb}"


def _count(value: str, *, context: bool = False) -> int:
    """A count typed to ``grep`` in decimal digits, held at the verb's ceiling, which no body reaches; ``-1`` where
    it is not in digits, or is a context the library reads as none, past its 32-bit count."""
    if not (value.isascii() and value.isdigit()):
        return -1
    digits = value.lstrip("0")
    # A count of more digits than the library's largest has is past both bounds, and is never converted.
    count = _LIBRARY_COUNT + 1 if len(digits) > _LIBRARY_DIGITS else int(digits or "0")
    return -1 if context and count > _LIBRARY_COUNT else min(count, INT_CEILING)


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
