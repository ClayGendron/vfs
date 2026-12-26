"""The rows of the eight readings as sets of test ids: which ids each row would take away.

A row is (reading, confidence, kind, spots, note). The kinds:
  remove  the test goes and nothing takes its place
  merge   the test goes and a named test stays, with any assertion the note says must move
  thin    some cases of a parametrized test go
  fold    one test loops over the cases, so ids go and every case still runs
A spot is "path:line" or "path::name", with an optional keep(params) that says which cases stay.
``python rows.py`` prints the rows and writes the sets under lists/.
"""
from __future__ import annotations
import ast, collections, functools, json, pathlib, re, sys
HERE = pathlib.Path(__file__).resolve().parent
ROOT = next(p for p in (pathlib.Path.cwd(), *pathlib.Path.cwd().parents) if (p / "pyproject.toml").exists())

def load(name):
    found = collections.defaultdict(list)
    for line in (HERE / "lists" / name).read_text().splitlines():
        if "::" in line:
            found[line.split("[", 1)[0]].append(line)
    return found
SQ, PG, PSY = load("collected-sqlite.txt"), load("collected-postgres.txt"), load("collected-psycopg.txt")

@functools.lru_cache(None)
def spans(path):
    out = []
    def walk(node, inside):
        for n in node.body:
            if isinstance(n, ast.ClassDef):
                walk(n, [*inside, n.name])
            elif isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef):
                out.append((min([d.lineno for d in n.decorator_list] + [n.lineno]), n.end_lineno, "::".join([*inside, n.name])))
    walk(ast.parse((ROOT / path).read_text()), [])
    return out

def named(spot):
    if "::" in spot:
        return spot
    path, line = spot.split(":")
    [name] = [n for lo, hi, n in spans(path) if lo <= int(line) <= hi]
    return f"{path}::{name}"

def params(i):
    return i.split("[", 1)[1][:-1] if "[" in i else ""

def only(*kept):
    return lambda p: p in kept
def first(n=1):
    return ("first", n)
def without(*gone):
    return lambda p: p not in gone
def match(pattern):
    return lambda p: re.search(pattern, p) is not None

def gone(book, spots):
    ids = []
    for spot in spots:
        spot, keep = spot if isinstance(spot, tuple) else (spot, None)
        group = book.get(named(spot), [])
        if isinstance(keep, tuple):
            ids += group[keep[1]:]
        else:
            ids += [i for i in group if keep is None or not keep(params(i))]
    return ids

CONF = "tests/storage/test_conformance.py"
def contract(name, keep=None, legs=("TestSqliteConformance", "TestMemoryConformance", "TestPostgresConformance", "TestPostgresPsycopgConformance")):
    return [(f"{CONF}::{leg}::{name}", keep) if keep else f"{CONF}::{leg}::{name}" for leg in legs]

D, B, M, N, R = "tests/storage/database/", "tests/base/", "tests/mcp/", "tests/mcp_servers/", "tests/results/"
T, P, H, K = "tests/", "tests/programs/", "tests/shell/", "tests/kernel_store/"
def at(path, *lines):
    return [f"{path}:{line}" for line in lines]

ROWS = {}
def row(key, conf, kind, spots, note="", book="sqlite"):
    assert key not in ROWS, key
    ROWS[key] = dict(reading=key[:2], conf=conf, kind=kind, spots=spots, note=note, book=book)

# --- 01 database, a to reads -------------------------------------------------
row("01-judgements", "high", "merge", at(D+"test_judgement_answers.py", 264), "one loop asserts both halves")
row("01-grants-self", "high", "thin", at(D+"test_grants_read.py", 369))
row("01-profile-constants", "high", "merge", at(D+"test_dialects.py", 100,103,120,126,131,143,148,154,200,213,219,224,231,244,251,528,772)+at(D+"test_coherence.py", 535), "one new test holds the 18 values as a table")
row("01-pool-spellings", "high", "thin", [(D+"test_drivers.py:141", match(r"pool-sqlite\+aiosqlite://$|recycle-sqlite\+aiosqlite://$"))])
row("01-autocommit", "high", "thin", [(D+"test_drivers.py:220", match(r"-postgres$|^on the engine-file$"))])
row("01-bulk-mode", "high", "thin", [(D+"test_bulk.py:516", only("postgres-driver-asyncpg","postgres-core-asyncpg"))])
row("01-corrupt-posting", "high", "thin", [(D+"test_grep.py:385", only("truncated"))])
row("01-unknown-dialect", "high", "merge", at(D+"test_dialects.py", 107))
row("01-refused-build", "high", "thin", [(D+"test_drivers.py:351", only("creator"))])
row("01-creator-isolation", "high", "thin", [(D+"test_drivers.py:158", match(r"^sqlite.*tmp|^postgres")), (D+"test_drivers.py:227", first())])
row("01-wall-passed", "high", "merge", at(D+"test_grep.py", 804,944), "four assertions move")
row("01-old-format", "high", "merge", at(D+"test_engine.py", 542,585), "'no CREATE is sent' moves")
row("01-retries-spent", "high", "merge", at(D+"test_coherence.py", 1176,1194), "`retryable` and the recovery move")
row("01-synchronous", "medium", "thin", [(D+"test_engine.py:277", only("OFF-relaxed","FULL-full"))])
row("01-input-refusal", "high", "thin", [(D+"test_embed.py:754", match("^exception|response-400"))])
row("01-expire-on-commit", "high", "remove", at(D+"test_core.py", 299))
row("01-host-is-core", "medium", "remove", at(D+"test_core.py", 284))
row("01-engine-setter", "low", "remove", at(D+"test_core.py", 293))
row("01-seams-fire", "high", "remove", at(D+"test_coherence.py", 857))
row("01-topology-pin", "high", "remove", at(D+"test_engine.py", 414))
row("01-format-version", "medium", "remove", at(D+"test_lexical.py", 315))
row("01-imports-downward", "medium", "remove", at(D+"test_pages.py", 55))
row("01-bump-guard", "medium", "merge", at(D+"test_coherence.py", 124))
row("01-unlike-keys", "high", "merge", at(D+"test_bulk.py", 409))
row("01-sqlstate", "high", "merge", at(D+"test_dialects.py", 171))
row("01-candidate-budget", "high", "merge", at(D+"test_grep.py", 782), "the 'narrow the pattern' wording moves")
row("01-never-indexed", "high", "merge", at(D+"test_grep.py", 1099), "the 'no epoch' assertion moves")
row("01-word-regexp", "high", "merge", at(D+"test_grep.py", 727))
row("01-mismatch-surfaces", "medium", "merge", at(D+"test_engine.py", 694), "`stat` joins the list of the test that stays")
row("01-posting-cap", "high", "merge", at(D+"test_indexing.py", 1206))
row("01-indexable-stamp", "high", "merge", at(D+"test_indexing.py", 760))
row("01-two-terms", "high", "merge", at(D+"test_pathterms.py", 420), "'/src/app/main.py is admitted' moves")
row("01-declared-budgets", "medium", "merge", at(D+"test_lexical.py", 469), "an upper bound on each budget joins test_indexing.py:2052")
row("01-destination-1000", "high", "thin", [(D+"test_authorized.py:550", without("1000"))])
row("01-fan-2000", "medium", "thin", [(D+"test_reads.py:697", without("2000"))])
row("01-generation-once", "high", "merge", at(D+"test_grep.py", 1033))
row("01-nothing-pending", "high", "merge", at(D+"test_grep.py", 262,1223), "the 'no scan' spy moves")
row("01-pending-scans", "high", "merge", at(D+"test_grep.py", 1231))
row("01-allow-scan", "high", "merge", at(D+"test_grep.py", 251))
row("01-globs-admit", "high", "merge", at(D+"test_grep.py", 606,470))
row("01-lost-publish", "high", "merge", at(D+"test_indexing.py", 1025,1594), "two counts and the lease assertion move")
row("01-glob-plan", "high", "thin", [(D+"test_reads.py:1397", without("declared")), (D+"test_reads.py:1420", without("declared"))])
row("01-one-session", "medium", "merge", at(D+"test_reads.py", 721))
row("01-signature-none", "high", "merge", at(D+"test_fresh.py", 609), "one more line for a word no file holds")
row("01-under-256k", "high", "thin", [(D+"test_fresh.py:524", without("sqlite-under-256k"))])
row("01-redrive-mode", "high", "merge", at(D+"test_coherence.py", 816))
row("01-split-batch", "medium", "merge", at(D+"test_embed.py", 591), "'no canary was sent' and 'every vector is stored' move")
row("01-vector-page", "medium", "thin", [(D+"test_embed.py:888", match("^postgres"))])
row("01-copy-mirror", "high", "merge", at(D+"test_edges.py", 189))
row("01-not-markdown", "high", "merge", at(D+"test_links.py", 146), "the stamp assertion moves")
row("01-exclusions-shrink", "high", "remove", at(D+"test_pathterms.py", 568))
row("01-and-composes", "high", "remove", at(D+"test_membership.py", 56))
row("01-probe-spelling", "medium", "remove", at(D+"test_indexing.py", 814))
row("01-grants-oracle-sqlite", "unsure", "thin", at(D+"test_grants_read.py", 226,592))
# the server legs
row("01p-fresh", "high", "remove", at(D+"test_fresh.py", 334,473,495,524,531,547,829,892,908,919,965,978,986,1002,1017,1025,1033,1082,1092,1102,1122,1140,1159), "stays on SQLite", "postgres")
row("01p-isolation", "high", "thin", [(D+"test_races.py:387", match("^pinned"))], "", "postgres")
row("01p-redrives", "high", "merge", at(D+"test_races.py", 1948), "", "postgres")
row("01p-ranged", "high", "thin", [(f"{D}test_ranged_reads.py:{n}", match("^engine")) for n in (112,124,271,318)]+at(D+"test_ranged_reads.py", 155,308,335,296), "stays on SQLite", "postgres")
row("01p-gram", "high", "remove", at(D+"test_grep.py", 2051,2074), "stays on SQLite", "postgres")
row("01p-synchronous", "high", "thin", [(D+"test_engine.py:322", only("on-full","off-relaxed"))], "", "postgres")
row("01p-trait", "high", "remove", at(D+"test_engine.py", 213), "stays on SQLite", "postgres")
row("01p-schema-made", "high", "merge", at(D+"test_engine.py", 1046), "", "postgres")
row("01p-signature-none", "high", "merge", at(D+"test_fresh.py", 609), "", "postgres")
row("01p-commit-model", "medium", "thin", [(D+"test_atomicity.py:134", only("write","delete","grant","accept_body","destroy","set_posture","rebuild"))], "", "postgres")
row("01p-loosened", "medium", "thin", [(D+"test_races.py:2622", match("at-path"))], "one shape for each seam and writer", "postgres")
row("01p-member", "medium", "thin", [(D+"test_races.py:2525", only("postgres-write"))], "", "postgres")
row("01p-refused-roles", "medium", "merge", at(D+"test_engine.py", 1054,1086,1105), "the exact data of the three moves", "postgres")
row("01p-stamp-seed", "medium", "remove", at(D+"test_engine.py", 1508), "stays on SQLite", "postgres")
row("01p-absent-fields", "medium", "remove", at(D+"test_caller_rights.py", 149), "stays on SQLite", "postgres")

# --- 02 database, after reads ------------------------------------------------
SEEDS = tuple(map(str, (14,15,21,23,24,25,26,30,31,35,37,44,46,58,174)))
row("02-traverse-seeds", "high", "thin", [(D+"test_traverse.py:438", only(*SEEDS))])
row("02-delete-2k", "medium", "thin", [(D+"test_trash.py:1220", without("2k"))])
row("02-vector-10", "medium", "thin", [(D+"test_vector_leg.py:476", without("10-None"))])
row("02-postings-home", "high", "merge", at(D+"test_segments.py", 192,199,218))
row("02-selection-reads", "medium", "merge", at(D+"test_refresh.py", 1057))
row("02-transfer-sqlite", "medium", "thin", [(D+"test_topology.py:356", match("^memory"))])
row("02-render-chunked", "high", "merge", at(D+"test_render.py", 152), "'chunked and not indexable' moves")
row("02-session-grep", "medium", "merge", at(D+"test_session_folder_index.py", 280), "one grep before any pass")
row("02-landing", "high", "remove", at(D+"test_render.py", 547))
row("02-defective-glob", "high", "remove", at(D+"test_search.py", 289))
row("02-wall-positive", "high", "remove", at(D+"test_search.py", 296))
row("02-v35", "high", "remove", at(D+"test_versions.py", 301))
row("02-seam-unset", "high", "remove", at(D+"test_topology.py", 199))
row("02-seam-clear", "high", "merge", at(D+"test_topology.py", 222), "a second `clear`")
row("02-pin-borrow", "high", "merge", at(D+"test_topology.py", 116), "one line moves")
row("02-trash-write", "high", "remove", at(D+"test_writes.py", 706))
row("02-sibling-bump", "high", "remove", at(D+"test_writes.py", 515))
row("02-revive", "high", "remove", at(D+"test_writes.py", 2097))
row("02-trash-days", "high", "remove", at(D+"test_trash.py", 918))
row("02-meta-chain", "high", "remove", at(D+"test_segments.py", 85))
row("02-grant-cache", "high", "merge", at(D+"test_rights.py", 554), "the read refused before the grant")
row("02-weight", "high", "merge", at(D+"test_rights.py", 738))
row("02-walk-deadline", "medium", "merge", at(D+"test_traverse.py", 490))
row("02-uncapped", "medium", "merge", at(D+"test_statistics.py", 548), "two lines move")
row("02-unrendered", "high", "thin", [(D+"test_refresh.py:1355", only("text-own-statistics"))])
row("02-name-glob-20000", "medium", "thin", [(D+"test_statistics.py:962", without("20000"))])
row("02-anonymous-24", "unsure", "thin", [(D+"test_rights.py:1289", match("private-roots-plain|fan-private-(roots|src)-(plain|metachar)|composed-private-src-plain"))], "which nine cases repeat is not named in the reading")
row("02p-changes", "medium", "remove", at(D+"test_session_changes.py", 1007,1022,1661,536), "stays on SQLite", "postgres")
row("02p-replays", "medium", "thin", [(D+"test_replays.py:1198", match("format-3")), D+"test_replays.py:1406"], "stays on SQLite", "both")
row("02p-holds-none", "medium", "remove", at(D+"test_rights.py", 2901), "stays on SQLite", "both")
row("02p-metadata-row", "medium", "remove", at(D+"test_trash.py", 3797), "stays on SQLite", "postgres")

# --- 03 storage conformance --------------------------------------------------
MEMORY_KEEPS = """test_a_closed_storage_refuses_every_verb_until_its_host_starts_it test_a_verb_a_close_overtakes_is_refused_and_opens_nothing
test_a_close_waits_for_the_transaction_in_hand_and_no_later_one_begins test_twenty_create_only_writes_of_one_path_admit_one
test_twenty_concurrent_appends_keep_every_line test_twenty_writers_that_require_one_vid_land_once test_twenty_marked_creates_of_one_path_land_once
test_first_writes_at_once_leave_one_home_and_one_posture test_writers_of_the_same_tools_at_once_leave_one_row_each
test_accept_body_never_substitutes_a_rivals_bytes test_a_live_page_keeps_its_index_on_statistics_that_predate_a_mass_delete""".split()
row("03-memory", "high", "thin", sorted(k for k in SQ if "::TestMemoryConformance::" in k and k.rsplit("::", 1)[1] not in MEMORY_KEEPS))
row("03-plan-store", "medium", "thin", [f"{CONF}::TestSqliteConformance::{n}" for n in ("test_the_roots_alone_plan_is_index_served","test_the_scope_fan_plan_is_index_served","test_the_chunk_page_plan_is_the_engines_own","test_the_refresh_selection_plans_seek","test_every_callers_scan_statement_only_seeks")], "the system actor joins test_statistics.py:993")
row("03-edit-equals", "medium", "thin", contract("test_edit_equals_read_then_a_guarded_write", match("^writer|system-(two-in-sequence|a-deleted-file|absent-over-a-file)$")), "", "all")
CANCEL = "tests/storage/test_cancelled_call.py"
row("03-cancel-hosts", "medium", "thin", [], "filled below")
row("03-destroy-rungs", "low", "thin", contract("test_only_the_system_actor_destroys_below_read_write", match("contribute|none")), "", "all")
row("03-vid-left", "high", "merge", contract("test_a_change_names_the_row_it_left"), "one assertion moves", "all")
row("03-storage-six", "high", "merge", sum((contract(n) for n in ("test_move_into_itself_is_invalid","test_move_file_over_file_is_exists","test_glob_respects_max_count","test_delete_cascades_edges_naming_the_deleted_entry_as_source","test_material_writes_stamp_strictly_increasing_revisions","test_ls_single_path_keeps_the_fail_whole_shape")), []), "`rows == ()` moves", "all")
row("03-damaged-copy", "high", "merge", contract("test_a_copy_of_a_damaged_file_is_damaged_the_same_way"), "the error's kind moves", "all")
row("03-heals", "medium", "merge", contract("test_a_write_over_a_damaged_file_heals_it"), "the read-back moves", "all")
row("03-cancelled-read", "medium", "merge", sorted(k for k in SQ if k.startswith(CANCEL+"::TestACancelledRead::")))
row("03-lookup", "medium", "merge", contract("test_lookup_replay_misses_an_unused_key_in_one_select")+contract("test_lookup_replay_misses_another_callers_key"), "", "all")
row("03-anonymous-private", "high", "merge", contract("test_anonymous_is_unauthenticated_on_a_private_mount"), "", "all")
row("03-walk-three", "medium", "merge", [CONF+"::TestTraverseStatements::test_a_neighborhood_walk_of_depth_three_is_five_statements"], "the count of five moves", "all")
row("03-search-no-grant", "high", "remove", contract("test_search_accepts_an_authority_and_applies_no_grant"), "", "all")
row("03-not-keyed", "high", "remove", contract("test_keyed_call_refuses_a_verb_that_is_not_keyed"), "", "all")
row("03-same-bases", "medium", "remove", [CONF+"::test_the_psycopg_leg_runs_every_contract_the_asyncpg_leg_runs"])
row("03-python-shapes", "high", "remove", ["tests/storage/test_protocol.py::"+n for n in ("test_transport_error_is_an_exception_subclass","test_transport_error_raises_and_carries_a_message","test_resolved_pair_shape_is_a_src_dest_namedtuple")])
row("03-anonymous-verbs", "high", "fold", contract("test_anonymous_is_unauthenticated_on_every_verb_of_a_private_mount", first()), "one world and a loop", "all")
row("03-bad-page", "high", "fold", contract("test_a_bad_page_is_refused_before_any_read", first()), "one world and a loop", "all")
row("03-old-names", "unsure", "remove", ["tests/storage/test_protocol.py::"+n for n in ("test_the_old_family_names_are_gone","test_the_old_index_names_are_gone")])

# --- 04 base -----------------------------------------------------------------
row("04-trash-address", "medium", "fold", [(B+"test_trash_view.py:768", only("anonymous-destroy","named-destroy"))])
row("04-keys-faces", "medium", "thin", [], "filled below")
row("04-closed-direct", "medium", "merge", at(B+"test_dispatch.py", 2233), "the verb the answer names moves")
row("04-tmp-rights", "medium", "thin", [(B+"test_session_folder.py:209", match(r"^/tmp/ann-|-grant$"))], "each operation once, each path once")
row("04-faces-take", "high", "fold", [(B+"test_listing_cursor.py:420", first())])
row("04-policy-trash", "medium", "thin", [(f"{B}test_policies.py:{n}", match("/work$")) for n in (2260,2285,2309)], "the deep mount keeps one address a test")
row("04-fork-refused", "high", "fold", [(B+"test_session_fork.py:264", first())])
row("04-owners", "medium", "thin", [(B+"test_authority.py:268", match(r"^system-|-\*$"))])
row("04-search-grep", "high", "merge", [(B+"test_search_merge.py:316", first())], "the grep comparison and the `rs` case move")
row("04-classify", "medium", "merge", [B+"test_dispatch.py::"+n for n in ("test_classify_no_paths_sweeps_table_and_skips_incapable","test_classify_region_scopes_owner_and_unscopes_deeper_binds","test_classify_plain_path_is_scoped_to_its_terminal","test_classify_invalid_path_refuses_with_empty_plan","test_classify_scoped_incapable_refuses_with_empty_plan","test_classify_dedups_skips_across_region_paths","test_hop_grant_exhaustion_refuses_without_token","test_hop_grant_exit_restores_the_callers_budget")])
row("04-mount-signatures", "high", "fold", [(B+"test_mount_authority.py:43", first())])
row("04-closed-router", "high", "remove", at(B+"test_mounts.py", 947))
row("04-places", "medium", "thin", [(B+"test_tool_places.py:82", match("Async|^0-"))])
row("04-if-vids", "medium", "merge", [*at(B+"test_dispatch.py", 1478,1507,1518,1529), (B+"test_dispatch.py:1496", without("no-entry"))])
row("04-rewind-turn", "high", "thin", [(B+"test_session_rewind.py:95", only("","a/b"))])
row("04-two-tables", "medium", "fold", [(B+"test_history.py:160", first()), (B+"test_install_extensions.py:60", first())])
row("04-merge-fanout", "medium", "merge", at(B+"test_dispatch.py", 2257,2271,2284,2295))
row("04-guard-shapes", "high", "thin", [(B+"test_session_guard.py:547", match("^move|copy-generator"))])
row("04-page-sizes", "medium", "thin", [(B+"test_listing_cursor.py:164", only("1","3")), (B+"test_listing_cursor.py:174", only("1","4"))])
row("04-new-kinds", "medium", "merge", at(B+"test_gates.py", 62), "the three kinds are listed in :55")
row("04-merge-results", "low", "merge", at(B+"test_dispatch.py", 1976,2043,2052))
row("04-detach-step", "medium", "merge", at(B+"test_mounts.py", 562,569))
row("04-write-formula", "high", "merge", at(B+"test_write_at_scale.py", 142,151), "two assertions move")
row("04-kernel-name", "high", "thin", [(B+"test_mounts.py:474", first())])
row("04-guard-bool", "medium", "thin", [(B+"test_session_guard.py:1237", only("0","yes"))])
row("04-chat-stacks", "medium", "thin", [(B+"test_session_turns.py:339", match("vercel|langgraph"))])
row("04-turn-type", "high", "fold", [(B+"test_session_turns.py:182", first())])
row("04-posture-signatures", "high", "fold", [(B+"test_mount_posture.py:245", first()), (B+"test_mount_posture.py:251", first())])
row("04-kernel-reach", "high", "remove", at(B+"test_kernel_store.py", 389))
row("04-bin-mount", "high", "remove", at(B+"test_mounts.py", 1452))
row("04-verb-noun", "high", "remove", at(B+"test_mount_admin.py", 84))
row("04-copy-proof", "medium", "merge", at(B+"test_policies.py", 568))
row("04-rmdir-evidence", "high", "merge", at(B+"test_mounts.py", 423), "`errors[0].kind` moves")
row("04-first-calls", "high", "merge", at(B+"test_bin_entries.py", 167))
row("04-backstop", "medium", "merge", at(B+"test_dispatch.py", 1858))
row("04-tool-edge", "low", "merge", at(B+"test_tool_edges.py", 119))
row("04-scoped-grep", "high", "remove", at(B+"test_grep_namespace.py", 119))
row("04-closed-grants", "high", "remove", at(B+"test_grant_routing.py", 110))
row("04-exec-storage", "high", "remove", at(B+"test_exec_scripts.py", 1341))
row("04-exclusion-meta", "medium", "remove", at(B+"test_glob_namespace.py", 370))
row("04-exit-hop", "medium", "remove", at(B+"test_dispatch.py", 2379))
row("04-recorder", "medium", "remove", at(B+"test_dispatch.py", 2530))
row("04-doubles", "low", "remove", at(B+"test_chmod.py", 58))
row("04-two-kinds", "low", "remove", at(B+"test_authority.py", 138))

# --- 05 top level ------------------------------------------------------------
LABELS = """read-columns read-non-str-column-item tree-str-depth write-non-bytes-data write-int-vid write-upper-vid write-vid-with-entries write-vids-with-path
write-vids-not-a-mapping write-vids-non-str-key write-vids-not-a-vid write-append-with-the-mark write-append-with-entries write-append-with-if-absent
write-absent-with-vid write-absent-with-vids edit-int-vid edit-vid-with-paths edit-vids-with-path delete-int-vid delete-vids-with-path move-vid-with-moves
restore-vid-with-paths copy-vids-with-src-dest move-dest-vid-without-replace move-dest-vids-without-replace move-empty-dest-vids-without-replace
copy-dest-vid-without-replace copy-dest-vids-without-replace copy-empty-dest-vids-without-replace grep-bogus-case-mode exec-non-dict-arguments
exec-words-beside-an-object exec-nul-in-a-word exec-env-no-mapping exec-env-bad-name exec-env-nul-in-a-value exec-nul-in-cwd""".split()
row("05-listing-seeds", "high", "fold", [(T+"test_listing.py:33", first())])
row("05-garbage", "medium", "thin", [(T+"test_params.py:510", without(*LABELS))])
# _BAD_IDS: 3 is 7 (not text), 1 empty, 5 a NUL, 6 a surrogate, 7 overlong; both positions keep those five.
row("05-claims", "medium", "thin", [(T+"test_authority.py:540", lambda p: not re.fullmatch(r"(act-)?sub-\d+", p) or p.rsplit("-",1)[1] in ("1","3","5","6","7"))])
row("05-import-shapes", "high", "fold", [(T+"test_native.py:687", first())])
row("05-segments", "high", "merge", at(T+"test_session_folders.py", 136), "one assertion joins the test at 169")
row("05-turn-ids", "high", "thin", [(T+"test_session_ids.py:134", only("plain","slash","nul","256 ascii"))])
row("05-mount-inverse", "high", "merge", at(T+"test_paths.py", 743,747))
row("05-members", "medium", "thin", [(T+"test_authority.py:742", only("None","bad_members1","alice0","bad_members4","bad_members5","42","bad_members7","bad_members8","bad_members9","bad_members13","bad_members14","bad_members17","bad_members18","bad_members27"))])
row("05-wasiverse-reader", "high", "fold", [(T+"test_package.py:342", first())])
row("05-folder-spelling", "high", "merge", [*at(T+"test_session_folders.py", 76,84,89,97), (T+"test_session_folders.py:109", only("owner_id2"))], "any id absent from the table of 169 is added to it")
row("05-cli-refused", "high", "thin", [(T+"test_cli.py:354", match("^command0|sqlite-not-a-database"))])
row("05-lawful-id", "high", "merge", at(T+"test_session_ids.py", 56))
row("05-pure-builder", "medium", "remove", [(k, match("^rust$")) for k in sorted(SQ) if "BuilderContract::" in k and any(params(i)=="pure" for i in SQ[k])])
row("05-cannot-start", "medium", "thin", [(T+"test_grammar.py:601", only("EAGAIN","interpreter","hello","thread")), (T+"test_grammar.py:612", only("EAGAIN","interpreter","hello","thread"))])
row("05-path-repeats", "high", "thin", [*at(T+"test_paths.py", 479,1296), (T+"test_paths.py:970", first()), (T+"test_paths.py:1032", only("/src","/.vfs/trash"))])
row("05-scalar-kinds", "high", "fold", [(T+"test_params.py:114", first())])
row("05-native-four", "medium", "merge", at(T+"test_native.py", 546,946,951,280))
row("05-absent-names", "medium", "remove", at(T+"test_params.py",125)+at(T+"test_steps.py",129)+at(T+"test_paths.py",1049)+at(T+"test_package.py",94))
row("05-tmp-refusal", "medium", "thin", [(T+"test_session_folders.py:230", match("not_found$|^/tmp-vfs.perm"))])
row("05-ops-gone", "high", "remove", at(T+"test_ops.py", 83,240,270))
row("05-docs-copies", "medium", "remove", at(T+"test_sync.py", 988,1025,1143))
row("05-guard-children", "medium", "fold", at(T+"test_suite_guards.py", 362,368,379), "one child pytest serves the four")
row("05-refused-batch", "medium", "thin", [(T+"test_manual_search.py:412", match("^Input|Status.*400"))])
row("05-hops", "low", "thin", [(T+"test_offload.py:1153", without("sizes0-0","sizes5-1"))])
row("05-import-mcp", "high", "merge", at(T+"test_package.py", 147,152))
row("05-table-signatures", "medium", "merge", at(T+"test_params.py", 55,227), "defaults not in test_steps.py:167 move there")
row("05-reserved-kind", "medium", "merge", at(T+"test_authority.py", 548,588))
row("05-manifest", "medium", "merge", at(T+"test_skills.py",343)+at(T+"test_credentials.py",114))
row("05-before-returning", "medium", "merge", at(T+"test_call_log_losses.py", 872))
row("05-no-hang", "high", "merge", at(T+"test_suite_guards.py", 349), "the assertion joins a quiet child run")

# --- 06 mcp ------------------------------------------------------------------
S = M+"test_schemas.py"
row("06-schema-copies", "high", "thin", [(S+":207", only("chmod-2025-06-18"))])
row("06-hints", "high", "thin", [(S+":182", match("2025-06-18$"))])
row("06-no-schema", "high", "thin", [(S+":219", only("chmod-2024-11-05","cli-2024-11-05"))])
def _decodes(p):
    return p.startswith("call-") or "-200-application/json-" in p or bool(re.search(r"-404-application/json-unknown$|-200-text/event-stream-unknown$", p))
row("06-undecodable", "medium", "thin", [(N+"test_encoded_replies.py:190", _decodes)])
row("06-versions-text", "high", "thin", [(M+"test_reply.py:1059", match("^(33|1000)-.*2024-11-05$"))])
row("06-cli-payloads", "high", "thin", [(M+"test_line_tool.py:166", first(2))])
row("06-no-annotations", "high", "thin", [(S+":176", first())])
row("06-input-copy", "high", "thin", [(S+":131", first())])
row("06-serve-stated", "high", "remove", at(M+"test_serve.py", 551,438))
row("06-serve-cannot", "medium", "remove", at(M+"test_serve.py", 472))
row("06-budget-types", "medium", "thin", [(M+"test_budgets.py:42", match("text$|^True-"))])
row("06-two-files", "medium", "thin", [(M+"test_reply.py:1029", match("^(7|1000)-in-path-order-(payload_bytes|text)$"))])
row("06-images", "medium", "thin", [(f"{M}test_wire.py:{n}", match("2024-11-05|2025-06-18")) for n in (447,470,501,516)]+[(M+"test_wire.py:489", only("2025-06-18"))])
row("06-version-lines", "high", "thin", [(f"{M}test_reply.py:{n}", match("2024-11-05|2025-06-18")) for n in (1070,1082,1102)])
row("06-older-revision", "high", "merge", [(M+"test_reply.py:561", match("2024-11-05$")), M+"test_reply.py:570"], "two assertions on one reply")
row("06-resources", "medium", "thin", [(f"{M}test_serve.py:{n}", first()) for n in (1135,1180,1457)]+at(M+"test_serve.py", 1935))
row("06-compressed", "medium", "thin", [(N+"test_encoded_replies.py:112", match("gzip$(?<!deflate, gzip)|^200-application/json-"))])
row("06-every-reply", "high", "merge", at(M+"test_reply.py", 636), "one loop over both lists of answers")
row("06-leeway", "high", "thin", [(M+"test_auth.py:625", only("30-30.0"))])
row("06-lacks-keyword", "high", "thin", [(M+"test_serve.py::test_serve_rejects_invalid_stdio_options", without("token-verifier-set","allow-anonymous-true","actor-for-client-set")), (M+"test_serve.py::test_serve_rejects_invalid_http_options", without("authority-set"))])
row("06-non-wire", "medium", "remove", at(S, 765,778), "the lines they reach go too")
row("06-tightened", "high", "thin", [(M+"test_line_tool.py:226", only("None-7500","1-1"))])
row("06-uncompressed", "high", "thin", [(N+"test_encoded_replies.py:87", first())])
row("06-config-errors", "medium", "thin", [(M+"test_command.py:568", without("leeway-over-max","too-many-keys")), (M+"test_command.py:475", without("http-flag-on-stdio"))])
row("06-kind-tables", "high", "remove", at(S, 749,753))
row("06-exits-one", "high", "merge", at(M+"test_reply.py", 368))
row("06-limit-maximum", "high", "fold", [(M+"test_tools.py:149", first())])
row("06-main-module", "medium", "merge", at(M+"test_command.py", 734,760))
row("06-reply-repeats", "high", "remove", at(M+"test_reply.py", 528,745))
row("06-annotations-read", "medium", "remove", at(M+"test_reply.py", 608))
row("06-non-loopback", "high", "remove", at(M+"test_serve.py", 1552))
row("06-request-auth", "medium", "remove", at(M+"test_serve.py", 1585))
row("06-admits-cli", "medium", "remove", at(M+"test_serve.py", 1548), "an HTTP test replaces it")
row("06-frozenset", "medium", "remove", at(M+"test_serve.py", 1673))
row("06-subset", "high", "merge", at(M+"test_serve.py", 1256))
row("06-failed-write", "high", "remove", at(N+"test_reply.py", 497))
row("06-manual", "high", "merge", at(N+"test_manual.py", 218), "both tests' assertions stay")
row("06-server-down", "medium", "merge", at(N+"test_directory.py", 573), "both depths stay")
row("06-empty-page", "high", "merge", at(N+"test_walk.py", 441), "the empty second page joins the loop")
row("06-hundred", "low", "remove", at(N+"test_add_mcp.py", 281))
row("06-unsent", "medium", "remove", at(N+"test_owner.py", 242))
row("06-nonzero", "medium", "thin", [(M+"test_wire.py:135", without("grep nomatch /notes/a.md-1"))])
row("06-inverse", "unsure", "remove", sorted(k for k in SQ if k.startswith((M+"test_inverse.py::", M+"test_inverse_hostile.py::"))), "with src/vfs/mcp/testing.py")

# --- 07 shell and programs ---------------------------------------------------
LANGUAGE = json.loads((HERE/"lists"/"language-cases.json").read_text()) if (HERE/"lists"/"language-cases.json").exists() else {}
row("07-language", "medium", "thin", [(H+"test_host.py::test_a_language_case_runs_on_the_vfs_host_as_on_the_reference_host", lambda p: p in LANGUAGE.get("keep", [p]))])
GREPS = ("matching-lines-from-a-file","missing-file-is-status-two","reads-stdin-from-pipe","dash-operand-is-standard-input","count-with-multiple-files")
row("07-grep-cases", "medium", "thin", [(H+"test_programs.py::test_a_grep_or_find_case_runs_on_the_vfs_host_as_bash_recorded_it", lambda p: not p.startswith("programs/grep/") or "recursive" in p or p.rsplit("/",1)[1] in GREPS)])
row("07-occupied", "high", "thin", [(k, match("sqlite$")) for k in sorted(SQ) if k.startswith(H+"test_occupied_targets.py::")])
row("07-errno", "high", "fold", [(P+"test_caller_files.py::test_each_kind_answers_its_errno", first())])
row("07-javascript", "high", "fold", [(P+"test_javascript_runs.py::"+n, first()) for n in ("test_one_stored_file_imports_another","test_how_a_run_ends","test_a_write_takes_no_flag","test_a_package_is_never_found","test_a_program_reads_its_input_whole")])
row("07-utils", "high", "fold", [(P+"test_word_runs.py::test_each_word_of_utils_runs_over_a_relative_name", first())])
row("07-redirection", "high", "merge", [H+"test_host.py::test_a_command_never_runs_before_its_refused_redirection"], "the line becomes a sixth parameter")
row("07-loop-budget", "high", "merge", at(H+"test_host.py", 653), "two checks move")
row("07-trav", "high", "thin", [(H+"test_programs.py::test_a_verb_with_no_unix_name_is_one_call_of_its_verb_as_the_caller", lambda p: not p.startswith("trav outbound"))])
row("07-cut-grep", "medium", "merge", at(H+"test_search_bounds.py", 99), "a `-rl` line and the whole message join test_programs.py:823")
row("07-pandas", "high", "remove", at(P+"test_limit_runs.py", 159))
row("07-adds-up", "high", "remove", [H+"test_page_counts.py::test_the_counts_add_up"])

# --- 08 smaller areas --------------------------------------------------------
X = "tests/pattern_matching/test_matcher_parity.py"
row("08-paging-seeds", "high", "fold", [(R+"test_paging.py:67", first())])
row("08-oracle-budget", "high", "remove", at(X, 145,157,166,176,186,203,232,244,250,267,299))
row("08-bytes-repr", "high", "fold", [(R+"test_render.py:1063", only("None-accept_body","projection1-accept_body"))])
row("08-kinds-words", "high", "fold", [(R+"test_facts.py:57", first())])
row("08-hint-bound", "high", "fold", [(R+"test_execution.py:573", first())])
row("08-bytes-bodies", "medium", "fold", [(X+":108", first())])
row("08-bad-after", "high", "thin", [(K+"test_turns.py:332", match("file$"))])
row("08-other-rows", "high", "fold", [(R+"test_render.py:1133", first())])
row("08-behind-memory", "medium", "thin", [(f"{K}test_behind.py:{n}", match("file$")) for n in (594,614,626,636,647,660,678,688,1074,1084)])
row("08-ladder", "high", "fold", [(T+"lint/test_code_shape.py:605", first())])
row("08-results-laws", "high", "merge", at(R+"test_results.py", 78,159,164,196,259,305,312,430)+at(R+"test_result_laws.py", 328))
row("08-harness-own", "high", "remove", at(T+"ranking/test_harness.py", 126,339,343))
row("08-merge-floors", "medium", "remove", at(T+"ranking/test_harness.py", 317))
row("08-bm25-gate", "medium", "merge", at(T+"ranking/test_harness.py", 141), "the metrics are rewritten in Python")
row("08-top10-statistics", "medium", "merge", at(T+"ranking/test_harness.py", 188,202))
row("08-hash-pin", "high", "merge", at(T+"ranking/test_embedders.py", 15))
row("08-empty-renders", "high", "merge", at(R+"test_render.py", 567,888,979))
row("08-answer-table", "medium", "merge", at(R+"test_rows.py", 96,289))
row("08-verb-for", "medium", "remove", at(R+"test_render.py", 925), "with the branches it reaches")
row("08-old-paths", "medium", "remove", at(R+"test_results.py", 666))
row("08-gram-repeats", "high", "merge", at(T+"models/test_code_grams.py", 328,333,506), "one `assert_no_false_negative` line moves")
row("08-vector-repeats", "high", "merge", at(T+"models/test_vector_native.py", 23,44,49), "the dialect set moves")
row("08-format-45", "high", "merge", at(T+"models/test_rows.py", 276,948))
row("08-call-table", "medium", "merge", at(T+"models/test_kernel_rows.py", 400), "the partial-index clause moves")
row("08-model-repeats", "high", "merge", at(T+"models/test_models.py", 371,743))
row("08-hash-seed", "high", "remove", at(T+"models/test_lexical.py", 132))
row("08-dropped-fields", "medium", "remove", at(T+"models/test_signals_kernel.py",92)+at(T+"models/test_models.py",132)+at(T+"models/test_vector.py",137))
row("08-two-constants", "high", "remove", at(K+"test_store.py", 145))
row("08-last-format", "medium", "merge", at(K+"test_store.py", 1589), "the earlier number is a second value of :316")
row("08-one-name", "high", "remove", at(T+"embedding/test_spec.py", 58))
row("08-context-shapes", "high", "remove", at(T+"lint/test_context_shape.py", 363,393))
row("08-context-words", "medium", "remove", at(T+"lint/test_context_shape.py", 97,406,412))
row("08-retired-names", "medium", "remove", at(T+"lint/test_code_shape.py", 403,413,426,817))
row("08-standards-words", "medium", "remove", at(T+"lint/test_code_shape.py", 487,540))
row("08-skills", "medium", "merge", at(T+"lint/test_code_shape.py", 551), "the skill's output folder moves")
row("08-old-docs", "high", "remove", at(T+"scripts/test_docs_site.py", 118))
row("08-uncached", "unsure", "remove", [T+"ranking/test_harness.py:154", T+"ranking/test_harness.py:159", (T+"ranking/test_harness.py:246", match("^hash")), T+"ranking/test_embedders.py:27", T+"embedding/test_adapters.py:131"])

# --- rows whose keep depends on the parameter names --------------------------
def _hosts():
    keep_first = []
    for n in ("test_the_scope_knows_its_cancellation_and_what_follows_it_runs","test_the_caller_is_raised_the_cancellation_it_was_cancelled_with","test_a_cancellation_from_outside_ends","test_a_time_limit_around_a_scope_raises"):
        for k in SQ:
            if k.startswith(CANCEL) and f"::{n}" in k:
                keep_first.append((k, match("in a file$")))
    return keep_first
ROWS["03-cancel-hosts"]["spots"] = _hosts()
FORMS = {}
for i in SQ[named(B+"test_dispatch.py:1394")]:
    verb = params(i).split("-", 1)[0]
    FORMS.setdefault(verb, params(i).rsplit("-", 1)[0])
ROWS["04-keys-faces"]["spots"] = [(B+"test_dispatch.py:1394", lambda p: p.endswith("-AsyncVirtualFileSystem") or p.rsplit("-", 1)[0] in FORMS.values())]

PSY_KEEP = """test_the_write_of_tools_marks_each_entry_and_no_directory test_writers_of_the_same_tools_at_once_leave_one_row_each
test_chmod_of_ten_thousand_files_is_one_lock_and_one_update test_the_widest_lawful_name_is_stored_and_read_back
test_the_authority_page_query_finds_stored_unlawful_names test_removing_a_membership test_a_posture_held_mid_relabel_is_in_force_before_its_labels_catch_up
test_every_row_carries_the_everyone_level_at_its_path test_first_writes_at_once_leave_one_home_and_one_posture test_rungs_at_reads_each_slice_of_keys_once
test_ten_thousand_entries_beneath_an_unmade_home_make_one_home test_ls_lists_only_what_the_caller_may_see test_tree_never_admits_a_sibling_that_sorts_inside_a_grant
test_tree_cuts_a_posture_hole_and_keeps_its_siblings test_tree_shows_an_owned_row_only_where_every_member_sees
test_a_hidden_only_term_never_reaches_the_statistics_export test_hidden_dirty_rows_never_change_what_search_and_grep_show""".split()
def _psycopg():
    spots = []
    for module in ("tool_entries", "mode", "derived", "grants"):
        for lo, _, name in spans(f"tests/support/{module}_contract.py"):
            test = name.rsplit("::", 1)[-1]
            rights_history = module == "grants" and 2710 <= lo <= 3145
            if test.startswith("test_") and test not in PSY_KEEP and not rights_history:
                spots.append(f"{CONF}::TestPostgresPsycopgConformance::{test}")
    return spots
row("03q-psycopg", "medium", "thin", _psycopg(), "", "psycopg")

BOOKS = {"sqlite": SQ, "postgres": PG, "psycopg": PSY}
RANK = {"high": 0, "medium": 1, "low": 2, "unsure": 2}
def ids_of(r, book):
    holds = {"sqlite": ("sqlite",), "postgres": ("postgres",), "psycopg": ("psycopg",), "both": ("postgres","psycopg"), "all": ("sqlite","postgres","psycopg")}[r["book"]]
    return gone(BOOKS[book], r["spots"]) if book in holds else []

if __name__ == "__main__":
    for key, r in ROWS.items():
        counts = {b: len(ids_of(r, b)) for b in BOOKS}
        print(key, r["conf"], r["kind"], *(f"{b}={c}" for b, c in counts.items() if c), "" if any(counts.values()) else "NOTHING")
    for book in BOOKS:
        for name, rank in (("A", 0), ("B", 1), ("C", 2)):
            ids = sorted({i for r in ROWS.values() if RANK[r["conf"]] <= rank for i in ids_of(r, book)})
            (HERE/"lists"/f"{name}-{book}.txt").write_text("\n".join(ids)+"\n")
            print(name, book, len(ids))
