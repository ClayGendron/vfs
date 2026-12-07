"""The lint's committed lists: the open-question ratchet, the ladder's exceptions and the size baseline.

``OPEN_QUESTION_ALLOWANCE`` is the ratchet for the documents written before the process: the
open-question lines each may hold. It was generated on the landing day by ``open_question_hits``
over the numbered specs and the memos dated before the process; an entry that admits more than the
file holds fails, so the table only ever shrinks. The ratchet's keys are paths under ``context/``.

``UPWARD_IMPORT_ALLOWANCE`` is the layer ladder's exceptions: each pair, importer then imported, admits
the imports of exactly that pair that point up the ladder, and a pair that matches none fails as stale.
``MODULE_LINE_BASELINE`` holds each module over the line ceiling at its exact count, keyed by its path
from the repository root: a module that grows fails, and one that shrinks lowers its entry with it.

``PATH_STATEMENT_SIDES`` lists, by module of the database backend and function, the statements outside the
descent module that test ``path``, or ``parent_id`` with ``name``, for equality or membership, each with the
side of the tombstone it reads: ``live``, ``deleted``, or ``both`` for the two that keep every row at a path.
"""

from __future__ import annotations

UPWARD_IMPORT_ALLOWANCE: frozenset[tuple[str, str]] = frozenset(
    {
        ("vfs.base", "vfs.session"),
        ("vfs.sync_session", "vfs.sync"),
        ("vfs.results.preview", "vfs.pattern_matching.grep"),
        ("vfs.results.render", "vfs.pattern_matching.grep"),
        ("vfs.models.signals", "vfs.storage.ranking"),
    }
)

MODULE_LINE_BASELINE: dict[str, int] = {
    "src/vfs/base.py": 3369,
    "src/vfs/storage/backends/database/backend.py": 1695,
    "src/vfs/storage/backends/database/rights.py": 1539,
    "src/vfs/storage/backends/database/reads.py": 1047,
    "src/vfs/storage/backends/database/writes.py": 1435,
}

PATH_STATEMENT_SIDES: dict[str, dict[str, tuple[str, ...]]] = {
    "authorized.py": {"_least_inside": ("live",)},
    "edges.py": {"_endpoint_rows": ("live", "live")},
    "labels.py": {"relabel_spans": ("both",)},
    "links.py": {"_resolve_candidates": ("live",)},
    "modes.py": {"_lock": ("live",)},
    "pathterms.py": {"_path_ids": ("both",)},
    "serialized.py": {"point_row": ("live",)},
    "writes.py": {
        "append_rows": ("live",),
        "_upsert_layer": ("live",),
        "_occupant_query": ("live",),
        "_update_materials": ("live",),
        "_values_update_stmt": ("live",),
        "_guarded_stmt": ("live",),
        "_bump_values_stmt": ("live",),
        "_bump_by_rowcount": ("live",),
    },
}

OPEN_QUESTION_ALLOWANCE: dict[str, int] = {
    "context/research/2026-04-18-posix-and-related-standards.md": 1,
    "context/research/2026-04-18-spec-driven-development.md": 1,
    "context/research/2026-04-19-filesystem-spec.md": 1,
    "context/research/2026-04-19-freebsd.md": 1,
    "context/research/2026-04-19-fsp-vfs-synthesis.md": 1,
    "context/research/2026-04-19-langchain.md": 1,
    "context/research/2026-04-19-langgraph.md": 1,
    "context/research/2026-04-19-language-server-protocol.md": 1,
    "context/research/2026-04-19-libfuse.md": 1,
    "context/research/2026-04-19-mcp-python-sdk.md": 1,
    "context/research/2026-04-19-mcp-specification.md": 1,
    "context/research/2026-04-19-plan9-and-plan9port.md": 1,
    "context/research/2026-04-19-scip.md": 1,
    "context/research/2026-04-19-unix-history.md": 1,
    "context/research/2026-04-20-graphify-and-lightrag.md": 1,
    "context/research/2026-04-23-letta.md": 1,
    "context/research/2026-04-23-openviking.md": 1,
    "context/research/2026-05-03-database-filesystem-history-and-philosophy.md": 1,
    "context/research/2026-06-13-openclaw-positioning-and-demo.md": 1,
    "context/research/2026-07-08-stable-id-namespace-proposal.md": 1,
    "context/research/2026-07-22-control-plane-data-plane-prior-art.md": 7,
    "context/research/2026-07-24-hermetic-runtime-and-wasm-cli.md": 2,
    "context/research/2026-07-25-multimodal-result-content-brief.md": 1,
    "context/research/2026-07-25-write-vs-topology-prior-art.md": 1,
    "context/research/2026-08-10-mcp-2026-07-28-stateless-revision.md": 1,
    "context/research/2026-08-10-okf-open-knowledge-format.md": 1,
    "context/research/2026-08-16-gram-planner-expansion-caps.md": 1,
    "context/research/2026-09-05-permissions-lens-authz-engines-and-databases.md": 2,
    "context/research/2026-09-30-authz-list-filtering-prior-art.md": 1,
    "context/research/2026-10-02-grants-at-100k-users-measured.md": 5,
    "context/research/2026-10-02-row-labelled-acls-and-the-list-problem-prior-art.md": 5,
    "context/specifications/archive/148-sessions-narrowing-and-pending/spec.md": 1,
    "context/specifications/archive/149-serve-auth-token-to-authority/spec.md": 1,
    "context/specifications/archive/152-binary-bodies-and-text-renderings/spec.md": 1,
    "context/specifications/archive/174-write-preconditions-and-the-guarded-append/spec.md": 1,
    "context/specifications/archive/175-integrity-verify-on-read-and-scrub/spec.md": 5,
    "context/specifications/archive/179-the-storage-seam-as-the-kernel/spec.md": 2,
    "context/specifications/archive/180-history-pack-on-reindex-and-the-bounded-sweep/spec.md": 8,
    "context/specifications/archive/004-postgres-native-meeting-subgraph/spec.md": 1,
    "context/specifications/archive/005-root-local-filesystem-host-paths/spec.md": 1,
    "context/specifications/archive/009-cloud-style-sharing-and-access-control/spec.md": 1,
    "context/specifications/archive/010-align-primitives-vfsentry-and-candidate/spec.md": 1,
    "context/specifications/archive/011-mssql-native-multi-hop-traversal/spec.md": 1,
    "context/specifications/archive/012-mssql-freetexttable-lexical-search/spec.md": 1,
    "context/specifications/archive/014-auto-chunk-and-auto-index-on-write/spec.md": 1,
    "context/specifications/archive/015-routers-call-public-api-not-impl/spec.md": 1,
    "context/specifications/archive/016-namespace-primitives-cleanup/spec.md": 1,
    "context/specifications/archive/017-topology-resource-and-mount-ctl/spec.md": 1,
    "context/specifications/archive/018-bind-aliases/spec.md": 1,
    "context/specifications/archive/019-union-mounts-and-shadow-resolution/spec.md": 1,
    "context/specifications/archive/020-remote-backends-as-mount-targets/spec.md": 1,
    "context/specifications/archive/021-cross-server-graph-edges/spec.md": 1,
    "context/specifications/archive/022-hybrid-search-across-mounts/spec.md": 1,
    "context/specifications/archive/023-per-session-namespaces/spec.md": 1,
    "context/specifications/archive/024-graph-workspace-sessions/spec.md": 1,
    "context/specifications/archive/027-embedded-code-execution/spec.md": 1,
    "context/specifications/archive/038-branded-rebase-and-path-length-policy/spec.md": 1,
    "context/specifications/archive/039-execute-permission-tier/spec.md": 1,
    "context/specifications/archive/040-terminal-gate-chokepoint/spec.md": 1,
    "context/specifications/archive/041-mount-spine-visibility/spec.md": 1,
    "context/specifications/archive/042-mount-table-lock/spec.md": 1,
    "context/specifications/archive/043-entry-authoring-intent/spec.md": 1,
    "context/specifications/archive/044-mount-rights-mask/spec.md": 1,
    "context/specifications/archive/045-verb-wire-contract/spec.md": 1,
    "context/specifications/archive/046-storage-composition-decision/spec.md": 1,
    "context/specifications/archive/048-mount-lock-reentrancy/spec.md": 1,
    "context/specifications/archive/050-spine-reads-diverge-by-input-shape/spec.md": 1,
    "context/specifications/archive/054-mcp-serve-locks-topology/spec.md": 1,
    "context/specifications/archive/055-posix-mounts-inmemory-default/spec.md": 1,
    "context/specifications/archive/056-storage-mounts/spec.md": 1,
    "context/specifications/archive/057-result-envelope/spec.md": 1,
    "context/specifications/archive/058-row-level-permission-grants/spec.md": 1,
    "context/specifications/archive/069-routing-decomposition/spec.md": 1,
    "context/specifications/archive/070-principal-scoped-sessions/spec.md": 1,
    "context/specifications/archive/071-ingress-type-gates/spec.md": 1,
    "context/specifications/archive/072-database-storage-backend/spec.md": 1,
    "context/specifications/archive/073-glob-segment-semantics/spec.md": 1,
    "context/specifications/archive/091-glob-namespace-routing/spec.md": 1,
    "context/specifications/archive/092-pattern-only-glob-seam/spec.md": 1,
    "context/specifications/archive/093-grep-content-search/spec.md": 1,
    "context/specifications/archive/094-glob-language-field-parity/spec.md": 1,
    "context/specifications/archive/095-reindex-integrity-and-engine-parity/spec.md": 1,
    "context/specifications/archive/096-gram-coverage-chunk-boundaries/spec.md": 1,
    "context/specifications/archive/097-grep-runtime-bounds-and-isolation/spec.md": 1,
    "context/specifications/archive/098-literal-text-and-line-semantics/spec.md": 1,
    "context/specifications/archive/099-ownership-and-vocabulary-cleanup/spec.md": 1,
    "context/specifications/archive/100-gram-planner-upgrades/spec.md": 1,
    "context/specifications/archive/101-move-copy-drop-overwrite/spec.md": 1,
    "context/specifications/archive/103-grep-pipeline-rust-core/spec.md": 1,
    "context/specifications/archive/104-path-segment-index/spec.md": 1,
    "context/specifications/archive/105-overlay-probe-index/spec.md": 1,
    "context/specifications/archive/106-bytes-content-path/spec.md": 1,
    "context/specifications/archive/107-overlay-verdict-at-recheck/spec.md": 1,
    "context/specifications/archive/108-pushdown-statement-growth/spec.md": 1,
    "context/specifications/archive/109-pins-for-unpinned-laws/spec.md": 1,
    "context/specifications/archive/110-seam-bounds/spec.md": 1,
    "context/specifications/archive/111-assembly-and-batch-shapes/spec.md": 1,
    "context/specifications/archive/112-pure-scan-slice-integrity/spec.md": 1,
    "context/specifications/archive/113-width-and-mask-pins/spec.md": 1,
    "context/specifications/archive/114-engine-leg-harness-reentrancy/spec.md": 1,
    "context/specifications/archive/115-bind-accounting-and-docstring-trues/spec.md": 1,
    "context/specifications/archive/116-decision-pass-hygiene/spec.md": 1,
    "context/specifications/archive/117-rust-chunking-engine/spec.md": 1,
    "context/specifications/archive/118-matcher-offload/spec.md": 1,
    "context/specifications/archive/120-reindex-loop-offload/spec.md": 1,
    "context/specifications/archive/121-generation-redirty-probe/spec.md": 1,
    "context/specifications/archive/122-grep-close-lifecycle/spec.md": 1,
    "context/specifications/archive/125-consolidations-and-prose-trues/spec.md": 1,
    "context/specifications/archive/150-rights-at-scale/spec.md": 1,
    "context/specifications/archive/151-typed-shapes-in-the-grants-algebra/spec.md": 1,
}
