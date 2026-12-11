# Steps

A [step](../glossary.md#step) is one verb call that VFS is about to run, frozen after the kernel has checked its arguments and paths. A [policy](policies.md) chooses which steps it sees from its parameter type annotation: `Step` covers every verb, `Mutation` covers the 17 write-gated verbs (including `chmod` and `accept_body`), and each verb has its own step class.

Every step carries `verb`, `paths`, `subtree`, `authority`, `via`, and `touches(path)`. A step on a trash address includes the original path in `paths` so `touches` matches both names, on every mount: under a mount at `/work`, `/work/.vfs/trash/a.md` adds `/work/a.md`. The bare trash root of a mount adds the mount's root path: `/.vfs/trash` adds `/`, and `/work/.vfs/trash` adds `/work`, so a listing there touches what the same listing of the mount's root touches. A `destroy` of the bare trash root, the retention pass, adds nothing. A step made by hand takes the mount route as `mount_of`, a function from a path to the path of the mount that holds it; without it the step is read as one root mount. Batch forms keep their caller-supplied items in `targets` (for the nine batched path verbs), `entries`, `moves`, `copies`, or `edges`, and scoped searches keep their roots in `roots`. `step.authority` distinguishes direct callers (`Authority.of`) from callers acting on behalf of others (`Authority.on_behalf_of`).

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
