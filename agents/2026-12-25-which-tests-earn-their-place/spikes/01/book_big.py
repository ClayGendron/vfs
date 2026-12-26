"""Faults for the largest thinned and merged rows that no other book tries, one plausible fault a line of the rule cut."""
DB = "src/vfs/storage/backends/database/"
D = "tests/storage/database/"


def m(path, old, new, *scope, **more):
    return dict(edits=[(path, old, new)], scope=list(scope), **more)


REPLY, RENDER, VERS, PAIRS = "src/vfs/mcp/reply.py", "src/vfs/results/render.py", "src/vfs/results/versions.py", "src/vfs/pairs.py"
PAGES = ["tests/mcp/test_reply.py", "tests/results"]
ADMIT = "    refusal = await admits_refusal(group.dest_mount, \"write\", who, write)\n    if refusal is None:"
def by_chunk(n):
    return (f"    for start in range(0, len(blanks), {n}):\n"
            "        refusal = await admits_refusal(group.dest_mount, \"write\", who, _page_write(blanks[start : start + %d], {}, replace=replace))\n" % n
            + "    if refusal is None:")
RIGHTS = ["tests/storage", "-k", "rights or grant or listing or road or cursor or label"]
MUTANTS = {
    # 06-versions-text and 06-two-files: the keys a cut page of versions prints
    "VT-whole-keys": m(RENDER, "more_lines(self._file_keys.kept(cut.kept_indices))", "more_lines(self._file_keys.whole)", *PAGES),
    "VT-text-only": m(REPLY, "file_keys=_file_keys(answer) if isinstance(answer, Versions) else None,", "file_keys=_file_keys(answer) if isinstance(answer, Versions) and structured else None,", *PAGES),
    "VT-reserve": m(RENDER, "widest = self._file_keys.widest", 'widest = ""', *PAGES),
    "2F-path-order": m(VERS, "        for index, row in enumerate(self.rows):\n            if row.path in cut:", "        for index, row in enumerate(sorted(self.rows, key=lambda row: str(row.path))):\n            if row.path in cut:", *PAGES),
    "2F-later-run": m(VERS, "                cut.add(row.path)\n        keys", "                pass\n        keys", *PAGES),
    "2F-last-file": m(VERS, "            if row.path in cut:\n                continue", "            if cut:\n                continue", *PAGES),
    "2F-structured-keys": m(REPLY, "if post_ledger.admit(kv_cost(\"next_versions\", clean_next)):", "if len(clean_next) < 2 and post_ledger.admit(kv_cost(\"next_versions\", clean_next)):", *PAGES),
    # 04-copy-proof: the judgement asked again for every so many pairs
    "CP-chunk-100": m(PAIRS, ADMIT, by_chunk(100), "tests/base/test_policies.py"),
    "CP-chunk-2000": m(PAIRS, ADMIT, by_chunk(2000), "tests/base/test_policies.py"),
    # 02-selection-reads: a read of the refresh that loses its limit still seeks the index
    "SL-slice-unlimited": m(DB + "indexing.py", ".limit(wanted).subquery(\"candidates\")", ".subquery(\"candidates\")", D + "test_refresh.py", D + "test_indexing.py"),
    "SL-render-unlimited": m(DB + "render.py", "        .limit(limit)\n", "", D + "test_refresh.py", D + "test_render.py"),
    # 01-grants-self: SQLite reading the grants instead of being sent the pieces
    "GS-sqlite-reads": m(DB + "rights.py", "if subject is None or self._profile.range_source != \"unnest\" or rights.whole:", "if subject is None or self._profile.range_source is None or rights.whole:", D + "test_grants_read.py", D + "test_rights.py"),
    # 01-grants-oracle-sqlite: the two faults the reading names, and one arm of each kind
    "GO-owned-unscoped": m(DB + "ranges.py", "[entry.c.owner_id == owner, *below])", "[entry.c.owner_id == owner, below[0]])", *RIGHTS, drop="BG"),
    "GO-granted-unscoped": m(DB + "ranges.py", "ranges.arms, profile, below)", "ranges.arms, profile, below[:1])", *RIGHTS, drop="BG"),
    "GO-holed-unscoped": m(DB + "ranges.py", "ranges.holed_arms, profile, holed)", "ranges.holed_arms, profile, holed[:1])", *RIGHTS, drop="BG"),
    "GO-everyone-unscoped": m(DB + "ranges.py", "entry.c.everyone_level >= need, unholed, *within)", "entry.c.everyone_level >= need, unholed)", *RIGHTS, drop="BG"),
    "GO-owned-in-hole": m(DB + "ranges.py", "[entry.c.owner_id == owner, *below])", "[entry.c.owner_id == owner, *within])", *RIGHTS, drop="BG"),
    "GO-page-again": m(DB + "listings.py", "stmt.where(entry.c.name > last)", "stmt.where(entry.c.name >= last)", *RIGHTS, drop="BG"),
    "GO-road-shown-whole": m(DB + "listings.py", "observe_for(view, m, fetched, mint) if view.shows(m) else road_observation(m[\"path\"])\n            for m in mappings\n            if view.shows(m)", "observe_for(view, m, fetched, mint)\n            for m in mappings\n            if view.shows(m)", *RIGHTS, drop="BG"),
}
