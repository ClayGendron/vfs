# A policy is shown the objects the storage is handed

A draft, written on 2026-12-12. It is not reviewed and nothing in it is built. Checked against the branch `policy-allow-deny-and-mcp-serving` of pull request 130, at the commit that adds this file. It records a class of fault found by the last check of that pull request and not closed there, because closing it is a design choice.

## The outcome wanted

A policy judges the same paths the storage is handed, whatever object the caller passed. An argument that is a subclass of `str`, `Path`, `list` or `TwoPathOperation` gives a caller no way to have a policy judge one path and a route reach another.

## Builds on

- [A verb's arguments are stated once](../2026-12-12-a-verbs-arguments-are-stated-once/spec.md). Its choice (a), a step built once and routed, closes this fault by construction; its choices (b) and (c) leave it open.
- [A policy judges each step](../2026-11-22-a-policy-judges-each-step/spec.md), built on the branch, for what a step and a policy are.
- Pull request 130 must land on `dev` first; this work is a branch off `dev` after it.

## Terms

- Step: the frozen record of a verb call that a policy is shown (`src/vfs/steps.py`).
- Route: the kernel code that resolves a verb's arguments and hands them to a storage (`src/vfs/base.py`).
- Lying object: an instance of a subclass of a built-in or of a vfs type whose overridden method answers differently from the object's own data, or differently on two calls.

## What the code does today

A verb gates its arguments, then two readers resolve the caller's objects separately. The step is built from the call dict by `steps.build`, which resolves each path argument with `resolve_path` (`_canonical_path`). The route resolves the same objects again with `resolve_path`, with the verb's own mutation rule. `resolve_path` passes an instance of `Path` through unchanged and normalises any other `str` with `str` methods, `split` among them (`src/vfs/paths.py`).

Two resolutions of one mutable or overridable object can differ. `probes-review-6/y01_objects_that_lie_about_themselves.py` in [the review work directory](../2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/README.md) runs each verb as a named caller under a policy that denies whatever touches `/secret.txt`, and prints for each lying object whether the storage reached the secret (EXECUTED at the commit that adds this file: 32 lines print `leak=True`, two of them the `cwd` of `exec`, where the step and the storage agree).

| Lying object | Verbs where the storage reached the secret |
|---|---|
| A `str` subclass whose `split` answers differently inside `steps.py`, or on its first call only | `read`, batch `read`, `write`, `edit`, `delete`, `move`, `copy` (source and destination), `ls`, `glob`, `grep`, `mkedge`, `exec` |
| A `Path` subclass made with the unchecked brand constructor, with a lying `__eq__` and `startswith` | `read`, batch `read`, `write`, an `Entry` of a batch `write`, `edit`, `delete`, `move`, `ls`, `grep`, an `Edge` of a batch `mkedge`, `exec` |
| A `list` subclass whose `__iter__` answers differently inside `steps.py` | batch `read`, batch `edit`, batch `delete`, `grep` |
| A `TwoPathOperation` subclass with a lying `src` | batch `copy` |

What does not leak (EXECUTED, same probe): a `str` subclass that overrides `__str__`, `__eq__`, `__hash__`, `startswith`, `__iter__`, `__len__`, `__getitem__`, `encode`, `casefold`, `lower`, `__format__`, `strip`, `__contains__` or `endswith`; a generator for a batch; a list that lies only after its first pass; a tuple subclass for a pair; a list subclass or generator of pairs, since pairs are read once and stored back.

Two of these were closed in pull request 130, on the `__str__` override alone: a step resolved `str(value)` and the edges route resolved `str(edge.source)`, each where the other resolved the value itself. Both now resolve the value itself, held by `tests/base/test_policies.py`, the tests named `whatever_str_says`.

## The problem

Who can do it. Only a caller in the same process can build a lying object. An MCP tool argument is JSON and arrives as an exact `str`, `list` or `dict`; the command line passes exact strings (INFERRED from the transports; no end-to-end run was made).

What it gains. A caller in the same process passes its own `authority`, and a policy is not consulted for the system authority (`src/vfs/base.py`, `_admit`, `if who.is_system`). Such a caller gains nothing it could not have by passing `Authority.system()` (READ). The rights check reads the route's resolved plan, so it judges what the storage is handed (INFERRED; not probed).

Why it is still a fault. A policy is written to judge what a call will do. A host that forwards a caller's object to a verb under a caller's authority, and trusts its policies, is shown something else. No host in this repository does so; a third-party host could.

## Decisions

1. The fault is recorded and not closed in pull request 130. Reason: every point fix removes one override and leaves the class, and the fixes that close the class change where arguments are read, which is the subject of the spec this one builds on.
2. The severity is Low. Reason: the two paragraphs above.

## Tests

None is added by this spec. A build adds, for each row of the table above, a test that the call is refused with `policy_denied` or that the storage is handed the path the policy was shown, and it keeps the probe's lines as the list of objects to cover.

## Scope

In, under either choice below: `src/vfs/steps.py`, `src/vfs/base.py`, `src/vfs/params.py`, `src/vfs/paths.py`, `tests/base/test_policies.py`. Out: the transports, which hand exact types already.

## Not checked

- `rmedge` with a lying `Path` in an `Edge`, the `if_vids` mappings, `tree`, `stat`, `search`, `versions`, `restore` and `destroy` were not probed.
- No run was made through MCP or the command line to show that a lying object cannot arrive from outside the process.
- The cost of choice (2) on a 10,000-entry batch was not counted.

## Choices to confirm

1. The step is built from the values the route resolved. One resolution, read by both. It is choice (a) of the spec this one builds on, with that spec's four changes of behaviour and its cost of one step a call.
2. The gate turns each argument into an exact type once: `str.__str__(value)` for a `str` that is not exactly `str`, a fresh resolution for a `Path` that is not exactly `Path`, `list(value)` read once for a batch, and a plain `TwoPathOperation` for each pair; the step and the route then read the gate's values and never the caller's objects. What it changes: nothing for a caller that passes exact types. What it costs: one pass over each batch at the gate, which the routes already make.
3. Nothing is built, and the reference page for policies says that a policy's guarantee holds for arguments of the exact declared types.

The recommendation is (2) if the spec this one builds on is ruled (b) or (c), and nothing further if it is ruled (a).

## One line

A caller in the same process can pass an object that answers one way to the policy and another way to the route; pull request 130 closed the `__str__` case, and the rest waits for a choice between reading arguments once and saying the guarantee covers exact types only.
