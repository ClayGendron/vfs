# Fixes to make after the re-review and the merge check

This record lists the changes pull request 130 still needs at head `5ddad661`, after [the re-review of the fix commits](2026-12-11-re-review-of-the-fix-commits.md) and [the check of the merge with dev](2026-12-11-check-of-the-merge-with-dev.md). It is the contract the next review reads the fix commits against. Every fix is made test first, on the pull request's own branch, one commit per group.

## What is already closed

R3 (the shell crate's layering test) was closed by `072b00de`, and M1 (the tool-count pin and four uncovered lines) by `5ddad661`; all thirteen CI checks are green on `5ddad661` (EXECUTED, the check runs of that commit). Neither is in this set.

## Decisions

1. Every High and Medium finding that is still open is fixed: R1, M4, R2, M2, M3 and M5.
2. A policy is asked only after the caller's rights pass, on every route. The documentation page for policies states that order, so M2 is fixed in the code and the page is left as it is.
3. The Low findings (R4 to R7, M6, C3 to C6 and the request-authority fallback) are not in this set.

## The fixes

### G1. A trash address shows a policy its original path on every mount (R1, M4)

A trash address under any mount, `/<mount>/.vfs/trash/<rest>`, puts the original path `/<mount>/<rest>` in the step's paths beside the address itself, as the root mount's trash address already does. The mount's trash head comes from the mount route, never from a search for the text `/.vfs/trash/` in a path: a file that merely has that text in its name under a mount with no such head is not a trash address. The bare trash root of a mount is not matched. Nested mounts resolve to the deepest mount. `restore` with `to=` shows the policy the original path of the source and the destination path. Accepted when the probes `r02`, `r02b` and `m01` print no BROKEN line, and tests on a second mount and on a nested mount cover `read`, `stat`, `restore`, `restore(to=)`, and the shell's `cat` and `head`.

### G2. A cross-mount copy asks rights before policy (M2)

A caller with no right on a cross-mount copy gets the refusal the same copy gets inside one mount: `vfs.unauthenticated` for the anonymous caller and `vfs.not_found` for a named caller with no right, never `vfs.permission_denied.policy`. Accepted when the matrix probe `m02` shows no refused mutation whose kind differs from dev's, with a deny-all policy registered.

### G3. `serve()` refuses a keyword it would ignore (R2)

Given a transport value, `serve()` honours every keyword the value does not carry (`tools` is one) and raises for a keyword that the value carries, naming the keyword. Nothing is dropped in silence. The docstring says which keywords belong where. Accepted when the probe `r06` prints no BROKEN line.

### G4. A cut `versions` page resumes where the wire stopped (M3)

When the wire budget cuts a `versions` page, the resume key the caller receives continues from the last version that left on the wire, as a cut listing page does. Accepted when paging a 450-version file through the served tool with `limit=420` returns every version exactly once.

### G5. The policy wiring the merge wrote is pinned (M5)

Policy tests cover `restore(to=)`, `replace=True` and `version=` on every verb that takes them, the cross-mount copy, and the step a policy is shown for `versions`. Accepted when each of the three mutants named in the merge check turns at least one test red: the admit call removed from the `restore(to=)` route, the extra-step flag forced false, and the `versions` step shown with the system authority.
