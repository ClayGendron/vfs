"""The rows the readings would keep at a lower price: recorded seconds today, setup, call and teardown of every id a spot names.

``python cheaper.py <run>``. The last field says whether a trial patch of the cheaper-tests study covers it.
"""
import sys
import durations, rows
from rows import B, D, H, K, M, N, P, R, T, at, gone
CONF = rows.CONF
def c(name, legs=("TestSqliteConformance",)): return [f"{CONF}::{leg}::{name}" for leg in legs]
P1, P6 = "patch 1", "patch 6"
CHEAPER = [
    ("A step fed a list is one call", [H+"test_programs.py::test_a_step_with_a_list_is_one_call_of_its_verb"], "one batched write of the 2,000 files", P1, "07"),
    ("Served `grep` and `find` lines", [H+"test_programs.py::"+n for n in ("test_a_served_grep_prints_what_the_library_prints_at_one_grep_call","test_a_served_find_prints_what_the_library_prints_at_one_glob_call","test_a_served_grep_with_context_count_invert_or_line_prints_what_the_library_prints")], "one world for both runs of a line; the seeds in one batch are in patch 1", P1+", the seeds", "07"),
    ("`history_fs`, the three paging tests that stay", [M+"test_reply.py::test_a_versions_batch_of_three_files_pages_every_version_once_wherever_the_cut_falls"], "one history a module; the figure is the third test alone, the thinned rows hold the rest", P1+", in batches", "06"),
    ("300 patterns over 3,000 files", at(D+"test_fresh.py", 800), "300 files, or the matcher and the signature with no store", "no; the study kept it whole", "01"),
    ("Ten thousand tools", at(B+"test_tools.py", 1009), "2,000 tools, limits cut in proportion", "no", "04"),
    ("The start check of every tool", at(M+"test_serve.py", 3034), "200 tools", "no", "06"),
    ("A count before a scan", at(H+"test_search_bounds.py", 505), "one batched write", "no", "07"),
    ("Statements grow by chunk", at(H+"test_engines.py", 131), "one world an engine for the five lines", "no", "07"),
    ("No statement grows with the dirty set", at(D+"test_refresh.py", 505), "1,000 files and the parameter budget cut by the same factor", "no; the study kept it whole", "02"),
    ("Two writers cross the threshold; a second crossing", [D+"test_statistics.py::TestPlannerStatistics::"+n for n in ("test_two_writers_crossing_together_analyze_once","test_another_pooled_connection_is_replaced_after_a_second_crossing")], "tens of files, then ten times as many", "no", "02"),
    ("Ten thousand seeds of a walk", [D+"test_traverse.py::TestStatements::test_ten_thousand_seeds_issue_the_declared_statement_count"], "both budgets asked of one store", "no", "02"),
    ("Waits behind a held writer", [K+"test_store.py::test_a_mount_read_returns_while_the_store_writer_is_held", T+"test_call_log_losses.py::test_a_writer_that_never_landed_a_flush_is_not_seen"], "the shipped bound of one second", P6, "05 and 08"),
    ("A key for every row", at(D+"test_writes.py", 2239), "2,500 files", "no", "02"),
    ("The scope channel, grep and search", c("test_scope_channel_greps_as_composition")+c("test_scope_channel_searches_as_composition"), "67 of the 163 cases; glob keeps them all", "no", "03"),
    ("Ten thousand patterns", c("test_a_page_of_ten_thousand_patterns_builds_each_chunk_once_a_fetch"), "the key written down, not learnt from a first page", "no", "03"),
    ("Both prefilters answer alike", [B+"test_glob_namespace.py::test_both_prefilters_answer_alike"], "smaller worlds", "no", "04"),
    ("A rewind of 10,000 files", at(B+"test_session_rewind_files.py", 1364), "2,000 files", "no", "04"),
    ("A hang fails alone; a swallowed deadline", at(T+"test_suite_guards.py", 298, 316), "a deadline of one second", "no", "05"),
    ("Ranking quality", at(T+"ranking/test_harness.py", 147, 209, 276, 296, 322), "one loaded corpus and one keyword run a module", "no", "08"),
    ("Ten thousand ranged paths", at(D+"test_ranged_reads.py", 449), "1,000 binary files in place of 10,000", "no", "01"),
    ("Fresh rows in bounded executions", at(D+"test_fresh.py", 416), "1,000 and 2,000 files with the row constant at 100", "no", "01"),
    ("A caller of many grants", at(D+"test_grep.py", 1894), "the grants stored in one transaction", "no", "01"),
    ("Ten thousand files copied across mounts", [B+"test_copy_across_mounts_at_scale.py::test_ten_thousand_files_copy_across_mounts_bounded_and_offloaded"], "a lower page size and fewer files", "no", "04"),
    ("The proof of a copy across mounts", at(B+"test_policies.py", 568), "one guarded run at 10,000 beside the one at 10, in place of four runs", "no", "04"),
    ("A wide scoped glob", at(B+"test_glob_namespace.py", 662), "1,000 roots", "no", "04"),
    ("An edit past the body bound", at(P+"test_door.py", 603), "4,096 replacements of 1,024 characters", "no", "07"),
    ("A hidden tool among the words", at(T+"test_bin_words.py", 228), "two kernels in all", "no", "05"),
    ("The destination probe", at(D+"test_authorized.py", 587), "1,000 and 2,000 rows", "no", "01"),
    ("A paged and a cut listing", [k for k in rows.SQ if k.startswith(D+"test_listing_bounds.py::")], "one world a module", "no", "01"),
    ("The facade's shared guard", at(T+"test_sync.py", 418,471,486,866,903), "one closed facade a module", "no", "05"),
    ("The facade on a batch of 10,000", at(T+"test_sync.py", 828), "500 entries", "no", "05"),
    ("Relative paths in a batch", at(B+"test_tools.py", 5066), "1,000 entries", "no", "04"),
    ("Pages over two mounts", at(B+"test_listing_cursor.py", 247,259), "30 files and pages of 10", "no", "04"),
    ("Appends keep their tails", at(D+"test_versions.py", 319), "25 appends a file", "no", "02"),
    ("Every answer survives storage", at(D+"test_replays.py", 695,1032), "the lawful answers built once a module", "no", "02"),
    ("A page of a session's changes", at(D+"test_session_changes.py", 916), "1,000 rows", "no", "02"),
    ("A long history over HTTP", at(M+"test_tools.py", 318), "a shorter history under a lower ceiling", "no", "06"),
    ("Two hundred files", at(H+"test_programs.py", 374,529), "one batched write", "no", "07"),
    ("Expiry in chunks", at(T+"test_call_log_lifetime.py", 828,1299), "the chunk constant patched", "no", "05"),
    ("A worker's death; a garbled answer", at(T+"test_grammar.py", 209,302), "the parser called for thirteen of the cases", "no", "05"),
]
def spent(d, spots):
    ids = gone(rows.SQ, spots)
    return len(ids), sum(durations.total(d[i]) for i in ids if i in d)
if __name__ == "__main__":
    d = durations.read(sys.argv[1])
    out = []
    for what, spots, how, covered, reading in CHEAPER:
        n, s = spent(d, spots)
        assert n, what
        name = rows.named(spots[0])
        out.append((s, n, what, name + (f" and {len(spots)-1} more" if len(spots) > 1 else ""), how, covered, reading))
    for o in sorted(out, reverse=True): print("\t".join(map(str, (round(o[0], 1), *o[1:]))))
    print("total", round(sum(o[0] for o in out), 1), sum(o[1] for o in out))
