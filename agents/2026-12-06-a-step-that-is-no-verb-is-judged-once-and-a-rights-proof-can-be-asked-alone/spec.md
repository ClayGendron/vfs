# A step that is no verb is judged once, and a rights proof can be asked alone

A short spec, written on 2026-12-06 against `dev` at `57c61c88`, and not reviewed. It holds decisions 23 and 24 of `agents/2026-11-22-a-policy-judges-each-step/spec.md` (the policy spec) as numbered before that spec's cut of 2026-12-06, which its decision 22, now 17, cut out because their one caller is the rewind. It rests on the policy spec being built, and is built in one pull request with `agents/2026-11-22-a-rewind-puts-a-sessions-files-back/spec.md` (the rewind spec, decisions 9 and 13). The full text of both decisions was written in the policy spec's draft of 2026-11-22, which git holds at `2a3aacfa` under the same path.

Superseded on 2026-12-13, and nothing of it is to be built: [part 10 of spec 4](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/part-10-a-rewind-with-files-puts-back-every-file-the-session-changed-in-the-removed-turns-all-or-nothing-only-where-nobody-else-changed-it-and-a-preview-reports-the-same.md), which replaces the rewind spec's decisions 5 to 18, shows each batch of a rewind to the policies as its own verb's step before the first step is sent, so that a policy typed for a verb is asked, and proves each batch with `admits_refusal`, which `dev` already holds (`src/vfs/mounts.py:420`). Its review found that one `RewindStep` would let a rewind pass a policy typed for `delete` or `move` unasked.

## The outcome wanted

A rewind that puts a session's files back is shown to the policies as one step, `RewindStep`, judged once before any file is put back, and each batch of its plan is proven against the caller's rights first, so that nobody is asked about a file the session may not change.

## Builds on

- The policy spec: `Step`, `Mutation`, `STEPS`, `_admit`, `admits`, `decisions.within` and the call context.
- `agents/2026-12-06-a-policy-may-ask-its-caller-and-a-call-that-names-no-person-fails-instead/spec.md`, for `fs._chosen`, `from_payload` and the interrupted outcome a rewind may meet.
- The session spec's key and the turn spec's turn number, which `RewindStep` carries.

## Decisions

1. **`RewindStep(Mutation)`** with `verb = "rewind"` and four fields, `before: str`, `session_key: int`, `turn_number: int` and `through: int`. Its `paths` are every path the plan would change, its `subtree` is false, its `authority` the session's, its `via` `None`. It has no row in the parameter table.
2. **`STEP_CLASSES: Final[dict[str, type[Step]]]`** holds the 25 verb classes and `RewindStep`, keyed by `verb`. `STEPS` stays the 25, keyed by `Op`, since the table is built from it. A policy's `covers` and `from_payload` read `STEP_CLASSES`.
3. **`await fs._ask(step) -> Result | None`** judges a step built outside a call site: `_admit`'s steps 1 to 6 and 8, with no rights proof, since a step that is no verb has no gate to run. It is kernel-private.
4. **`await fs._proof(verb, /, *, authority, **arguments) -> Result`** calls the public verb inside `decisions.proving(self)`, a fourth mark of the call context, `proving: frozenset[object]`. With the mark set for this kernel, `_admit` asks no policy, asks each mount the call reaches for `admits` whether or not a policy is typed for the verb, and returns the refusals merged as the verb would merge them, or a result with the verb in `ops` and nothing else. Nothing is dispatched. The gate still runs first. For the system authority, and for a verb that is no `Mutation`, it returns the empty result at once.
5. **Batches run inside `within`.** The rewind's batches, once `_ask` has allowed the step, run inside `decisions.within(fs)`, so their verbs are not judged again. The storage still judges every batch's rights.

Reason: the step classes are the one place that says what a policy can be shown, and a rollback of 300 files that met the policies as 300 writes would be 300 questions with the files half put back between them.

## Cost

A proof is the policy spec's: 4 read statements for a batch by a named caller with cached rights, for each mount the batch reaches, chunked by `membership_budget`. One `_ask` for each rewind.

## Tests

`RewindStep` is in `STEP_CLASSES` and not in `STEPS`, and a policy typed `Mutation` covers it while one typed `DeleteStep` does not. `_proof` under a named caller with no right returns the storage's refusal with 0 dispatches and 0 policy calls; for the system authority it issues 0 statements. A rewind's batches under a `Mutation` policy call the policy once in all.

## Scope

One pull request with the rewind spec.

## Not checked

- Nothing was probed for this spec. The rewind spec is not built, and its fields are read from its text.

## Choices to confirm

None beyond the policy spec's.

## One line

A rewind is one step of its own class, judged once by `_ask` after each batch is proven by `_proof`, and built with the rewind spec.
