"""The statement fragments the Postgres spikes share: the caller's principals, and its grants as one multirange.

`MINE` reads every grant of the caller's principals at the wanted levels; `MINE_SCOPED` only those at or below
the scope bound as `$3`. Both sort by the lower bound inside the aggregate, so the merge sees sorted input.
"""

from __future__ import annotations

LEVELS = ["read", "add", "contribute", "read_write"]
PRINCIPALS = "(SELECT $1::text AS id UNION ALL SELECT c.ancestor_id FROM vfs_principal_closure c WHERE c.member_id = $1)"
_COVER = """CROSS JOIN LATERAL (VALUES (g.path_prefix::text, g.path_prefix::text, '[]'),
        (CASE WHEN g.path_prefix = '/' THEN '/' ELSE g.path_prefix || '/' END, CASE WHEN g.path_prefix = '/' THEN '0' ELSE g.path_prefix || '0' END, '[)')) v(lo, hi, b)"""
_AGG = "coalesce(range_agg(vfs_path_range(v.lo, v.hi, v.b) ORDER BY v.lo), '{}'::vfs_path_multirange)"


def mine(scoped: bool, principals: str = PRINCIPALS, level: str = "AND g.level = ANY($2::text[])") -> str:
    within = "AND g.path_prefix >= $3 AND g.path_prefix < $3 || '0'" if scoped else ""
    return f"""(SELECT {_AGG} FROM {principals} p CROSS JOIN LATERAL (SELECT g.path_prefix FROM vfs_grants g
        WHERE g.principal_id = p.id {within} {level} OFFSET 0) g {_COVER})"""


MINE = mine(False)
MINE_SCOPED = mine(True)
