"""The entries of ``/bin`` a process stores in its root storage: what its start writes and what it names."""

from __future__ import annotations

from vfs import StoredTool, ToolText, tool
from vfs.catalogue import differing, shipped_catalogue
from vfs.models.version import measure_text


@tool
def shout(text: str) -> str:
    """Shout a text back in capitals."""
    return text.upper()


def _marked(text: str) -> StoredTool:
    return StoredTool(kind="file", content_hash=measure_text(text).content_hash, executable=True, tool=True)


def _stored_as_written(catalogue) -> dict[str, StoredTool]:
    return {str(catalogue.entries[name].face): _marked(catalogue.entries[name].manual) for name in catalogue.names}


def test_an_entrys_hash_is_the_hash_its_manual_measures() -> None:
    catalogue = shipped_catalogue().with_added(shout)
    for name in ("grep", "shout"):
        entry = catalogue.entries[name]
        assert entry.content_hash == measure_text(entry.manual).content_hash


def test_a_fresh_storage_differs_at_every_entry() -> None:
    catalogue = shipped_catalogue().with_added(shout)
    plan = differing(catalogue, {})
    assert [text.path for text in plan.texts] == [str(path) for path in catalogue.paths]
    assert plan.texts[catalogue.names.index("shout")] == ToolText("/bin/shout", catalogue.entries["shout"].manual)
    assert plan.over_scripts == ()
    assert plan.directories == ()


def test_a_storage_as_written_differs_nowhere() -> None:
    catalogue = shipped_catalogue().with_added(shout)
    assert differing(catalogue, _stored_as_written(catalogue)) == ((), (), ())


def test_only_the_entries_that_differ_are_planned() -> None:
    catalogue = shipped_catalogue().with_added(shout)
    stored = _stored_as_written(catalogue)
    stored["/bin/grep"] = stored["/bin/grep"]._replace(content_hash="0" * 64)
    stored["/bin/wc"] = stored["/bin/wc"]._replace(executable=False)
    stored["/bin/cat"] = stored["/bin/cat"]._replace(tool=False)
    del stored["/bin/ls"]
    stored["/bin/shout"] = StoredTool(kind="directory", content_hash=None, executable=False, tool=False)
    plan = differing(catalogue, stored)
    assert sorted(text.path for text in plan.texts) == ["/bin/cat", "/bin/grep", "/bin/ls", "/bin/wc"]
    assert plan.over_scripts == ("/bin/cat",)
    assert plan.directories == ("/bin/shout",)


def test_a_stored_path_the_catalogue_does_not_hold_is_left() -> None:
    catalogue = shipped_catalogue()
    stored = _stored_as_written(catalogue)
    stored["/bin/gone"] = _marked("an old tool")
    assert differing(catalogue, stored) == ((), (), ())
