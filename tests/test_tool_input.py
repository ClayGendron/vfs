"""The guard that counts the values of JSON text before it is parsed."""

from __future__ import annotations

import json

import pytest

from vfs import tool_input
from vfs.tool_input import json_text_is_over_check_budget

VALUE_BYTES = 1_024 + 128
"""The least one value weighs, so a budget of this many times N admits N values."""


# ---------------------------------------------------------------------------
# Text the guard counts
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "count"),
    [
        ("[]", 0),
        ("7", 0),
        ('"a,b,[c],{d}"', 0),
        ("[1,2,3]", 2),
        ("[[],[],[]]", 3),
        ('{"a":{"b":[{}]}}', 3),
        ('["",""]', 1),
        (r'["\"",","]', 1),
        (r'["\\",[1,2,3],"\\"]', 4),
        (r'["\\\"],[",[]]', 1),
        (r'{"a\\":"[","\"b":["]",","]}', 2),
        (r'["\u005c",",\n,","é,",3]', 3),
        ('["' + ",[" * 1_000 + '",1]', 1),
    ],
)
def test_the_marks_of_valid_json_are_counted_outside_its_strings(text: str, count: int) -> None:
    """Mutant: end a string at an escaped quote, or run past the quote that closes it."""
    json.loads(text)
    assert not json_text_is_over_check_budget(text, count * VALUE_BYTES)
    assert count == 0 or json_text_is_over_check_budget(text, count * VALUE_BYTES - 1)


@pytest.mark.parametrize(
    "text",
    [
        pytest.param('"' + r"\"" * 500, id="escaped-quotes-in-an-open-string"),
        pytest.param(r"\"" * 500, id="escaped-quotes-from-the-start"),
        pytest.param('"' + r"\"" * 500 + "\\", id="a-lone-backslash-last"),
        pytest.param('"' + r"\\\"" * 500, id="backslashes-and-quotes-in-turn"),
        pytest.param('["a","b",' + '"' + r"\"," * 500, id="an-open-string-after-closed-ones"),
        pytest.param('"' + "a" * 1_000, id="a-long-open-run"),
        pytest.param('"', id="one-quote"),
        pytest.param('"\\', id="one-quote-and-a-backslash"),
    ],
)
def test_an_open_string_is_read_once(text: str) -> None:
    """Mutant: require the closing quote, so each quote of an open string starts a scan to the end that fails.

    A quote no match holds is a scan thrown away and begun again at the next quote, so the scans of a text
    are its matches alone, and they read each character once, only where every quote lies inside a match.
    """
    spans = [match.span() for match in tool_input._JSON_STRING.finditer(text)]
    assert [place for place, char in enumerate(text) if char == '"' and not _within(spans, place)] == []
    assert spans[-1][1] >= len(text) - 1


def _within(spans: list[tuple[int, int]], place: int) -> bool:
    return any(start <= place < end for start, end in spans)
