# A keyed call sent again is judged by the policies before its stored answer is found

A short spec, written on 2026-12-06 and not reviewed. It records a question found while `agents/2026-11-22-a-policy-judges-each-step/spec.md` (the policy spec) was written against a tree that also holds `agents/2026-11-25-request-key-is-an-argument-of-every-keyed-verb-at-the-router/spec.md` (the request-key spec, on the branch `request-key-is-an-argument-of-every-keyed-verb-at-the-router` at `67a17301`). Neither spec is built. It decides nothing yet; it states the facts and the choices.

## The outcome wanted

A caller that lost the reply to a keyed `move` sends the same call again with the same key and gets the first answer back, whether or not a policy or the caller's rights changed in between.

## When it must be decided

The case cannot arise until a storage declares `replay`, which the stored-answer spec does (the request-key spec's "177-3", its decision 2); a keyed call to any other mount is refused `unsupported` before the policy spec's call site. This spec is decided before the stored-answer spec is built.

## The problem

- The request-key spec promises that "the same call sent again gets its first answer back" (its decision 4), and leaves the answer to the storage, per slice (its decisions 6 to 9). The kernel sends the key only at dispatch.
- The policy spec asks the policies, and for a change first proves the caller's rights with `admits`, after the gate and the replay check and before dispatch (its decisions 8 and 10). A resend is a new verb call, so it is judged again.
- So a call that landed, sent again after a policy began to deny it, or after the caller's grant was revoked, is refused before the storage can return the stored answer. The caller reads "Refused by a policy" or `permission_denied`, and is told nothing changed, when the first call committed. INFERRED from the two specs; nothing is built.
- The same can happen inside the storage today if the storage runs its rights gate before it looks the key up; the order there is the replay storage's spec's (named "177-3" in the request-key spec).

## Choices

1. **Look the key up first.** The kernel asks each mount of the plan for a stored answer under the key before `_admit`; a hit is returned unjudged. It costs one keyed lookup for each keyed call, and returns a past answer to a caller who may no longer be allowed to make the change, which is a read of the past result only.
2. **Judge first, and word the refusal.** A keyed call refused by a policy or a proof carries a datum saying that a call with this key may already have landed, so that the caller reads the row before it acts.
3. **Leave it.** A keyed resend after a change of rule or right is refused, and the caller rereads the file.
4. **Closed: the storage's `admits` answers from a stored answer under the key.** The policy spec sends `admits` the verb's arguments less `request_key` (its decision 8, `_admit`'s step 7, and `agents/2026-12-06-each-changing-verbs-rights-judgement-is-one-function-and-a-storage-answers-admits-with-it/spec.md`, decision 6), so a proof never sees the key and cannot look it up. Opening this choice would mean sending the key to `admits`.

The policy spec takes none of them, since the request key's replay is not built. Its step carries no key (`agents/2026-12-06-each-verb-has-one-step-class-and-the-parameter-table-is-built-from-them/spec.md`, decision 6), so no choice here changes a step.

## One line

A resend with a request key meets the policies and the rights proof before its stored answer, and which comes first is decided before the replay storage is built.
