"""Routes of the kernel the router's ``/bin`` answers reached before ``/bin`` was stored, reached another way.

A connected server's tools beside ``/dev`` reach the merges of two views: a batched read that spends
its byte budget on the server's manuals reads no further view, and a ``grep`` across both answers their
merge. A walk from a path the face refuses, and an edge from a static view, meet their refusals.
"""

from __future__ import annotations

from typing import Any, cast

import pytest

from tests.mcp_servers.test_directory import FakeOwner, _install_fake, _maps_snapshot
from vfs import AsyncVirtualFileSystem, Authority, ErrorKind
from vfs import deadline as vfs_deadline

SYSTEM = Authority.system()


async def test_a_batched_read_that_spends_its_budget_on_a_server_reads_no_further_view() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        _install_fake(fs, FakeOwner(_maps_snapshot("maps")))
        with vfs_deadline.verb_ceilings(read_bytes=1):
            read = await fs.read(
                paths=("/mcp/maps/tools/geocode", "/mcp/maps/tools/distance", "/dev/null"), authority=SYSTEM
            )
        assert read.paths == ("/mcp/maps/tools/geocode",)
        assert [error.kind for error in read.errors] == [ErrorKind.truncated]
    finally:
        await fs.close()


async def test_a_grep_across_a_server_and_a_static_view_answers_their_merge() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        _install_fake(fs, FakeOwner(_maps_snapshot("maps")))
        found = await fs.grep("coordinates", paths=("/dev", "/mcp/maps/tools"), authority=SYSTEM)
        assert found.success, found.errors
        assert found.paths == ("/mcp/maps/tools/geocode",)
    finally:
        await fs.close()


async def test_a_walk_from_a_path_the_face_refuses_is_answered_by_that_refusal() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        walked = await fs.traverse("outbound", "/.vfs/x", authority=SYSTEM)
        assert walked.success is False
        assert [(error.kind, error.path) for error in walked.errors] == [(ErrorKind.invalid, "/.vfs/x")]
    finally:
        await fs.close()


async def test_an_edge_from_a_static_view_is_refused_at_its_source() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        assert (await fs.write(path="/a.txt", content="a", authority=SYSTEM)).success
        made = await fs.mkedge(source="/dev/null", target="/a.txt", edge_type="cites", authority=SYSTEM)
        assert made.success is False
        assert [(error.kind, error.path) for error in made.errors] == [(ErrorKind.invalid, "/dev/null")]
    finally:
        await fs.close()


async def test_a_glob_across_a_server_and_a_static_view_honors_max_count() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        _install_fake(fs, FakeOwner(_maps_snapshot("maps")))
        found = await fs.glob("*", paths=("/dev", "/mcp/maps/tools"), max_count=1, authority=SYSTEM)
        assert found.success, found.errors
        assert len(found.rows) == 1
    finally:
        await fs.close()


async def test_an_overlong_mcp_grant_path_that_overflows_its_seam_address_is_refused() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        overlong = "/mcp/" + "/".join(["a" * 200] * 5) + "/" + "b" * 10
        refused = await fs.grant(overlong, "ann", "read", authority=SYSTEM)
        assert refused.success is False
        assert [(error.kind, str(error.path)) for error in refused.errors] == [(ErrorKind.invalid, overlong)]
    finally:
        await fs.close()


def test_tool_embedder_and_tool_vectors_reject_wrong_types() -> None:
    with pytest.raises(TypeError, match="tool_embedder"):
        AsyncVirtualFileSystem(tool_embedder=cast("Any", "bad"))
    with pytest.raises(TypeError, match="tool_vectors"):
        AsyncVirtualFileSystem(tool_vectors=cast("Any", "yes"))
