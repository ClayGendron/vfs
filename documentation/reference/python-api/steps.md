# Steps

A [step](../glossary.md#step) is one verb call that VFS is about to run, frozen after the kernel has checked its arguments and paths. A [policy](policies.md) chooses which steps it sees from its parameter type annotation: `Step` covers every verb, `Mutation` covers the 17 write-gated verbs (including `chmod` and `accept_body`), and each verb has its own step class.

Every step carries `verb`, `reach`, `subtree`, `authority`, `via`, and `touches(path)`. `reach` is every path the step acts on. A step on a trash address includes the original path in `reach` so `touches` matches both names, on every mount: under a mount at `/work`, `/work/.vfs/trash/a.md` adds `/work/a.md`. The bare trash root of a mount—and its parent `/.vfs`, which holds the trash head—adds the mount's root path: `/.vfs/trash` and `/.vfs` add `/`, and `/work/.vfs/trash` and `/work/.vfs` add `/work`, so a listing or search there touches what the same operation on the mount's root touches. A `destroy` of the bare trash root, the retention pass, adds nothing. A `TraverseStep` sets `subtree=True` and adds each seed's mount root to `reach` whenever the walk can leave the seed's subtree (anything other than `method="outbound"` with `edge_types=("fs",)` alone). A step made by hand takes the mount route as `mount_of`, a function from a path to the path of the mount that holds it; without it the step is read as one root mount. A step's other fields keep the names and the types of its verb's parameters. Batch forms keep their caller-supplied items in `paths` (for the nine batched path verbs), `entries`, `moves`, `copies`, or `edges`, and scoped searches keep their roots in `paths`. **A policy decides on `touches()` or `reach`, never on `paths`.** `paths` holds the caller's own argument and nothing more: it is `None` on a call that names one path, and a step class whose verb takes no `paths` has no such field. The original path of a trash address and a destination, of a `move`, a `copy` or a `restore` with `to`, are in `reach` only, so a policy that guards a folder by reading `paths` lets them through. A field that takes one of a fixed set of words is typed as the verb's parameter is: `GlobStep.case_mode` is a `CaseMode`, `GrepStep.output_mode` a `GrepOutputMode`, `GlobStep.kind` an `ObjectKind`, `GrantStep.level` a `GrantLevel`, `SetPostureStep.posture` a `Posture`, and `MkedgeStep.provenance` an `AuthoredProvenance`. `step.authority` distinguishes direct callers (`Authority.of`) from callers acting on behalf of others (`Authority.on_behalf_of`).

A rewind that puts a session's files back has no step class of its own. Each batch it will send is shown as the ordinary step of its verb, before anything changes, as [Policies](policies.md) says.

```python
from vfs import (
    DeleteStep,
    EditStep,
    Line,
    MoveStep,
    Mutation,
    Step,
)
```

::: vfs.Step

::: vfs.Mutation

::: vfs.Line

::: vfs.ReadStep

::: vfs.WriteStep

::: vfs.EditStep

::: vfs.DeleteStep

::: vfs.RestoreStep

::: vfs.DestroyStep

::: vfs.AcceptBodyStep

::: vfs.StatStep

::: vfs.VersionsStep

::: vfs.MkdirStep

::: vfs.MkedgeStep

::: vfs.RmedgeStep

::: vfs.MoveStep

::: vfs.CopyStep

::: vfs.ChmodStep

::: vfs.LsStep

::: vfs.TreeStep

::: vfs.GlobStep

::: vfs.GrepStep

::: vfs.SearchStep

::: vfs.TraverseStep

::: vfs.ExecStep

::: vfs.GrantStep

::: vfs.RevokeStep

::: vfs.GrantsStep

::: vfs.SetPostureStep

::: vfs.AddMemberStep

::: vfs.RemoveMemberStep
