# Pull request 130 code-style review, findings Q15 to Q29, each put to a refutation attempt

Findings Q15 to Q29 of `2026-12-11-code-style-review.md` in this directory were each put to a refutation attempt against head commit `8b3396a6`, checked out read-only at `/tmp/claude-0/s/426957257020/scratchpad/pr130` (WT below); `origin/dev` is the base. For each finding every cited `path:line` was opened in WT, `git show origin/dev:<path>` was read to tell new from pre-existing, the cited rule was looked up in `AGENTS.md`, `context/standards/how-we-code.md` or `context/standards/testing.md`, and the specs under `agents/2026-1*/spec.md` were searched for declared intent. Commands run (EXECUTED): `grep -n`/`grep -c` over the cited files; `git show`, `git diff --name-status` and `git diff --stat` against `origin/dev`; a stdlib `ast` script over every test file comparing test-function names at head with `origin/dev` (test counts, `_and_` names, lengths, asserts); an `ast` script for function lengths and docstrings in `mcp/adapter.py` and `mcp/serve.py`; `uv run --no-sync python` probes of `_keyed_write`, `_keyed_mkdir`, `schemas._decode_strict_base64` and `adapter._decode_strict_standard_b64`. Not run: `cargo` (no Rust finding turned on a compiler or clippy result), the test suite, any ruff rule. Not reached: the full bodies of `tests/mcp/test_adapter.py` and `tests/mcp/test_inverse.py` beyond their numbered comments; every sub-claim of Q26 beyond the nine spot-checked below.

## Verdicts

### Q15. `steps._paths_of` is a type switch closed only by an `assert`, and the "adding a verb" note leaves it out

Verdict: CONFIRMED WITH CORRECTIONS. Corrected severity: Low (was Medium).

Checks (READ). `src/vfs/steps.py` is new in the pull request (`git show origin/dev:src/vfs/steps.py` fails: not on dev, EXECUTED). `_paths_of` is at `:753-797`; the `MoveStep` and `CopyStep` branches are at `:763-770` and differ only in the field read (`moves` against `copies`); the closing `assert isinstance(step, (TreeStep, ... RemoveMemberStep))` is at `:782-796` and names ten classes. The switch covers 26 classes in all, matching the 26 `class ...Step(` definitions (EXECUTED, `grep -c`). `_SUBTREE_VERBS` is at `:732`. The module docstring (`:9-14`) lists the steps for adding a verb and names neither `_paths_of` nor `_SUBTREE_VERBS`. `_convert_field` special-cases `row_name == "paths"` at `:816`. The five `# noqa: TC001`/`TC003` marks are at `:23`, `:28`, `:29`, `:43`, `:44` with no reason.

Refuting evidence (READ). The claim that the assert "is the only thing that notices a class missing from the switch" is false. `tests/test_steps.py:333` `test_paths_and_subtree_of_each_verb` builds a step for every op and ends `assert covered_ops == ALL_OPS` (`:401`), and it checks both `step.paths` and `step.subtree` against expected values. A new verb added to `Op` fails that test until a case is written for it, and the case fails (the assert fires under pytest, which does not run with `-O`) until `_paths_of` and `_SUBTREE_VERBS` handle it. A wrong `_SUBTREE_VERBS` entry is caught by the same test. The cited rule "`assert` narrows, never validates" concerns caller input ("must never be the thing that turns bad input into a refusal"); here the step is built from the kernel's own `STEPS[op]` table, no caller input can reach the fall-through, and the assert narrows the type so `step.path` type-checks. That rule does not apply.

Corrections. The filter rows are not "ext, ext_not, globs, globs_not and case_mode ... in each of GlobStep, GrepStep and SearchStep": `GlobStep` (`:484-487`) has no `globs` row, and `SearchStep` (`:547-550`) has no `case_mode` row; the four shared rows carry identical doc text in all three, so the factory argument does hold for them. The `"paths"` special case exists because scope rows use kind `str_seq` (an empty sequence "finds nothing", `:156-161`) while batch rows use `path_seq`; a fix needs a new kind or a flag, not only a rename.

Best case for the code (INFERRED). The switch is a closed, tested mapping over a fixed set of 26 classes, and the exhaustiveness test makes a missed edit fail at once. It holds against the "only an assert guards it" part. It does not hold against the duplicated Move/Copy branch, the docstring's incomplete verb checklist, or the missing noqa reason, which are real but local; hence Low.

### Q16. The trash verbs take a `judge` callback through an XOR of parameters enforced by `assert`, and keep a branch only tests reach

Verdict: CONFIRMED WITH CORRECTIONS. Corrected severity: Medium (unchanged).

Checks. `restore_rows` (`trash.py:398`) takes `judge` at `:408` beside `hint`; `assert hint is not None` is at `:438` (READ). `destroy_rows` (`:545`) takes `judge` at `:554`; `assert plan is not None` `:596`, `assert plan.root_id is not None` `:598`, `assert plan.cutoff is not None` `:603` (READ). `grep -rn "restore_rows(\|destroy_rows("` finds the only `src/` callers at `backend.py:1116` and `:1147`, both passing `judge=judge`, and the judge-less calls only at `tests/storage/database/test_coherence.py:363`, `:394`, `:428`, `:636` (EXECUTED; same four lines on `origin/dev`). `DestroyPlan` (`:489`), `destroy_plan`, `restore_plan` and the `judge` parameter are new in the pull request (`git show origin/dev:.../trash.py | grep DestroyPlan` finds nothing; on dev `restore_rows` took `gate`, `permit`, `reach` and a required `hint`, EXECUTED). `classified(ErrorKind.permission_denied, path)` appears at `:525`, `:530`, `:541` (EXECUTED).

Corrections. The XOR-by-assert exists in `restore_rows` only: `destroy_rows` has no `hint` parameter and its judge-less branch calls `destroy_plan(..., shows=None)` with no assert. The assert guards an internal call contract, not caller input, so "`assert` narrows, never validates" is stretched, though no gate precedes it either. The proposed "return the plan alone from `judge`, since it carries its refusals" does not work as written: `judge_restore` and `judge_destroy` return `Judged(gate, tuple(refusals))` with no plan when the anonymous gate refuses (`judgements.py:348`, `:405`), and `_with_gate` returns `Judged(None, (gate,))` when the gate cannot be resolved (`judgements.py:70`); the plan would have to be built to carry those refusals.

Best case for the code (INFERRED). Keeping the judge-less branch lets four rival-write coherence tests drive `restore_rows`/`destroy_rows` directly on a session. It does not hold: those tests now exercise a plan path production never takes (`shows=None`, no `permit`, no `reach`), so the coherence tests pin a branch other than the one served, which is a concrete maintenance cost and keeps Medium.

### Q17. A verb's keyword list lives in five places, six `_keyed_*` functions are identities, and "gate" names three things in one method

Verdict: CONFIRMED WITH CORRECTIONS. Corrected severity: Low (was Medium).

Checks. `_keyed_*` and `_KEYED_CALLS` (`backend.py:151-234`) are new (not on `origin/dev`, EXECUTED). For `mkdir` the keywords appear in `DatabaseStorage.mkdir` (`:1166`), `_keyed_mkdir` (`:192`), `judge_mkdir` (`judgements.py:204`), `MkdirStep` and the frozen fixture (READ). `plain()` is applied at `backend.py:1309` and again in `_keyed_grant` (`:215`), and a third time in `grant_judgement` (`rights.py:1013-1014`) (READ). `restore_rows(authority=authority)` (`:1123`) and `destroy_rows(authority=who)` (`:1154`) sit in adjacent methods (READ). `trash.py` took `judge` while `modes.py:68`, `trash.py:148` (`delete_rows`) and `topology.py:136` keep `gate` (EXECUTED, grep).

Refuting evidence. The six functions are not identities. `_keyed_write(entries=[])` returns `{'entries': [], 'if_vids': None, 'if_absent': False, 'append': False, 'parents': False}` and `_keyed_mkdir(path='/a', bogus=1)` raises `TypeError` (EXECUTED). They fill omitted defaults and refuse unknown keywords before `self._replays.prepare` digests the call (`_prepare_keyed`, `:1718-1725`, docstring "its digests from canonicalized *arguments*"), so an omitted default and an explicit one digest alike; "default the rest to the identity" would break replay matching unless defaults are filled some other way (for example `Signature.bind` plus `apply_defaults`). The rewrite "derive `_ARG_SIGNATURES` ... from the judge functions' own signatures" describes what the code already does: `_ARG_SIGNATURES` is built from `inspect.signature(fn)` of each `_SESSION_JUDGES` entry (`judgements.py:523-528`, READ). "Three different things are called gate" inside one method was not found: `self._gate` and a local `async def gate` meet in `chmod` (`:984-985`), `delete` (`:1069-1071`) and the move/copy method (`:1773-1777`); `self._gate` and `judged.gate` meet in `rmedge`'s `run` (`:1276-1282`); no method holds all three (EXECUTED, grep of `gate` in `backend.py`). The `judge` rename is arguably justified: the trash callback returns `(refusals, plan)`, a different contract from the `gate` callbacks that return `list[ResultError]`. The "three shapes" of `Judged` hold (`list(judged.refusals)` `:986`, `judged.refusals` `:936`, `(judged.refusals, judged.plan)` `:1112`).

Best case for the code (INFERRED). The keyed table is a canonicaliser for replay digests, and a missed keyword surfaces at once as a `TypeError`. It holds against "speculative generality"; the multi-place keyword list and the doubled `plain()` remain as local duplication, hence Low.

### Q18. The sixteen judgement functions are not uniform where they could be

Verdict: CONFIRMED WITH CORRECTIONS (severity only). Corrected severity: Low (was Medium).

Checks (READ). `judgements.py` and `grant_judgement` are new (`git show origin/dev:` fails for `judgements.py`; dev `rights.py` has `grant_refusal` but no `grant_judgement`, EXECUTED). `judge_grant` `:421`, `judge_revoke` `:450`, `judge_set_posture` `:477` each call `grant_judgement` and wrap `() if refusal is None else (refusal,)`. `judge_edit` (`:163`) and `judge_chmod` (`:184`) have the same body but for the rung key and the deleted parameters. `_judge_add_member` (`:123`) and `_judge_remove_member` (`:129`) differ only in the op string. `judge_destroy` (`:391`) takes positional `trash_days`; `admit_op` has a separate `run_destroy` closure (`:554`) and `_ARG_SIGNATURES[op].bind(**arguments)` at `:560` with its result discarded and no comment. `judge_restore` nests `permit` with a parameter `s` inside `check` (`:346-371`). `Judged.gate` is `None` when `_with_gate` fails (`:69-70`), and `backend.py:1279` asserts it. `grant_judgement` (`rights.py:999-1024`) switches on `op: str` and writes `clean_principal = None if principal is None else plain(principal)` twice (`:1013`, `:1019`). Every quote and line number checks out.

Best case for the code (INFERRED). Each judge must keep the uniform outward signature `(session, host, gate_for, who, *, <verb keywords>)` so one table dispatches them and `_ARG_SIGNATURES` can be read off them; per-verb functions keep that shape visible. It holds partly: the repeated bodies are 8 to 12 lines each and sit side by side, so the cost of a change is three adjacent edits rather than a drift risk across files. The discarded `bind` with no comment is the clearest readability defect. Severity is Low by the review's own scale (local readability), not Medium.

### Q19. `_Host` passes an argument to `_read` through a mutable flag on `self`

Verdict: CONFIRMED WITH CORRECTIONS. Corrected severity: Low (was Medium).

Checks. `self._next_read_terminal` is initialised at `host.py:551`, set at `:589` and cleared in `finally` at `:593`, and read and cleared in `_read` at `:623-624` (READ; the review's `:588-593` and `:623-625` are off by one at the edges). `_read` has one call site (`:591`) (EXECUTED, grep). The flag is new: dev's `_read` at `:552` has no such attribute (EXECUTED).

Refuting evidence. No interleaving is possible today: `answer` sets the flag and `await self._read(...)` begins synchronously, reading and clearing it before its first suspension, and the concurrent `wait` tasks in `_answered` (`:456-476`) never read it (READ, INFERRED); the review frames the race as future-only, which is accurate. Best case for the code: two tests on `origin/dev` (`tests/shell/test_host.py:547`, `:587`) monkeypatch `_Host._read` with spies of the form `counted(self, *args)` that take no keywords; a `terminal=` keyword would make them raise `TypeError` (READ). That reason is weak, since the spies need only `**kwargs`. The finding holds, but it is one class, three lines and no present defect: Low by the review's scale.

### Q20. Many new tests pin several behaviours each and say so in their names

Verdict: CONFIRMED. Severity: Medium.

Checks. Rule exists: `context/standards/testing.md:45` "One behaviour per test. If a test name needs "and", split it." (READ). The `ast` script finds 197 test functions whose names are not on `origin/dev`, 74 with `_and_` (EXECUTED; same as the review; the 17 new test files alone hold 129, 44 with `_and_`). `tests/test_cli.py:170` `test_serve_http_flags_key_files_and_python_m_delegation` is 351 lines with 34 asserts, docstring as quoted, and `# 6. Config errors (EX_CONFIG = 78): ...` at `:409`; `tests/mcp/test_serve.py:1188` is 339 lines with 35 asserts; `tests/test_cli.py:583` is 241 lines with 41 asserts (EXECUTED). Numbered comments: `tests/test_cli.py` 16, `tests/mcp/test_inverse.py` 12, `tests/mcp/test_adapter.py` 24, none on dev (EXECUTED). `tests/mcp/test_resources.py` has 2 tests in 440 lines and `tests/mcp/test_tools.py` 1 in 215 (EXECUTED). `_http_client` has the same body at `tests/mcp/test_serve.py:119` and `tests/mcp/test_wire.py:30` (READ). A fifth long test not named by the review: `tests/support/grants_contract.py:1580` `test_admits_agrees_with_each_verb_on_rights`, 340 lines (EXECUTED).

Best case for the code (INFERRED). Bundling shares expensive setup (key files, an ASGI app) and keeps the suite inside its one-minute budget. It does not hold: fixtures share setup without bundling assertions, and names such as `..._defensive_branches_and_missing_extra` name covered lines, not behaviours.

### Q21. In the Rust shell, `ExecFrame.terminal_stage` means two things, the generic executor names one program, and cleanup is repeated on every exit

Verdict: CONFIRMED WITH CORRECTIONS. Severity: Medium (unchanged).

Checks (READ). The field doc at `crates/vfs-shell/src/machine/shell.rs:384-385` is as quoted. `exec_command` takes the field at `machine/exec/command.rs:15`; `exec_simple_inner` computes `terminal_cat` with `name == "cat"` and replaces the field at `:512-521`. `Prog::is_terminal_stage` (`programs/mod.rs:253-256`) documents the second meaning. `lines.rs:42-50` holds the rest of the eligibility rule. `run_stages` takes `top_terminal` (`machine/exec/mod.rs:487`) and `run_pipeline` passes `top` (`:396`). `abort_terminal()` is written at `programs/mod.rs:269`, `:273`, `:284`, `:288` (EXECUTED, grep); `let (open, bytes): (RequestKey, Vec<u8>) = read;` is at `:277` and `RequestKey` is otherwise unused in that file beyond the import at `:31` (EXECUTED). `clear_terminal` and `abort_terminal` in `machine/io.rs` set the same two fields to `None` in opposite order (READ). The field is new (`git show origin/dev:.../shell.rs | grep terminal_stage` is empty), and `"cat"` is the only program-name string compared in `command.rs` (EXECUTED).

Corrections. `mod.rs:269` etc. refer to `crates/vfs-shell/src/programs/mod.rs`, not the `machine/exec/mod.rs` also listed in the Place line. "The seven new `pub fn` on `Hub` have no doc comment" is true (seven added, EXECUTED) but it is the file's convention: on `origin/dev` `io.rs` has 35 `pub fn` on `Hub`, about five with a `///` line (EXECUTED), so that sub-point is not a departure the pull request introduced.

Best case for the code (INFERRED). Reusing the frame field avoids a second field threaded through the same save-and-restore points. It does not hold: after `exec_simple_inner` the field's doc comment is false, which is the misreading the finding names.

### Q22. Three strict base64 decoders and two patterns for one rule

Verdict: CONFIRMED WITH CORRECTIONS. Corrected severity: Medium (was Low).

Checks. `_STD_B64_RE` and `_URLSAFE_B64_RE` at `adapter.py:1251-1252`; the padding expression at `:1407`, `:1423`, `:1441` (EXECUTED, grep); `_decode_strict_standard_b64` `:1411-1426` and `_decode_legacy_urlsafe_b64` `:1429-1449`; `schemas.py:67` `_STRICT_B64_RE = \A[A-Za-z0-9+/=]+\Z` and `_decode_strict_base64` `:638-648` (READ).

Refuting evidence against one detail, and a stronger finding in its place. The review says the two decoders "agree today, by way of the standard library". They do not agree. A probe (EXECUTED) gives: `"QR=="` is accepted by `schemas._decode_strict_base64` as `b'A'` and refused by `adapter._decode_strict_standard_b64` with "non-canonical base64 padding bits"; `"QQ=="`, `"ab=c"`, `"=abc"` and `"YQ==YQ=="` are treated alike. The adapter's canonical pad-bit check is a spec decision for inbound media blocks (`agents/2026-12-10-the-wire-adapter-reads-an-mcp-reply-back-into-an-answer/spec.md:243`, decision 3, option (a) taken), and the schemas decoder, which parses tool-call `data` arguments, does not apply it. Which strings are valid base64 therefore differs by direction, and no spec found declares that the tool-argument path should be lenient (EXECUTED, grep for "non-canonical" over `agents/`). This is the concrete cost of keeping two implementations of one rule, so the severity rises to Medium.

Best case for the code (INFERRED). The decoders serve different surfaces (inbound tool arguments against foreign replies) with different size guards and error wording. It holds for the wording, not for the validity rule.

### Q23. Names that say something other than what the thing is

Verdict: CONFIRMED WITH CORRECTIONS. Severity: Low (unchanged).

Checks. `resources.py:69` `_is_directory(uri) -> MCPError` beside `_not_found`, `_exceeds_budget`, `_unavailable` (READ). `judging.py:118-125` `refused(op, step, verdict, *, answer)` beside `from vfs.results import refused as results_refused` (`:14`); `base.py:2389` calls `refused(...)` and `:2450` `judging.refused(...)` (READ). `decisions.py:28` `log = logging.getLogger(__name__)`, imported by `judging.py:11` as `_log`; every other module on dev and head uses `_log: Final` (EXECUTED, grep). `serve.py:397-398` stores `app` as `self.inner` and `self._app`; `inner` is read twelve times in `tests/mcp/test_serve.py` (EXECUTED). `cli.py:206` strips before comparing with `SYSTEM_NAME`, `:209` does not strip before `ANONYMOUS_NAME` (READ). Abbreviations in `adapter.py`: `blk` 26, `btype` 17, `b_idx` 61, `dec` 23, `err` 21 occurrences, among others (EXECUTED, `grep -cw`).

Corrections. The TypeVar point is refuted: public single-letter TypeVars are the repository convention, with about twenty `T`/`R`/`A`/`K`/`B`/`S = TypeVar(...)` on `origin/dev` (`batching.py:25`, `deadline.py:32`, `backend.py:119`, `results/__init__.py:74`, ...) against one `_M` (EXECUTED, `git grep`). `fb`, `prim` and `sec` are not in `adapter.py` (zero occurrences, EXECUTED); they are in `src/vfs/results/render.py:578-602`. The public `log` in `decisions.py` exists so that `judging.py` logs under the `vfs.decisions` logger that `tests/test_judging.py` captures (`:64` and eight more); `logging.getLogger("vfs.decisions")` would do the same without a public name, so the point stands as naming only.

### Q24. `judging.py`: a stringly typed field, the same log-and-refuse pair written three times, and module-global mutable state

Verdict: CONFIRMED WITH CORRECTIONS. Severity: Low (unchanged).

Checks (READ). `Refusal.failed: str | None` (`judging.py:33`); `_detail_of` compares it with `"raised"`, `"returned"`, `"timeout"` (`:106-115`); `result_errors.py:91` documents the three values in prose. In `judge`, the "timed out" warning plus `Refusal(failed="timeout", ...)` appears at `:64-65`, `:80-81`, `:83`+`:94`; the "raised" pair at `:67-68`, `:73-74`, `:77-78`. `_HELD_LOOP_WARNED: set[str]` is at `:24`.

Correction. The process-wide warn-once is declared intent: the comment above the set reads "Track policy names that have already logged the event-loop-hold warning once per process." The consequence the review names (a second kernel with a same-named policy is not warned) follows from that stated design, so that sub-point is a design note, not a smell the code hides. The other two sub-points hold.

### Q25. Undefined terms, numbered step comments, and missing docstrings on the functions that most need them

Verdict: CONFIRMED WITH CORRECTIONS. Severity: Low (unchanged).

Checks. "Layer 1"/"Layer 2" at `serve.py:16`, `:30`, `:879`, `:892` (EXECUTED, grep). "Step 1" to "Step 3" at `adapter.py:794`, `:808`, `:815`; "Step 1" to "Step 5" at `cli.py:339`, `:420`, `:427`, `:442`, `:448` (EXECUTED). The six longest `adapter.py` functions (`_project_run`, `_project_rows`, `_project_graph`, `_project_grants`, `_from_native_reply`, `_from_foreign_reply`) have no docstring (EXECUTED, `ast`). The `budgets.py` sentence is at `:92` and `:112` and is new (EXECUTED).

Corrections. No cited standard requires a function docstring: AGENTS.md "File organization" asks for a module docstring, and how-we-code.md has no rule requiring docstrings on private functions (READ); the point is a readability judgement, not a broken rule. "Layer 1" is self-describing where it appears ("Layer 1 HTTP middleware rejects ...", `:16`); only "Layer 2" is bare. `_check_open_postures` is 48 lines (`:233-280`), not 50 (EXECUTED). Numbered step comments break no rule in either standard.

### Q26. Small repeated blocks in the remaining new code

Verdict: CONFIRMED WITH CORRECTIONS. Severity: Low (unchanged).

Spot checks (EXECUTED unless marked). `decisions.py:271-301` `in_line`, `within`, `consulting` share one body around one changed field of `CallContext` (READ). `jwt.decode(` twice in `mcp/auth.py`; `split(".", 1)[0]` twice and "invalid database URL" twice in `url.py`; `release_candidate()` seven times in `shell/host.py`; `if self._capture is not None:` twice in `host_components.py`; `Outcome(ops=(op,), errors=list(` five times in `judgements.py` (none in `backend.py`); `answer=Rows[EntryRow]` five times in `base.py` `_read_bounded`. `envelope.py:1021` `_sanitize_bytes` and `ranking.py:45` `_sanitized_for_payload` are new (absent on dev).

Corrections. `src/vfs/mcp/cli.py` has seven `ErrorKind.invalid` refusals, not eight (EXECUTED, `grep -c`). The five `Outcome(ops=(op,), ...)` constructions are all in `judgements.py`, not split with `backend.py`. `schemas._invalid` (`:632`) returns an `Outcome`, while `mcp/cli.py` builds a `Run` row through `refused_line`, so it is not "the same thing" and cannot be reused as is. Sub-claims not spot-checked: the `mounts.py` comprehension, `terminal.py` `release_candidate`/`discard_open`, and the `resources.py` mapping.

### Q27. Sibling modules disagree on small conventions

Verdict: CONFIRMED WITH CORRECTIONS. Severity: Low (unchanged).

Checks (READ). `adapter.py:205-213` (`to_call_tool_result`) and `:1280-1291` (`from_call_tool_result`) raise `TypeError` for a wrong-typed argument; `serve.py:182-190` raises `ValueError` for the same kind of mistake. `serve.py:369` builds `{"kind": "vfs.internal", "message": ...}` by hand beside two siblings built with `classified(...)`. `base.py:58` `from vfs import decisions, judging, steps` with `:63` `from vfs.decisions import Policy, PolicySet` and `:145` `from vfs.steps import STEPS, Mutation`. `cli.py:22-23` puts `if TYPE_CHECKING:` before the first-party imports at `:25-30`, against AGENTS.md "a trailing `if TYPE_CHECKING:` block".

Correction. The how-we-code.md rule quoted ("A constructor argument raises `ValueError` at construction", `:24`) names constructors; `to_call_tool_result`, `from_call_tool_result` and `serve` are functions, so the rule does not decide between the two. `TypeError` for a wrong type is the common choice on `origin/dev` (at least 17 `raise TypeError` sites across ten modules, one already in `adapter.py`, EXECUTED). The inconsistency between siblings is real; the proposed "`ValueError` at both" has no rule behind it, and `TypeError` at both is equally consistent.

### Q28. The new Rust test is one 188-line function that decodes a tuple by position

Verdict: CONFIRMED WITH CORRECTIONS. Severity: Low (unchanged).

Checks. `crates/vfs-shell/tests/statuses.rs` gains 188 lines (EXECUTED, `git diff --stat`); the test runs from `#[test]` at `:116` to `}` at `:302`, 187 lines including the attribute. `reads: Vec<(String, RequestKey, bool)>` at `:122`; positional `.1`/`.2` access appears on 14 lines (EXECUTED); `Some(TerminalSpan {` appears seven times (EXECUTED). The comment opening the second half runs three lines (`:273-275`), against AGENTS.md "Inline comments and comment blocks are 2 lines maximum" (READ). The table's second column `expect_terminal_read` is explained only by the loop at `:294` (READ).

Correction. The 188 is the file's insertion count, not the function's length (187 with the attribute). The more apt rule for "one test for eligible lines, one for disqualified" is testing.md "One behaviour per test", which the finding does not cite.

### Q29. `open_postures` raises where every other storage call returns a row

Verdict: REFUTED (declared intent, and the comparison is false). Final severity: none.

Checks (READ). `backend.py:1400-1404` raises `RuntimeError(refusal.message)` when `ensure_ready()` refuses; `serve.py:255-259` wraps the call in `except Exception` and raises a new `RuntimeError` naming the mount.

Refuting evidence (READ). The shape is specified: `agents/2026-11-25-serve-answers-each-request-under-its-own-authority-and-refuses-an-open-mount/spec.md:86` says the method finishes provisioning "with `await self._host.ensure_ready()` (raising `RuntimeError` if provisioning refuses)", and `:81` says "If any `open_postures()` call raises, abort startup with `RuntimeError` naming the binding path even when `allow_open=True`." The protocol docstring (`storage/protocol.py:693-700`) calls it "Optional startup inspection ... a host-side check and ... not a routed verb or capability", so the verb-answer rule does not bind it; a server refusing to start is an exception by design. "Every other storage call returns a row" is also false: `_rows` (`backend.py:1703-1716`), which `open_postures` and the embed step both use, documents "driver failures escape raw", so driver errors already raise on the sibling paths. Collapsing a classified refusal and a programming error into one exception type is the specified startup behaviour.

## Summary table

| Finding | Original severity | Verdict | Final severity | Reason |
|---|---|---|---|---|
| Q15 `_paths_of` switch closed by an assert | Medium | CONFIRMED WITH CORRECTIONS | Low | `test_paths_and_subtree_of_each_verb` asserts every op is covered, so the assert is not the only guard; the assert rule is about caller input; filter-row list was wrong for Glob and Search |
| Q16 trash `judge` XOR and test-only branch | Medium | CONFIRMED WITH CORRECTIONS | Medium | judge-less branch reached only from four tests is true; the XOR assert is in `restore_rows` only; "return the plan alone" fails because the gate's refusals carry no plan |
| Q17 keyword list in five places, `_keyed_*` identities, three gates | Medium | CONFIRMED WITH CORRECTIONS | Low | `_keyed_*` fill defaults and refuse unknown keywords for replay digests (executed); `_ARG_SIGNATURES` is already derived from judge signatures; no method holds three "gate" meanings |
| Q18 judgement functions not uniform | Medium | CONFIRMED WITH CORRECTIONS | Low | every quote and line holds; duplicates are short and adjacent, and the discarded `bind` is a local readability point |
| Q19 `_next_read_terminal` flag on `self` | Medium | CONFIRMED WITH CORRECTIONS | Low | true, but one class, no reachable race today, and the only reason found (positional test spies) is weak |
| Q20 tests pin several behaviours | Medium | CONFIRMED | Medium | 197 added tests, 74 with `_and_`, the 351-line test and numbered-comment counts all reproduced; testing.md rule exists |
| Q21 Rust `terminal_stage` two meanings | Medium | CONFIRMED WITH CORRECTIONS | Medium | dual meaning, `"cat"` in the executor and four `abort_terminal` exits hold; undocumented `Hub` methods are the file's prevailing convention |
| Q22 three base64 decoders | Low | CONFIRMED WITH CORRECTIONS | Medium | the decoders do not agree: `"QR=="` is accepted by `schemas` and refused by `adapter` (executed), so the duplication already diverges |
| Q23 misleading names | Low | CONFIRMED WITH CORRECTIONS | Low | TypeVar point refuted by repo convention; `fb`, `prim`, `sec` are in `render.py`, not `adapter.py` |
| Q24 `judging.py` string field, repeats, global set | Low | CONFIRMED WITH CORRECTIONS | Low | string field and triple repeats hold; the once-per-process warning is declared in the comment above the set |
| Q25 undefined terms, step comments, docstrings | Low | CONFIRMED WITH CORRECTIONS | Low | facts hold; no standard requires function docstrings or bans numbered comments; "Layer 1" is described where used; 48 lines, not 50 |
| Q26 small repeated blocks | Low | CONFIRMED WITH CORRECTIONS | Low | nine spot checks hold; `mcp/cli.py` has seven invalid refusals, not eight; `schemas._invalid` builds a different type |
| Q27 sibling conventions | Low | CONFIRMED WITH CORRECTIONS | Low | inconsistencies hold; the `ValueError` rule covers constructors only and `TypeError` is common on dev |
| Q28 188-line Rust test | Low | CONFIRMED WITH CORRECTIONS | Low | tuple indexing, seven repeated asserts and the three-line comment hold; the function is 187 lines, 188 is the file's insertion count |
| Q29 `open_postures` raises | Low | REFUTED | none | the spec specifies the `RuntimeError` and startup abort, and the `_rows` siblings also let driver failures escape raw |
