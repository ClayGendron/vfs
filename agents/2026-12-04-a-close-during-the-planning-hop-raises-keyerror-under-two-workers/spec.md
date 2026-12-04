# A close during the planning hop raises KeyError under two workers

A draft, written on 2026-12-04 from the code review of the case-folded glob, whose standards checks name the failure as outside that change. The facts were run on the branch `glob-matches-case-insensitively-on-every-engine` at `2bb82755`; the review ran the same node red at `bd9bc4d1` on `dev`. It is not reviewed, and nothing is built.

## The outcome wanted

`AsyncVirtualFileSystem.close()` landing while a `glob` or `grep` is in flight returns without raising, on the first call of a process as on every later one, so `tests/base/test_glob_namespace.py::test_a_close_during_the_planning_hop_answers_a_result` passes under `-n 2` and under `-n 0` alike.

## The problem

`uv run pytest -n 2 -q -p no:randomly 'tests/base/test_glob_namespace.py::test_a_close_during_the_planning_hop_answers_a_result[1-glob]'` failed in 4 of 5 runs, and the same node failed in 1 of 1 run under `-n 0`; the failure is `assert closed is None` with `closed` a `KeyError('connection')` from `fs.close()`. So the failure needs neither xdist nor a second worker: it needs a fresh process.

The traceback runs `AsyncVirtualFileSystem.close` (`src/vfs/base.py:577`, `_close_one`) → `DatabaseStorage.close` (`src/vfs/storage/backends/database/backend.py:1225`) → `engine.py:435` → `core.py:256` `await self.engine.dispose()` → SQLAlchemy `StaticPool.dispose`, `.venv/lib/python3.13/site-packages/sqlalchemy/pool/impl.py:483`, `del self.__dict__["connection"]`. `StaticPool.dispose` tests `"connection" in self.__dict__`, then closes the connection, then deletes the key; the close yields to the loop, and the key is gone by the time the `del` runs, so another path removed or never kept it while the in-flight verb held the pool.

A scratch pytest file that repeats the test's steps 20 times in one process, with `tests/conftest.py` loaded as a plugin, failed on its first iteration in 4 of 5 processes and on no later iteration (0 of 95). The same steps in a plain `uv run python` script, without the test tree's conftest, failed in 0 of 200 calls across `glob` and `grep` with zero and one yields. The conftest's autouse fixture `_dispose_test_local_storages` wraps `DatabaseStorage.__init__` and `aiosqlite.Connection.stop`; which of the two, or the cold process and offload pools of a first call, opens the window is not yet known.

## Decisions to make

1. Where the fix belongs: `DatabaseHost.close` serializing a dispose against in-flight checkouts, `AsyncVirtualFileSystem.close` waiting for in-flight verbs before closing storages, or the test conftest if the window is its own wrapping and no caller can reach it.
2. Whether an in-flight verb that loses its storage answers `vfs.backend_unavailable`, as the test already admits, or completes before the close proceeds.

## Tests

The existing node, run under `-n 0` and `-n 2` in a fresh process, is the red test. A unit test that holds a `StaticPool` checkout open across `DatabaseStorage.close()` on its first use in a process would pin the fix at the layer it lands in.

## Scope

`src/vfs/base.py` close, `src/vfs/storage/backends/database/core.py` and `engine.py` close, and `tests/conftest.py` if the window is the fixture's.

## Not checked

Whether a Postgres storage, which uses a queue pool, shows the same race; whether the plain script fails at a higher repetition count; which conftest wrapper, if either, is needed for the failure.

## One line

A first `close()` in a process, landing during a verb's planning hop, raises `KeyError('connection')` out of SQLAlchemy's `StaticPool.dispose`, under one worker as under two.
