"""The verdicts after the trials: every row with its status, the sets the statuses give, and the seconds each saves.

    python final.py            write lists/final-<status>-<book>.txt and rows.tsv, and print the totals
A status is verified, conditional or refuted. ``STAYS`` puts single ids of a row back.
"""
import collections, sys
import durations, rows

COND, REF, OPEN = "conditional", "refuted", "open"
# key -> (status, words). A row not named here is conditional on its own note, or verified where it has none.
SAID = {
    "02-traverse-seeds": (COND, "seeds 13, 28 and 39 stay beside the fifteen: three faults of the walk were caught by no seed of the fifteen"),
    "05-members": (COND, "the two cases of a member with a space at an end stay: no case kept caught the check without its strip"),
    "06-hints": (COND, "the `search` case stays on every revision, or one test loops over the revisions"),
    "06-main-module": (COND, "only :734 goes; :760 is the one cover of `src/vfs/mcp/__main__.py`"),
    "06-server-down": (COND, "both depths go into the test that stays; `mcp_servers/directory.py:753` loses its cover otherwise"),
    "01-retries-spent": (COND, "only :1176 goes; :1194 alone fails when first touch lets a spent retry escape, the fault it came with"),
    "01-redrive-mode": (REF, "the test cited reaches another branch; `writes.py:1112` loses its cover and the fault it came with goes unseen"),
    "03-old-names": (REF, "the first is the only killer of ledger row N3"),
    "06-non-wire": (REF, "four checks in `mcp/schemas.py` lose their cover unless they go too, a change of `src/`"),
    "06-admits-cli": (REF, "`mcp/serve.py:731` loses its cover until an HTTP test exists"),
    "02-anonymous-24": (OPEN, "the seconds are one shared fixture's, so nothing is saved, and the nine cases are not named"),
    "04-copy-proof": (REF, "a judgement asked again for every 2,000 pairs is seen by this test alone; one guarded run at 10,000 beside the one at 10 keeps that for about half the time"),
    "01-grants-oracle-sqlite": ("verified", "of seven faults of the scope, the owner and the page, five were caught by other SQLite tests and two by no test at all; the Postgres ids stay"),
    "06-inverse": (OPEN, "waits on whether `mcp/testing.py` stays"),
    "08-uncached": (OPEN, "they skip where the corpora are absent and cost nothing"),
}
# The faults put into a copy of the source for a row, by the keys of mutants.jsonl; a row not named was tried by coverage alone.
TRIED = {
    "03-memory": "MEM-no-turns MEM-no-rearm MEM-lock-kept MEM-close-no-wait MEM-close-open-gate P10",
    "03-plan-store": "V1 V3 D12-terms D12-index D12-pending-key D12-render-key D16-one-index",
    "06-versions-text": "VT-whole-keys VT-text-only VT-reserve", "06-two-files": "2F-path-order 2F-later-run 2F-last-file 2F-structured-keys",
    "07-language": "HO-append HO-create-new HO-stat-size HO-can-read HO-list-page HO-remove HO-touch",
    "07-grep-cases": "HO-stat-size HO-list-page HO-served-word HO-served-case HO-served-after",
    "07-occupied": "HO-replace HO-terminal HO-append HO-create-new HO-remove HO-touch",
    "01-grants-oracle-sqlite": "GO-owned-unscoped GO-granted-unscoped GO-holed-unscoped GO-everyone-unscoped GO-owned-in-hole GO-page-again GO-road-shown-whole",
    "02-traverse-seeds": "TR-root-cut TR-lowpoint TR-back-edge TR-strip-once TR-no-induced TR-owner-order TR-meet-order TR-minimal-last TR-one-bridge-end TR-stop-early TR-claim-tie TR-union-root",
    "04-copy-proof": "CP-chunk-100 CP-chunk-2000", "02-selection-reads": "SL-slice-unlimited SL-render-unlimited D12-index", "01-grants-self": "GS-sqlite-reads",
    "08-paging-seeds": "PG-frontier PG-after", "06-schema-copies": "SC-copy SC-one-op", "06-hints": "SC-hint-rev SC-hint-op", "06-no-schema": "SC-old-schema", "06-no-annotations": "SC-old-notes",
    "06-undecodable": "UD-call-in-doubt UD-stream UD-expiry UD-breaks",
    "05-garbage": "GA-only-with GA-requires GA-not-with GA-words GA-env-name GA-env-value GA-str-map GA-str-map-shape GA-vids-shape GA-vids-key GA-vids-value GA-dict GA-vid GA-bytes",
    "05-claims": "CL-sub-reserved", "05-members": "CL-member-strip CL-member-self", "05-turn-ids": "TU-normal", "01-pool-spellings": "T52 T53 PO-spelling", "01-autocommit": "T55 T56 T57",
    "02-unrendered": "D21", "02-transfer-sqlite": "H17", "01-destination-1000": "E2", "01p-stamp-seed": "E13", "03-cancelled-read": "T4 T7 T9 T24", "03-cancel-hosts": "T15 T58",
    "03-old-names": "N3", "01-bump-guard": "FX-bump-guard FX-bump-live", "01-redrive-mode": "FX-redrive-classify", "01-retries-spent": "FX-first-touch FX-read-exhausted",
    "01-split-batch": "FX-embed-split FX-embed-canary", "08-top10-statistics": "FX-tail-or", "02-walk-deadline": "FX-walk-wall FX-walk-no-wall", "01-seams-fire": "FX-seam-silent",
    "04-merge-results": "FX-merge-same-error FX-merge-no-dedup",
    "01p-loosened": "PG-no-label-proof", "01p-member": "PG-removal-unstamped", "01p-fresh": "PG-signature-bit", "01p-ranged": "PG-slice-char", "01p-refused-roles": "PG-privilege", "01p-schema-made": "PG-privilege",
    "01p-synchronous": "PG-durability-off", "01p-isolation": "PG-write-repeatable", "03q-psycopg": "PSY-sqlstate PSY-bulk-last PSY-membership-count PSY-mark-count",
}
STAYS = {
    "02-traverse-seeds": lambda i: i.endswith(("[13]", "[28]", "[39]")),
    "05-members": lambda i: "bad_members23]" in i or "bad_members24]" in i,
    "06-hints": lambda i: "[search-" in i,
    "06-main-module": lambda i: "imports_the_serve_command" in i,
    "01-retries-spent": lambda i: "first_touch" in i,
}
SOURCE = {"01": "01 database a to reads", "02": "02 database after reads", "03": "03 conformance", "04": "04 base", "05": "05 top level", "06": "06 mcp", "07": "07 shell and programs", "08": "08 smaller areas"}


def status(key):
    r = rows.ROWS[key]
    if key in SAID:
        return SAID[key]
    if r["book"] != "sqlite" and key not in TRIED and not any(rows.ids_of(r, "sqlite")):
        return OPEN, "no fault was put in on a server"
    if r["kind"] == "fold":
        return COND, "one test loops over every case" + (f"; {r['note']}" if r["note"] and "loop" not in r["note"] else "")
    if r["note"] and not r["note"].startswith("stays on SQLite"):
        return COND, r["note"]
    return "verified", r["note"]


def ids(key, book):
    stays = STAYS.get(key, lambda i: False)
    return [i for i in rows.ids_of(rows.ROWS[key], book) if not stays(i)]


def seconds(key, book, d):
    parts = ("setup", "teardown") if rows.ROWS[key]["kind"] == "fold" else ("setup", "call", "teardown")
    return sum(d[i].get(p, 0) for i in ids(key, book) if i in d for p in parts)


RUNS = {"sqlite": "sq-base", "postgres": "pg-base", "psycopg": "psy-base"}
def recorded():
    return {b: durations.read(r) if (rows.HERE / r / "phases").exists() else {} for b, r in RUNS.items()}


if __name__ == "__main__":
    d = recorded()
    sets = collections.defaultdict(set)
    total = collections.Counter()
    table = []
    for key in rows.ROWS:
        st, words = status(key)
        line = [key, rows.ROWS[key]["kind"], rows.ROWS[key]["conf"], st, words]
        for book in RUNS:
            got = ids(key, book)
            s = seconds(key, book, d[book])
            line += [len(got), round(s, 2)]
            fresh = [i for i in got if i not in sets["verified", book] | sets[COND, book]] if st not in (REF, OPEN) else []
            sets[st, book] |= set(got)
            if st not in (REF, OPEN):
                total[st, book] += s
        table.append(line)
    for (st, book), got in sorted(sets.items()):
        (rows.HERE / "lists" / f"final-{st}-{book}.txt").write_text("\n".join(sorted(got)) + "\n")
        print(st, book, len(got), round(total[st, book], 1))
    for book in RUNS:
        both = sets["verified", book] | sets[COND, book]
        (rows.HERE / "lists" / f"final-both-{book}.txt").write_text("\n".join(sorted(both)) + "\n")
        # A fold's cases still run, so they are left out of the timing list.
        cut = {i for k in rows.ROWS if status(k)[0] not in (REF, OPEN) and rows.ROWS[k]["kind"] != "fold" for i in ids(k, book)}
        (rows.HERE / "lists" / f"final-cut-{book}.txt").write_text("\n".join(sorted(cut)) + "\n")
        print("both", book, len(both), "without the folds", len(cut))
    (rows.HERE / "rows.tsv").write_text("\n".join("\t".join(map(str, l)) for l in table) + "\n")
