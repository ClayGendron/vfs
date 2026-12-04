# Pattern replacement honours `nocasematch`

A draft written on 2026-12-04 from the code review of the linear-time matcher (`context/reviews/2026-12-04-the-shell-matches-in-linear-time-code-review.md`, L1). It is not reviewed, and nothing is built; the fix changes an answer a line sees.

## The divergence

`shopt -s nocasematch; x=ABC; echo ${x#a} ${x%c} ${x/b/-} ${x//[b]/-}` prints `ABC ABC A-C A-C` in bash 5.2.21 and `ABC ABC ABC ABC` in the shell. bash honours `nocasematch` for `${x/}`, `${x//}`, `${x/#}` and `${x/%}`, and not for `#` and `%`.

## The fix

`replace` in `crates/vfs-shell/src/machine/expand.rs` passes `false` to `Pattern::cut` and `Pattern::find`; pass `sh.options.shopt("nocasematch")` for the four `/` forms only, and add the line above to `the_four_constructs_answer_as_the_manual_says` in `crates/vfs-shell/tests/linear_match.rs`.

## One line

The four replace forms fold case under `nocasematch`, as bash's do.
