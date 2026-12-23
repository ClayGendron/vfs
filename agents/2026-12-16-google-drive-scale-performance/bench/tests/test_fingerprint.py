"""The fingerprint covers every row and field of an answer, and row order only where the verb defines it."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from ..meter import fingerprint


class _Row(BaseModel):
    path: str
    size_bytes: int
    score: float
    created_at: str
    vid: str


class _Answer(BaseModel):
    rows: list[_Row]
    errors: list[str]


def _answer(**changes_to_last_row: Any) -> _Answer:
    rows = [_Row(path=f"/a/{i:04d}", size_bytes=i, score=1 / (i + 1), created_at="t0", vid=f"v{i}") for i in range(500)]
    rows[-1] = rows[-1].model_copy(update=changes_to_last_row)
    return _Answer(rows=rows, errors=[])


def test_one_field_of_one_row_far_down_changes_the_fingerprint() -> None:
    assert fingerprint(_answer(), ordered=True) != fingerprint(_answer(size_bytes=1), ordered=True)


def test_wall_clock_fields_and_generated_identifiers_are_left_out() -> None:
    assert fingerprint(_answer(), ordered=True) == fingerprint(_answer(created_at="t1", vid="other"), ordered=True)


def test_row_order_matters_only_where_the_verb_defines_it() -> None:
    answer = _answer()
    reversed_rows = _Answer(rows=list(reversed(answer.rows)), errors=[])
    assert fingerprint(answer, ordered=True) != fingerprint(reversed_rows, ordered=True)
    assert fingerprint(answer, ordered=False) == fingerprint(reversed_rows, ordered=False)


def test_the_time_a_maintenance_pass_ran_is_left_out() -> None:
    assert fingerprint({"retention": {"destroyed": 1, "ran_at": "t0"}}, ordered=True) == fingerprint(
        {"retention": {"destroyed": 1, "ran_at": "t1"}}, ordered=True
    )


def test_plain_answers_are_fingerprinted_too() -> None:
    assert fingerprint({"ok": 3}, ordered=True) != fingerprint({"ok": 4}, ordered=True)
