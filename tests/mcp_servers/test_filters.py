"""A ``grep``, a ``glob`` and a ``search`` at ``/mcp`` choose what they choose in the same tree stored as files."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from tests.mcp_servers.test_directory import ALICE, ANON, SYSTEM, FakeOwner, _install_fake
from vfs import AsyncVirtualFileSystem
from vfs.mcp_servers.snapshot import ServerSnapshot, build_snapshot

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from vfs.authority import Authority

# The directory the server's own tree is stored in as files, beside the one it is connected at.
STORED = "/stored"
CONNECTED = "/mcp"

ROOTS = [
    ("",),
    ("/maps",),
    ("/maps/tools",),
    ("/maps/tools/geocode",),
    ("/maps/tools/geocode", "/maps/tools/geo.md"),
    ("/maps/prompts", "/maps/tools/geocode"),
    ("/maps", "/maps/tools/geocode"),
]

# Each filter is written with HEAD where a pattern names the directory the tree lies in.
FILTERS: list[dict[str, tuple[str, ...]]] = [
    {},
    {"globs": ("*",)},
    {"globs": ("geo*",)},
    {"globs": ("maps/**",)},
    {"globs": ("tools/*", "zzz")},
    {"globs": ("HEAD/maps/**",)},
    {"globs": ("HEAD/maps/tools/geocode",)},
    {"globs_not": ("zzz",)},
    {"globs_not": ("geo*",)},
    {"globs_not": ("maps/**",)},
    {"globs_not": ("tools/geocode",)},
    {"globs_not": ("HEAD/maps/tools/geocode",)},
    {"ext": ("md",)},
    {"ext_not": ("md",)},
    {"globs": ("tools/*",), "globs_not": ("distance",), "ext_not": ("md",)},
]

# Roots where at least one is refused once these two are closed: closed itself, not there, or beneath a file.
GEOCODE = "/maps/tools/geocode"
PROMPTS = "/maps/prompts"
BESIDE = [
    (GEOCODE, "/maps/tools/distance"),
    (GEOCODE, "/maps/tools"),
    ("/maps", PROMPTS),
    (PROMPTS, "/maps/tools/geo.md", GEOCODE),
    ("/maps/tools/nope", "/maps/tools/distance"),
    ("/maps", "/nowhere"),
    ("/maps/tools/distance/deeper", "/maps/tools/distance"),
    ("/maps/tools/nope", "/nowhere"),
]


def _described(name: str, text: str) -> dict[str, Any]:
    return {"name": name, "description": text, "inputSchema": {"type": "object"}}


def _snapshot(server: str) -> ServerSnapshot:
    tools = [_described(name, "Find the coordinates.") for name in ("distance", "geo.md", "geocode")]
    return build_snapshot(
        server=server,
        tools=tools,
        resources=(),
        templates=(),
        prompts=({"name": "geo-route", "description": "Plan a route."},),
        taken_at=0.0,
        min_ttl_ms=0,
    )


async def _tree_twice() -> AsyncVirtualFileSystem:
    """A file system that holds one server's tree at ``/mcp/maps`` and, as files, at ``/stored/maps``."""
    snapshot = _snapshot("maps")
    fs = AsyncVirtualFileSystem(tool_vectors=False)
    _install_fake(fs, FakeOwner(snapshot))
    manuals = {str(entry.face): entry.manual for entry in (*snapshot.tools.values(), *snapshot.prompts.values())}
    for face, text in {**manuals, str(snapshot.index_face): snapshot.index_text}.items():
        path = face.replace(CONNECTED, STORED, 1)
        assert (await fs.write(path=path, content=text, parents=True, authority=SYSTEM)).success
    return fs


async def _chosen(
    fs: AsyncVirtualFileSystem, verb: str, head: str, roots: Sequence[str], filters: Mapping[str, tuple[str, ...]]
) -> list[str]:
    """The paths beneath *head* that *verb* answers for *roots* and *filters*, written from *head*."""
    paths = [head + root for root in roots]
    given: dict[str, Any] = {
        channel: tuple(value.replace("HEAD", head) for value in values) for channel, values in filters.items()
    }
    if verb == "grep":
        found = await fs.grep("coordinates|route", paths=paths, output_mode="files", authority=ALICE, **given)
    elif verb == "search":
        found = await fs.search("coordinates", paths=paths, limit=50, authority=ALICE, **given)
    else:
        pattern, *more = given.pop("globs", ("**",))
        pattern = "{" + ",".join((pattern, *more)) + "}" if more else pattern
        found = await fs.glob(pattern, paths=paths, authority=ALICE, **given)
    assert found.success and found.errors == [], (verb, paths, given, found.errors)
    return sorted(str(path).removeprefix(head) for path in found.paths)


@pytest.mark.parametrize("verb", ["grep", "glob", "search"])
async def test_the_filters_choose_at_mcp_what_they_choose_among_stored_files(verb: str) -> None:
    fs = await _tree_twice()
    try:
        answered = {
            (roots, str(filters)): (
                await _chosen(fs, verb, CONNECTED, roots, filters),
                await _chosen(fs, verb, STORED, roots, filters),
            )
            for roots in ROOTS
            for filters in FILTERS
        }
        assert {case: pair for case, pair in answered.items() if pair[0] != pair[1]} == {}
        assert sum(bool(stored) for _connected, stored in answered.values()) > len(answered) // 2, (
            "the table is no void"
        )
    finally:
        await fs.close()


@pytest.mark.parametrize("closed", [None, "/maps", "/maps/tools", "/maps/tools/geocode"])
async def test_an_anonymous_search_is_shown_what_a_grep_of_the_same_root_is_shown(closed: str | None) -> None:
    """With no name, by the directories at and beneath the root named; and as stored files where all above is open."""
    fs = await _tree_twice()

    async def _shown(verb: str, head: str, roots: Sequence[str]) -> tuple[list[str], list[tuple[str, str]]]:
        paths = [head + root for root in roots]
        if verb == "grep":
            found = await fs.grep("coordinates", paths=paths, output_mode="files", authority=ANON)
        else:
            found = await fs.search("coordinates", paths=paths, limit=50, authority=ANON)
        refused = [(error.kind, str(error.path).removeprefix(head)) for error in found.errors]
        return sorted(str(path).removeprefix(head) for path in found.paths), refused

    try:
        if closed is not None:
            for head in (CONNECTED, STORED):
                assert (await fs.set_posture(head + closed, "none", authority=SYSTEM)).success
        for roots in ROOTS:
            shown = await _shown("search", CONNECTED, roots)
            grepped, refused = await _shown("grep", CONNECTED, roots)
            assert shown[1] == refused and (refused or shown[0] == grepped), roots
            above_is_open = closed is None or all(not (root + "/").startswith(closed + "/") for root in roots)
            assert not above_is_open or shown == await _shown("search", STORED, roots), roots

        assert (await fs.set_posture("/mcp", "none", authority=SYSTEM)).success
        assert (await fs.set_posture("/mcp/maps", "read", authority=SYSTEM)).success
        for roots in (["/maps"], ["/maps/tools"], ["/maps/tools/geocode"], ["/maps/prompts", "/maps/tools/geocode"]):
            shown = await _shown("search", CONNECTED, roots)
            assert shown == await _shown("grep", CONNECTED, roots), roots
            assert closed not in (None, "/maps") or "/maps/tools/geocode" in shown[0], roots
        for paths in (["/mcp"], ["/"], None):
            nothing = await fs.search("coordinates", paths=paths, authority=ANON)
            assert not [path for path in nothing.paths if str(path).startswith("/mcp/")], paths
    finally:
        await fs.close()


async def test_a_search_rooted_at_the_root_and_at_a_server_reads_both() -> None:
    """A root at ``/`` reaches every server, and its patterns are matched from ``/``, whatever else is named."""
    fs = await _tree_twice()
    _install_fake(fs, FakeOwner(_snapshot("mail")))
    try:
        for roots in (["/"], ["/", "/mcp/maps"], ["/", "/mcp"], None):
            for globs, server in ((("/mcp/maps/**",), "maps"), (("mcp/mail/**",), "mail")):
                found = await fs.search("coordinates", paths=roots, globs=globs, limit=50, authority=ALICE)
                assert {str(path).split("/")[2] for path in found.paths} == {server}, (roots, globs)
                found = await fs.search("coordinates", paths=roots, globs_not=globs, limit=50, authority=ALICE)
                servers = {str(path).split("/")[2] for path in found.paths if str(path).startswith("/mcp/")}
                assert servers == {"maps", "mail"} - {server}, (roots, globs)
    finally:
        await fs.close()


@pytest.mark.parametrize("who", [ALICE, ANON, SYSTEM], ids=["named", "anonymous", "system"])
async def test_a_refused_root_is_reported_beside_the_rows_of_the_others_as_among_stored_files(who: Authority) -> None:
    """An anonymous caller refused at one root for its rights is answered the refusals alone, as there."""
    fs = await _tree_twice()

    async def _searched(head: str, roots: Sequence[str], globs: tuple[str, ...]) -> tuple[list[str], list[Any]]:
        paths = [head + root for root in roots]
        found = await fs.search("coordinates", paths=paths, globs=globs, limit=50, authority=who)
        errors = [(error.kind, str(error.path).removeprefix(head), error.severity) for error in found.errors]
        assert found.success is not bool(errors)
        return sorted(str(path).removeprefix(head) for path in found.paths), errors

    try:
        for head in (CONNECTED, STORED):
            for closed in (GEOCODE, PROMPTS):
                assert (await fs.set_posture(head + closed, "none", authority=SYSTEM)).success
        # Stored files refuse an anonymous caller a pattern's own directory too, so it is given none that has one.
        patterns = ((), ("geo*",)) if who is ANON else ((), ("geo*",), ("tools/*",))
        for roots in BESIDE:
            for globs in patterns:
                connected, stored = await _searched(CONNECTED, roots, globs), await _searched(STORED, roots, globs)
                assert connected == stored, (roots, globs)

        shown = {roots: await _searched(CONNECTED, roots, ()) for roots in BESIDE}
        at_geocode, absent, beneath = shown[BESIDE[0]], shown[BESIDE[4]], shown[BESIDE[6]]
        distance = ["/maps/tools/distance"]
        assert absent == (distance, [("vfs.not_found", "/maps/tools/nope", "error")])
        assert beneath == (distance, [("vfs.wrong_kind", "/maps/tools/distance", "error")])
        if who is ALICE:
            assert at_geocode == (distance, [("vfs.not_found", GEOCODE, "error")])
        elif who is ANON:
            assert at_geocode == ([], [("vfs.unauthenticated", GEOCODE, "error")])
        else:
            assert at_geocode == ([*distance, GEOCODE], [])
    finally:
        await fs.close()


async def test_a_refused_root_at_a_server_leaves_a_search_of_the_root_its_servers() -> None:
    """A root at ``/`` reaches every server, though another root of the call is refused."""
    fs = await _tree_twice()
    try:
        found = await fs.search("coordinates", paths=["/", "/mcp/maps/tools/nope"], limit=50, authority=ALICE)
        assert [(error.kind, str(error.path)) for error in found.errors] == [("vfs.not_found", "/mcp/maps/tools/nope")]
        servers = sorted(str(path) for path in found.paths if str(path).startswith("/mcp/"))
        assert servers == [f"/mcp/maps/tools/{name}" for name in ("distance", "geo.md", "geocode")]
    finally:
        await fs.close()
