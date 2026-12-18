# Shared brief for every reviewer of the vfs pull-request stack 137 / 138 / 139

You are one of several independent reviewers. Each has its own slice. You did not write this code.
The three questions that matter, in this order of weight for the owner: **will it scale, is it secure, is it correct.**

## What is under review

Repository: `claygendron/vfs` (Python package `src/vfs` with a required Rust extension `crates/vfs-core`).
Three stacked pull requests, none merged:

| PR | Range (base..tip) | Lands on |
|---|---|---|
| 137 | `origin/dev..origin/perf/google-drive-scale-performance` (base 29591618, tip 1bc11eba, 17 commits) | `dev` |
| 138 | `origin/perf/google-drive-scale-performance..origin/perf/arch-1-grant-materialization` (tip 39e0e731, 3 commits, schema 41→42) | PR 137's branch |
| 139 | `origin/perf/arch-1-grant-materialization..origin/perf/arch-2-recursive-cte-traverse` (tip fc2cb009, 1 commit, schema 42→43) | PR 138's branch |

Three read-only checkouts, one per PR head (detached):

- `/tmp/claude-0/s/369549116152/scratchpad/wt/pr137`
- `/tmp/claude-0/s/369549116152/scratchpad/wt/pr138`
- `/tmp/claude-0/s/369549116152/scratchpad/wt/pr139`

`/home/user/vfs` is the same repository at `dev`'s tip (the base of PR 137). All refs above resolve in any of them.
Get a diff with e.g. `git -C /home/user/vfs diff origin/dev..origin/perf/google-drive-scale-performance -- <path>`.
Read whole files at the tip to judge a change; report only on what the range changed.

Commit messages and the PR descriptions (`gh api repos/claygendron/vfs/pulls/<n> --jq .body`) are the author's
**claims**. They are material to test, never facts to repeat. A claim you could not confirm is a finding.

## Read first

- `/home/user/vfs/AGENTS.md`, sections "Production posture" and "The reference deployment". The reference
  deployment is the scale filter for every finding: 10,000,000 files, about 1,000,000 directories, about
  100,000,000 chunks, 1,000 people plus their agents, about 150,000 verb calls a day (20 a second at peak), 10,000-file
  batches as a supported contract, a 1,000,000-file nightly batch, a daily full rebuild, every verb call judged against
  row-level grants. Bind caps: SQLite 32,766 variables and expression depth 1,000, asyncpg 32,767 binds, SQLAlchemy
  32,700. The "Per lock" rules there bind every design (a read never waits on a writer; a lock is held for the length
  of a commit). Name the multiplier a cost rides on (per verb call, per file write, per index visit, per batch, per
  corpus, per lock), then multiply.
- `/home/user/vfs/.claude/skills/scale_review/SKILL.md`, `adversarial_review/SKILL.md`, `verify_findings/SKILL.md`
  for procedure and evidence standard. Use them as method; do NOT write a review file anywhere in the repository.
- `/home/user/vfs/context/standards/how-we-code.md` where a question of house pattern comes up.

## Running things

- Each checkout gets its own `.venv` with the Rust extension built. A checkout is usable once the file `.venv-ready`
  exists in its root. The build may still be running when you start: read code first, check for the file later,
  and never run `uv sync`, `pip`, `cargo build` or `maturin` yourself (others share the same checkout).
- Run with `cd <checkout> && uv run --no-sync python <script>` or `uv run --no-sync pytest <one file or -k expr> -n 0 -p no:cacheprovider`.
- The machine has 4 cores and 15 GB shared by about ten reviewers. Never run the whole test suite. Never use more
  than 2 worker processes. Every shell command gets a timeout of about twice your estimate; a timeout that fires is
  a finding to diagnose, not a number to raise.
- Scratch scripts and outputs go ONLY under `/tmp/claude-0/s/369549116152/scratchpad/agents/<your-name>/`.
  Never edit, stash, checkout, commit or push anything in `/home/user/vfs` or the three checkouts. If you must
  mutate a source file to prove something, copy the package to your scratch directory and mutate the copy.
- SQLite is always available. A local **Postgres 16 with pgvector 0.8.1** may be up at
  `postgresql+asyncpg://vfs:vfs@localhost:15416/vfs` (role `vfs` is a superuser). Test with
  `PGPASSWORD=vfs psql -h localhost -p 15416 -U vfs -d vfs -c 'select 1'`. If it is up, create your own database
  (`CREATE DATABASE rv_<yourname>` then `CREATE EXTENSION vector` inside it) and use only that. The engine test legs
  read `VFS_TEST_POSTGRES_URL`. It is Postgres 16, not 19: a claim specific to another major version stays
  UNVERIFIED and you say so. If Postgres is not up, say which claims you could not test because of it.
- No Docker. No network beyond package registries and GitHub.
- Use `EXPLAIN QUERY PLAN` (SQLite) and `EXPLAIN (ANALYZE, BUFFERS)` (Postgres) on the statements the change builds,
  at a data shape that resembles the reference deployment in the dimension that matters (many grants, deep trees,
  wide directories, dense graphs), not at the 6,000-file size the author benchmarked. Count statements, bind
  parameters, rows visited and bytes sent; do not report wall-clock time as evidence of anything but an order of magnitude.

## Evidence standard

- A finding is **VERIFIED** only with an executed reproduction (script path plus the output that shows it) or, for
  a pure reading finding, the exact lines quoted with `path:line` at the named PR head and a traced call path that
  reaches them from a public verb.
- Before a finding goes in your report, try to refute it: reproduce it, check whether a docstring or spec declares
  the behaviour on purpose, check that a real caller can reach it. Drop what is refuted. What you could neither
  reproduce nor refute is reported as **UNVERIFIED**, clearly labelled.
- Do not pad. Ten real findings beat thirty guesses. Do not report style.

## What to return (your final message, nothing else matters)

1. One line: your slice and which checkouts and engines you actually ran things on.
2. Findings, most severe first. For each:
   - `PR <n>` that introduced it, `path:line` at that PR's head, a title of at most 12 words
   - severity: `critical` (leak of a row the caller may not see, corruption, data loss, wrong results),
     `major` (violated contract, breaks or degrades badly at the reference deployment, unpinned high-risk behaviour),
     `minor` (bounded waste, decay), `question` (intent unclear)
   - category: `scale`, `security`, `correctness`, `concurrency` or `tests`
   - what is wrong, in plain short sentences
   - the failure scenario with concrete numbers at the reference deployment (which multiplier, what it multiplies to)
   - evidence: repro path and key output, or the quoted lines; VERIFIED or UNVERIFIED
   - the direction of a fix in one or two sentences (do not write the fix)
3. A ledger: what you checked and found clean (so the reader knows the surface you covered), and what you did not
   reach and why.

Keep the final message under about 1,800 words. Plain sentences, one idea each.

## Remote Postgres: the latency proxy

The owner's specific worry is whether these changes hold up against a **remote** Postgres, where every round trip
costs network time and every lock is held for the round trips inside its transaction. The local Postgres hides both.
`/tmp/claude-0/s/369549116152/scratchpad/tools/latency_proxy.py` stands in for the network: it delays each
direction, and counts wire round trips and bytes (read its docstring). Start your own instance on your own ports
(they are assigned in your task), in the background with a deadline, and point the SQLAlchemy URL at it:

    timeout 1500 python3 /tmp/claude-0/s/369549116152/scratchpad/tools/latency_proxy.py \
        --listen <port> --upstream 15416 --delay-ms 5 --stats-port <stats port> &
    # URL: postgresql+asyncpg://vfs:vfs@127.0.0.1:<port>/rv_<yourname>
    python3 .../latency_proxy.py --query <stats port> --reset     # read counters, then zero them

Useful settings: `--delay-ms 0.5` (1 ms round trip, same zone), `--delay-ms 5` (10 ms, another zone or a managed
service behind a proxy), `--delay-ms 25` (50 ms, another region). TLS is off on the local server so the counts are
the protocol's own. Whenever your slice builds a statement sequence for Postgres, say how many round trips a verb
call makes, how many of them sit inside a transaction that holds a lock another caller needs, and what a 10 ms round
trip does to it. A change that removed statements helps a remote database; a change that added a round trip inside
a lock, a large payload re-sent on every call, or a second connection per call hurts it. Stop your proxy when done.

A fourth checkout, `/tmp/claude-0/s/369549116152/scratchpad/wt/dev`, is `origin/dev` (the base of PR 137), for
before/after comparison. It becomes usable the same way, when `.venv-ready` exists in it.
