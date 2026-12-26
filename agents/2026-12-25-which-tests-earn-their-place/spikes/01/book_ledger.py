"""The rows of the mutant ledger whose named killer is in the removal set, and those the readings name as owed."""
DB = "src/vfs/storage/backends/database/"
T = "tests/storage/database/"
CONF = "tests/storage/test_conformance.py"
CANCEL = ["tests/storage/test_cancelled_call.py", T + "test_attempts.py", T + "test_oneconnection.py", T + "test_engine.py"]
DRIVERS = [T + "test_drivers.py", T + "test_engine.py"]


def m(path, old, new, *scope, **more):
    return dict(edits=[(path, old, new)], scope=list(scope), **more)


MUTANTS = {
    "V1": m(DB + "scope.py", ".where(*base, where, *group)", ".where(*base, where)", T + "test_search.py", T + "test_grep.py", T + "test_statistics.py", CONF, "-k", "statistics or search or grep or dirty_rows or only_seeks"),
    "V3": m(DB + "scope.py", "in product(wheres, rights):", "in product(wheres, rights[:1]):", T + "test_search.py", T + "test_grep.py", T + "test_rights.py"),
    "D2": m(DB + "indexing.py", "        await session.execute(unstamped.where(membership(entry.c.id, ids, profile)))\n", "        unstamped.where(membership(entry.c.id, ids, profile))\n", T + "test_search.py", T + "test_indexing.py", T + "test_refresh.py"),
    "D6": m(DB + "membership.py", "chunked(keys, budget - len(epoch_slice))", "chunked(keys, budget)", T + "test_refresh.py", T + "test_lexical.py", T + "test_segments.py"),
    "D12-terms": m(DB + "indexing.py", "pinned = [*terms, rare(profile, ~entry.c.encoded), ~entry.c.indexable] if seek else terms", "pinned = terms", T + "test_refresh.py", CONF, "-k", "TestSeeks or TestScale or plans_seek"),
    "D12-index": m("src/vfs/models/rows.py", '        Index("ix_vfs_entries_index_pending", "encoded", "chunked", "indexable", "deleted_at", "id"),\n', "", T + "test_refresh.py", CONF, "-k", "TestSeeks or TestScale or plans_seek"),
    "D12-pending-key": m("src/vfs/models/rows.py", '"chunked", "indexable", "deleted_at", "id"', '"chunked", "indexable", "id"', T + "test_refresh.py", CONF, "-k", "TestSeeks or TestScale or plans_seek"),
    "D12-render-key": m("src/vfs/models/rows.py", '"render_status", "deleted_at", "id"', '"render_status", "id"', T + "test_refresh.py", CONF, "-k", "TestSeeks or TestScale or plans_seek"),
    "D16-one-index": m("tests/support/plan_store.py", "return all(name in DIRTY_INDEXES or", 'return all(name == "ix_vfs_entries_encoded_kind" or', "tests/test_plan_store.py"),
    "D21": m(DB + "render.py", 'pending = rare(profile, entry.c.render_status == "pending")\n    stmt = select(func.count())', 'pending = entry.c.render_status == "pending"\n    stmt = select(func.count())', T + "test_refresh.py"),
    "D25": m(DB + "indexing.py", "selected.where(pair)", "selected.where(pair, live)", T + "test_refresh.py", T + "test_indexing.py"),
    "H17": m(DB + "authorized.py", "return refusals or await admit_destinations(session, host, checks, op, operations, replace=replace)", "return refusals", T + "test_topology.py", T + "test_authorized.py", T + "test_rights.py"),
    "E2": m(DB + "labels.py", "    await watch_postures(session, tables)\n    above_root", "    above_root", T + "test_labels.py", T + "test_topology.py", T + "test_authorized.py", T + "test_races.py"),
    "E13": m(DB + "engine.py", "        await conn.execute(insert(self.tables.principal_revisions).values(principal_id=EVERYONE_NAME, revision=0))\n", "", T + "test_engine.py", T + "test_dialects.py", T + "test_rights.py"),
    "F1-no-clear": m(DB + "engine.py", "            if state.driver is not None:\n                with suppress(sqlite3.Error, ValueError):\n                    cursor = await state.driver.execute(STATISTICS_CLEAR)\n                    await cursor.close()\n", "", T + "test_statistics.py"),
    "F1-open-cursor": m(DB + "engine.py", "                    await cursor.close()\n            raise", "            raise", T + "test_statistics.py"),
    "F2-cancels-nothing": m("src/vfs/sync.py", "others = list(self._calls)", "others = []", "tests/test_sync.py"),
    "F2-cancels-all": m("src/vfs/sync.py", "others = list(self._calls)", "others = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]", "tests/test_sync.py"),
    "F2-no-wait": m("src/vfs/sync.py", "        await asyncio.gather(*others, return_exceptions=True)\n        await self._fs.close()", "        await self._fs.close()", "tests/test_sync.py"),
    "F3": m("src/vfs/sync.py", "asyncio.run_coroutine_threadsafe(self._tracked(start), self._loop)", "asyncio.run_coroutine_threadsafe(start(), self._loop)", "tests/test_sync.py"),
    "F4": m("src/vfs/sync.py", "        try:\n            return await start()\n        finally:\n            self._calls.discard(task)", "        return await start()", "tests/test_sync.py"),
    "P10": m(DB + "engine.py", "            self._ready = False\n", "            pass\n", CONF, T + "test_engine.py"),
    "P21": m(DB + "indexing.py", "_POSTING_BATCH_BYTES: Final = 1 << 20", "_POSTING_BATCH_BYTES: Final = 1 << 60", T + "test_indexing.py", T + "test_lexical.py"),
    "N3": m("src/vfs/storage/__init__.py", "__all__ = [", "SupportsGlean = SupportsRankedSearch\n\n__all__ = [", "tests/storage/test_protocol.py", "tests/test_ops.py", "tests/lint"),
    "N9": m("src/vfs/results/render.py", 'if fn == "search" and _holds', 'if fn == "query" and _holds', "tests/results", "tests/test_ops.py"),
    "R2": m(DB + "pathterms.py", "ordered = ranked[:_INTERSECT_TERMS]", "ordered = ranked[:1]", T + "test_pathterms.py", T + "test_grep.py"),
    "T4": m(DB + "attempts.py", "def _at_first_use(_session: Session, _transaction: object) -> None:\n    refuse_a_marked_attempt()", "def _at_first_use(_session: Session, _transaction: object) -> None:\n    return", *CANCEL),
    "T7": m(DB + "attempts.py", "    if not cancellations:", "    if not cancellations or (not task.cancelled() and task.exception() is None):", *CANCEL),
    "T9": m(DB + "core.py", "await (run_out_of_reach(fn) if self.profile.attempts_out_of_reach else fn())", "await fn()", *CANCEL, "-k", "not TimeLimitAndByACancelScope"),
    "T15": m(DB + "attempts.py", "    raise first\n", "    raise asyncio.CancelledError\n", *CANCEL),
    "T24": m(DB + "core.py", "            refuse_statements_of_marked_attempts(bind)\n", "", *CANCEL),
    "T58": m(DB + "attempts.py", "first = next((kept for kept in cancellations if kept.args), cancellations[0])", "first = cancellations[0]", *CANCEL),
    "T52": m(DB + "drivers.py", '            _require(merged, "poolclass", StaticPool, f"{_ONE_CONNECTION}, and another pool opens a second, empty one")\n', "", *DRIVERS),
    "T53": m(DB + "drivers.py", '            _require(merged, "pool_recycle", -1, f"{_ONE_CONNECTION}, and a recycled connection is a new, empty one")\n', "", *DRIVERS),
    "T55": m(DB + "drivers.py", 'for within in (None, "execution_options"):', 'for within in ("execution_options",):', *DRIVERS),
    "T56": m(DB + "drivers.py", 'for within in (None, "execution_options"):', "for within in (None,):", *DRIVERS),
    "T57": m(DB + "drivers.py", 'str(options.get("isolation_level")).upper() ==', 'str(options.get("isolation_level")) ==', *DRIVERS),
    # The three faults of the in-memory store alone; a bare SQLite file never runs the code they change.
    "MEM-no-turns": m(DB + "core.py", "            sessions = SerializedSessions(sessions)\n", "", CONF, both=True),
    "MEM-no-rearm": m(DB + "core.py", "            rearm_on_fresh_connection(bind, self._rearm)\n", "", CONF, T + "test_oneconnection.py", T + "test_engine.py", both=True),
    "MEM-lock-kept": m(DB + "oneconnection.py", "        except BaseException:\n            self._lock.release()\n            raise", "        except BaseException:\n            raise", CONF, T + "test_oneconnection.py", "tests/storage/test_cancelled_call.py", both=True),
    "MEM-close-no-wait": m(DB + "engine.py", "            await self._gate.emptied()\n", "", CONF, T + "test_closing.py", T + "test_engine.py", both=True),
    "MEM-close-open-gate": m(DB + "closing.py", '        """Refuse every session asked for from now on; those in hand run to their end."""\n        self._shut = True', '        """Refuse every session asked for from now on; those in hand run to their end."""\n        self._shut = False', CONF, both=True),
}
