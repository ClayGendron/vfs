# An approved `exec` judges each call its script makes

A draft, written on 2026-12-17 against the branch `claude/dreamy-clarke-8bngqn`, whose `src/` and `crates/` are those of spec 5's branch at `e47f0f02`. It is not reviewed, and nothing is built. It is work found while [part 14 of spec 6](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/part-14-a-program-that-needs-an-approval-is-stopped-asked-about-and-continues.md) was written and reviewed ([its review](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/reviews/part-14-spec-review.md), finding H2), and it is a finding against [the job spec](../2026-11-22-a-job-is-interrupted-and-resumed/spec.md), which is a draft and unbuilt. Nothing on this tree is wrong today: the hole opens when the job spec's dispatch of an approved step is built as written.

## The outcome wanted

A policy asks about an `exec` of a stored script. A person approves it. The script then runs, and every verb it makes, and every `exec` it makes of another script, is judged by the policies exactly as it would be had the first `exec` been allowed outright.

`await fs.exec("/w/outer.sh", authority=alice)` returns an interrupted result; `await fs.resume(job_id, True, authority=alice)` returns the run, whose standard error holds `outer.sh: line 2: /w/inner.sh: Refused by a policy: inner.sh may not run (policy no_inner_script)`.

The approval covers the one step that was asked about, the `exec` of `/w/outer.sh`. It covers nothing the script goes on to do.

## What the code does today

- `decisions.within(fs)` (`src/vfs/decisions.py:268-275`) adds the kernel to `inner` of the call context, a context variable. `_admit` skips every policy when the kernel is in `inner` (`src/vfs/base.py:4049`). The mark is inherited by every task and every copied context below the block.
- One caller uses it today: a rewind's batch (`src/vfs/rewind.py:1114`), whose verbs restore files and run no caller's code.
- The job spec dispatches an approved step "inside `decisions.within(fs)` … so the policies the run has just asked are not asked a second time" (`../2026-11-22-a-job-is-interrupted-and-resumed/spec.md:548`). The policy spec names resumed-step dispatch as a use of `within` ([its section 4](../2026-11-22-a-policy-judges-each-step/spec.md), `:226`).
- The ready-made `review` policy of [the ask directory](../2026-12-06-a-policy-may-ask-its-caller-and-a-call-that-names-no-person-fails-instead/spec.md) is typed for a mutation or an `ExecStep`, so an `exec` is a step a person is asked about.
- EXECUTED, [the probe of part 14](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-14/part_14_what_an_exec_run_inside_within_asks.py) and [the probe of its review](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-14-review/review_what_within_lets_pass_and_what_removing_the_kernel_restores.py), on this tree with two policies, one that denies a write to a path holding `secret` and one that denies an `exec` of `inner.sh`:
  - A. An `exec` of `/w/outer.sh`, which runs `/w/inner.sh`, which writes `secret.txt`. Plain: exit 126, the policies asked about both scripts, nothing stored. Inside `within`: exit 0, no policy asked at all, `secret.txt` stored.
  - B. A write made as a task in a copy of a context copied inside `within`: it succeeds with no policy asked.
  - C. The same with the kernel removed from `inner` in the copied context: the write is refused and the policy is asked once.

## The problem

Built as the job spec is written, an approved `exec` runs with every policy off for everything beneath it. A person who answers "yes, run this script" has, without being told, also allowed every write, delete and nested `exec` the script makes, including those a policy denies outright. Stored shell scripts are built on this branch (spec 5 part 8), so the first approved `exec` under the ready-made `review` would run unjudged. A wasiverse program of spec 6 would run the same way.

## Decisions

1. **`within` covers the admission of the dispatched step and nothing a caller's code does beneath it.** For a step that is one verb over files, the two are the same and nothing changes. For an `exec`, the script's and the program's own calls are judged call by call. Reason: an answer is to the step that was asked about; the policy spec's own words for `within` are "internal kernel workflows that invoke public verbs on a caller's behalf after an outer step was already judged", and a script's calls are not the kernel's.
2. **`decisions.outside(fs)` is the inverse of `within`.** A context manager in `src/vfs/decisions.py`, beside `within` and with its shape: it sets the call context with `fs` removed from `inner`, keeps `via` and `consulting`, and resets its token in `finally`. It is not exported from `vfs`. Reason: one named place takes the mark off, as one named place puts it on.
3. **`_exec_core` enters `outside(self)` after the `exec` step is admitted and before any arm runs.** `src/vfs/base.py:3702`. Every arm is covered by the one call: a host tool, a stored shell script, and the arms spec 6 adds (a word, a `#!` script, a stored module, the door). A nested `exec` is admitted in a context without the mark, so it is judged, and enters `outside` in its turn. Reason: the arms are where a caller's code runs; placing the call in each arm, or in spec 6's provider and door alone, leaves the next arm unjudged (finding H2 names the stored shell script).
4. **A host tool's calls through its context are judged as they are today.** Spec 5 part 7 hands a tool the verbs as the caller; outside `within` those calls ask the policies, and decision 3 makes the same true inside it. Reason: a tool is host code, but its calls are made as the caller and are steps of their own.
5. **This lands with the job spec's third landing, which brings the dispatch inside `within`.** Before that landing no `exec` runs inside `within`, and `outside` would have no caller but a test. Where the job spec's third landing does not carry them, the first commit of spec 6's part 14, which is built after that landing, carries decisions 2 and 3, as that part says. Reason: the fix belongs beside the code that opens the hole.
6. **The job spec's sentence at its line 548 is amended** to read: "inside `decisions.within(fs)`, so the policies the run has just asked are not asked a second time about that step; an `exec` leaves `within` before its script or program runs, so every call beneath it is judged". The policy spec's list of uses of `within` gains the same clause. Reason: the two specs are where a builder reads the rule.

## Cost

Nothing is added to a verb call that is not an `exec`. An `exec` sets one context variable and resets it. The calls beneath an approved `exec` each ask their policies, as they would beneath an allowed one: at the reference deployment's 1,500 runs a day that is no new work, since those calls are judged today. No lock, no statement and no row is added.

## Tests

In `tests/test_decisions.py`, beside the tests of `within`:

- `test_outside_removes_the_kernel_from_inner_and_resets_when_its_body_raises`.

In the tests of `exec`, with a policy double that counts its calls:

- `test_an_exec_dispatched_inside_within_judges_each_call_its_script_makes`: an `exec` of a stored script made inside `within`; the script's write that a policy denies is refused; the policy is asked once about the write and not at all about the outer `exec`.
- `test_a_nested_exec_inside_within_is_judged`: the outer script runs a second script a policy denies; the second answers 126 and the policy was asked about it once.
- `test_a_host_tools_calls_inside_within_are_judged`: the same for a tool that writes through its context.
- `test_a_rewind_batch_still_asks_no_policy`: the one caller of `within` today is unchanged, counted.

Each is written and seen failing before decisions 2 and 3 are built; the first two fail today when the `exec` is made inside `within` by the test.

## Scope

In: `outside` in `src/vfs/decisions.py`; its one call in `_exec_core`; the four tests; the two sentences of decision 6. Out: everything else of the job spec; how a wasiverse run is stopped and started again, which is part 14's.

## Not checked

- Postgres: the probes ran on the in-memory storage; the context variable is not an engine matter.
- Whether any other verb than `exec` runs a caller's code beneath its own admission. `cli` is not a step and each verb of a line is judged on its own.

## Choices to confirm

1. **Where the mark is taken off.** Taken: in `_exec_core`, once, for every arm. The other side narrows `within` at the job spec's dispatch, so that it wraps the step's admission alone and never its body; that is the cleaner shape and is the job spec's to take when it is built, and it makes `outside` unnecessary.

## One line

A person's "yes" to an `exec` allows that `exec` and nothing beneath it: `_exec_core` leaves `within` before a script or program runs, so each of its calls is judged.
