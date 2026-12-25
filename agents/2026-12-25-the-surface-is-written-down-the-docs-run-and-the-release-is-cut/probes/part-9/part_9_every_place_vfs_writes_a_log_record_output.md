Captured at `0b0dbfda` on 2026-12-25 by `timeout 120 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-9/part_9_every_place_vfs_writes_a_log_record.py`. Times, ids and temporary paths differ on each run.

| Place | Level | Message and arguments |
|---|---|---|
| src/vfs/authority.py:54 | getLogger | __name__ |
| src/vfs/authority.py:586 | debug | `'%s names no authority and runs as default_authority, a %s actor', op, default.actor.kind` |
| src/vfs/authority.py:609 | warning | `'default_authority is the system actor, so every call that names no authority passes every rights check and is shown to no policy'` |
| src/vfs/base.py:368 | getLogger | __name__ |
| src/vfs/base.py:6828 | warning | `'the tools of /bin were not stored, %s: %s', counted, cause` |
| src/vfs/base.py:1579 | warning | `_RECORD_NOT_ENDED, mount.path, code, len(answered)` |
| src/vfs/base.py:4390 | error | `"programs cannot run in this process, which was forked after the file system's first call; make that call in the worker"` |
| src/vfs/base.py:6816 | warning | `'the tools of /bin were stored over the unmarked files at %s and not at the directories at %s', ', '.join(plan.over_scripts) or 'no path', ', '.join(plan.directories) or 'no path'` |
| src/vfs/base.py:6797 | warning | `'the root storage is not written by this file system: %d entries of /bin differ from its tools and are answered as stored', len(plan.texts)` |
| src/vfs/base.py:6859 | warning | `'root storage holds a shadowed entry at /%s; mount this storage beneath the root to read it', name` |
| src/vfs/call_log.py:74 | getLogger | __name__ |
| src/vfs/call_log.py:320 | error | `'call log account failed; further call-log account errors are suppressed', exc_info=True` |
| src/vfs/call_log.py:559 | warning | `'call log clock failed; falling back to system clock and suppressing further call-log warnings', exc_info=True` |
| src/vfs/call_log.py:709 | warning | `'call log failed to record %s; further call-log build failures are suppressed', verb, exc_info=True` |
| src/vfs/catalogue.py:924 | error | `'tool %s failed: body raised CancelledError', entry.name` |
| src/vfs/catalogue.py:931 | error | `'tool %s failed:\n%s', entry.name, async_out.failed_tb` |
| src/vfs/catalogue.py:955 | error | `'tool %s return conversion failed:\n%s', entry.name, converted.failed_tb` |
| src/vfs/catalogue.py:326 | debug | `'left tool task %s returned after deadline', tool_name` |
| src/vfs/catalogue.py:507 | error | `'tool %s validator failed:\n%s', entry.name, checked.failed_tb` |
| src/vfs/catalogue.py:935 | error | `'tool %s return conversion failed:\n%s', entry.name, async_out.converted.failed_tb` |
| src/vfs/catalogue.py:317 | debug | `'left tool task %s finished cancelled', tool_name` |
| src/vfs/catalogue.py:320 | debug | `'left tool task %s raised %s after deadline', tool_name, type(exc).__name__` |
| src/vfs/catalogue.py:324 | debug | `'left tool task %s failed after deadline', tool_name` |
| src/vfs/catalogue.py:577 | error | `'tool %s failed:\n%s', entry.name, plain_out.failed_tb` |
| src/vfs/catalogue.py:581 | error | `'tool %s return conversion failed:\n%s', entry.name, plain_out.converted.failed_tb` |
| src/vfs/decisions.py:29 | getLogger | __name__ |
| src/vfs/decisions.py:228 | exception | `message, *args, stacklevel=2` |
| src/vfs/decisions.py:230 | warning | `message, *args, stacklevel=2` |
| src/vfs/kernel_store/behind.py:58 | getLogger | __name__ |
| src/vfs/kernel_store/behind.py:680 | warning | `_CLOSED_WITH, self._label, self._lost_at_close` |
| src/vfs/kernel_store/behind.py:594 | warning | `_HELD, self._label, outcome.held.error.message, self._capacity` |
| src/vfs/kernel_store/behind.py:604 | error | `_NEVER, count, name, self._label, cause.error.message` |
| src/vfs/kernel_store/behind.py:606 | info | `_WRITTEN_AGAIN, self._label, self._failures, self.dropped - self._dropped_at_failure` |
| src/vfs/kernel_store/behind.py:609 | info | `_BOUND_CLEARED, self._label, self._bound_dropped` |
| src/vfs/kernel_store/behind.py:239 | warning | `_BOUND_DROPPED, self._label, self._capacity` |
| src/vfs/kernel_store/destroy.py:49 | getLogger | __name__ |
| src/vfs/kernel_store/destroy.py:232 | warning | `_FAILED, label, removed, failure` |
| src/vfs/kernel_store/sessions.py:71 | getLogger | __name__ |
| src/vfs/kernel_store/sessions.py:970 | warning | `'%s', line` |
| src/vfs/kernel_store/sessions.py:962 | warning | `'%s', kept` |
| src/vfs/kernel_store/store.py:127 | getLogger | __name__ |
| src/vfs/kernel_store/store.py:1083 | warning | `_IN_MEMORY_WARNING` |
| src/vfs/kernel_store/store.py:973 | warning | `'%s', refusal.message` |
| src/vfs/manual_search.py:78 | getLogger | __name__ |
| src/vfs/manual_search.py:424 | warning | `'the tool embedder failed (%s); manuals are ranked by their words until it answers', type(exc).__name__` |
| src/vfs/manual_search.py:485 | warning | `'%d tool manuals of the server %s were not embedded; they are ranked by words', skipped, self.server` |
| src/vfs/manual_search.py:387 | warning | `'the tool embedder refused a manual (%s); it is ranked by its words', type(exc).__name__` |
| src/vfs/mcp/serve.py:97 | getLogger | __name__ |
| src/vfs/mcp/serve.py:489 | warning | `'serving anonymously writable mount %s (%s) because allow_open=True', binding, detail` |
| src/vfs/mcp/serve.py:492 | warning | `'serving tools a caller with no name could call (%s) because allow_open=True', chunk` |
| src/vfs/mcp/serve.py:867 | warning | `'Refusing legacy HTTP session: caller reached per-owner limit (%d)', self.max_sessions_per_owner` |
| src/vfs/mcp_servers/call.py:81 | getLogger | __name__ |
| src/vfs/mcp_servers/carrier.py:52 | getLogger | __name__ |
| src/vfs/mcp_servers/carrier.py:289 | warning | `'mcp server %s: a reply held a credential and was withheld', server` |
| src/vfs/mcp_servers/owner.py:95 | getLogger | __name__ |
| src/vfs/mcp_servers/owner.py:1286 | warning | `'mcp server %s: omitted invalid entries (tools=%d, resources=%d, templates=%d, prompts=%d)', self._name, snap.dropped.tools, snap.dropped.resources, snap.dropped.templates, snap.dropped.prompts` |
| src/vfs/mcp_servers/owner.py:1424 | warning | `'mcp server %s: the client was left before its close finished', self._name` |
| src/vfs/mcp_servers/owner.py:912 | warning | `'mcp server %s: snapshot walk failed', self._name` |
| src/vfs/mcp_servers/owner.py:690 | warning | `'mcp server %s: connection lost', self._name` |
| src/vfs/mcp_servers/pool.py:50 | getLogger | __name__ |
| src/vfs/mcp_servers/pool.py:158 | warning | `'mcp server %s: its credential is the token the caller sent, and it is not forwarded', server` |
| src/vfs/mcp_servers/pool.py:505 | warning | `"mcp server %s: the host's credential store failed with %s", self._name, kind.__name__` |
| src/vfs/mcp_servers/pool.py:686 | warning | `"mcp server %s: the host's credential store failed with %s", self._name, type(exc).__name__` |
| src/vfs/mcp_servers/pool.py:752 | warning | `'mcp server %s: a connection did not close in time', self._name` |
| src/vfs/offload.py:132 | getLogger | __name__ |
| src/vfs/offload.py:880 | warning | `'a tool thread %s', tail` |
| src/vfs/offload.py:882 | warning | `'tool %s %s', name, tail` |
| src/vfs/offload.py:736 | debug | `'tool thread finished after its event loop closed; dropping late result'` |
| src/vfs/offload.py:896 | debug | `'tool thread returned after deadline or cancellation; dropping late value'` |
| src/vfs/offload.py:898 | debug | `'tool thread raised %s after deadline or cancellation; dropping late error', type(outcome.payload).__name__` |
| src/vfs/offload.py:743 | debug | `'tool thread finished after its event loop closed; dropping late result'` |
| src/vfs/programs/__init__.py:15 | getLogger | __name__ |
| src/vfs/programs/image.py:39 | getLogger | __name__ |
| src/vfs/programs/image.py:164 | warning | `'no image of Python is named, so one was made in memory, as each process will; %s', _ADVICE` |
| src/vfs/programs/image.py:155 | warning | `'the image of Python was not loaded, so one is made in memory: %s; %s', exc, _ADVICE` |
| src/vfs/programs/image.py:134 | warning | `'the image of Python could not be made: %s: %s', type(exc).__name__, exc` |
| src/vfs/programs/image.py:121 | warning | `'the image of Python could not be made: %s: %s', type(exc).__name__, exc` |
| src/vfs/programs/limits.py:60 | getLogger | __name__ |
| src/vfs/programs/limits.py:421 | error | `'%s: the run was cancelled, and not by vfs', word` |
| src/vfs/programs/limits.py:429 | error | `'%s: the run failed with %s', word, type(failure).__name__, exc_info=failure` |
| src/vfs/programs/store.py:129 | warning | `'%s did not run: the files of the program %s are not right in the store %s: %s', word, program, os.environ.get(STORE_VARIABLE) or "the platform's folder", error` |
| src/vfs/programs/store.py:152 | warning | `'%s is %r, which is not 1, so a compiled program copied from elsewhere is not loaded', TRUST_COPIES_VARIABLE, value` |
| src/vfs/programs/store.py:110 | warning | `'the catalogue of programs was not read, so none is offered: %s: %s', type(exc).__name__, exc` |
| src/vfs/programs/words.py:53 | getLogger | __name__ |
| src/vfs/programs/words.py:313 | error | `'%s: %s failed inside vfs, and %d more: %s', name, broke, more, cause` |
| src/vfs/storage/backends/database/engine.py:120 | getLogger | __name__ |
| src/vfs/storage/backends/database/engine.py:239 | warning | `_UNSUPPORTED_DIALECT, self._profile.name` |
| src/vfs/storage/backends/database/engine.py:308 | warning | `_NO_GRAMMAR_WORKER, reason` |
| src/vfs/storage/backends/database/engine.py:576 | warning | `_TRASH_DAYS_MISMATCH, self._stored_trash_days, self.trash_days` |
| src/vfs/storage/backends/database/engine.py:579 | warning | `_HISTORY_DAYS_MISMATCH, self._stored_history_days, self.history_days` |
| src/vfs/tool_context.py:78 | getLogger | __name__ |
| src/vfs/tool_context.py:2224 | debug | `'nested tool call %s raised %s after context ended', op, type(late_exc).__name__` |
| src/vfs/tools.py:91 | getLogger | __name__ |

71 calls in 21 modules: {'debug': 10, 'error': 13, 'exception': 1, 'info': 2, 'warning': 45}
