# Extglob lists and `=~` match in time linear in the text

A draft written on 2026-12-04 as landing 2 of `agents/2026-11-21-the-shell-matches-in-linear-time/spec.md`, whose landing 1 made plain globs linear. It is not reviewed, and nothing is built.

## The outcome wanted

`shopt -s extglob; [[ $x == *(*(a)) ]]` over 3,000 characters and `[[ $x =~ ^a*$ ]]` over 5,000 answer as bash answers them, and no extglob list or extended regular expression makes the shell's matcher take more than its size times the text's length in steps.

## The problem

Extglob: `pattern.rs` still runs a pattern with a list through the memoized walk; `*(...)` and `+(...)` compute their reachable ends by calling each alternative for every (from, to) pair, which is at least cubic and compounds when lists nest, and the walk answers no match when it passes 64 list levels or 2,000 frames, which `!=`, `case` and `${x/}` turn into an answer. `=~`: `regex.rs` counts 2n+5 walk steps for `^a*$` over n `a` (2,005 at 1,000), so its work is linear, but it stacks one frame per matched character and ends at 4,000 characters with status 2 and "too complex"; in a debug test thread the native stack overflowed at 2,000 characters before that limit.

## A divergence found beside it

`${x/pat/rep}` and its `//`, `/#` and `/%` forms ignore `nocasematch`, which bash 5.2 honours for them and not for `#` and `%`: `shopt -s nocasematch; x=ABC; echo ${x#a} ${x%c} ${x/b/-} ${x//[b]/-}` prints `ABC ABC A-C A-C` in bash 5.2.21 and `ABC ABC ABC ABC` in the shell (`context/reviews/2026-12-04-the-shell-matches-in-linear-time-code-review.md`, L1). The base passed `MatchOptions::default()` to `replace` and landing 1 passes `false` to `cut` and `find`, so no answer changed there. The fix passes `sh.options.shopt("nocasematch")` into `replace` for the four `/` forms only, with the line above as its test.

## Choices this draft leaves

- `@(...)`, `?(...)`, `*(...)`, `+(...)` compile to the same position-set run as plain globs, with each list as a sub-automaton (Thompson construction); `!(...)` has no such construction and needs either a per-start run of its alternatives over the remaining text, quadratic, or a complement construction whose size can grow exponentially in the pattern.
- `=~` as a Pike simulation of the same tree with POSIX leftmost-longest group rules, which differ from leftmost-first in subgroups; the subgroup answer bash gives through glibc must be pinned case by case.
- Back-references: glibc's ERE accepts `\1`, and the parser today reads `\1` as the character `1`; whether to add them (a backtracking engine only for an expression that holds one) is a separate decision.
- `grep` and `sed` share the regex engine and gain the same change.

## One line

Extglob lists and `=~` join plain globs in costing at most the pattern's size times the text's length.
