"""A prototype of part 3's decisions 1 to 6, put over the product at run time for the probes beside it.

It changes no file of the tree. ``install()`` patches the classes in memory, so the same probe runs on the tree as it
is and on the tree as the part would leave it. The kinds part 2 adds are not in the tree yet, so ``deployment`` is
shown as ``vfs.unavailable`` with a false flag and the word "deployment" in front of the detail.
"""

from __future__ import annotations

import asyncio
import random
from functools import wraps

from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.pool import StaticPool

from vfs.results import ErrorKind, classified
from vfs.storage.backends.database import commits, core, engine
from vfs.storage.backends.database import dialects as d
from vfs.storage.backends.database.attempts import run_out_of_reach
from vfs.storage.backends.database.commits import CommitInDoubt
from vfs.storage.backends.database.failures import engine_error_data

LOST = frozenset({"57P01", "57P02", "57P05", "25P03", "25P04"})
REDRIVES = 1


class ConnectRefused(SQLAlchemyError):
    def __init__(self, orig: Exception) -> None:
        super().__init__(str(orig))
        self.orig = orig

    @property
    def sqlstate(self) -> str | None:
        return d.sqlstate_attribute(self.orig)


def refusing(raw_connection):
    @wraps(raw_connection)
    def opened(*args, **kwargs):
        try:
            return raw_connection(*args, **kwargs)
        except (SQLAlchemyError, TypeError):
            raise
        except Exception as exc:
            raise ConnectRefused(exc) from exc

    return opened


def is_disconnect(dialect, exc) -> bool:
    if isinstance(exc, ConnectionError):
        return True
    if not isinstance(exc, DBAPIError):
        return False
    if exc.connection_invalidated:
        return True
    state = d.sqlstate_attribute(d.driver_origin(exc))
    if state is not None and (state[:2] == "08" or state in LOST):
        return True
    try:
        return isinstance(exc.orig, Exception) and bool(dialect.is_disconnect(exc.orig, None, None))
    except Exception:
        return False


async def with_retry(self, fn):
    step = self._retry_base_delay
    attempt, redrives = 1, 0 if isinstance(self.engine.sync_engine.pool, StaticPool) else REDRIVES
    while True:
        try:
            return await (run_out_of_reach(fn) if self.profile.attempts_out_of_reach else fn())
        except (DBAPIError, ConnectionError, d.StaleSnapshot) as exc:
            if not isinstance(exc, d.StaleSnapshot) and not d.is_retryable(self.profile, exc):
                if redrives and is_disconnect(self._dialect, exc):
                    redrives -= 1
                    continue
                raise
            if attempt >= self._retry_attempts:
                if isinstance(exc, d.StaleSnapshot):
                    raise
                raise d.StaleSnapshot(f"a retryable engine conflict outlived {attempt} attempts") from exc
            await asyncio.sleep(random.uniform(step / 2, step))
            step *= 2
            attempt += 1


def install() -> None:
    today_init, today_classify = core.EngineCore.__init__, core.EngineCore.classify_failure

    def init(self, **options):
        today_init(self, **options)
        if self._profile.name != "sqlite":
            sync = self.engine.sync_engine
            sync.raw_connection = refusing(sync.raw_connection)

    def classify(self, exc, *, context):
        data = engine_error_data(self.profile, exc)
        if isinstance(exc, ConnectRefused):
            state = exc.sqlstate or ""
            if state[:2] == "28" or state in {"3D000", "42501"} or isinstance(exc.orig, ValueError):
                return classified(ErrorKind.unavailable, detail="deployment: " + str(exc), data=data)
            return classified(ErrorKind.backend_unavailable, retryable=True, detail=str(exc), data=data)
        if isinstance(exc, CommitInDoubt):
            data = engine_error_data(self.profile, exc.__cause__)
            return classified(ErrorKind.in_doubt, retryable=False, detail=exc.context, data=data)
        if d.is_insufficient_privilege(exc):
            return classified(ErrorKind.unavailable, detail="deployment: " + str(d.driver_origin(exc)), data=data)
        return today_classify(self, exc, context=context)

    core.EngineCore.__init__ = init
    core.EngineCore.classify_failure = classify
    core.EngineCore.with_retry = with_retry
    core.is_disconnect = commits.is_disconnect = is_disconnect
    today_refusal = engine.first_touch_refusal
    engine.first_touch_refusal = lambda exc, *rest: None if isinstance(exc, ConnectRefused) else today_refusal(exc, *rest)
