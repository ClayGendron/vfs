# A builtin of the shell answers `--version` in its own words

Folded on 2026-12-09 into [the spec for a builtin's own manual](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual/spec.md), whose decision 9 carries this work: `NAME (vfs shell) VERSION`, and a second line `Serves a subset of the options of GNU sed; 'sed --help' lists them.` where the builtin follows another program, with no GNU banner, copyright or version number. Its four choices are taken as recommended. This directory is kept for its history and is not built on its own. The draft follows unchanged.

A draft, written on 2026-12-06 from [the first review](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual-and-is-named-a-builtin/reviews/2026-12-06-spec-review.md) (its finding M3) of the spec for a builtin's own manual, which was cut the same day and whose manuals are now [a spec of their own](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual/spec.md), which leaves `--version` as it is. It is not reviewed, and nothing is built. It was checked against `dev` at `57c61c88`. It is short on purpose: it states the facts and the choices it leaves.

## The outcome wanted

Every builtin of vfs answers `--version` one way, with text written for vfs, and an agent that asks `sed --version` to learn which dialect of `sed` it has gets an answer it can act on.

## Builds on

- **The spec for a builtin's own manual, specified and not built.** It makes every command word of the shell a builtin with a manual, keeps `--version` out of every manual's `Not served` paragraph, and draws the line between interface, which follows GNU's spelling, and prose, which is vfs's own (its decision 1). This spec lands after it or beside it.

## What the code does today

- `sed --version` prints a banner of fourteen lines (`crates/vfs-shell/src/programs/sed.rs:94` to `:107`, READ): `sed (GNU sed) 4.9`, the Free Software Foundation's copyright line, the GPL's licence lines, the names of GNU sed's authors, a line on SELinux, and GNU's home-page, help and bug-report lines. It is GNU sed's own text.
- The seven programs of `pure.rs` refuse `--version` as `option '--version' is not supported` (`pure.rs:253`, `:320`, `:370`, `:496`, `:759`, `:806`, READ); `printenv`'s is at `:759` beside `--null`.
- The other library programs refuse it in their reader's own way, as they refuse `--help` today (`invalid option -- '-'`, `unrecognized option '--version'`), READ from the same readers.
- The nine verbs with no Unix name refuse it as an unrecognized option through `_getopt` (`src/vfs/shell/programs.py:809`, READ).

## The problem

Two things are wrong. `sed --version` prints another project's copyright, licence and authors as if they were this program's, which AGENTS.md's rule against copying prior art forbids, and it claims to be GNU sed 4.9, which it is not. And the other builtins answer one question four ways. An agent or a script that probes a tool's dialect does so by `--version`: a common probe is `sed --version 2>/dev/null | grep -q GNU`, which picks GNU's forms (`sed -i` with no suffix, `-E`) over BSD's. Today that probe succeeds on `sed` and fails on every other builtin.

## Choices to confirm

1. **What a builtin's `--version` prints.** Options: one line in vfs's words, `NAME (vfs) VERSION`, with vfs's release and status 0, for every builtin; that line plus a second saying which GNU program's forms it reads (`reads its options and scripts as GNU sed does`); or a refusal as `option '--version' is not supported` for every builtin, `sed` included. Recommended: the two lines, since the second is the fact a probe needs and the first is true.
2. **What a probe for GNU `sed` sees.** Options: keep the word `GNU` in the answer, as the second line above does, so `grep -q GNU` still succeeds and picks the forms this `sed` serves; or drop it, so the probe falls to BSD's forms, which this `sed` does not all serve. Recommended: keep it, in a sentence that says this `sed` follows GNU's, not that it is GNU's.
3. **Where the text lives.** Options: one function in `crates/vfs-shell/src/programs/mod.rs` that builds the line from the name and the crate's version, used by every reader beside its `--help` branch; or a `const` beside each program. Recommended: one function, since the text differs only by name.
4. **The nine verbs.** Options: the same answer; or none, since they have no GNU counterpart. Recommended: the same first line and no second.

## Not checked

- How often recorded agent lines run `--version`, or probe `sed` for GNU.
- What the corpus image's GNU programs print for `--version`; nothing was run.

## One line

A builtin's `--version` is one line of vfs's own, and `sed`'s says it follows GNU sed without claiming to be it.
