"""Print the first sort of the heads: each file known to be built, by the pull request that built it, and the rest.

A row names a directory by the start of its name. The sort is of what is known on 2026-12-25; it is where the
build of the part begins, and each row is checked again there.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
AGENTS = ROOT / "agents"
FOLD = AGENTS / "2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0" / "data" / "inventory.json"

MCP = "2026-12-11, #130"
CALLS = "2026-12-14, #133"
SESSION = "2026-12-15, #135"
TOOLS = "2026-12-23, #142"
SHELL = "2026-12-09, #127"
HISTORY = "2026-12-11, #129"
PROGRAMS = "2026-12-23, #147"
CALLS_PLAN = "2026-12-12-every-call-is-a-row"
SESSION_PLAN = "2026-12-12-a-session-is-stored"
TOOLS_PLAN = "2026-12-15-a-tool-is-a-file"
HISTORY_PLAN = "2026-12-09-a-files-history"
PROGRAM_PLAN = "2026-12-16-a-program-runs"
MANUAL_PLAN = "2026-12-17-a-tools-manual"

# directory, state, when and by which pull request, the page that was built where it is another
SPECS: tuple[tuple[str, str, str, str], ...] = (
    ("2026-11-25-serve-answers", "built", MCP, ""),
    ("2026-11-25-the-cli-tool", "built", MCP, ""),
    ("2026-11-25-a-trusted-subsystem", "built", MCP, ""),
    ("2026-12-04-the-token-verifier", "built", MCP, ""),
    ("2026-12-10-the-wire-adapter-declares", "built", MCP, ""),
    ("2026-12-10-the-wire-adapter-projects", "built", MCP, ""),
    ("2026-12-10-the-wire-adapter-reads", "built", MCP, ""),
    ("2026-12-10-vfs-serve", "built", MCP, ""),
    ("2026-12-10-the-wire-adapter-emits", "in part", MCP, ""),
    ("2026-12-07-the-wire-adapter", "built", "2026-12-07, #125", ""),
    ("2026-11-25-the-wire-adapter", "through", "2026-12-07 and 2026-12-11, #125 and #130", "2026-12-07-the-wire-adapter"),
    ("2026-11-22-a-policy-judges", "built", MCP, ""),
    ("2026-12-06-each-changing-verbs", "built", MCP, ""),
    ("2026-12-06-each-verb-has-one", "built", MCP, ""),
    ("2026-12-06-a-keyed-call-sent", "built", MCP, ""),
    ("2026-12-05-a-rights-change", "through", CALLS, CALLS_PLAN),
    ("2026-12-05-a-delete-a-restore", "through", CALLS, CALLS_PLAN),
    ("2026-12-05-every-verb-call", "through", CALLS, CALLS_PLAN),
    ("2026-12-12-the-files-one-write", "through", CALLS, CALLS_PLAN),
    ("2026-11-22-the-session-remembers", "through", SESSION, SESSION_PLAN),
    ("2026-11-22-a-session-works-in-turns", "through", SESSION, SESSION_PLAN),
    ("2026-11-22-a-rewind-puts", "through", SESSION, SESSION_PLAN),
    ("2026-12-06-a-sessions-row", "through", SESSION, SESSION_PLAN),
    ("2026-12-05-clipped-output", "through", SESSION, SESSION_PLAN),
    ("2026-11-25-a-registered-host-tool", "through", TOOLS, TOOLS_PLAN),
    ("2026-11-25-a-callers-rung-at-many", "through", TOOLS, TOOLS_PLAN),
    ("2026-11-25-a-mounted-server", "through", TOOLS, TOOLS_PLAN),
    ("2026-12-06-exec-is-the-one-verb", "through", TOOLS, TOOLS_PLAN),
    ("2026-11-25-a-files-replaced-versions", "through", HISTORY, HISTORY_PLAN),
    ("2026-11-25-any-prior-version", "through", HISTORY, HISTORY_PLAN),
    ("2026-11-25-a-read-refuses-a-body", "through", HISTORY, HISTORY_PLAN),
    ("2026-11-25-every-written-row", "through", HISTORY, HISTORY_PLAN),
    ("2026-11-25-the-system-actor-accepts", "through", HISTORY, HISTORY_PLAN),
    ("2026-11-25-move-and-copy-take", "through", HISTORY, HISTORY_PLAN),
    ("2026-11-25-a-cross-mount-file-copy", "through", HISTORY, HISTORY_PLAN),
    ("2026-11-25-every-mutating-verb-sent", "through", HISTORY, HISTORY_PLAN),
    ("2026-12-06-a-keyed-batch-across", "through", HISTORY, HISTORY_PLAN),
    ("2026-12-06-an-edge-weight", "through", HISTORY, HISTORY_PLAN),
    ("2026-11-21-an-append-keeps", "through", HISTORY, HISTORY_PLAN),
    ("2026-12-04-a-slice-keeps", "through", HISTORY, HISTORY_PLAN),
    ("2026-11-25-a-ranged-read", "through", HISTORY, HISTORY_PLAN),
    ("2026-11-24-a-deleted-file-keeps", "through", HISTORY, HISTORY_PLAN),
    ("2026-11-24-the-trash-is-emptied", "through", HISTORY, HISTORY_PLAN),
    ("2026-11-25-the-trash-retention", "through", HISTORY, HISTORY_PLAN),
    ("2026-11-24-one-file-is-restored", "through", HISTORY, HISTORY_PLAN),
    ("2026-12-04-a-restore-refused", "through", HISTORY, HISTORY_PLAN),
    ("2026-12-04-every-library-program", "built", SHELL, ""),
    ("2026-12-06-a-lastpipe-stage", "built", SHELL, ""),
    ("2026-12-04-pattern-replacement", "built", SHELL, ""),
    ("2026-12-04-the-shells-corpus-test", "built", SHELL, ""),
    ("2026-12-06-two-shell-tests", "built", SHELL, ""),
    ("2026-12-04-the-shell-has-one-option", "built", SHELL, ""),
    ("2026-11-22-shell-runtime", "built", SHELL, ""),
    ("2026-11-22-shell-wire", "built", SHELL, ""),
    ("2026-11-25-a-pipeline-runs", "built", SHELL, ""),
    ("2026-11-25-a-piped-while-read", "built", SHELL, ""),
    ("2026-11-22-shell-file-reads", "built", SHELL, ""),
    ("2026-12-06-the-shell-shows-read", "built", SHELL, ""),
    ("2026-11-22-shell-file-operations", "built", SHELL, ""),
    ("2026-12-04-the-shell-runs-the-rest", "built", SHELL, ""),
    ("2026-12-03-a-shell-line-whose", "built", SHELL, ""),
    ("2026-12-04-a-shell-line-reads", "built", SHELL, ""),
    ("2026-12-04-a-line-ended-by", "built", SHELL, ""),
    ("2026-12-04-a-shell-read-program", "built", SHELL, ""),
    ("2026-11-25-the-shell-parses", "built", SHELL, ""),
    ("2026-11-25-the-shell-resolves", "built", SHELL, ""),
    ("2026-12-06-the-builtins-of-bash", "built", SHELL, ""),
    ("2026-12-06-what-a-builtin-prints", "built", SHELL, ""),
    ("2026-12-04-a-router-bounds", "built", SHELL, ""),
    ("2026-11-21-the-shell-closes", "in part", SHELL, ""),
    ("2026-12-06-the-shell-pages-corpus", "built", SHELL, ""),
    ("2026-12-09-the-shell-of-0-1-0", "built", SHELL, ""),
    ("2026-12-17-a-connection-to-an-https", "built", TOOLS, ""),
    ("2026-12-17-a-relative-path", "built", TOOLS, ""),
    ("2026-12-18-a-verbs-columns", "built", "2026-12-23, #143", ""),
    ("2026-12-22-the-extension-builds", "built", PROGRAMS, ""),
    ("2026-12-11-specs-that-still", "built", "this part's own pull request", ""),
    ("2026-11-21-the-sync-session-twin", "closed", "this part's own pull request", ""),
)

PLANS: tuple[tuple[str, str, frozenset[int]], ...] = (
    (CALLS_PLAN, CALLS, frozenset(range(2, 10))),
    (SESSION_PLAN, SESSION, frozenset(range(2, 11))),
    (TOOLS_PLAN, TOOLS, frozenset(range(2, 20))),
    (MANUAL_PLAN, "2026-12-23, #142 and #143", frozenset({2, 3, 4})),
    (PROGRAM_PLAN, PROGRAMS, frozenset({2, 3, 4, 5, 6, 9, 10, 11, 13})),
)


def directory(start: str) -> Path:
    found = [path for path in AGENTS.glob(f"{start}*") if path.is_dir()]
    if len(found) != 1:
        raise SystemExit(f"{start} names {len(found)} directories")
    return found[0]


def part_number(path: Path) -> int:
    return int(path.name.split("-")[1])


sorted_files: set[Path] = set()
counts: Counter[str] = Counter()
print("## Single specs\n\n| Directory | State | When, by which pull request | Built as |\n|---|---|---|---|")
for start, state, when, successor in SPECS:
    home = directory(start)
    sorted_files.add(home / "spec.md")
    counts[state] += 1
    shown = f"`{directory(successor).name}`" if successor else "itself"
    print(f"| `{home.name}` | {state} | {when} | {shown} |")

print("\n## Plans and their parts\n\n| Plan | Built parts | By | Parts not built, given no sentence |\n|---|---|---|---|")
for start, when, built in PLANS:
    home = directory(start)
    parts = sorted(home.glob("part-*.md"), key=part_number)
    done = [part_number(path) for path in parts if part_number(path) in built]
    left = [part_number(path) for path in parts if part_number(path) not in built]
    sorted_files.update(path for path in parts if part_number(path) in built)
    sorted_files.add(home / "plan.md")
    counts["a plan"] += 1
    counts["a built part"] += len(done)
    print(f"| `{home.name}` | {done} | {when} | {left or 'none'} |")

numbered = sorted(directory(HISTORY_PLAN).glob("[0-9][0-9]-*.md"))
sorted_files.update([*numbered, directory(HISTORY_PLAN) / "overview.md"])
counts["a numbered spec or the overview"] = len(numbered) + 1
print(f"\n`{directory(HISTORY_PLAN).name}`: {len(numbered)} numbered specs and the overview, built {HISTORY}.")

raw = json.loads(FOLD.read_text(encoding="utf-8"))
rows = raw if isinstance(raw, list) else next(iter(raw.values()))
early = {
    AGENTS / Path(row["dir"]).name / "spec.md"
    for row in rows
    if row["state"] in {"built", "part"} and (AGENTS / Path(row["dir"]).name / "spec.md").exists()
} - sorted_files
counts["built or built in part before the inventory of 2026-12-08"] = len(early)
names = ("spec.md", "plan.md", "part-*.md", "overview.md", "[0-9][0-9]-*.md")
every = {path for name in names for path in AGENTS.glob(f"2026-*/{name}") if "2026-12-25" not in str(path)}
print("\n## Counts\n")
for name, number in counts.items():
    print(f"- {name}: {number}")
print(f"- files in this sort: {len(sorted_files | early)} of {len(every)}")
print(f"- files not in it, to be sorted by the rule: {len(every - sorted_files - early)}")
if missing := sorted(str(path) for path in sorted_files if not path.exists()):
    print("- named and not there:", missing)
print("\n## Not in the sort\n")
print("\n".join(f"- `{path.relative_to(AGENTS)}`" for path in sorted(every - sorted_files - early)))
