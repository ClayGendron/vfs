"""The vfs host's own shell manuals, brand, and short-name spellings.

The ``vfs-shell`` crate is host-agnostic and ships only Unix library, bash builtin, keyword,
and refused-word manuals under the generic ``shell`` brand. This module owns everything specific
to the vfs host: the ``vfs shell`` brand string, the manuals of the vfs programs with no Unix name,
the vfs-annotated ``grep`` manual (documenting ``--include``, ``--exclude``, and ``--files-from``),
and the ``trav`` -> ``traverse`` spelling. All of these are passed to the shell machine via
``Config`` so ``NAME --help``, ``help NAME``, ``man NAME``, and ``NAME --version`` agree by
construction without hardcoding vfs inside ``crates/vfs-shell``.
"""

from __future__ import annotations

import textwrap
from typing import Final

from vfs.native import extension

SHELL_BRAND: Final = "vfs shell"
"""The brand printed in ``NAME --version`` on the vfs host."""

SPELLINGS: Final[dict[str, str]] = {"trav": "traverse"}
"""Short names for host programs; each runs the program it names and prints that program's manual."""

DOT: Final = "."
"""The builtin bash also spells ``source``; the path gate reads ``/bin/.`` as ``/bin``, so it is listed nowhere."""

DOT_HELD_AT: Final = "source"
"""The word whose path decides ``.``: bash runs the two as one builtin, so ``.`` is held exactly where it is."""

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
    "skills": """\
Usage: skills [-n MAX] [--files-from=FILE] [PATH]...
  or:  skills --check [--files-from=FILE] PATH...
Print each skill you may read: its directory, a tab, and its
description. A skill is a directory that holds a well-formed SKILL.md.

The skills are looked for beneath each PATH, or every mount.

With --check, say whether each PATH, a SKILL.md or a directory that
holds one, is a well-formed skill: the line PATH: ok, or one line
PATH: FIELD: WORDS for each rule it breaks.

The name is 1 to 64 lower-case letters, digits and single hyphens, and
is its directory's name; the description is 1 to 1,024 characters with
no < or >. The page "The format of a skill" states the format in full.

Options:
  -n, --max-count=MAX    print at most MAX skills
      --check            check each PATH in place of listing
      --files-from=FILE  read more PATHs from FILE, one a line; - is
                         standard input
      --help             print this manual and exit
      --version          print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 found, or every PATH ok; 1 found nothing, or a fault;
2 trouble.

Example:
  skills /team
  skills --check /team/skills/quarterly-report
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
    "versions": """\
Usage: versions [-n LIMIT] [--after=KEY] PATH
Print version history for PATH newest first: VERSION DATE ACTOR DIFF SIZE.

Options:
  -n, --limit=LIMIT  print at most LIMIT versions (100)
      --after=KEY    resume after the continuation key from a previous page
      --help         print this manual and exit
      --version      print the shell's version and exit

  Any option not listed here is refused.

Exit status: 0 done; 1 refused; 2 misuse.

Example:
  versions -n 10 /docs/a.md
""",
}

_GREP_VFS_NOTE: Final = """\
On vfs, --include, --exclude and --files-from are served with -r or -R
(--files-from implies -r), spelled with '=', when every FILE is a directory,
with no --include after an --exclude, with no -c beside --include or
--exclude, with every other option one of -EFGeiynlLcrRhHsqvwx, -mABC or
-NUM with a count in digits, -m above 0, their long forms, --color and
--line-buffered, and a GLOB of characters, '*', '?' and brackets, no '/',
'**', '{' or '}'. Any other form of them is refused as not supported."""

_GREP_HOST_SERVED: Final[frozenset[str]] = frozenset({"--include", "--exclude"})


def _build_grep_manual() -> str:
    """Overlay the vfs ``grep`` note onto the crate's generated manual and drop flags vfs serves from ``Not served``."""
    base = extension().shell_manual("grep")
    assert base is not None
    head, rest = base.split("\nOptions:\n", 1)
    opts_and_tail = rest.replace("FILE: host index", "FILE: see On vfs", 1)
    before_not, not_and_tail = opts_and_tail.split("Not served:", 1)
    raw_not, after_not = not_and_tail.split("\n\n", 1)
    kept = [
        item
        for raw in raw_not.replace("\n", " ").split(",")
        if (item := raw.strip().rstrip(".")) and item not in _GREP_HOST_SERVED
    ]
    wrapped_not = textwrap.fill(
        "Not served: " + ", ".join(kept) + ".",
        width=78,
        subsequent_indent="  ",
        break_long_words=False,
        break_on_hyphens=False,
    )
    return f"{head}\n{_GREP_VFS_NOTE}\n\nOptions:\n{before_not}{wrapped_not}\n\n{after_not}"


GREP_MANUAL: Final[str] = _build_grep_manual()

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
