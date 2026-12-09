"""``grep`` and ``find``, served from the indexed verbs where the verbs' answer is GNU's.

The two programs keep GNU's names and GNU's output. A search of a tree runs in one of three ways.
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

from vfs.params import INT_CEILING
from vfs.result_errors import ErrorKind
from vfs.results import classified
from vfs.shell.invocation import (
    FILES_FROM,
    Out,
    Ran,
    Reads,
    absolute,
    gathered,
    named_paths,
    quoted,
    reason,
    report,
)
from vfs.shell.patterns import case_folds_alike, fnmatch_safe, glob_safe, verb_regex
from vfs.storage.backends import SCAN_TIER_BUDGET

if TYPE_CHECKING:
    from vfs.models import EntryRow, GrepHit
    from vfs.ops import GrepOutputMode
    from vfs.paths import ObjectKind
    from vfs.results import ResultError
    from vfs.shell.invocation import Caller, Invocation, Named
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
    "w": "word",
    "v": "invert",
    "x": "line",
}
"""The short options of ``grep`` a served form may carry, each by what it sets."""

_GREP_WALKED: Final[dict[str, str]] = {
    "o": ", or use -n to print the matching lines",
    "b": "",
    "Z": "",
    "a": "",
    "I": "",
    "U": "",
    "f": ", or give each pattern with -e",
}
"""The short options the library reads and the index does not serve, each with what to type instead."""

_GREP_LONG_WALKED: Final[dict[str, str]] = {
    "only-matching": "o",
    "byte-offset": "b",
    "null": "Z",
    "text": "a",
    "binary": "U",
}

_GREP_VALUED: Final = frozenset("mABC")
"""The short options of ``grep`` a served form may carry that take a count: ``-m`` and the context."""

_LIBRARY_COUNT: Final = 2**32 - 1
"""The largest context the library reads; it reads a larger ``-A``, ``-B`` or ``-C`` as none."""

_LIBRARY_DIGITS: Final = len(str(_LIBRARY_COUNT))
"""Digits of the library's largest count; a count typed with more is past it and the verb's ceiling."""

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
    "invert-match": "v",
    "line-regexp": "x",
    "word-regexp": "w",
    "fixed-regexp": "F",
}

_GREP_LIBRARY_LONG: Final = (
    "basic-regexp", "extended-regexp", "fixed-regexp", "fixed-strings", "perl-regexp", "after-context",
    "before-context", "binary-files", "byte-offset", "context", "color", "colour", "count", "devices",
    "directories", "dereference-recursive", "exclude", "exclude-from", "exclude-dir", "file",
    "files-with-matches", "files-without-match", "group-separator", "include", "ignore-case",
    "no-ignore-case", "initial-tab", "label", "line-buffered", "line-number", "line-regexp", "max-count",
    "no-filename", "no-group-separator", "no-messages", "null", "null-data", "only-matching", "quiet",
    "recursive", "regexp", "invert-match", "silent", "text", "binary", "with-filename", "word-regexp",
    "files-from",
)  # fmt: skip
"""The long options the library's ``grep`` reads, so a unique prefix of one is read as that one."""

_GREP_LONG_SAME: Final[dict[str, str]] = {"fixed-regexp": "fixed-strings", "colour": "color"}
"""The long names of ``grep`` that stand for the option another name stands for, by that name."""

_GREP_LONG_VALUED: Final[dict[str, str]] = {
    "max-count": "m",
    "after-context": "A",
    "before-context": "B",
    "context": "C",
}

_GREP_IGNORED: Final = frozenset({"color", "colour", "line-buffered"})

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
    before: int = 0
    after: int = 0
    max_count: int | None = None


class _Walks(NamedTuple):
    """A recursive line the index does not serve and the library walks: what is not served, what
    to type instead, and the paths the walk starts from."""

    what: str
    advice: str
    operands: tuple[str, ...]


class _GrepRoot(NamedTuple):
    """One root of a served ``grep``: its path, the name its files print under, and its kind."""

    path: str
    shown: str
    directory: bool


async def grep(caller: Caller, asked: Invocation) -> Ran | Reads | None:
    """``grep -r``, or ``grep`` over a list of paths, served by one call of the ``grep`` verb.

    ``None`` hands the line to the library. A line that names a list is never handed back once
    it is served: the library does not read the option, so a verb answer that carries an error
    or a warning prints the matches it holds, then each reason, keeps each as a fact of the line,
    and exits 2. A note of less weight than a warning is neither printed nor counted.
    """
    form = _grep_form(asked.words)
    if form is None or isinstance(form, Ran):
        return form
    if isinstance(form, _Walks):
        return await _walk_gate(caller, "grep", asked.cwd, form)
    translated = _grep_pattern(form)
    if isinstance(translated, _Walks):
        if form.files_from is not None:
            return None
        return await _walk_gate(caller, "grep", asked.cwd, translated)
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
        invert = "invert" in form.options
        if invert and dirs:
            over = await _over(caller, out, dirs, names, "file", SCAN_BOUND)
            if over is not False:
                said = (
                    f"-v reads every file beneath {_held(names, which=True)} more than {SCAN_BOUND:,} files; "
                    "name a smaller directory"
                )
                return over if isinstance(over, Ran) else _refused(caller, out, said, 2)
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
            invert_match=invert,
            before_context=form.before if lines else 0,
            after_context=form.after if lines else 0,
            output_mode=mode,
            max_count=form.max_count if mode != "files" else None,
            authority=caller.authority,
        )
        result = await ask(allow_scan=invert)
        if any(fact.kind == ErrorKind.unindexable_pattern for fact in result.errors):
            over = await _over(caller, out, dirs, names, "file", SCAN_BOUND) if dirs else False
            if over is not False:
                shown = " ".join(form.patterns)
                said = (
                    f"'{shown}' has no run of 3 characters the index can look up, and {_held(names)} more than "
                    f"{SCAN_BOUND:,} files; add a literal of 3 or more characters, or name a smaller directory"
                )
                return over if isinstance(over, Ran) else _refused(caller, out, said, 2)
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
    for fact in facts:
        caller.keep(fact)
        where = shown_as.get(str(fact.path), str(fact.path)) if fact.path is not None else None
        out.err(f"grep: {where}: {reason(fact)}\n" if where is not None else f"grep: {reason(fact)}\n")
    if trouble or facts:
        return out.done(2)
    return out.done(0 if selected else 1)


async def _grep_roots(
    caller: Caller, form: _GrepForm, out: Out, named: list[Named], explicit: bool
) -> tuple[list[_GrepRoot], bool]:
    """The named paths that are there, told apart by one ``stat`` of them all, and whether one was not.

    A path the path gate refuses is not there, as it was when each operand had a ``stat`` of its own.
    """
    paths = list(dict.fromkeys(one.path for one in named if one.path is not None))
    kinds: dict[str, str | None] = {}
    if paths:
        stat = await caller.fs.stat(None, paths, authority=caller.authority)
        kinds = {str(row.path): row.kind for row in stat.rows}
    roots: list[_GrepRoot] = []
    trouble = False
    for one in named:
        if one.path is None or one.path not in kinds:
            if "silent" not in form.options:
                out.err(f"grep: {one.written}: No such file or directory\n")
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


def _grep_form(words: list[str]) -> _GrepForm | _Walks | Ran | None:
    """Read a ``grep`` line the way GNU's getopt does: ``None`` when the library must read it, a walk
    for a recursive line with an option the library reads and the index does not, and the misuse of
    a list named twice. A list named with ``--files-from=FILE`` implies ``-r``."""
    options: set[str] = set()
    dialect: Dialect = "basic"
    with_name: bool | None = None
    patterns: list[str] = []
    includes: list[str] = []
    excludes: list[str] = []
    operands: list[str] = []
    files_from: str | None = None
    counts: list[tuple[str, int]] = []
    digits: str | None = None
    walked: str | None = None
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
            name = _grep_long_name(name)
            digits = None
            if name in _GREP_IGNORED:
                continue
            if name == FILES_FROM:
                if not equals:
                    return None
                if files_from is not None:
                    return Ran(((2, _GREP_LIST_TWICE.encode()),), 2)
                files_from = value
                continue
            if name in _GREP_LONG_WALKED:
                walked = walked or _GREP_LONG_WALKED[name]
                continue
            if name in ("regexp", "file") and not equals:
                if index >= len(words):
                    return None
                value = words[index]
                index += 1
                equals = "="
            if name == "file":
                walked = walked or "f"
                patterns.append(value)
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
            if name in _GREP_LONG_VALUED:
                if not equals:
                    if index >= len(words):
                        return None
                    value = words[index]
                    index += 1
                counts.append((_GREP_LONG_VALUED[name], _count(value, context=name != "max-count")))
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
            if letter.isascii() and letter.isdigit():
                # Adjacent digits are one context count, as the library reads GNU's ``-NUM``.
                digits = (digits or "") + letter
                counts.append(("C", _count(digits)))
                continue
            digits = None
            if letter == "e" or letter == "f" or letter in _GREP_VALUED:
                value = letters[at:] if at < len(letters) else (words[index] if index < len(words) else None)
                if value is None:
                    return None
                if at >= len(letters):
                    index += 1
                if letter == "e":
                    patterns.extend(value.split("\n"))
                elif letter == "f":
                    walked = walked or "f"
                    patterns.append(value)
                else:
                    counts.append((letter, _count(value, context=letter != "m")))
                break
            if letter in _GREP_WALKED:
                walked = walked or letter
                continue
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
    before, after, max_count = _grep_counts(counts)
    if not patterns:
        if not operands:
            return None
        patterns.extend(operands.pop(0).split("\n"))
    if any(not glob_safe(glob) for glob in (*includes, *excludes)):
        return None
    if (includes or excludes) and "count" in options:
        return None
    if "-" in operands:
        if files_from is not None or len(operands) == 1:
            return None
        return _Walks("- beside a directory", ", or search the directory and the input apart", tuple(operands))
    if walked is None and (before < 0 or after < 0 or (max_count is not None and max_count < 1)):
        walked = "m" if max_count == 0 else "count"
    if walked is not None:
        if files_from is not None or includes or excludes:
            return None
        what = {"m": "-m 0", "count": "a count not written in decimal digits"}.get(walked, f"-{walked}")
        return _Walks(what, _GREP_WALKED.get(walked, ""), tuple(operands))
    return _GrepForm(
        tuple(patterns),
        dialect,
        frozenset(options),
        with_name,
        tuple(includes),
        tuple(excludes),
        tuple(operands),
        files_from,
        before,
        after,
        max_count,
    )


def _grep_unread(pattern: str, operands: tuple[str, ...]) -> _Walks:
    """The walk of a pattern the verb's language cannot hold, naming its construct where it is known."""
    if "\\<" in pattern or "\\>" in pattern or "\\b" in pattern:
        return _Walks("a word edge such as \\<", ", or use -w", operands)
    if "[[:" in pattern:
        return _Walks("a class such as [[:digit:]]", ", or write a bracket range such as [0-9]", operands)
    return _Walks(f"the pattern '{pattern}'", "", operands)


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


def _grep_long_name(name: str) -> str:
    """A long option as the library's getopt reads it: the one name it is, or a prefix of one name
    or of names that all stand for one option, as ``--fixed`` and ``--colo`` are."""
    if name in _GREP_LIBRARY_LONG:
        return name
    found = [known for known in _GREP_LIBRARY_LONG if known.startswith(name)]
    stands_for = {_GREP_LONG_SAME.get(known, known) for known in found}
    return found[0] if len(stands_for) == 1 else name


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


def _grep_pattern(form: _GrepForm) -> Translated | _Walks:
    """The form's patterns as one pattern of the verb's language, or the walk of a pattern not served."""
    if "word" in form.options and ("line" in form.options or len(form.patterns) > 1):
        return _Walks("-w with -x or more than one pattern", ", or use -e once", form.operands)
    parts: list[Translated] = []
    for pattern in form.patterns:
        translated = verb_regex(pattern, form.dialect)
        if translated is None:
            return _grep_unread(pattern, form.operands)
        if "ignore_case" in form.options and not case_folds_alike(pattern):
            return _Walks(
                f"-i with the pattern '{pattern}'", ", or drop -i and write both cases in brackets", form.operands
            )
        if "word" in form.options and not _word_edged(translated.literal):
            return _Walks(f"-w with the pattern '{pattern}'", ", or use -w with a plain word", form.operands)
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


class _FindTest(NamedTuple):
    """One test of a served ``find``: what it reads, the kind it compares, or the pattern it matches.

    A pattern is matched as GNU ``fnmatch`` reads it with no flags. With ``nocase``, both sides are
    first lowered one character at a time, as ``FNM_CASEFOLD`` lowers each with glibc's ``towlower``.
    """

    reads: str
    value: str
    nocase: bool = False


_FIND_WALKED_ALONE: Final = frozenset(
    {"!", "-not", "-o", "-or", "(", "-empty", "-prune", "-quit", "-depth", "-d", "-false", "-print", "-print0"}
)
"""The tests and operators of ``find`` with no value that the library walks for and ``glob`` cannot judge."""

_FIND_WALKED: Final = frozenset(
    {"-size", "-newer", "-type", "-name", "-iname", "-path", "-wholename", "-ipath", "-maxdepth", "-mindepth"}
)
"""The tests of ``find`` with a value the library walks for, where ``glob`` cannot judge that value."""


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
    if isinstance(read, str):
        walks = _Walks(read, ", or select by -name first", tuple(starts))
        return await _walk_gate(caller, "find", cwd, walks)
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
        directory = stat.rows[0].kind == "directory"
        visits = [(start, directory, 0)]
        if directory and (maxdepth is None or maxdepth > 0):
            listing = await caller.fs.glob(
                pattern, paths=(path,), kind=kind, max_count=None, authority=caller.authority
            )
            if not listing.success or listing.errors:
                report(caller, out, "find", listing, {path: start})
                status = 1
                continue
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


def _find_expression(tokens: list[str]) -> tuple[list[_FindTest], int, int | None] | str | None:
    """A ``find`` expression of tests joined by and, its global depth options first; the first test
    the library walks for and the index does not serve; or ``None`` for the library to read."""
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
        if token in _FIND_WALKED_ALONE:
            return token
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
            return token if token in _FIND_WALKED else None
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


async def _walk_gate(caller: Caller, program: str, cwd: str, walks: _Walks) -> Ran | None:
    """``None`` hands a recursive line to the library's walk when its roots hold at most
    :data:`WALK_BOUND` entries; over it, the line is refused in words that say what to type."""
    typed = walks.operands or (".",)
    paths = tuple(dict.fromkeys(absolute(cwd, one) for one in typed))
    out = Out(program)
    status = 2 if program == "grep" else 1
    over = await _over(caller, out, paths, list(typed), None, WALK_BOUND, status=status)
    if over is False:
        return None
    said = (
        f"{walks.what} is not served from the index, and {_held(list(typed))} more than {WALK_BOUND:,} "
        f"entries; name a smaller directory{walks.advice}"
    )
    return over if isinstance(over, Ran) else _refused(caller, out, said, status)


async def _over(
    caller: Caller,
    out: Out,
    roots: tuple[str, ...],
    names: list[str],
    kind: ObjectKind | None,
    bound: int,
    *,
    status: int = 2,
) -> bool | Ran:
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
        return out.done(status)
    return sum(1 for row in found.rows if any(_under(root, str(row.path)) for root in roots)) > bound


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
