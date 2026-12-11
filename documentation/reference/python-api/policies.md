# Policies

A [policy](../glossary.md#policy) is a host-written `async` function marked with `@policy`. VFS shows it each [step](steps.md) it is typed for before any storage acts, and the function returns `Decision.allow()` or `Decision.deny(reason)`.

```python
from vfs import (
    AsyncVirtualFileSystem,
    Decision,
    DeleteStep,
    MoveStep,
    policy,
)

@policy
async def contracts_are_frozen(
    step: DeleteStep | MoveStep,
) -> Decision:
    if step.touches("/contracts"):
        return Decision.deny(
            "Contracts are frozen until Friday."
        )
    return Decision.allow()

fs = AsyncVirtualFileSystem(policies=[contracts_are_frozen])
```

- **Annotation selects steps.** A policy typed `Mutation` covers all 16 write-gated verbs (including `chmod`) and adds zero cost on reads. A policy typed for no step VFS shows a policy (such as `AddMemberStep | RemoveMemberStep`) is refused at definition time. A step on a trash address touches the original path as well, on every mount: `/.vfs/trash/contracts/old.md` touches `/contracts/old.md`, and under a mount at `/work`, `/work/.vfs/trash/contracts/old.md` touches `/work/contracts/old.md`. A step on the bare trash root of a mount touches the mount's root as well: `/.vfs/trash` touches `/`, and `/work/.vfs/trash` touches `/work`. A listing there (`ls`, `tree`, `glob`) is therefore judged as the same listing of the mount's root is, and a policy that refuses one refuses the other; a `stat` there touches the root alone, as a `stat` of the root does. Retention `destroy()` is the one exception: its step holds the trash root and nothing else.
- **Policies only narrow.** For mutations, VFS proves rights first using the verb's own judgement (`admits`), narrowing multi-mount batches to admitted mounts; unauthorized calls never reach a policy and answer identically to no-policy execution.
- **Strictest wins, fail closed.** Every matching policy runs sequentially in insertion order; one denial refuses the step and reports every reason. Any raised exception, non-`Decision` return, or timeout (default 10 seconds, `@policy(timeout=...)`) fails closed under `vfs.permission_denied.policy`.
- **System authority is exempt.** Calls made as `Authority.system()` are shown to no policy. A policy reading its own file system must pass `authority=Authority.system()`. `step.authority` distinguishes `Authority.of` from `Authority.on_behalf_of`.
- **Committed keyed resends bypass policies.** A resend of an already-committed keyed call (`request_key=`) returns its stored receipt (`vfs.replayed`) before rights proofs and policies run, without asking policies again.

::: vfs.policy

::: vfs.Policy

::: vfs.Decision
