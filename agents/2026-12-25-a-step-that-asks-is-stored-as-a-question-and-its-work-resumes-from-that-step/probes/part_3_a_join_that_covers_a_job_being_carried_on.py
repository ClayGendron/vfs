"""Which partial unique index lets a call made again join its job, on SQLite and on Postgres.

Run with: uv run python <this file>. SQLite in memory, and a schema of its own on the shared Postgres, dropped at the
end. Prints row counts and what each statement did, never a time.
"""

import secrets

import sqlalchemy as sa

POSTGRES = "postgresql+psycopg://vfs:vfs@localhost:15416/vfs"
STATES = {"interrupted only": "state = 'interrupted'", "interrupted or running": "state IN ('interrupted','running')"}


def outcome(connection: sa.Connection, statement: str) -> str:
    """What *statement* did: its row count, or the name of the error, with the transaction kept usable."""
    try:
        with connection.begin_nested():
            return f"{connection.execute(sa.text(statement)).rowcount} row(s)"
    except sa.exc.IntegrityError:
        return "a constraint error"


def walk(connection: sa.Connection, where: str) -> None:
    connection.execute(sa.text("CREATE TABLE jobs (job_id TEXT PRIMARY KEY, digest TEXT, state TEXT, lapsed INTEGER)"))
    connection.execute(sa.text(f"CREATE UNIQUE INDEX one_job ON jobs (digest) WHERE {where}"))

    def store(job: str) -> str:
        return outcome(
            connection,
            f"INSERT INTO jobs VALUES ('{job}', 'd', 'interrupted', 0) "
            f"ON CONFLICT (digest) WHERE {where} DO NOTHING",
        )

    print("  first call stores its job:", store("a"))
    print("  the same call while it waits:", store("b"))
    print("  the job is claimed:", outcome(connection, "UPDATE jobs SET state='running' WHERE job_id='a'"))
    print("  the same call while it is carried on:", store("c"))
    print("  the claimed job stops again:", outcome(connection, "UPDATE jobs SET state='interrupted' WHERE job_id='a'"))
    connection.execute(sa.text("DELETE FROM jobs WHERE job_id <> 'a'"))
    connection.execute(sa.text("UPDATE jobs SET state='interrupted', lapsed=1 WHERE job_id='a'"))
    print("  the same call once the job has lapsed:", store("e"))
    gone = outcome(connection, "DELETE FROM jobs WHERE digest='d' AND lapsed=1")
    print("  the lapsed row removed:", gone, "; the insert made once more:", store("e"))
    print("  rows at the end:", connection.execute(sa.text("SELECT count(*) FROM jobs")).scalar())
    connection.execute(sa.text("DROP TABLE jobs"))


def main() -> None:
    lite = sa.create_engine("sqlite://")
    server = sa.create_engine(POSTGRES)
    schema = f"vfs_p_{secrets.token_hex(4)}"
    try:
        for label, where in STATES.items():
            print(f"== sqlite, index over {label}")
            with lite.begin() as connection:
                walk(connection, where)
            print(f"== postgres, index over {label}")
            with server.begin() as connection:
                connection.execute(sa.text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
                connection.execute(sa.text(f"SET LOCAL search_path TO {schema}"))
                walk(connection, where)
    finally:
        with server.begin() as connection:
            connection.execute(sa.text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))


main()
