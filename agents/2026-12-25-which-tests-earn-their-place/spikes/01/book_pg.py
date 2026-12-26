"""Faults for the rows of the Postgres legs. ``drop="PG"`` deselects the final asyncpg list, ``drop="PSY"`` the psycopg one."""
DB = "src/vfs/storage/backends/database/"
D = "tests/storage/database/"
CONF = "tests/storage/test_conformance.py"


def m(path, old, new, drop, *scope):
    return dict(edits=[(path, old, new)], scope=[*scope], drop=drop, deadline=1500)


RACES = [D + "test_races.py", "-m", "postgres"]
PSY = [CONF, "-m", "postgres_psycopg"]
MUTANTS = {
    # 01p-loosened, 01p-member, 01p-commit-model
    "PG-no-label-proof": m(DB + "labels.py", "    if await _stamp_under_share(session, tables, profile) != watched:", "    if await _stamp_under_share(session, tables, profile) is None:", "PG", *RACES),
    "PG-removal-unstamped": m(DB + "rights.py", "        return Grants(ops=(\"remove_member\",), errors=[fact])\n    await stamp_principals(session, tables, [member], revision)\n", "        return Grants(ops=(\"remove_member\",), errors=[fact])\n", "PG", *RACES),
    # 01p-fresh, 01p-gram, 01p-ranged, 01p-refused-roles and 01p-schema-made, 01p-synchronous, 01p-isolation
    "PG-signature-bit": m(DB + "fresh.py", ">> 29)::int) = 1", ">> 28)::int) = 1", "PG", D + "test_fresh.py", D + "test_grep.py", "-m", "postgres"),
    "PG-slice-char": m(DB + "slices.py", "            encoded = func.convert_to(prefix, literal_column(\"'UTF8'\"), type_=LargeBinary)", "            return cast(func.substr(content, _bound(window.start), _bound(window.count)), LargeBinary)", "PG", D + "test_ranged_reads.py", CONF, "-m", "postgres"),
    "PG-privilege": m(DB + "dialects.py", '_SQLSTATE_INSUFFICIENT_PRIVILEGE: Final = "42501"', '_SQLSTATE_INSUFFICIENT_PRIVILEGE: Final = "42502"', "PG", D + "test_engine.py", D + "test_schemas.py", "-m", "postgres"),
    "PG-durability-off": m(DB + "dialects.py", 'relaxed=frozenset({"off"})\n            ),', 'relaxed=frozenset({"no"})\n            ),', "PG", D + "test_engine.py", "-m", "postgres"),
    "PG-write-repeatable": m(DB + "dialects.py", '    write_isolation="READ COMMITTED",\n    topology_isolation="READ COMMITTED",\n    values_join=True,\n    tuple_in=True,\n    # asyncpg', '    write_isolation="REPEATABLE READ",\n    topology_isolation="READ COMMITTED",\n    values_join=True,\n    tuple_in=True,\n    # asyncpg', "PG", *RACES),
    # 03q-psycopg: what only that driver can do wrong
    "PSY-sqlstate": m(DB + "dialects.py", 'state = getattr(origin, "sqlstate", None) or getattr(origin, "pgcode", None)', 'state = None if type(origin).__module__.startswith("psycopg") else getattr(origin, "sqlstate", None)', "PSY", *PSY),
    "PSY-bulk-last": m(DB + "bulk.py", "        await session.execute(insert(table), list(rows))\n        return\n    keys", "        await session.execute(insert(table), list(rows)[: max(1, len(rows) - (dialect.driver == \"psycopg\"))])\n        return\n    keys", "PSY", *PSY),
    "PSY-membership-count": m(DB + "rights.py", "    if removed.rowcount == 0:\n", "    if removed.rowcount == 0 or session.get_bind().dialect.driver == \"psycopg\":\n", "PSY", *PSY),
    "PSY-mark-count": m(DB + "labels.py", "await session.execute(reset)).rowcount == 0:", "await session.execute(reset)).rowcount == (0 if session.get_bind().dialect.driver != \"psycopg\" else -1):", "PSY", *PSY),
}
