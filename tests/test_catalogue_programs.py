"""The words of wasiverse's programs added to a catalogue: their order, their manuals, and what does not change."""

from __future__ import annotations

from vfs import tool
from vfs.catalogue import ShippedWord, shipped_catalogue
from vfs.models.version import measure_text
from vfs.programs.store import shared_wasiverse


def _word(name: str) -> ShippedWord:
    entry = shipped_catalogue().with_programs({name: "jq"}).entries[name]
    assert isinstance(entry, ShippedWord)
    return entry


def test_the_words_of_the_programs_named_are_added_in_order() -> None:
    plain = shipped_catalogue()
    made = plain.with_programs({"yes": "utils", "awk": "awk", "jaq": "jq"})
    assert made.names == tuple(sorted({*plain.names, "yes", "awk", "jaq"}))
    assert made.paths == tuple(made.entries[name].face for name in made.names) == tuple(sorted(made.paths))
    added = {name: made.entries[name] for name in ("yes", "awk", "jaq")}
    assert {name: entry.program for name, entry in added.items() if isinstance(entry, ShippedWord)} == {
        "yes": "utils",
        "awk": "awk",
        "jaq": "jq",
    }


def test_no_program_adds_no_word() -> None:
    assert shipped_catalogue().with_programs({}) == shipped_catalogue()


def test_a_words_entry_holds_the_manual_wasiverse_ships_and_its_hash() -> None:
    entry = _word("jaq")
    text = shared_wasiverse().manual("jaq")
    assert (entry.name, str(entry.face)) == ("jaq", "/bin/jaq")
    assert (entry.manual, entry.content_hash) == (text, measure_text(text).content_hash)
    assert text.startswith("NAME\n")
    assert _word("jaq") is entry, "a manual is read once a process"
    rev = shipped_catalogue().with_programs({"rev": "utils"}).entries["rev"]
    assert rev.manual == shared_wasiverse().manual("rev"), "the word's own, not its program's"


def test_the_shells_own_words_do_not_change() -> None:
    plain = shipped_catalogue()
    made = plain.with_programs({"awk": "awk"})
    assert all(made.entries[name] is plain.entries[name] for name in plain.names)
    assert {entry.program for entry in plain.entries.values() if isinstance(entry, ShippedWord)} == {None}
    assert "awk" not in shipped_catalogue().entries


def test_an_application_tool_added_first_is_kept() -> None:
    @tool
    def shout(text: str) -> str:
        """Shout a text."""
        return text.upper()

    before = shipped_catalogue().with_added(shout)
    made = before.with_programs({"awk": "awk"})
    assert (made.tool_names, made.tool("shout")) == (("shout",), before.tool("shout"))
    assert made.descriptors() == (shout,)
    assert made.names == tuple(sorted({*before.names, "awk"}))
