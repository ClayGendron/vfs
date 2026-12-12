"""What vfs on ``dev`` does today for five shapes of caller: one person, an actor for one
person, a member of a group, a room of two people, and a name that is a group.

Run with ``uv run --no-sync python <this file>``. It builds one in-memory vfs, sets the rights a
small company would, and prints which of four files each caller can read. Nothing is asserted;
the output is the finding.
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.authority import authority_from_attestation, authority_from_token, owner_key

FILES = {
    "/company/handbook.md": "everyone may read this",
    "/eng/design.md": "granted to group:eng",
    "/home/ann/notes.md": "ann only",
    "/home/bob/notes.md": "bob only",
    "/deals/q4.md": "granted to ann and to bob one by one",
}


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    system = Authority.system()
    for path, content in FILES.items():
        written = await fs.write(path=path, content=content, parents=True, authority=system)
        assert written.success, written.errors

    # Rights, set by the system: nothing for everyone, then what each name holds.
    print("posture /        ->", (await fs.set_posture("/", "none", authority=system)).success)
    print("posture /company ->", (await fs.set_posture("/company", "read", authority=system)).success)
    print("member eng ann   ->", (await fs.add_member("group:eng", "ann", authority=system)).success)
    print("member eng bob   ->", (await fs.add_member("group:eng", "bob", authority=system)).success)
    print("member eng cy    ->", (await fs.add_member("group:eng", "cy", authority=system)).success)
    print("grant /eng       ->", (await fs.grant("/eng", "group:eng", "read_write", authority=system)).success)
    print("grant /home/ann  ->", (await fs.grant("/home/ann", "ann", "read_write", authority=system)).success)
    print("grant /home/bob  ->", (await fs.grant("/home/bob", "bob", "read_write", authority=system)).success)
    print("grant /deals ann ->", (await fs.grant("/deals", "ann", "read", authority=system)).success)
    print("grant /deals bob ->", (await fs.grant("/deals", "bob", "read", authority=system)).success)

    ann, bob, cy = Principal("ann"), Principal("bob"), Principal("cy")
    helper = Principal("helper-bot", kind="service")
    roombot = authority_from_token({"sub": "room-bot", "kind": "service", "scope": "vfs:attest-members"})
    callers: dict[str, object] = {
        "ann as herself": Authority.of(ann),
        "cy as himself": Authority.of(cy),
        "helper-bot for ann (token sub+act)": authority_from_token({"sub": "ann", "act": {"sub": "helper-bot"}}),
        "helper-bot for ann and bob": Authority.on_behalf_of({ann, bob}, actor=helper),
        "helper-bot for ann, bob and cy": Authority.on_behalf_of({ann, bob, cy}, actor=helper),
        "room-bot attests [ann, bob]": authority_from_attestation(roombot, ["ann", "bob"]),
        "anonymous": Authority.anonymous(),
    }

    print()
    header = "caller".ljust(36) + "".join(path.rsplit("/", 2)[-2].ljust(9) for path in FILES)
    print(header + " owner of a new file    owner key")
    for name, authority in callers.items():
        if not isinstance(authority, Authority):
            print(name.ljust(36), "refused at the door:", authority)
            continue
        cells = []
        for path in FILES:
            got = await fs.read(path, authority=authority)
            cells.append(("read" if got.success else "-").ljust(9))
        print(name.ljust(36) + "".join(cells), repr(authority.owner_subject).ljust(22), owner_key(authority)[:12])

    print()
    print("A name that is a group, at each door:")
    for label, make in {
        'Principal("group:eng")': lambda: Principal("group:eng"),
        'token {"sub": "group:eng"}': lambda: authority_from_token({"sub": "group:eng"}),
        'attest ["ann", "group:eng"]': lambda: authority_from_attestation(roombot, ["ann", "group:eng"]),
    }.items():
        try:
            made = make()
        except ValueError as error:
            print(" ", label.ljust(30), "ValueError:", error)
        else:
            print(" ", label.ljust(30), "->", made if not isinstance(made, Authority) else "an authority")

    print()
    print("A grant to a name that is a set:")
    for name in ("ann+bob", "party:ann+bob"):
        outcome = await fs.grant("/deals", name, "read", authority=system)
        print(" ", name.ljust(16), "success" if outcome.success else [str(e.kind) for e in outcome.errors])
    await fs.close()


asyncio.run(main())
