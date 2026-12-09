"""A developer's verb typed as a command is not found: it exits 127 with a hint, calls no verb, and
keeps one ``vfs.unrecognized`` warning naming it, as every name vfs knows and never runs does."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.results import ErrorKind
from vfs.shell import host as host_module

if TYPE_CHECKING:
    import pytest

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))
DEVELOPER_VERBS = (
    "destroy",
    "set_posture",
    "add_member",
    "remove_member",
    "add_mount",
    "remove_mount",
    "update_mount",
    "install_extensions",
)


async def test_a_developer_verb_is_not_found_and_kept_as_unrecognized(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem()
    assert (await fs.grant("/", "ada", "read_write", authority=SYSTEM)).success
    called: list[str] = []
    for verb in DEVELOPER_VERBS:

        async def spy(*args: Any, _verb: str = verb, **kwargs: Any) -> None:
            called.append(_verb)

        monkeypatch.setattr(fs, verb, spy)
    line = "; ".join(f"{verb} / x; echo $?" for verb in DEVELOPER_VERBS) + "; nosuch; echo $?; sweep; echo $?"
    result = await fs.cli(line, authority=ADA)
    assert result.stdout == "127\n" * (len(DEVELOPER_VERBS) + 2)
    assert called == []
    for verb in DEVELOPER_VERBS:
        hint = host_module.UNKNOWN_PROGRAMS[verb]
        assert hint == f"command not found; {verb} is a developer's verb, left off the tools a line is given"
        assert f"{verb}: {hint}" in result.stderr
    kept = [(e.kind, e.message) for e in result.errors]
    assert kept == [
        (ErrorKind.unrecognized, f"Unrecognized verb: {v}: {host_module.UNKNOWN_PROGRAMS[v]}") for v in DEVELOPER_VERBS
    ]
    assert result.success is True


async def test_every_name_of_the_never_table_keeps_one_fact() -> None:
    fs = AsyncVirtualFileSystem()
    result = await fs.cli("git log; git status; python3 -c 1", authority=ADA)
    assert [e.message for e in result.errors] == [
        f"Unrecognized verb: git: {host_module.UNKNOWN_PROGRAMS['git']}",
        f"Unrecognized verb: python3: {host_module.UNKNOWN_PROGRAMS['python3']}",
    ]
