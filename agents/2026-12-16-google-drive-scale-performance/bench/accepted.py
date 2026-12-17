"""Regressions and failed shape checks a review accepted, each with its reason and the bound it holds up to.

A red is a question, and the answer may be to accept it: the gate exists to make a cost visible, not to
force a mechanism into the code to hide it. An entry names a workload (or a shape check) and one count;
``compare`` prints it apart from the failures and passes while the value stays within ``up_to``. For a
shape check, ``up_to`` bounds the ratio.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Accepted:
    """One accepted regression: the workload or shape check, the count, the bound and the reason."""

    workload: str
    count: str
    up_to: float
    reason: str


ACCEPTED: tuple[Accepted, ...] = ()
