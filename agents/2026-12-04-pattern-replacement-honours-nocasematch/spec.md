# Pattern replacement honours `nocasematch`

A spec written on 2026-12-04 from the code review of the linear-time matcher (`context/reviews/2026-12-04-the-shell-matches-in-linear-time-code-review.md`, L1). Built on 2026-12-09: `replace` in `crates/vfs-shell/src/machine/expand.rs` takes `nocase`, read from `nocasematch` by the `Replace` operator, and passes it to `Pattern::cut` and `Pattern::find`; `#` and `%` still pass none. Pinned in `the_four_constructs_answer_as_the_manual_says` (`crates/vfs-shell/tests/linear_match.rs`), seen failing first, and by the recorded corpus case `parameter-expansion/replace-folds-case-under-nocasematch`. Run: `cargo test --release -p vfs-shell -p vfs-shell-wasm`.

## The divergence

`shopt -s nocasematch; x=ABC; echo ${x#a} ${x%c} ${x/b/-} ${x//[b]/-}` prints `ABC ABC A-C A-C` in bash 5.2.21 and in the pinned bash 5.3.15 and `ABC ABC ABC ABC` in the shell. bash honours `nocasematch` for `${x/}`, `${x//}`, `${x/#}` and `${x/%}`, and not for `#` and `%`.

## The fix

`replace` in `crates/vfs-shell/src/machine/expand.rs` passes `false` to `Pattern::cut` and `Pattern::find`; pass `sh.options.shopt("nocasematch")` for the four `/` forms only, and add `shopt -s nocasematch; x=ABC; echo ${x#a} ${x%c} ${x/b/-} ${x//[b]/-} ${x/#a/-} ${x/%c/-} ${x##a*} ${x%%b*}`, which bash answers `ABC ABC A-C A-C -BC AB- ABC ABC`, to `the_four_constructs_answer_as_the_manual_says` in `crates/vfs-shell/tests/linear_match.rs`.

## One line

The four replace forms fold case under `nocasematch`, as bash's do.
