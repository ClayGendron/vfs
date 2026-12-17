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


_BLOCKS_FOR_BYTES = (
    "PostgreSQL: a statement of a caller of many grants reads the grants through the principal closure where "
    "the base was sent them, so blocks rise and bytes sent fall by two to three orders; accepted on review, "
    "2026-12-17"
)
_RATIO = (
    "the ladder's ratio of the same trade on PostgreSQL: the base met the bound only by sending the grants as "
    "bytes; on SQLite, where it is gated by the same entry, every count fell and the low rungs fell furthest"
)

_FIRST_CALL = (
    "PostgreSQL, the first call on a new connection: the cold resolution of rights is folded into fewer, longer "
    "statements, about 1,160 bytes more sent for three statements and three round trips fewer (23 to 20); "
    "accepted on review, 2026-12-17"
)
_SNAPSHOT = (
    "PostgreSQL: the statement is byte-identical on the base and holds no rights term; the snapshot rebuilt for "
    "this head holds the same 40,500 entries in 4,091 heap pages against 5,478, and the planner reads it whole "
    "where on the base it joins three indexes; accepted for now on review, 2026-12-17, until the base is "
    "measured again on a snapshot built the same way"
)

# Each bound sits about a tenth above the value measured at fb642216; the comment gives base, then head.
ACCEPTED: tuple[Accepted, ...] = (
    Accepted("ladder_traverse_g10000_warm", "blocks", 415, _BLOCKS_FOR_BYTES),  # 25, 375
    Accepted("ladder_traverse_g10000_cold", "blocks", 615, _BLOCKS_FOR_BYTES),  # 313, 559
    Accepted("traverse_neighborhood_d2_gdrive_1000", "blocks", 785, _BLOCKS_FOR_BYTES),  # 492, 711
    Accepted("traverse_outbound_d3_gdrive_1000", "blocks", 635, _BLOCKS_FOR_BYTES),  # 356, 575
    Accepted("ladder_traverse_10000_vs_1000", "engine_work", 5.8, _RATIO),  # 1.00, 5.28
    Accepted("ladder_grep_10000_vs_1000", "engine_work", 2.5, _RATIO),  # 1.00, 2.28
    Accepted("ladder_search_lexical_10000_vs_1000", "engine_work", 9.1, _RATIO),  # 4.13, 8.27; SQLite 2.94, 6.51
    Accepted("ladder_search_lexical_1000_vs_100", "engine_work", 4.0, _RATIO),  # 2.76, 3.66; SQLite 1.24, 2.22
    Accepted("ladder_search_vector_10000_vs_1000", "engine_work", 8.3, _RATIO),  # 5.72, 7.51; SQLite 2.97, 5.92
    Accepted("fresh_stat", "bytes_sent", 6_500, _FIRST_CALL),  # 4,738, 5,901
    Accepted("fresh_read", "bytes_sent", 6_600, _FIRST_CALL),  # 4,834, 5,997
    Accepted("fresh_ls", "bytes_sent", 7_350, _FIRST_CALL),  # 5,504, 6,667
    Accepted("fresh_glob", "bytes_sent", 6_900, _FIRST_CALL),  # 5,106, 6,269
    Accepted("glob_all_headers_paged_gdrive_1000", "blocks", 5_600, _SNAPSHOT),  # 1,777, 5,085
    Accepted("glob_team_scoped_gdrive_1000", "blocks", 4_550, _SNAPSHOT),  # 883, 4,129
)
