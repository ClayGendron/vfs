"""The folder of a session under ``/tmp``: its path, the owner's segment, and the sentence a refusal gains.

Every session has one folder in the root storage, ``/tmp/<owner's segment>/<id>``. The owner's
segment is the session's owner id written as one segment of a path, by :func:`owner_segment`,
which :mod:`vfs.paths` defines and this module re-exports. The names here read a path and nothing
else: no function does I/O.

```python
owner_segment("ada@example.com")  # "ada@example.com"
owner_segment("auth0/ada")  # "auth0%2Fada"
session_temp_path("ann", "s1")  # "/tmp/ann/s1"
beneath_tmp("/.vfs/trash/tmp/ann/s1/out.txt")  # True (seam trash address)
```
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, Literal, TypeVar

from vfs.paths import TMP_ROOT as TMP_ROOT
from vfs.paths import address_of, is_within
from vfs.paths import beneath_tmp as beneath_tmp
from vfs.paths import owner_segment as owner_segment
from vfs.result_errors import TARGET_KEY
from vfs.results import ErrorKind, Outcome, ResultError
from vfs.session_ids import check_session_id, new_token

if TYPE_CHECKING:
    from vfs.authority import Authority

SESSION_FOLDER_SLICE: Final = 1_000
"""The most rows one slice of a folder's purge removes, and so the most one hold of the mount's point covers."""

OUTPUT_DIRECTORY: Final = "output"
"""The directory of a session's folder where the kernel saves the streams it cut from a reply."""

TEMP_PATH_KEY: Final = "temp_path"
"""The key of an error's ``data`` that holds the caller's own folder, or ``None`` for a call through no session."""

_HINTED_KINDS: Final = frozenset({ErrorKind.not_found, ErrorKind.permission_denied})
_NO_SESSION_HINT: Final = (
    "this call was made through no session, and a temporary directory is reached only through its session"
)

_O = TypeVar("_O", bound=Outcome)


# ---------------------------------------------------------------------------
# A folder's path
# ---------------------------------------------------------------------------


def session_temp_path(owner_id: str, id: str) -> str:
    """Return the path of the folder of the session ``id`` of the owner ``owner_id``.

    The path is ``/tmp``, the owner's segment (:func:`owner_segment`) and the id, joined by
    ``/``. A host that lists sessions as the system authority reads a session's folder from a
    row's ``owner_id`` and ``id`` with it. The call does no I/O and says nothing about whether
    the folder stands.

    It raises :class:`~vfs.exceptions.ValidationError` with one ``vfs.invalid`` error for an id
    that is not a lawful session id.
    """
    return f"{TMP_ROOT}/{owner_segment(owner_id)}/{check_session_id(id)}"


# ---------------------------------------------------------------------------
# The files of saved output
# ---------------------------------------------------------------------------


def new_output_stem() -> str:
    """Return a new stem for the files of one call's saved output: 26 lower-case characters from 128 random bits.

    The bits come from the operating system's secure generator, so a stem is made with no read,
    no counter and no clock, no caller can guess one, and two processes do not make the same one.
    """
    return new_token()


def output_path(folder: str, stem: str, stream: Literal["stdout", "stderr"]) -> str:
    """Return the path of the file that holds ``stream`` of the call ``stem`` names, in the folder ``folder``.

    It is ``<folder>/output/<stem>.stdout.txt`` or ``<stem>.stderr.txt``. The two files of one
    call share a stem, so they pair. The call does no I/O.
    """
    return f"{folder}/{OUTPUT_DIRECTORY}/{stem}.{stream}.txt"


def block_output_path(folder: str, stem: str, index: int, ext: str) -> str:
    """Return the path of the file that holds binary block ``index`` of reply ``stem`` in ``folder``.

    It is ``<folder>/output/<stem>.<index>.<ext>`` where ``index`` is decimal with no padding,
    so it never collides with :func:`output_path`. The call does no I/O.
    """
    return f"{folder}/{OUTPUT_DIRECTORY}/{stem}.{index}.{ext}"


# ---------------------------------------------------------------------------
# The hint on a refusal
# ---------------------------------------------------------------------------


def folder_hint(folder: str | None) -> str:
    """The sentence a refusal beneath ``/tmp`` ends with: the caller's folder, or that it has none."""
    return _NO_SESSION_HINT if folder is None else f"the temporary directory of this session is {folder}"


def with_folder_hint(result: _O, authority: Authority) -> _O:
    """Return ``result`` with each refusal beneath ``/tmp`` outside the caller's folder naming that folder.

    An error is changed when its kind is ``vfs.not_found`` or ``vfs.permission_denied`` and a
    path it was raised for is ``/tmp`` or beneath it, and not the folder of ``authority`` or a path
    beneath that. The path it was raised for is its second entry where its own path is the
    ancestor a walk stopped at, and both where the call named two paths. Through a session its
    message gains the folder's path and its ``data`` gains ``temp_path``. Through no session the
    message says so and ``temp_path`` is ``None``. The kind does not change. The sentence is added
    from the path alone, whether or not anything stands there, so it tells the caller nothing of
    another folder.

    The system authority's results, and a result with no such error, are returned unchanged.
    """
    if authority.is_system:
        return result
    folder = authority.session_folder
    errors = [_hinted(error, folder) for error in result.errors]
    if all(new is old for new, old in zip(errors, result.errors, strict=True)):
        return result
    return result.model_copy(update={"errors": errors})


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _addressed(error: ResultError) -> list[str]:
    """The paths ``error`` was raised for: its second entry alone where its own path is an ancestor of it."""
    locus = address_of(error.path or "/").stored
    second = (error.data or {}).get(TARGET_KEY)
    if second is None:
        return [locus]
    target = address_of(second).stored
    return [target] if is_within(target, locus) else [locus, target]


def _hinted(error: ResultError, folder: str | None) -> ResultError:
    """``error`` with the sentence and the key, when it is a refusal beneath ``/tmp`` outside ``folder``."""
    if error.kind not in _HINTED_KINDS or error.path is None:
        return error
    outside = [path for path in _addressed(error) if folder is None or not is_within(path, folder)]
    if not any(beneath_tmp(path) for path in outside):
        return error
    data = {**(error.data or {}), TEMP_PATH_KEY: folder}
    return error.model_copy(update={"message": f"{error.message}; {folder_hint(folder)}", "data": data})
