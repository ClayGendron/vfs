<!--
DIÁTAXIS TYPE: Reference (information-oriented)
THE RULE: This is the on-disk/wire CONTRACT. Model it on the SQLite file
format spec: every path segment in a table, every reserved constant explicit,
and for each fixed invariant state WHY it is fixed.
SOURCE TO MIGRATE FROM: docs/index.md "Metadata Namespace"
-->

# Metadata path format

The `/.vfs` directory is each storage's internal tree at the storage seam (holding its per-mount trash view at `/.vfs/trash` and internal view addresses). No face accepts paths beneath a mount's `/.vfs`; callers read, restore, and destroy deleted entries across every mount through the unified `/trash` view at `/trash/<path>`.
