"""The vfs host's own shell manuals, brand, and short-name spellings.

The ``vfs-shell`` crate is host-agnostic and ships only Unix library, bash builtin, keyword,
and refused-word manuals under the generic ``shell`` brand. This module owns everything specific
to the vfs host: the ``vfs shell`` brand string, the nine manuals for vfs verbs with no Unix name,
the vfs-annotated ``grep`` manual (documenting ``--include``, ``--exclude``, and ``--files-from``),
and the ``trav`` -> ``traverse`` spelling. All of these are passed to the shell machine via
``Config`` so ``NAME --help``, ``help NAME``, ``man NAME``, and ``NAME --version`` agree by
construction without hardcoding vfs inside ``crates/vfs-shell``.
"""

from __future__ import annotations

from typing import Final

from vfs.native import extension

SHELL_BRAND: Final = "vfs shell"
"""The brand printed in ``NAME --version`` on the vfs host."""

SPELLINGS: Final[dict[str, str]] = {"trav": "traverse"}
"""Short names for host programs; each runs the program it names and prints that program's manual."""

VERB_MANUALS: Final[dict[str, str]] = {
    "edit": """\
Usage: edit [-a] PATH OLD NEW
Replace the first OLD in PATH with NEW.

Options:
  -a, --all      replace every OLD
      --help     print this manual and exit
      --version  print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 done; 1 refused; 2 misuse.

Example:
  edit /docs/a.md 'teh' 'the'
""",
    "glob": """\
Usage: glob [-t f|d] [-n MAX] [--files-from=FILE] PATTERN [PATH]...
Print the paths whose names or paths match PATTERN.

The paths are looked for beneath each PATH, or every mount.

Options:
  -t, --type=f|d         only files, or only directories
  -n, --max-count=MAX    print at most MAX paths
      --files-from=FILE  read more PATHs from FILE, one a line; - is
                         standard input
      --help             print this manual and exit
      --version          print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 found; 1 found nothing; 2 trouble.

Example:
  glob '**/*.md' /docs
""",
    "grant": """\
Usage: grant PATH PRINCIPAL LEVEL
Give PRINCIPAL the level LEVEL at PATH and beneath.

LEVEL is list, read, add, contribute or read_write.

Options:
      --help     print this manual and exit
      --version  print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 done; 1 refused; 2 misuse.

Example:
  grant /docs alice read
""",
    "grants": """\
Usage: grants PATH
Print PATH PRINCIPAL LEVEL for each grant deciding access at PATH.

Options:
      --help     print this manual and exit
      --version  print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 done; 1 refused; 2 misuse.

Example:
  grants /docs/a.md
""",
    "mkedge": """\
Usage: mkedge -t TYPE SOURCE TARGET
Make an edge of TYPE from SOURCE to TARGET, or refresh it.

Options:
  -t, --type=TYPE  the edge's type
      --help       print this manual and exit
      --version    print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 done; 1 refused; 2 misuse.

Example:
  mkedge -t cites /docs/a.md /docs/b.md
""",
    "revoke": """\
Usage: revoke PATH PRINCIPAL
Remove the grant of PRINCIPAL at exactly PATH.

Options:
      --help     print this manual and exit
      --version  print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 done; 1 refused; 2 misuse.

Example:
  revoke /docs alice
""",
    "rmedge": """\
Usage: rmedge -t TYPE SOURCE TARGET
Remove the edge of TYPE from SOURCE to TARGET.

Options:
  -t, --type=TYPE  the edge's type
      --help       print this manual and exit
      --version    print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 done; 1 refused; 2 misuse.

Example:
  rmedge -t cites /docs/a.md /docs/b.md
""",
    "search": """\
Usage: search [-n LIMIT] [--files-from=FILE] QUERY [PATH]...
Print the paths that best match QUERY, best first.

The paths are looked for beneath each PATH, or every mount.

Options:
  -n, --limit=LIMIT      print at most LIMIT paths (10)
      --files-from=FILE  read more PATHs from FILE, one a line; - is
                         standard input
      --help             print this manual and exit
      --version          print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 found; 1 found nothing; 2 trouble.

Example:
  search 'token expiry' /docs
""",
    "traverse": """\
Usage: traverse [OPTION]... [--files-from=FILE] METHOD [START]...
Walk the edges from each START by METHOD.

METHOD is inbound, outbound, neighborhood or meet.

Options:
  -d, --depth=DEPTH         hops from the nearest start, or all (1)
  -t, --type=TYPE           follow edges of TYPE
  -T, --exclude-type=TYPE   leave edges of TYPE out
  -n, --limit=LIMIT         at most LIMIT nodes from each storage (128)
  -m, --minimal             a meet keeps only the nodes that hold the
                            starts together
  -e, --edges               print SOURCE TYPE TARGET for each edge, not
                            the nodes
      --files-from=FILE     read more STARTs from FILE, one a line; - is
                            standard input
      --help                print this manual and exit
      --version             print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 found; 1 found nothing; 2 trouble.

Example:
  traverse -d 2 outbound /docs/a.md
""",
}

GREP_MANUAL: Final = """\
Usage: grep [OPTION]... PATTERNS [FILE]...
Print each line of each FILE, or of standard input, that matches.

On vfs, --include, --exclude and --files-from are served with -r or -R
(--files-from implies -r), spelled with '=', when every FILE is a directory,
with no --include after an --exclude, with no -c beside --include or
--exclude, with every other option one of -EFGeiynlLcrRhHsqvwx, -mABC or
-NUM with a count in digits, -m above 0, their long forms, --color and
--line-buffered, and a GLOB of characters, '*', '?' and brackets, no '/',
'**', '{' or '}'. Any other form of them is refused as not supported.

Options:
  -E, --extended-regexp, -G, --basic-regexp  extended, or basic, regexps
  -F, --fixed-strings, --fixed-regexp        PATTERNS are strings, not regexps
  -e, --regexp=PATTERNS, -f, --file=FILE     PATTERNS given, or read from FILE
  -i, -y, --ignore-case, -v, --invert-match  ignore case; select non-matches
  -w, --word-regexp, -x, --line-regexp       match whole words, or whole lines
  -c, --count, -o, --only-matching           print counts, or only the matches
  -l, --files-with-matches, -L, --files-without-match
                                             print the names that match, or not
  -q, --quiet, --silent, -s, --no-messages   print nothing, or no error message
  -n, --line-number, -H, --with-filename     prefix the line number, or the name
  -h, --no-filename, -Z, --null              no name, or a NUL after each name
  -r, -R, --recursive, --dereference-recursive
                                             search each directory's files too
  -m, --max-count=NUM, --files-from[=FILE]   at most NUM lines; FILE: see On vfs
  -A, --after-context=NUM, -B, --before-context=NUM, -C, --context=NUM
                                             NUM lines after, before or around
  -0, -1, -2, -3, -4, -5, -6, -7, -8, -9     -NUM is the same as -C NUM
  -b, --byte-offset, -a, -I, -U, --text, --binary, --line-buffered
                                             -b: offsets; the rest: no effect
      --color[=WHEN], --colour[=WHEN]        accepted and has no effect
      --help                                 print this manual and exit
      --version                              print the shell's version and exit

  Any option not listed here is refused.

Not served: --perl-regexp, --binary-files, --devices, --directories, --exclude,
  --exclude-from, --exclude-dir, --group-separator, --include, --no-ignore-case,
  --initial-tab, --label, --no-group-separator, --null-data.

Exit status: 0 a line matched; 1 no line matched; 2 an error.
"""

_HOST_MANUAL_MAP: Final[dict[str, str]] = {**VERB_MANUALS, "grep": GREP_MANUAL}

HOST_MANUALS: Final[tuple[tuple[str, str], ...]] = tuple(sorted(_HOST_MANUAL_MAP.items()))
"""``(name, text)`` pairs supplied to ``ShellMachine`` for host-only verbs and the vfs ``grep`` note."""

HOST_SPELLINGS: Final[tuple[tuple[str, str], ...]] = tuple(sorted(SPELLINGS.items()))
"""``(alias, canonical)`` pairs supplied to ``ShellMachine`` so ``help`` and ``man`` resolve spellings."""


def manual(name: str) -> str | None:
    """The manual of ``name`` on the vfs host, checking host manuals and spellings before the crate."""
    canonical = SPELLINGS.get(name, name)
    if canonical in _HOST_MANUAL_MAP:
        return _HOST_MANUAL_MAP[canonical]
    return extension().shell_manual(canonical)


def version(name: str) -> str:
    """What ``NAME --version`` prints on the vfs host."""
    return extension().shell_version(name, SHELL_BRAND)
