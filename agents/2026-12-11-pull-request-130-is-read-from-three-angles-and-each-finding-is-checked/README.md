# Pull request 130, its reviews and their probes: what each directory holds and how a probe is read today

This work directory holds the reviews of pull request 130 (`policy-allow-deny-and-mcp-serving`) and the scripts those reviews ran. A probe is a script that prints what the code does; it is kept as it was written, at the head it was written against, and is never edited afterwards. The code moved on under the probes: names were renamed, modules were split, and some behaviours were changed by decision. This page says which probes still run as they are, which need a name substituted first, and which lines print BROKEN because a decision changed the behaviour and not because of a defect. It was checked at `bf223026` on 2026-12-12; each claim is labelled EXECUTED (run at that head), READ or INFERRED.

## What each directory holds

| Directory | What it holds | Head it was written against |
|---|---|---|
| `reviews/` | The 17 records listed under "The reviews in reading order" | each record names its own head in its first paragraph |
| `probes/` | `c1` to `c6`, one probe for each finding of the correctness and security review; nine `c_held_*` probes, the attacks that found nothing; `c_harness.py`, the live-HTTP harness they import | `8b3396a6` |
| `probes-structural/` | `s1`, the probe of structural finding S1 over the served HTTP application | `8b3396a6` |
| `probes-re-review/` | `r01` to `r18`, the probes of the re-review of the fix commits, named by the fix they check (F1 to F18) | `c12401fc` |
| `probes-merge-check/` | `m01` to `m04`, the probes of the check of the merge with `dev` | `072b00de` |
| `probes-review-3/` | `v01` to `v06`, the probes of the review of the fixes since the merge check | `c27fc2c7` |
| `probes-review-4/` | `w01` to `w12`, the probes of the review of the three waves, and four helpers they run (`_trees.py`, `_cli_dump.py`, `_surface_dump.py`, `_open_check.py`) | `98800d18` |
| `probes-review-5/` | `x01` to `x12`, the probes of the review of the fixes for W1 to W5 | `5e43d0e8` |
| `probes-review-6/` | `y01` and `y02`, the probes of the check of the path a policy judges; each is run with the checkout's root on `PYTHONPATH` | `707fd3e5` |

Every probe is run from the root of a checkout of the branch as `uv run --no-sync python <path to the probe>`, with the MCP extra installed. `r06` reads its standard input and is given `< /dev/null`. `r18` takes the path of an older tree as its first argument and prints its usage line without one. `r11` takes an optional file path to write its digest lines to. A probe that opens a live HTTP server binds a free loopback port and stops it itself.

## The reviews in reading order

1. [Structural design review](reviews/2026-12-11-structural-design-review.md), findings S1 to S20, at `8b3396a6`.
2. [Code style review](reviews/2026-12-11-code-style-review.md), findings Q1 to Q29, at `8b3396a6`.
3. [Correctness and security review](reviews/2026-12-11-correctness-and-security-review.md), findings C1 to C6, at `8b3396a6`.
4. [Structural design validation, S1 to S10](reviews/2026-12-11-structural-design-validation-s1-s10.md).
5. [Structural design validation, S11 to S20](reviews/2026-12-11-structural-design-validation-s11-s20.md).
6. [Code style validation, Q1 to Q14](reviews/2026-12-11-code-style-validation-q1-q14.md).
7. [Code style validation, Q15 to Q29](reviews/2026-12-11-code-style-validation-q15-q29.md).
8. [Correctness and security validation](reviews/2026-12-11-correctness-and-security-validation.md).
9. [The fixes to make before merge](reviews/2026-12-11-fixes-to-make-before-merge.md), F1 to F18, the contract drawn from records 1 to 8.
10. [Re-review of the fix commits](reviews/2026-12-11-re-review-of-the-fix-commits.md), `5461e6cc..c12401fc`.
11. [Check of the merge with dev](reviews/2026-12-11-check-of-the-merge-with-dev.md), the merge `442f20cb` and `072b00de`.
12. [The fixes after the re-review](reviews/2026-12-11-fixes-after-the-re-review.md), G1 to G5 and H1 to H4, at `5ddad661`.
13. [The Low findings and what was done](reviews/2026-12-11-the-low-findings-and-what-was-done.md), at `5ddad661`.
14. [Review of the fixes since the merge check](reviews/2026-12-11-review-of-the-fixes-since-the-merge-check.md), `072b00de..c27fc2c7`, findings V1 to V5.
15. [The Low designs to build](reviews/2026-12-11-the-low-designs-to-build.md), the decisions, the three waves, and what was done about W1 to W5.
16. [Review of the three waves and the review fixes](reviews/2026-12-11-review-of-the-three-waves-and-the-review-fixes.md), `c27fc2c7..98800d18`, findings W1 to W5.
17. [Review of the fixes for W1 to W5](reviews/2026-12-12-review-of-the-fixes-for-w1-to-w5.md), `abae2499..5e43d0e8`, verdict Lands, findings X1 and X2.

`ls reviews/` lists 17 files and each is in the list above once (EXECUTED).

## Names that changed under the probes

A probe written before a rename stops on its first use of the old name. The table is the substitution that makes a copy of it run; the probe file itself stays as it is.

| Name a probe uses | Name at the current head | Changed in |
|---|---|---|
| `step.paths`, read as every path the step reaches | `step.reach`; `step.paths` is now the caller's own `paths` argument, on the classes whose verb takes one | wave 2 |
| `step.targets`, `step.roots` | `step.paths` | wave 2 |
| `vfs.mcp.adapter` | `vfs.mcp.reply` (`to_call_tool_result`), `vfs.mcp.budgets` (`WireBudgets` and the size helpers) and `vfs.mcp.testing` (`from_call_tool_result`) | wave 2 for the inverse, wave 3 for the rest |
| `vfs.mcp.cli` | `vfs.mcp.line_tool` | wave 2 |
| `vfs.mcp.router_from_url` | `vfs.mcp.kernel_from_url` | wave 2 |
| `vfs.params._require_all_param_kinds` | `require_all_param_kinds` | wave 3 |
| `_principal_id`, `_hint_of`, `_sanitize_bytes`, `_sanitize_error_bytes`, `_configured_default_authority` | `principal_id`, `hint_of`, `sanitize_bytes`, `sanitize_error_bytes`, `default_authority` | wave 3 |
| `_decode_strict_base64` | the module `vfs.mcp.strict_base64` | wave 1 |
| `vfs.judging.refused` | `vfs.judging.policy_refusal` | wave 2 |
| `vfs.decisions.log` | private; a policy's failure is recorded through `vfs.decisions.log_policy_failure` | wave 2, then the fix of W5 |
| `vfs.cli._main_serve` | `vfs.mcp.command.main` | wave 3 |
| the serve option parsers in `vfs.mcp.command` (`_parse_tools_spec`, `_parse_stdio_serve_args`, `_parse_http_serve_args`, `_parse_key_entries`, `add_serve_options`, `serve_parser`) | `vfs.serve_options` | the fix of W1 |
| `vfs.mcp.resources`, `vfs.mcp.uri`, `WireBudgets(links=...)`, the `selection` keyword of the HTTP application builder | removed with the MCP resources (F1); there is no substitute | the fixes before merge |

The waves' own lists of renames are in [the Low designs to build](reviews/2026-12-11-the-low-designs-to-build.md), "What was done in wave 2" and "What was done in wave 3". The comparison probe `w08` carries the first five substitutions as a shim it puts in front of a copy of each held probe (READ).

## Which probes run unchanged at the current head

Each probe was run unchanged at `bf223026`, apart from `w08`, `w09` and `w10`, which were not run (EXECUTED: 44 runs, of which 27 ran to their end with exit 0, 16 stopped on an error and `r18` printed its usage line). "With the names substituted" means a copy outside the tree with `step.paths` written `step.reach`, `_require_all_param_kinds` written without its underscore, and the shim of `w08` for `vfs.mcp.adapter` and `vfs.mcp.cli` (EXECUTED: 14 runs).

| Probes | Unchanged at the current head | With the names substituted |
|---|---|---|
| `c2`, `c4`, `c6` | run and print "not reproduced": the finding is fixed | not needed |
| `c3` | stops on `vfs.mcp.adapter` | runs and prints "C3 not reproduced" |
| `c1`, `s1` | stop on `vfs.mcp.resources` and `vfs.mcp.adapter` | no substitute; the resources they probe are removed, and `s1` stops next on the removed `selection` keyword |
| `c5` | stops with `KeyError: 'result'` after printing `http=404`: the session is now bound to its opener, and the probe reads a result the refusal does not hold | no substitute; the adapted check is `v05` and `w05` |
| `c_held_http_transport_and_attestation`, `c_held_jwt_verifier_and_token_door`, `c_held_rights_matrix_dev_against_pull_request`, `c_held_served_tools_take_hostile_arguments`, `c_held_stateless_path_and_disconnect_race` | run to their end | not needed |
| `c_held_policy_parity_differential` | runs to its end; the `paths` it prints for each step is the caller's argument and no longer the reach | prints the reach |
| `c_held_inverse_adapter_hostile_replies` | stops on `vfs.mcp.adapter` | runs, `exceptions: 0` |
| `c_held_wire_budgets_forward_and_roundtrip` | stops on `vfs.mcp.adapter` | stops on `WireBudgets(links=...)`, removed; `r11` replaced it |
| `c_held_policy_failures_batch_statements_uri_codec` | runs its policy and batch parts, then stops on `vfs.mcp.uri` | no substitute for the URI part |
| `r01`, `r09` | run, 0 broken | not needed |
| `r02` | runs, 3 BROKEN by decision (below) | not needed |
| `r02b` | stops with `IndexError` where it reads `step.paths` | runs, 0 broken |
| `r04_r05` | stops on `vfs.mcp.adapter` | runs, 0 broken |
| `r06` | runs, 2 BROKEN by decision (below) | not needed |
| `r08` | stops on `vfs.mcp.adapter` | runs, 1 BROKEN by the probe's age (below) |
| `r11` | stops on `vfs.mcp.adapter` | runs, 15,708 digest lines |
| `r18` | prints its usage line without an older tree | not needed |
| `m01` | runs, 4 BROKEN: each reads `step.paths` as the reach and prints `paths=None` | runs, 0 broken |
| `m02` | runs, 0 broken | not needed |
| `m03` | stops on `vfs.mcp.adapter` | runs, 0 broken |
| `m04` | runs, 1 BROKEN by the probe's age (below) | not needed |
| `v01`, `v02` | stop on `vfs.mcp.adapter` | run, 0 broken |
| `v03` | runs, 0 broken | not needed |
| `v04` | stops on `CopyStep` having no `paths` | runs, 0 broken |
| `v05` | runs, 2 BROKEN by decision (below) | not needed |
| `v06` | stops on `vfs.mcp.adapter` | prints 37 HOLDS lines and stops at its first note, by decision (below) |
| `w01`, `w04`, `w05`, `w07`, `w12` | run, 0 broken | not needed |
| `w02` | runs, 4 BROKEN by decision (below) | not to be substituted: the old meaning is what it probes |
| `w03`, `w06`, `w11` | run, 0 broken; each compares `c27fc2c7` with `98800d18`, extracted from git, and does not read the current head | not needed |
| `w08`, `w09`, `w10` | not run for this page; each works on trees extracted at `c27fc2c7` and `98800d18` and takes 25, 3 and 8 minutes | not needed |

`w01` and `w07` printed BROKEN lines at `98800d18`, 5 and 1, and print none now: they are the probes of findings W1 and W3, which are fixed (EXECUTED).

## Lines that print BROKEN by decision and not by defect

- `r02`, three lines: `ls /.vfs/trash (bare root)`, `tree /.vfs/trash (bare root)` and `second mount, ls /work/.vfs/trash (bare root)`, each `vfs.permission_denied.policy`. The probe was written under the rule that the bare trash root of a mount is not matched by a folder policy. Decision H1 of [the fixes after the re-review](reviews/2026-12-11-fixes-after-the-re-review.md) reversed it: the bare trash root is judged as the mount's root is. `v03` is the probe of the rule as decided and prints 0 broken (EXECUTED).
- `r06`, two lines: `http_app refuses a non-HttpTransport` and `http_app refuses a non-fs`, each with `TypeError`. The probe expects `ValueError`. Decision Q27 of [the Low designs to build](reviews/2026-12-11-the-low-designs-to-build.md) made an argument of the wrong type raise `TypeError`; `w07` is the probe of the rule as decided (EXECUTED).
- `v05`, two lines, one for each endpoint: `alice's subjects through another actor are served (documented)`, answered `http=404`, "Session not found". The probe was written when a session belonged to its subjects alone. Decision 2 of the Low designs binds a session to the subjects and the actor that opened it; `w05` is the probe of the rule as decided (EXECUTED).
- `v06`, its two notes: `HttpTransport(port=9000) beside port=8000 ... the keyword at its default is read as unset` and `'stdio' with port=8000 and host='127.0.0.1' (the defaults) resolves ... without an error`. Finding V3 was fixed so that a keyword at its default is a stated keyword, and the call under the first note is now refused with `ValueError: port is already set by the HttpTransport value`, which stops the probe after its 37 HOLDS lines. `w12` is the probe of the rule as decided, 144 cases (EXECUTED).
- `w02`, four lines: a policy written on the old meaning of `step.paths` lets four calls land. The rename is decision S13 of wave 2; the fix of W2 is in the documentation, which now says a policy decides on `touches()` or `reach` and never on `paths`. The lines stay BROKEN for as long as the probe's policy reads `paths` (EXECUTED).

Two more lines are BROKEN by the age of the probe and not by a decision. `r08`, with the names substituted, prints `calls planned for 21 of 22 tools; unplanned=['versions']`: the probe was written before the merge with `dev` brought the `versions` verb, and its list of planned calls has none for it. `m04` prints `the dev run` BROKEN: it loads the current `tests/storage/database/test_judgement_answers.py` against the sources of `dev` at `85936954`, with four call classes stubbed, and the test module now imports a fifth, `DestroyCall`, that those sources lack; its five lines on the current head hold (EXECUTED).

## One line

The probes are kept as written; 27 of the 44 run for this page ran to their end unchanged at the current head, the rest run once the names in the table are substituted or probe something that was removed, and eleven lines print BROKEN because a decision changed the behaviour they were written for.
