"""The examples of the reference on principals, groups, service principals and parties that
run on ``dev`` today. Each block prints under a heading the reference quotes.

Run with ``uv run --no-sync python <this file>``. Nothing is asserted beyond the set-up; the
output is the finding.
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.authority import authority_from_attestation, authority_from_token

SYSTEM = Authority.system()
FILES = ("/company/handbook.md", "/eng/design.md", "/home/ann/notes.md", "/deals/q4.md")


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


async def reads(fs: AsyncVirtualFileSystem, authority: Authority, paths: tuple[str, ...] = FILES) -> str:
    cells = []
    for path in paths:
        got = await fs.read(path, authority=authority)
        cells.append(f"{path}: {'read' if got.success else told(got)}")
    return " | ".join(cells)


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    for path in (*FILES, "/home/bob/notes.md"):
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
    bob = Authority.of(Principal("bob"))
    print(" ", who(ann))
    print(" ", await reads(fs, ann))
    print("  write /home/ann/todo.md ->", told(await fs.write(path="/home/ann/todo.md", content="x\n", authority=ann)))
    edit = await fs.write(path="/company/handbook.md", content="edited by ann\n", authority=ann)
    print("  write /company/handbook.md (through group:staff, which group:eng is in) ->", told(edit))
    print("  a stranger:", await reads(fs, Authority.of(Principal("zed"))))
    print("  anonymous :", await reads(fs, Authority.anonymous()))

    print("\n## 3 a program acting for a person")
    helper = Principal("helper-bot", kind="service")
    for_ann = Authority.on_behalf_of({Principal("ann")}, actor=helper)
    print(" ", who(for_ann))
    print(" ", await reads(fs, for_ann))

    print("\n## 4 a group is no caller, and who may change rights")
    try:
        Principal("group:eng")
    except ValueError as error:
        print('  Principal("group:eng") -> ValueError:', error)
    print('  add_member("ann", "bob") ->', told(await fs.add_member("ann", "bob", authority=SYSTEM)))
    granted = await fs.grant("/home/ann", "bob", "read", authority=ann)
    print("  ann, who holds read_write there, grants /home/ann to bob ->", told(granted))
    print("  bob then:", await reads(fs, bob, ("/home/ann/notes.md",)))
    print("  ann revokes it ->", told(await fs.revoke("/home/ann", "bob", authority=ann)))
    print("  bob then:", await reads(fs, bob, ("/home/ann/notes.md",)))
    refused = await fs.grant("/home/ann", "zed", "read", authority=bob)
    print("  bob, who holds nothing there, grants /home/ann to zed ->", told(refused))
    print("  ann adds a member to group:eng ->", told(await fs.add_member("group:eng", "zed", authority=ann)))

    print("\n## 5 a service principal for one process")
    ingest = Authority.of(Principal("nightly-ingest", kind="service"))
    print(" ", who(ingest))
    print("  before any row :", await reads(fs, ingest))
    added = await fs.add_member("group:eng", "nightly-ingest", authority=SYSTEM)
    print('  add_member("group:eng", "nightly-ingest") ->', told(added))
    print("  as a member    :", await reads(fs, ingest))
    removed = await fs.remove_member("group:eng", "nightly-ingest", authority=SYSTEM)
    print('  remove_member("group:eng", "nightly-ingest") ->', told(removed))
    print("  after removal  :", await reads(fs, ingest))

    print("\n## 6 a group's service principal")
    print('  add_member("group:eng", "sp:eng") ->', told(await fs.add_member("group:eng", "sp:eng", authority=SYSTEM)))
    for_group = Authority.on_behalf_of(
        {Principal("sp:eng", kind="service")}, actor=Principal("nightly-ingest", kind="service")
    )
    print(" ", who(for_group))
    print(" ", await reads(fs, for_group))
    wrote = await fs.write(path="/eng/report.md", content="nightly numbers\n", authority=for_group)
    print("  write /eng/report.md ->", told(wrote))
    fixed = await fs.write(path="/eng/report.md", content="fixed by ann\n", authority=ann)
    print("  ann edits /eng/report.md ->", told(fixed))

    print("\n## 7 several people in one call")
    room_bot = Principal("room-bot", kind="service")
    for names in (["ann"], ["ann", "bob"], ["ann", "bob", "sp:eng"], ["ann", "zed"]):
        room = Authority.on_behalf_of({Principal(name) for name in names}, actor=room_bot)
        print(f"  for {names}")
        print("   ", who(room))
        print("   ", await reads(fs, room))
    two = Authority.on_behalf_of({Principal("ann"), Principal("bob")}, actor=room_bot)
    minutes = await fs.write(path="/eng/minutes.md", content="notes\n", authority=two)
    print("  ann and bob write /eng/minutes.md ->", told(minutes))

    print("\n## 8 who made each version of /eng/report.md, as the system sees it")
    history = await fs.versions("/eng/report.md", authority=SYSTEM)
    for row in history.rows:
        print(f"   version {row.version}: subjects={list(row.subjects)} actor={row.actor!r}")
    listing = await fs.ls("/eng", authority=ann)
    named = sorted(name for name in type(listing.rows[0]).model_fields if "owner" in name or "actor" in name)
    print("   fields of a listing row that name an owner or an actor:", named or "none")

    print("\n## 9 identity that arrives as a token")
    claims = {"sub": "ann", "scope": "files", "act": {"sub": "helper-bot", "kind": "service"}, "name": "Ann Lee"}
    from_token = authority_from_token(claims)
    assert isinstance(from_token, Authority)
    print("  claims:", claims)
    print(" ", who(from_token))
    print(" ", await reads(fs, from_token))
    print('  {"sub": "group:eng"} ->', getattr(authority_from_token({"sub": "group:eng"}), "kind", None))
    service = authority_from_token({"sub": "room-bot", "kind": "service", "scope": "vfs:attest-members"})
    assert isinstance(service, Authority)
    attested = authority_from_attestation(service, ["ann", "bob"])
    assert isinstance(attested, Authority)
    print("  attested by room-bot:", who(attested))
    unscoped = authority_from_token({"sub": "other-bot", "kind": "service"})
    assert isinstance(unscoped, Authority)
    print("  a service without the scope ->", getattr(authority_from_attestation(unscoped, ["ann"]), "kind", None))

    print("\n## 10 a session handle today")
    session = fs.session(ann, "thread-42")
    print("  ", type(session).__name__, "for", who(ann))
    print("   read through the handle ->", told(await session.read("/home/ann/notes.md")))
    await fs.close()


asyncio.run(main())
