# The builtins of bash print their manuals through `help` and `--help`

Folded on 2026-12-09 into [the spec for a builtin's own manual](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual/spec.md), whose decisions 13 to 15 and part C carry this work: a manual for each builtin of bash, its keywords and the refused words, and `--help` with status 2. Its three choices are decided there: a refused word gets a short manual that says why and what to type instead (choice 1, widened); the keywords that open a construct get manuals (choice 2); `help -d` and `-s` are served, and `-m` with them (choice 3). This directory is kept for its history and is not built on its own. The draft follows unchanged.

A draft, written on 2026-12-06 when [the spec for the shell's builtins](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual-and-is-named-a-builtin/spec.md) was cut to one pull request. That spec was cut again the same day into a spec that names a command word a builtin and [a spec that prints a builtin's manual](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual/spec.md); "the first spec" below is the second of those, and its decision numbers are cited. It is not reviewed, and nothing is built. It was checked against `dev` at `57c61c88`. It is short on purpose: it states the work that spec leaves, the facts that show it, and the choices it leaves.

## The outcome wanted

`help cd` prints a manual for `cd` in the layout of decision 1 of the first spec, and `cd --help` prints the same manual with status 2, as bash's builtins answer `--help`. `help` lists every builtin of the shell with the first line of its description, and its second list, the builtins of bash with no manual here, is empty.

## Builds on

- **The first spec, specified and not built.** It holds the layout (its decision 1), the lookup `programs::manual_of` (its decision 4), `help` and its listing (its decisions 7 and 8), the manuals of `help`, `type` and `command` (its decision 11), and the line between interface and prose that keeps bash's text out of a manual (its decision 1). This spec lands after it.
- **The shell machine, built on `dev`.** `BUILTINS` holds 61 names (`crates/vfs-shell/src/machine/builtins.rs:21`, READ). After the first spec, 58 of them have no manual.

## What the code does today

- `cd --help` prints `cd: --help: No such file or directory` with status 1, and `type --help` prints `type: --help: not found` (run on 2026-12-06 by [the probe](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual-and-is-named-a-builtin/probes/what_the_shell_answers_today.py) both specs share, EXECUTED).
- Twelve of the 58 are refused when the line is parsed, each with a reason (`crates/vfs-shell/src/syntax/parser.rs:19`, READ): `eval`, `source`, `.`, `exec`, `trap`, `jobs`, `fg`, `bg`, `disown`, `suspend`, `alias` and `unalias`. Nine more answer `not supported in this shell` (`builtins.rs:338`, READ): `enable`, `bind`, `complete`, `compgen`, `compopt`, `history`, `fc`, `ulimit` and `logout`, as `help` does until the first spec lands; `kill` answers that signals are not supported (`builtins.rs:258`).
- Bash's own help texts are under bash's license and are not copied; the bash-refusals spec's decision 10 already says `help` prints the shell's own text for that reason.

## The work

- A manual for each of the 58, in the first spec's layout and in vfs's own words, beside the builtin's code in `builtins.rs` or the module that runs it, reached through `builtins::manual`.
- Each builtin of bash prints its manual when its first word is `--help`, with status 2, as bash and brush answer it.
- The tests of the first spec that count the listing change: the second list is empty, and the first holds every name of `BUILTINS`.
- `documentation/reference/shell.md` drops its sentence that bash's builtins have no manual here.

## Cost

Text only: about 58 manuals of 0.3 to 3 KB in the module's read-only data, no request and no verb.

## Choices to confirm

1. **A builtin refused at parse or not supported.** Options: a manual of one line, the refusal's reason as the shell prints it; a full manual that says it is refused; or no manual and a line in the listing. Recommended: the one-line manual, which tells an agent why without teaching a form it cannot use.
2. **The keywords of bash** (`if`, `for`, `case`, `[[`, `((`, `function`), which bash's `help` also documents. Options: manuals here; or left out, as `help if` answers in the first spec. Recommended: manuals here, since an agent asks `help [[` as often as `help test`.
3. **`help -d` and `help -s`.** Once every builtin has a manual, both are one line read from it. Options: serve them; or leave them refused. Recommended: serve them, which is additive.

## One line

Every builtin of bash prints its own manual through `help NAME` and `NAME --help`, so `help` lists no builtin without one.
