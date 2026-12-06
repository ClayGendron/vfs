# A session's own policies are asked after the file system's, and can only add

A short spec, written on 2026-12-06 against `dev` at `57c61c88`, and not reviewed. It holds decision 17 of `agents/2026-11-22-a-policy-judges-each-step/spec.md` (the policy spec) as numbered before that spec's cut of 2026-12-06, which its decision 22, now 17, cut out because no session handle exists on `dev`. It rests on the policy spec being built, and is built with the handle of `agents/2026-11-22-a-session-is-stored-named-and-forked/spec.md` (the session spec), in whichever of the two pull requests lands second. It is written to ruling 3 of `agents/2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md`: only a session is guarded, by `write_guard`; `strict=` is gone.

## The outcome wanted

`fs.session(authority=None, id=None, *, write_guard=True, policies=())` gives a handle whose calls are judged by the file system's policies and then by its own. A session can ask for more review and never for less.

## Builds on

- The policy spec: `Policy`, `PolicySet`, `judge`, `Verdict`, the call context of its decision 4, and `_admit`.
- The session spec's decisions 2 to 4: the handle, its slot `_policies`, and the refusal "policies are not served yet" that this spec removes. That spec still writes `strict=True` in its signature; ruling 3 replaces it with `write_guard=True`, and this spec uses that name.
- `agents/2026-12-06-a-policy-may-ask-its-caller-and-a-call-that-names-no-person-fails-instead/spec.md`, for `fs._chosen` and `decisions.guarded`, which this spec extends to the context's policies.

## Decisions

1. **The handle's policies.** `fs.session(..., policies=[...])` builds one `PolicySet` with `decisions.policy_set(policies, beside=registry)`, with the policy spec's `TypeError` for an item that is no `Policy`. It does no I/O. `session.policies` returns them in order, as a tuple. They are code, and are not stored with the session.
2. **How they reach the call site.** `CallContext` gains `policies: PolicySet | None = None`. Each verb the handle forwards, and its `cli`, runs inside `decisions.with_policies(that_set)`. A handle given none enters nothing. The guarded router sits between the handle and the kernel and runs inside the same context.
3. **The order and the union.** At the call site the policies asked are the file system's in order, then the session's that are not equal to one already there. A policy in both is asked once, in the file system's place. `Verdict` gains `of_session: tuple[str, ...] = ()`, the names that came from the context, which the job spec stores on a job.
4. **One name, one policy.** `fs.session` raises `ValueError` when a policy it is given shares a name with a different one in its own list or in the file system's registry. A clash that appears later, because a policy was added to the file system afterwards, refuses the step before any policy is asked, with `data["failed"]` of `"duplicate"` and the detail `two policies are named <name>, so the step was refused`.
5. **No subtraction.** A handle has no `add_policy` and no `remove_policy`, and nothing it carries can take a file system's policy out of the asking.

Reason: the session law rules that a session never widens itself, and the same holds for review.

## Cost

One context set and reset per forwarded call when the handle has policies, and nothing when it has none. `policy_set` keeps its last results by the tuple it was given, so a handle made at the top of every request with the same policies builds the set once.

## Tests

In `tests/test_decisions.py`: the union's order and the policy in both asked once; a name clash at `fs.session` raises; a clash made later refuses with `"duplicate"` and 0 policy calls. In the session spec's tests: a handle with one denying policy refuses a write the plain kernel allows, and a bare `fs.cli` line is judged by the file system's policies alone.

## Scope

One pull request, the second of the policy spec and the session spec's handle to be built. The rule that a job its session's policies judged is resumed through a handle with policies of the same names is the job spec's decision 33.

## Not checked

- Whether the session spec, once rewritten to ruling 3, keeps `policies=()` as the last keyword of `fs.session`.

## Choices to confirm

None beyond the policy spec's.

## One line

A session's handle carries policies of its own, asked after the file system's and never in place of them, under `write_guard` and not `strict`.
