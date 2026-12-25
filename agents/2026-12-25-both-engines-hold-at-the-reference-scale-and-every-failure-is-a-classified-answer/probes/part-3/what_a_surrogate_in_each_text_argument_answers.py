"""What every text argument of every verb answers when it holds an unpaired surrogate, on SQLite in a file.

``exec`` runs against the recording storage of the tests, mounted at ``/run``: "served" there means that the storage
was handed the text.

    timeout 200 uv run python what_a_surrogate_in_each_text_argument_answers.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from collections import defaultdict
from pathlib import Path as FsPath

sys.path.insert(0, str(FsPath(__file__).resolve().parents[4]))

from tests.support.base_doubles import RunnerStorage
from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.storage.backends.sqlite import SQLiteStorage

BAD = "a\ud800"
P = "/" + BAD
ME = {"authority": Authority.system()}


def calls(fs: AsyncVirtualFileSystem) -> dict:
    ann = Authority.of(Principal("ann"))
    return {
        **{f"{verb} path": (lambda verb=verb: getattr(fs, verb)(P, **ME)) for verb in (
            "read", "stat", "ls", "tree", "versions", "delete", "restore", "destroy", "mkdir", "grants", "accept_body")},
        "write path": lambda: fs.write(path=P, content="x", **ME),
        "write content": lambda: fs.write(path="/ok.txt", content=BAD, **ME),
        "write entry content": lambda: fs.write(entries=[Entry(path="/ok2.txt", content=BAD)], **ME),
        "write request_key": lambda: fs.write(path="/k.txt", content="x", request_key=BAD, authority=ann),
        "write if_vids key": lambda: fs.write(path="/a.txt", content="x", if_vids={P: "absent"}, **ME),
        "write if_vids value": lambda: fs.write(path="/a.txt", content="x", if_vids={"/a.txt": BAD}, **ME),
        "edit old": lambda: fs.edit("/a.txt", old=BAD, new="y", **ME),
        "edit new": lambda: fs.edit("/a.txt", old="hello", new=BAD, **ME),
        "chmod path": lambda: fs.chmod(P, executable=True, **ME),
        "move src": lambda: fs.move(P, "/m", **ME),
        "move dest": lambda: fs.move("/a.txt", P, **ME),
        "copy src": lambda: fs.copy(P, "/m", **ME),
        "copy dest": lambda: fs.copy("/a.txt", P, **ME),
        "restore to": lambda: fs.restore("/trash/a.txt", to=P, **ME),
        "ls after": lambda: fs.ls("/", after=P, limit=1, **ME),
        "tree after": lambda: fs.tree("/", after=P, limit=1, **ME),
        "read columns": lambda: fs.read("/a.txt", columns=[BAD], **ME),
        "glob pattern": lambda: fs.glob(f"**/{BAD}*", **ME),
        "glob paths": lambda: fs.glob("**", paths=[P], **ME),
        "glob ext": lambda: fs.glob("**", ext=(BAD,), **ME),
        "glob ext_not": lambda: fs.glob("**", ext_not=(BAD,), **ME),
        "glob globs_not": lambda: fs.glob("**", globs_not=(f"**/{BAD}",), **ME),
        "glob after": lambda: fs.glob("**", after=P, limit=1, **ME),
        "grep pattern": lambda: fs.grep("hello" + BAD, **ME),
        "grep globs": lambda: fs.grep("hello", globs=(f"**/{BAD}",), **ME),
        "grep ext": lambda: fs.grep("hello", ext=(BAD,), **ME),
        "grep ext_not": lambda: fs.grep("hello", ext_not=(BAD,), **ME),
        "grep globs_not": lambda: fs.grep("hello", globs_not=(f"**/{BAD}",), **ME),
        "search ext": lambda: fs.search("hello", ext=(BAD,), **ME),
        "search ext_not": lambda: fs.search("hello", ext_not=(BAD,), **ME),
        "traverse edge_types_not": lambda: fs.traverse("neighbors", "/a.txt", edge_types_not=(BAD,), **ME),
        "versions after": lambda: fs.versions("/a.txt", after=BAD, **ME),
        "search query": lambda: fs.search("hello " + BAD, **ME),
        "search globs": lambda: fs.search("hello", globs=(f"**/{BAD}",), **ME),
        "grant principal": lambda: fs.grant("/a.txt", BAD, "read", **ME),
        "grant level": lambda: fs.grant("/a.txt", "ann", BAD, **ME),
        "revoke principal": lambda: fs.revoke("/a.txt", BAD, **ME),
        "set_posture posture": lambda: fs.set_posture("/a.txt", BAD, **ME),
        "add_member group": lambda: fs.add_member(BAD, "ann", **ME),
        "add_member member": lambda: fs.add_member("staff", BAD, **ME),
        "remove_member member": lambda: fs.remove_member("staff", BAD, **ME),
        "mkedge source": lambda: fs.mkedge(source=P, target="/a.txt", edge_type="refs", **ME),
        "mkedge edge_type": lambda: fs.mkedge(source="/a.txt", target="/b.txt", edge_type=BAD, **ME),
        "rmedge edge_type": lambda: fs.rmedge(source="/a.txt", target="/b.txt", edge_type=BAD, **ME),
        "traverse method": lambda: fs.traverse(BAD, "/a.txt", **ME),
        "traverse edge_types": lambda: fs.traverse("neighbors", "/a.txt", edge_types=(BAD,), **ME),
        "cli line": lambda: fs.cli("cat " + P, **ME),
        "cli cwd": lambda: fs.cli("pwd", cwd=P, **ME),
        "session id": lambda: fs.session(id=BAD, principal="ann"),
        "session principal": lambda: fs.session(principal=BAD),
        "sessions owner": lambda: fs.sessions(owner=BAD, **ME),
        "sessions after": lambda: fs.sessions(after=BAD, **ME),
        "exec path": lambda: fs.exec(f"/run/{BAD}", **ME),
        "exec args": lambda: fs.exec("/run/tool", [BAD], **ME),
        "exec arguments": lambda: fs.exec("/run/tool", arguments={"a": BAD}, **ME),
        "exec cwd": lambda: fs.exec("/run/tool", cwd=P, **ME),
        "exec env name": lambda: fs.exec("/run/tool", env={BAD: "1"}, **ME),
        "exec env value": lambda: fs.exec("/run/tool", env={"A": BAD}, **ME),
        "remove_mount path": lambda: fs.remove_mount(P, **ME),
        "update_mount path": lambda: fs.update_mount(P, **ME),
        "install_extensions path": lambda: fs.install_extensions(P, **ME),
    }


async def main() -> None:
    outcomes = defaultdict(list)
    with tempfile.TemporaryDirectory() as folder:
        fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=f"{folder}/a.db"))
        await fs.write(entries=[Entry(path="/a.txt", content="hello"), Entry(path="/b.txt", content="b")])
        tools = AsyncVirtualFileSystem()
        await tools.add_mount(RunnerStorage(), "/run", **ME)
        for name in calls(fs):
            try:
                answer = await calls(tools if name.startswith("exec ") else fs)[name]()
                errors = getattr(answer, "errors", None)
                outcome = "served" if not errors else f"answered {errors[0].kind} {(errors[0].data or {}).get('vfs.engine_error', '')}"
            except Exception as exc:
                outcome = f"RAISED {type(exc).__module__}.{type(exc).__name__}: {str(exc)[:80]!a}"
            outcomes[outcome].append(name)
        await fs.close()
        await tools.close()
    for outcome, names in sorted(outcomes.items()):
        print(f"{outcome}\n    {', '.join(names)}")


asyncio.run(main())
