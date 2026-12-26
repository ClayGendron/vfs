"""The grep matcher's oracle: Python ``re`` under the engine's line law.

Scans whole bodies (``\\n``-free patterns under ``re.MULTILINE``) when
the product's language walk proves it safe and the call has no context
or inversion to shape; otherwise splits and matches per line. It
takes no time budget: only the engine is ever given one.
"""

from __future__ import annotations

import re
from itertools import islice
from re import _parser as sre_parse  # ty: ignore[missing-module-member]
from typing import TYPE_CHECKING

from vfs.pattern_matching.grep import Body, MatchSpan, _escape_fixed, _gate, _walk_newline_capable, split_lines

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence


def pure_verifier(pattern: str, *, fixed_strings: bool, word_regexp: bool, case_mode: str) -> _PureMatcher:
    """The product's modifier wrapping and gate, then the oracle matcher."""
    text = _escape_fixed(pattern) if fixed_strings else pattern
    if word_regexp:
        text = rf"\b(?:{text})\b"
    insensitive = case_mode == "insensitive" or (case_mode == "smart" and not any(ch.isupper() for ch in pattern))
    _gate(text)
    whole_text_safe = not _walk_newline_capable(sre_parse.parse(text))
    flags = re.IGNORECASE if insensitive else 0
    return _PureMatcher(
        re.compile(text, flags),
        re.compile(text, flags | re.MULTILINE) if whole_text_safe else None,
    )


def _as_text(body: Body) -> str:
    return body if isinstance(body, str) else body.decode("utf-8", "surrogatepass")


class _PureMatcher:
    def __init__(self, line_rx: re.Pattern[str], multi_rx: re.Pattern[str] | None) -> None:
        self._line_rx = line_rx
        self._multi_rx = multi_rx

    def count_lines(
        self, texts: Sequence[Body], *, cap: int | None, invert: bool, budget: None
    ) -> tuple[list[int], bool]:
        assert budget is None
        counts: list[int] = []
        for body in texts:
            text = _as_text(body)
            if self._multi_rx is not None and not invert:
                count = sum(1 for _ in islice(self._whole_matches(text), cap))
            else:
                count = len(self._hit_numbers(split_lines(text), cap, invert))
            counts.append(count)
        return counts, True

    def hit_lines(
        self,
        texts: Sequence[Body],
        *,
        before: int,
        after: int,
        cap: int | None,
        invert: bool,
        budget: None,
    ) -> tuple[list[list[MatchSpan]], bool]:
        assert budget is None
        rows: list[list[MatchSpan]] = []
        for body in texts:
            text = _as_text(body)
            if self._multi_rx is not None and not invert and not before and not after:
                rows.append(self._hits_whole(text, cap))
            else:
                lines = split_lines(text)
                rows.append(_regions(lines, self._hit_numbers(lines, cap, invert), before, after))
        return rows, True

    def _whole_matches(self, text: str) -> Iterator[tuple[int, int]]:
        """Whole-text hits as ``(line_start, match_end)``, one per hit line."""
        assert self._multi_rx is not None
        last_start = -1
        for found in self._multi_rx.finditer(text):
            start = text.rfind("\n", 0, found.start()) + 1
            if start >= len(text) or start == last_start:
                continue
            last_start = start
            yield start, found.end()

    def _hits_whole(self, text: str, cap: int | None) -> list[MatchSpan]:
        hits: list[MatchSpan] = []
        cursor = 0
        line_no = 1
        for start, match_end in islice(self._whole_matches(text), cap):
            line_no += text.count("\n", cursor, start)
            cursor = start
            end = text.find("\n", match_end)
            content = text[start:] if end == -1 else text[start:end]
            hits.append((line_no, line_no, line_no, content))
        return hits

    def _hit_numbers(self, lines: list[str], cap: int | None, invert: bool) -> list[int]:
        found = (
            number
            for number, line in enumerate(lines, start=1)
            if (self._line_rx.search(line) is not None) is not invert
        )
        return list(islice(found, cap))


def _regions(lines: list[str], numbers: list[int], before: int, after: int) -> list[MatchSpan]:
    """Each hit's window clipped at its neighbours: after the previous region, before the next hit line."""
    regions: list[MatchSpan] = []
    floor = 1
    for index, number in enumerate(numbers):
        ceiling = numbers[index + 1] - 1 if index + 1 < len(numbers) else len(lines)
        start = max(floor, number - before, 1)
        end = min(ceiling, number + after, len(lines))
        regions.append((start, end, number, "\n".join(lines[start - 1 : end])))
        floor = end + 1
    return regions
