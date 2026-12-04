# Extglob lists match in time linear in the text

A draft written on 2026-12-04, split from `agents/2026-12-04-extglob-and-regex-match-in-linear-time/spec.md` when that spec was cut to the regular-expression engine. It is not reviewed, and nothing is built.

## The outcome wanted

`shopt -s extglob; [[ $x == *(*(a)) ]]` over 3,000 characters answers as bash answers, and no extglob list makes `[[ == ]]`, `case`, the parameter operators, pathname expansion or `find -name` take more than the pattern's size times the text's length in counted steps.

## The problem

`crates/vfs-shell/src/machine/pattern.rs` sends any pattern holding a list to the memoized walk; `*(...)` and `+(...)` compute reachable ends by calling each alternative for every (from, to) pair, cubic by reading the code and compounding when lists nest; the walk answers no match past 64 list levels or 2,000 frames, which `!=`, `case` and `${x/}` turn into an answer. None of this was counted yet: the first step of the build is to count `*(*(a))`, `+(a|ab)` and `!(a)*` at two sizes on the walk.

## Choices this draft leaves

- `?(...)`, `*(...)`, `+(...)`, `@(...)` compile to sub-programs of the same position list as plain globs (the construction the regular-expression run uses: splits and jumps followed with an explicit stack); the affix cuts on the reversed pattern then need each list reversed too.
- `!(...)` has no such construction: either a run of the list's alternatives from each start over the rest of the text, quadratic, or a complement automaton whose size can grow exponentially in the pattern; bash's own matcher is a backtracking walk.
- The walk stays as the reference, compared on every small extglob pattern as landing 1 compared plain globs.

## One line

Extglob lists join plain globs and regular expressions in costing at most the pattern's size times the text's length.
