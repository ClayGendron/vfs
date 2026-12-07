# Story M1's criteria are read through the rulings on serving

A draft, written on 2026-12-07 while [the wire adapter's first landing](../2026-12-07-the-wire-adapter-projects-an-answers-text-and-a-lines-shown-output-to-one-reply/spec.md) was specified, on branch `claude/the-wire-adapter-projects-an-answer-to-mcp-blocks` from `8fb35115`. It is not reviewed, and nothing is built. It records facts that work met and did not change, with the choices they leave. Its facts about the tree were run by that spec's probes, `probes/facts.py` and `probes/line.py`.

## The outcome wanted

A builder of the serving front reads story M1 of [the roadmap](../../context/standards/roadmap.md) and finds criteria that the rulings of 2026-12-05 and 2026-12-06 have not overturned, so that a test written from a criterion pins what was ruled.

## What the roadmap says today

- The goal of domain H: "Every agent-facing verb is a tool, plus one `cli` tool" (`roadmap.md:858`).
- The state: "Nothing is built (EXECUTED 2026-11-22: no `serve`, no `vfs.mcp`, no `[project.scripts]` entry, no `TokenVerifier`)" (`roadmap.md:862`).
- M1 criterion 1: `tools/list` names the agent-facing verbs in `fs.capabilities()` "plus `cli`: 21 on the default router, 20 on an unknown dialect ..., 1 with `tools={"cli"}`" (`roadmap.md:869`).
- M1 criterion 5: "The wire validates against the vendored 2025-06-18, 2025-11-25 and 2026-07-28 schemas" (`roadmap.md:873`).
- M1 criterion 6: the three hints "are derived from `ops.py` (`IDEMPOTENT_OPS`) and K5's replay table" (`roadmap.md:874`).
- M1 criterion 8: "HTTP with no token under a `read` posture serves `tools/list` and `ls` as `Authority.anonymous()`" (`roadmap.md:876`).

## What overturns each

- **Ruling 29** ([the write-up of 2026-12-05](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md)): two tool lists, `cli` alone at `/mcp` and the verbs and never `cli` at `/mcp/verbs`. The goal's "plus one `cli` tool" and criterion 1's sums no longer describe one list. On the tree as it stands, `ALL_OPS - DEVELOPER_OPS` holds 22 ops, and the default router offers 21 of them, every one but `exec` (run, the adapter spec's `probes/facts.py` and `probes/line.py`), so the verbs list on the default router would hold 21 tools and the `cli` list 1.
- **Ruling 57**: `exec` is listed with the verbs served over MCP, which a storage that offers `exec` adds to the count.
- **Ruling 27**: over HTTP a request with no credentials is refused with a 401 unless the host passes `allow_anonymous=True`. Criterion 8 holds only with that keyword.
- **The state line**: `vfs.mcp` and `TokenVerifier` exist (`src/vfs/mcp/auth.py`, run by `probes/facts.py`).
- **The adapter's decision 12**: a reply is checked against each revision by the wire models of mcp-types 2.3.0, and no schema is vendored; criterion 5's check stands, and its word "vendored" does not.
- **Criterion 6**: `IDEMPOTENT_OPS` and the replay table are not built (run, `probes/facts.py`); the adapter's choice L5 recommends landing the other two hints first.

## Choices

1. **Rewrite M1's goal and criteria 1, 5, 6 and 8 and the state line in place, each with a "Ruled on" note naming its ruling.** The roadmap then says what is to be built. Recommended, as the edit that the specs of 2026-12-05 already made to the guides they overturned.
2. **Leave the roadmap as it stands and let each spec of domain H carry its reading of the criteria.** `context/` takes no new work under `AGENTS.md`, and the roadmap lives there; each spec already states the ruling that wins.

## Scale

No code changes, and nothing rides any multiplier.

## One line

M1's criteria 1, 5, 6 and 8, its goal and its state line predate rulings 27, 29 and 57 and the adapter's check by mcp-types, and are rewritten in place or left for each spec to read through them.
