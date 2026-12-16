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
- **Decide on `touches()` or `reach`, never on `paths`.** `step.reach` is every path the step acts on, and `step.touches(path)` reads it. `step.paths`, on the step classes that have it, is the caller's own argument and nothing more: it is `None` on a call that names one path, and it holds neither the original path of a trash address nor a destination, which are in `reach` only. A policy that guards a folder by reading `paths` lets `restore(paths=["/.vfs/trash/contracts/old.md"])` through; the same policy on `touches("/contracts")` refuses it.
- **Policies only narrow.** For mutations, VFS proves rights first using the verb's own judgement (`admits`), narrowing multi-mount batches to admitted mounts; unauthorized calls never reach a policy and answer identically to no-policy execution. A `copy` batch that holds pairs across mounts is narrowed the same way: the step holds the pairs inside each admitted mount and the pairs of each cross-mount group whose proof passed, with the vids required of those pairs, and no path of a pair refused for rights.
- **A copy across mounts is proven and run page by page.** A file `copy` from one mount to another runs in pages, each page a `read` of the source mount and a `write` of the destination mount for the files whose bodies fit 8 MiB together, or for one larger file alone, and rights are checked on every page: the source mount judges each page's read and the destination mount judges each page's write, as that page runs. Before a policy is asked, VFS proves the first page alone, with the copy's sizing read of the sources and the destination's judgement of that page's write, so a caller with no right there reaches no policy. A later page the destination refuses is found after the policy was asked and after the earlier pages landed: those files stay, as they do with no policy, and the answer holds the refusal beside the rows that landed.
- **Strictest wins, fail closed.** Every matching policy runs sequentially in insertion order; one denial refuses the step and reports every reason. Any raised exception, non-`Decision` return, or timeout (default 10 seconds, `@policy(timeout=...)`) fails closed under `vfs.permission_denied.policy`.
- **System authority is exempt.** Calls made as `Authority.system()` are shown to no policy. A policy reading its own file system must pass `authority=Authority.system()`. `step.authority` distinguishes `Authority.of` from `Authority.on_behalf_of`.
- **A rewind with files is shown as ordinary steps.** `session.rewind(before_turn=..., files=True)` shows each policy every batch it will send, as the step of that batch's own verb: a `WriteStep`, a `DeleteStep`, a `RestoreStep` or a `MoveStep`. Every batch is shown before the first change is made, and one denial stops the rewind with nothing put back. So the policy above refuses a rewind that would delete or move anything beneath `/contracts`. The steps are not shown again as the rewind sends them, and the undo a rewind runs after another caller's change stopped it is shown to no policy. A rewind adds no step class.
- **Committed keyed resends bypass policies.** A resend of an already-committed keyed call (`request_key=`) returns its stored receipt (`vfs.replayed`) before rights proofs and policies run, without asking policies again.

::: vfs.policy

::: vfs.Policy

::: vfs.Decision
