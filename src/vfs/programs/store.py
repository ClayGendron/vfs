"""The process's one ``Wasiverse``, and what is known through it of the programs on this machine.

A program's files are put in wasiverse's own store by the host, as its application is built: vfs has no
command, method or keyword that downloads. Every use vfs makes of wasiverse is a method of the one object:

    done = await shared_wasiverse().run_async("jq", ["-n", "1+1"])

The object holds settings and no engine, so one made before a fork serves the child. Its first ``catalog``,
``manual`` or run starts the engine, and a child forked after that can run no program, which is why a file
system asks :func:`downloaded_programs` at its start and never as it is made.
"""

from __future__ import annotations

import os
from functools import cache
from types import MappingProxyType
from typing import TYPE_CHECKING, Final

from wasiverse import Wasiverse

from vfs.paths import Path
from vfs.programs import PROGRAMS_LOGGER
from vfs.result_errors import ErrorKind, classified

if TYPE_CHECKING:
    from collections.abc import Mapping

    from wasiverse import NotDownloaded

    from vfs.result_errors import ResultError

TRUST_COPIES_VARIABLE: Final = "VFS_TRUST_COPIED_PROGRAMS"
"""Set to ``1``, compiled programs copied from another machine or folder are loaded; a host sets it for its own."""

STORE_VARIABLE: Final = "WASIVERSE_STORE"
"""Wasiverse's own variable for the folder of its store, read here for the host's log alone."""

PROGRAM_WORDS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "awk": "awk",
        "jq": "jq",
        "jaq": "jq",
        "js": "js",
        "node": "js",
        "bun": "js",
        "qjs": "js",
        "perl": "perl",
        "python": "python",
        "python3": "python",
        "rg": "rg",
        "ripgrep": "rg",
        "sed": "sed",
        "sqlite3": "sqlite3",
        "utils": "utils",
        "base64": "utils",
        "cmp": "utils",
        "column": "utils",
        "comm": "utils",
        "df": "utils",
        "diff": "utils",
        "du": "utils",
        "less": "utils",
        "ln": "utils",
        "md5sum": "utils",
        "paste": "utils",
        "readlink": "utils",
        "realpath": "utils",
        "rev": "utils",
        "sha256sum": "utils",
        "yes": "utils",
    }
)
"""Each word the pinned release answers to, a program's name or an alias, and the program it runs.

It is a constant because asking wasiverse would start its engine, and the words are reserved before any start.
"""


# ---------------------------------------------------------------------------
# The one object
# ---------------------------------------------------------------------------


@cache
def shared_wasiverse() -> Wasiverse:
    """The process's one ``Wasiverse``, made at the first call and kept, over wasiverse's own store and cache.

    A compiled program is machine code the process runs, so one copied here from elsewhere is loaded only
    where the host sets ``VFS_TRUST_COPIED_PROGRAMS=1``. Two threads that make the first call together may each
    make one; both hold the same settings, so they share one engine.
    """
    return Wasiverse(trust_copied_cache=_copies_are_trusted())


# ---------------------------------------------------------------------------
# What is downloaded
# ---------------------------------------------------------------------------


def downloaded_programs() -> frozenset[str]:
    """The names of the programs whose files are present, read from the catalogue once, opening no program's file.

    A catalogue that cannot be read answers no program and logs why, so that no verb fails and the shell's
    own words are served: a child forked after wasiverse's engine started raises here.
    """
    try:
        programs = shared_wasiverse().catalog()
    except Exception as exc:
        PROGRAMS_LOGGER.warning(
            "the catalogue of programs was not read, so none is offered: %s: %s", type(exc).__name__, exc
        )
        return frozenset()
    return frozenset(program.name for program in programs if program.downloaded)


# ---------------------------------------------------------------------------
# A program whose files have gone
# ---------------------------------------------------------------------------


def files_gone(word: str, error: NotDownloaded) -> ResultError:
    """The refusal of *word*, one of :data:`PROGRAM_WORDS`, whose run raised *error*, and the line of the host's log.

    The caller is told the program and no folder of the host's. The log is told the store and wasiverse's own
    message, which names the command that restores the program.
    """
    program = PROGRAM_WORDS[word]
    PROGRAMS_LOGGER.warning(
        "%s did not run: the files of the program %s are not right in the store %s: %s",
        word,
        program,
        os.environ.get(STORE_VARIABLE) or "the platform's folder",
        error,
    )
    return classified(
        ErrorKind.program_unavailable,
        Path(f"/bin/{word}"),
        detail=f"{word}: the program {program} is not in this application's program store",
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _copies_are_trusted() -> bool:
    """Whether the host said ``1``; any other value but empty and ``0`` is logged, since it changes nothing."""
    value = os.environ.get(TRUST_COPIES_VARIABLE, "")
    if value not in ("", "0", "1"):
        PROGRAMS_LOGGER.warning(
            "%s is %r, which is not 1, so a compiled program copied from elsewhere is not loaded",
            TRUST_COPIES_VARIABLE,
            value,
        )
    return value == "1"
