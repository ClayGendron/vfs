# Experiment 13: the config file and read-only

Run on 2026-12-08 against `dev` at `c6a16bb4`, on Linux, with the SQLite the interpreter ships. Each script is run from the repository root as `uv run python <script>`, and its output is the file of the same name under `out/`. `d2_positions.py` was run once under each of Python 3.11, 3.12, 3.13 and 3.14 with `-I`. `LocalStorage` is not built, so every script that needs a storage uses `SQLiteStorage` on a file in a temporary folder.

| Script | What it shows |
|---|---|
| `a_posture_basics.py` | What one `set_posture` costs, what a posture at an absent path does, that no verb removes a posture row, that a grant to a named principal is another row, and that the system actor passes a posture of `read` and `none`. |
| `b_read_only.py` | A root mount built with `permissions="read"`: every write-gated verb refused for `local_mcp`, anonymous and system, each shell line, and what a direct storage call still does. |
| `c_one_transaction.py` | Two posture calls against one: the state a caller sees between two calls, and a loop of the single statement set inside one transaction. |
| `d_tomllib.py`, `d2_positions.py` | What `tomllib` accepts, refuses and reports, on each supported interpreter. |
| `e_chunked_statements.py` | The posture transaction as chunked multi-row statements: the statements counted at 1, 3, 20, 1,000 and 5,000 postures, and the stored rows compared with the single verb's. |
| `f_deny_ops.py` | The other mechanism for read-only, `deny_ops`, and what a refused call answers under it. |
| `g_apply_end_to_end.py` | The grammar, the difference and the apply as a sketch: the tutorial's step 6, an unchanged file, an entry removed, a host-set posture, 31 broken files, the file deleted. |
| `h_who_waits.py` | Which calls return and which wait on SQLite while the posture transaction is open. |
| `i_floor_then_whole.py` | The two pure functions of the two-step write, checked on every path of a small tree over 200,000 pairs of posture maps. |
| `j_grant_through_the_shell.py` | What the shell's `grant` does for a caller that holds the posture alone: a grant the caller makes to itself outlives a posture the file later takes back, and a mount that masks the grant-writing verbs refuses the line. |

## Sources read outside the tree

Three documentation pages were read as single files from the projects' public repositories on 2026-12-08. No repository was cloned and nothing was copied.

| Project | Repository and commit | File and lines | What was read |
|---|---|---|---|
| nginx | `nginx/nginx.org` at `87b97652` | `xml/en/docs/control.xml:65-71` | On a reload the master process checks the syntax of the new configuration and applies it; if that fails it rolls back and continues with the old configuration. |
| Prometheus | `prometheus/prometheus` at `646552db` | `docs/configuration/configuration.md:15-16` | A configuration that is not well-formed is not applied. |
| Caddy | `caddyserver/website` at `fef9d0c2` | `src/docs/markdown/api.md:65`, `:69` | A new config that fails is rolled back with no downtime; a config equal to the current one causes no reload. |
