"""Faults a thinned or merged case could have been the only one to catch, by the row of the readings they try."""
DB = "src/vfs/storage/backends/database/"
T = "tests/storage/database/"
CONF = "tests/storage/test_conformance.py"
TRAV = [T + "test_traverse.py", CONF, "-k", "test_traverse.py or raverse or walk or meet or neighborhood"]


def m(path, old, new, *scope, **more):
    return dict(edits=[(path, old, new)], scope=list(scope), **more)


W = DB + "traverse.py"
S = "src/vfs/mcp/schemas.py"
PA = "src/vfs/params.py"
AU = "src/vfs/authority.py"
TR = "src/vfs/mcp_servers/transport.py"
HO = "src/vfs/shell/host.py"
SHELL = ["tests/shell"]
MUTANTS = {
    # 02-traverse-seeds: the 188 seeds thinned to 15
    "TR-root-cut": m(W, "        if root_children > 1:", "        if root_children > 2:", *TRAV),
    "TR-lowpoint": m(W, "low[node] >= discovered[above]", "low[node] > discovered[above]", *TRAV),
    "TR-back-edge": m(W, "low[node] = min(low[node], discovered[nxt])", "low[node] = low[node]", *TRAV),
    "TR-strip-once": m(W, "if neighbor not in seeds and len(neighbors) == 1:", "if False:", *TRAV),
    "TR-no-induced": m(W, "    if not unexpanded:\n        return [], False", "    return [], False", *TRAV),
    "TR-owner-order": m(W, "rows, key=lambda r: (owner[r.near_id], r.edge.edge_type,", "rows, key=lambda r: (r.edge.edge_type,", *TRAV),
    "TR-meet-order": m(W, "                min(owner[r.near_id], owner[r.far.entry_id]),\n                max(owner[r.near_id], owner[r.far.entry_id]),\n", "", *TRAV),
    "TR-minimal-last": m(W, "kept.discard(removable[0][1])", "kept.discard(removable[-1][1])", *TRAV),
    "TR-one-bridge-end": m(W, "for end in (bridge.source_id, bridge.target_id):", "for end in (bridge.source_id,):", *TRAV),
    "TR-stop-early": m(W, "while frontier and union.components > 1:", "while frontier and union.components > 2:", *TRAV),
    "TR-claim-tie": m(W, "r.edge.edge_type, walk.nodes[r.near_id].path, r.far.path)", "r.edge.edge_type, r.far.path, walk.nodes[r.near_id].path)", *TRAV),
    "TR-union-root": m(W, "        if b < a:\n            a, b = b, a\n", "", *TRAV),
    # 08-paging-seeds: folded, so every case still runs; the fault shows the pages' other tests
    "PG-frontier": m("src/vfs/results/paging.py", "path_of(row) <= frontier)", "path_of(row) < frontier)", "tests/results/test_paging.py"),
    "PG-after": m("src/vfs/results/paging.py", "path_of(row) > after)", "path_of(row) >= after)", "tests/results/test_paging.py"),
    # 06: schemas, hints, no schema, annotations
    "SC-copy": m(S, "return copy.deepcopy(_wire_output_schema())", "return _wire_output_schema()", "tests/mcp/test_schemas.py"),
    "SC-one-op": m(S, "    if revision not in STRUCTURED_REVISIONS:\n        return None\n    return copy", '    if revision not in STRUCTURED_REVISIONS or (op == "grep" and revision == "2025-11-25"):\n        return None\n    return copy', "tests/mcp"),
    "SC-hint-rev": m(S, "        open_world_hint=False,", '        open_world_hint=op == "search" and revision == "2025-11-25",', "tests/mcp"),
    "SC-hint-op": m(S, 'read_only_hint=op in READ_OPS or op == "grants"', "read_only_hint=op in READ_OPS", "tests/mcp"),
    "SC-old-notes": m(S, "    if revision not in ANNOTATED_REVISIONS:\n        return None", '    if revision not in ANNOTATED_REVISIONS and op != "stat":\n        return None', "tests/mcp"),
    "SC-old-schema": m(S, "    if revision not in STRUCTURED_REVISIONS:\n        return None\n    return copy", '    if revision not in STRUCTURED_REVISIONS and op != "read":\n        return None\n    return copy', "tests/mcp"),
    # 06-undecodable
    "UD-call-in-doubt": m(TR, "            obs.reply_undecoded, observe = True, None", "            observe = None", "tests/mcp_servers"),
    "UD-stream": m(TR, "                self._obs.reply_undecoded = True", "                pass", "tests/mcp_servers"),
    "UD-expiry": m(TR, "if self.status_code != 404 or not self.had_session_id or self.reply_undecoded:", "if self.status_code != 404 or not self.had_session_id:", "tests/mcp_servers"),
    "UD-breaks": m(TR, "return not obs.reply_undecoded and breaks_connection_exc(exc)", "return breaks_connection_exc(exc)", "tests/mcp_servers"),
    # 05-garbage: one gate for each family of labels
    "GA-only-with": m(PA, "        if params.get(rule.param) == rule.value and params.get(rule.other) != rule.allowed:\n            return rule.msg\n        return None", "        return None", "tests/test_params.py", "tests/base", "tests/storage/test_replace.py"),
    "GA-requires": m(PA, "        if params.get(rule.param) is not None and params.get(rule.other) != rule.allowed:\n            return rule.msg\n        return None", "        return None", "tests/test_params.py", "tests/base", "tests/storage/test_replace.py"),
    "GA-not-with": m(PA, "return rule.msg if params.get(rule.param) == rule.value and params.get(rule.other) == rule.forbidden else None", "return None", "tests/test_params.py", "tests/base", "tests/storage/test_replace.py"),
    "GA-words": m(PA, 'return f"{op} {rule.param} items must not hold a NUL character" if held else None', "return None", "tests/test_params.py", "tests/base/test_dispatch.py", "tests/base/test_history.py"),
    "GA-env-name": m(PA, 'if not name or "=" in name or _NUL in name:', "if not name:", "tests/test_params.py", "tests/base/test_dispatch.py", "tests/base/test_history.py"),
    "GA-env-value": m(PA, "        if _NUL in value:", "        if False:", "tests/test_params.py", "tests/base/test_dispatch.py", "tests/base/test_history.py"),
    "GA-str-map": m(PA, "            if not isinstance(part, str):\n                return f\"{shape}", "            if False:\n                return f\"{shape}", "tests/test_params.py", "tests/base/test_dispatch.py", "tests/base/test_history.py"),
    "GA-str-map-shape": m(PA, "    if not isinstance(value, Mapping):\n        return f\"{shape}", "    if False:\n        return f\"{shape}", "tests/test_params.py", "tests/base/test_dispatch.py", "tests/base/test_history.py"),
    "GA-vids-shape": m(PA, "    if not isinstance(value, Mapping):\n        return f\"{op} {spec.name} must be a mapping of paths", "    if False:\n        return f\"{op} {spec.name} must be a mapping of paths", "tests/test_params.py", "tests/base/test_dispatch.py", "tests/base/test_history.py"),
    "GA-vids-key": m(PA, "        if not isinstance(key, str):\n            return f\"{op} {spec.name} keys", "        if False:\n            return f\"{op} {spec.name} keys", "tests/test_params.py", "tests/base/test_dispatch.py", "tests/base/test_history.py"),
    "GA-vids-value": m(PA, "        if not _vid_or_mark(vid):", "        if False:", "tests/test_params.py", "tests/base/test_dispatch.py", "tests/base/test_history.py"),
    "GA-dict": m(PA, '    "dict": _check_dict,', '    "dict": _check_passthrough,', "tests/test_params.py", "tests/base/test_dispatch.py", "tests/base/test_history.py"),
    "GA-vid": m(PA, '    "vid": _check_vid,', '    "vid": _check_passthrough,', "tests/test_params.py", "tests/base/test_dispatch.py", "tests/base/test_history.py"),
    "GA-bytes": m(PA, '    "bytes": _check_bytes,', '    "bytes": _check_passthrough,', "tests/test_params.py", "tests/base/test_dispatch.py", "tests/base/test_history.py"),
    # 05-claims, 05-members, 05-turn-ids: a place that checks less than the shared rule
    "CL-sub-reserved": m(AU, '    sub = principal_id(claims.get("sub"))\n    kind = _token_kind(claims)', '    raw = claims.get("sub")\n    sub = raw if raw in ("system", "anon", "*") else principal_id(raw)\n    kind = _token_kind(claims)', "tests/test_authority.py"),
    "CL-member-strip": m(AU, "        sub = principal_id(item)\n", "        sub = principal_id(item.strip() if isinstance(item, str) else item)\n", "tests/test_authority.py"),
    "CL-member-self": m(AU, "if sub is None or sub == service_sub:", "if sub is None:", "tests/test_authority.py"),
    "TU-normal": m("src/vfs/session_ids.py", '    return _checked(id, "a turn id", lambda detail: turn_refusal(detail, op=op))', '    id = id.strip() if isinstance(id, str) and len(id) < 200 else id\n    return _checked(id, "a turn id", lambda detail: turn_refusal(detail, op=op))', "tests/test_session_ids.py", "tests/base/test_session_turns.py"),
    # 07-occupied, 07-grep-cases, 07-language: the host's own work
    "HO-replace": m(HO, 'replace=bool(args.get("replace", False))', "replace=False", *SHELL),
    "HO-terminal": m(HO, 'terminal = bool(args.get("terminal", False))', "terminal = False", *SHELL),
    "HO-append": m(HO, 'append=mode == "append"', "append=False", *SHELL),
    "HO-create-new": m(HO, 'if_absent=mode == "create_new"', "if_absent=False", *SHELL),
    "HO-remove": m(HO, 'cascade=args["recursive"]', "cascade=True", *SHELL),
    "HO-stat-size": m(HO, "row.size_bytes or 0, row.executable is True, _micros", "0, row.executable is True, _micros", *SHELL),
    "HO-can-read": m(HO, 'return "stat", (*facts, row.can_read is True,', 'return "stat", (*facts, True,', *SHELL),
    "HO-list-page": m(HO, 'None if result.next_after is None else str(result.next_after)', "None", *SHELL),
    "HO-touch": m(HO, "            if result.failures and result.failures[0].kind == ErrorKind.exists:\n                return \"done\", None\n", "", *SHELL),
    "HO-served-word": m("src/vfs/shell/served.py", 'word_regexp="word" in form.options', "word_regexp=False", *SHELL),
    "HO-served-case": m("src/vfs/shell/served.py", 'case_mode="insensitive" if "ignore_case" in form.options else "sensitive"', 'case_mode="sensitive"', *SHELL),
    "HO-served-after": m("src/vfs/shell/served.py", "after_context=form.after if lines else 0", "after_context=0", *SHELL),
    # 01: the drivers' spellings
    "PO-spelling": m(DB + "drivers.py", "if lives_in_one_connection(address) or _memory_read_as_file(address):", "if lives_in_one_connection(address):", T + "test_drivers.py", T + "test_engine.py", T + "test_oneconnection.py"),
}
