# The shell shows read and write from the caller's rights, and `ls -l` prints GNU's mode column

A short spec, written on 2026-12-06 when [the executable-bit spec](../2026-11-22-a-file-carries-its-executable-bit/spec.md) was cut to its first pull request. It is not reviewed, and nothing is built. It is the second cut of that spec: the parts of the draft of 2026-11-22 that need the caller's rights on each row, which the first cut does not compute. It is written out in full before it is reviewed. It serves roadmap story F8 and D66, and it answers the column order that decision 7 of [the spec for the rest of the program table](../2026-12-04-the-shell-runs-the-rest-of-the-program-table/spec.md) waits on.

## The outcome wanted

`test -r f` and `test -w f` say whether a `read` and a `write` of `f` by the caller would pass the gate, as Linux's `access` call answers "may I read or write this". `ls -l` prints GNU's ten-character mode column first, so a caller that reads the columns by position reads them right. `stat -c %A`, `find -perm` and `find -executable` read the same letters, and `chmod -v` and `chmod -c` print GNU's line for a change. A mode shown to a caller never disagrees with what the gate does for that caller.

## Builds on

- The first cut, [the executable-bit spec](../2026-11-22-a-file-carries-its-executable-bit/spec.md), specified and not built: one stored bit, `vfs_entries.executable`, returned as `Observation.executable` by `stat` and `ls`, and carried on the shell's `Stat` and `List` replies (its decisions 1, 5, 18 and 19). This spec is built after it.
- [The rest of the program table](../2026-12-04-the-shell-runs-the-rest-of-the-program-table/spec.md), drafted and not built: its decision 7 widens the `List` reply's entry with the size, `updated_at`, `owner_id` and `version`, and its decision 6 serves `stat -c` with `%n %s %F`. The mode column is placed before its columns.
- The ladder in `src/vfs/ops.py:136-185` and the owner floor in `documentation/reference/access-levels.md`: `read` reads a row, and `contribute`, or ownership of the row, overwrites it.

## What is decided by the first cut

- Read and write are never stored. They are worked out from the caller's rights at the moment of asking, as the draft's decision 2 held.
- The layout of the mode column: GNU's ten characters, first on the line. The first character is `-` for a file and `d` for a directory. In each of the three triplets, `x` is the stored bit for a file, the same in all three, as a mount with no permission bits shows one mode for every class; for a directory, `x` is shown where the caller may list it. `r` and `w` are the caller's, in all three triplets.

## What this spec must decide

1. How the caller's rung on each row reaches the shell. One way is a field on `Observation` that `ls` and `stat` fill from the rung they already judge for each row; another is one `holds` call for each row, which costs a call per entry and is not what `ls -l` may cost (one `List` per directory). The first is expected; its cost on a listing of a directory of thousands of rows is not measured.
2. What `w` means for a directory: `add` beneath it, as Linux's `w` on a directory means creating in it.
3. Whether `find -executable` and `find -perm` are served from the indexed `glob` with the bit as a column, or run as the library's `find`.
4. The text of `chmod -v` and `chmod -c` for a mode whose `r` and `w` letters a `chmod` cannot change.

## Not checked

The cost of a rung for each row of a listing on either engine. Nothing was run for this spec.

## One line

The shell shows `r` and `w` from what the caller may do and `x` from the stored bit, so `test -w`, `ls -l` and `stat -c %A` never show a caller a right the gate would refuse.
