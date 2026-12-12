"""The examples of the reference on principals, groups, service principals and parties that
run on ``dev`` today. Each block prints under a heading the reference quotes.

Run with ``uv run --no-sync python <this file>``. Nothing is asserted beyond the set-up; the
output is the finding.
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.authority import authority_from_attestation, authority_from_token, owner_key

SYSTEM = Authority.system()


def told(outcome: object) -> str:
    """One word for an outcome: ``ok``, or the kinds of its errors."""
    if getattr(outcome, "success", False):
        return "ok"
    return ", ".join(error.kind.value for error in outcome.errors)  # type: ignore[attr-defined]


def who(authority: Authority) -> str:
    return (
        f"subjects={list(authority.subject_names)} actor={authority.actor.sub!r} "
        f"provenance={authority.provenance!r} owner_subject={authority.owner_subject!r}"
    )


async def reads(fs: AsyncVirtualFileSystem, authority: Authority, paths: tuple[str, ...]) -> str:
    cells = []
    for path in paths:
        got = await fs.read(path, authority=authority)
        cells.append(f"{path}: {'read' if got.success else told(got)}")
    return " | ".join(cells)


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    files = ("/company/handbook.md", "/eng/design.md", "/home/ann/notes.md", "/deals/q4.md")
    for path in (*files, "/home/bob/notes.md"):
        assert (await fs.write(path=path, content=f"text of {path}\n", parents=True, authority=SYSTEM)).success

    print("## 1 set-up by the system")
    for label, call in (
        ('set_posture("/", "none")', fs.set_posture("/", "none", authority=SYSTEM)),
        ('set_posture("/company", "read")', fs.set_posture("/company", "read", authority=SYSTEM)),
        ('grant("/home/ann", "ann", "read_write")', fs.grant("/home/ann", "ann", "read_write", authority=SYSTEM)),
        ('grant("/home/bob", "bob", "read_write")', fs.grant("/home/bob", "bob", "read_write", authority=SYSTEM)),
        ('grant("/deals", "ann", "read")', fs.grant("/deals", "ann", "read", authority=SYSTEM)),
        ('grant("/deals", "bob", "read")', fs.grant("/deals", "bob", "read", authority=SYSTEM)),
        ('grant("/eng", "group:eng", "read_write")', fs.grant("/eng", "group:eng", "read_write", authority=SYSTEM)),
        ('add_member("group:eng", "ann")', fs.add_member("group:eng", "ann", authority=SYSTEM)),
        ('add_member("group:eng", "bob")', fs.add_member("group:eng", "bob", authority=SYSTEM)),
        ('add_member("group:staff", "group:eng")', fs.add_member("group:staff", "group:eng", authority=SYSTEM)),
        (
            'grant("/company", "group:staff", "read_write")',
            fs.grant("/company", "group:staff", "read_write", authority=SYSTEM),
        ),
    ):
        print(f"  {label:50} -> {told(await call)}")

    print("\n## 2 a person")
    ann = Authority.of(Principal("ann"))
    print(" ", who(ann))
    print(" ", await reads(fs, ann, files))
    made = await fs.write(path="/home/ann/todo.md", content="buy milk\n", authority=ann)
    print("  write /home/ann/todo.md ->", told(made))
    edit = await fs.write(path="/company/handbook.md", content="edited by ann\n", authority=ann)
    print("  write /company/handbook.md (through group:staff, which group:eng is in) ->", told(edit))
    print("  a stranger:", await reads(fs, Authority.of(Principal("zed")), files))
    print("  anonymous :", await reads(fs, Authority.anonymous(), files))

    print("\n## 3 a program acting for a person")
    for_ann = authority_from_token({"sub": "ann", "act": {"sub": "helper-bot", "kind": "service"}})
    assert isinstance(for_ann, Authority)
    print(" ", who(for_ann))
    print(" ", await reads(fs, for_ann, files))

    print("\n## 4 a group is no caller")
    try:
        Principal("group:eng")
    except ValueError as error:
        print('  Principal("group:eng") -> ValueError:', error)
    refused = authority_from_token({"sub": "group:eng"})
    print('  authority_from_token({"sub": "group:eng"}) ->', getattr(refused, "kind", refused).value)
    print('  add_member("ann", "bob") ->', told(await fs.add_member("ann", "bob", authority=SYSTEM)))
    print(
        "  ann, who holds read_write there, grants /home/ann to bob ->",
        told(await fs.grant("/home/ann", "bob", "read", authority=ann)),
    )
    print("  bob then:", await reads(fs, Authority.of(Principal("bob")), ("/home/ann/notes.md",)))
    print("  ann revokes it ->", told(await fs.revoke("/home/ann", "bob", authority=ann)))
    print("  bob then:", await reads(fs, Authority.of(Principal("bob")), ("/home/ann/notes.md",)))
    print(
        "  bob, who holds nothing there, grants /home/ann to zed ->",
        told(await fs.grant("/home/ann", "zed", "read", authority=Authority.of(Principal("bob")))),
    )
    print("  ann adds a member to group:eng ->", told(await fs.add_member("group:eng", "zed", authority=ann)))

    print("\n## 5 a service principal for one process")
    ingest = authority_from_token({"sub": "nightly-ingest", "kind": "service"})
    assert isinstance(ingest, Authority)
    print(" ", who(ingest))
    print("  before any row :", await reads(fs, ingest, files))
    print(
        '  add_member("group:eng", "nightly-ingest") ->',
        told(await fs.add_member("group:eng", "nightly-ingest", authority=SYSTEM)),
    )
    print("  as a member    :", await reads(fs, ingest, files))
    print(
        '  remove_member("group:eng", "nightly-ingest") ->',
        told(await fs.remove_member("group:eng", "nightly-ingest", authority=SYSTEM)),
    )
    print("  after removal  :", await reads(fs, ingest, files))

    print("\n## 6 a team's service principal")
    print('  add_member("group:eng", "sp:eng") ->', told(await fs.add_member("group:eng", "sp:eng", authority=SYSTEM)))
    team = authority_from_token(
        {"sub": "sp:eng", "kind": "service", "act": {"sub": "nightly-ingest", "kind": "service"}}
    )
    assert isinstance(team, Authority)
    print(" ", who(team))
    print(" ", await reads(fs, team, files))
    print(
        "  write /eng/report.md ->",
        told(await fs.write(path="/eng/report.md", content="nightly numbers\n", authority=team)),
    )
    print(
        "  ann edits /eng/report.md ->",
        told(await fs.write(path="/eng/report.md", content="fixed by ann\n", authority=ann)),
    )

    print("\n## 7 several people in one call")
    bot = authority_from_token({"sub": "room-bot", "kind": "service", "scope": "vfs:attest-members"})
    assert isinstance(bot, Authority)
    for members in (["ann"], ["ann", "bob"], ["ann", "bob", "sp:eng"], ["ann", "zed"]):
        room = authority_from_attestation(bot, members)
        assert isinstance(room, Authority)
        print(f"  attest {members}")
        print("   ", who(room))
        print("   ", await reads(fs, room, files))
    two = authority_from_attestation(bot, ["ann", "bob"])
    assert isinstance(two, Authority)
    print(
        "  ann and bob write /eng/minutes.md ->",
        told(await fs.write(path="/eng/minutes.md", content="notes\n", authority=two)),
    )
    print("  owner key of [ann]      :", owner_key(Authority.of(Principal("ann")))[:16])
    print("  owner key of [ann, bob] :", owner_key(two)[:16])

    print("\n## 8 the grants that decide access at /eng/design.md, as the system sees them")
    listed = await fs.grants("/eng/design.md", authority=SYSTEM)
    for grant in listed.grants or ():
        print("  ", grant)

    print("\n## 9 who made each version of /eng/report.md, as the system sees it")
    history = await fs.versions("/eng/report.md", authority=SYSTEM)
    for row in history.rows:
        print(
            f"   version {row.version}: subjects={list(row.subjects)} actor={row.actor!r} provenance={row.provenance!r}"
        )
    listing = await fs.ls("/eng", authority=ann)
    print(
        "   fields of a listing row:",
        sorted(name for name in type(listing.rows[0]).model_fields if "owner" in name or "actor" in name)
        or "none that names an owner or an actor",
    )

    print("\n## 10 a session handle today")
    session = fs.session(ann, "thread-42")
    print("  ", type(session).__name__, "for", who(ann))
    print("   read through the handle ->", told(await session.read("/home/ann/notes.md")))
    await fs.close()


asyncio.run(main())
