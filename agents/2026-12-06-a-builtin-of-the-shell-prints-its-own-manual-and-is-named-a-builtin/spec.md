# A builtin of the shell prints its own manual and is named a builtin

A draft, written on 2026-12-06 from two rulings of that day. It is not reviewed, and nothing is built. The facts were probed on the branch `the-rulings-of-2026-12-05-are-written-into-their-specs`, built on `dev` at `64179203`. It is short on purpose: it states the rulings, the facts that show the work, and the choices it leaves.

## The outcome wanted

`type grep` prints `grep is a shell builtin`, and `command -v grep` prints `grep`. `grep --help`, `sort --help` and `cat --help` each print that command's manual and exit 0. `help` lists every builtin of the shell, and `help sort` prints the same manual. `ls /.vfs/bin` shows no `grep`.

## The rulings

1. **Ruled on 2026-12-06: the verbs are the file system API, and a command word in a line is not a program** (ruling 1 of [the spec for `exec`](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md)). A command word is a spelling of a verb or a text utility of the shell.
2. **Ruled on 2026-12-06: `/.vfs/bin` holds only what `exec` runs** (its ruling 7). `type grep` answers "grep is a shell builtin", as bash answers for `cd`, and the builtin's own `--help`, or `help NAME`, prints its manual. A manual file for every command word in `/.vfs/bin`, and a second served directory of manuals, were offered and not taken.

## What the code does today

Run on 2026-12-06 through `fs.cli`, as a named caller on an open file system:

| The line | Its answer |
|---|---|
| `type grep`, `type sort`, `type search` | `grep is /usr/bin/grep`, `sort is /usr/bin/sort`, `search is /usr/bin/search`, each a path that does not exist |
| `type cd` | `cd is a shell builtin` |
| `search --help` | its usage, status 0 |
| `grep --help` | status 2, `grep: unrecognized option '--help'`, then "Try 'grep --help' for more information." |
| `cat --help`, `sort --help` | status 1 and 2, `invalid option`, then "Try '... --help' for more information." |
| `help` | status 1, `help: not supported in this shell` |

So `search` prints a manual, as the reference says each of the nine verbs with no Unix name does, which was run for `search` alone. Of the shell's own module `grep`, `cat` and `sort` were run: each printed no manual and told the caller to try the option it refused. The other twenty names were not run. `which` names `/usr/bin/NAME` for every name the shell runs (`documentation/reference/shell.md`, "The Programs").

## What this reverses

- **The program-directory spec.** [It](../2026-11-25-the-router-serves-the-program-and-skill-views-and-resolves-a-name-by-the-index/spec.md) has `cat /.vfs/bin/grep` read a shipped manual and `command -v grep` print `/.vfs/bin/grep`. Under ruling 2 a builtin is at no path and prints its own manual.
- **The shell reference.** `documentation/reference/shell.md` lists the spellings of verbs and the text utilities under "The Programs" and says `which` names `/usr/bin/NAME`.
- **The rule that the shell answers as bash does, in one place.** Bash on Linux answers `type grep` with a path, since `grep` is a file there. Here `grep` is a verb, and the truthful answer is the one bash gives for its own builtins.

## Not checked

- What an agent does when `which grep` or `command -v grep` prints a bare name and no path. Recorded shell lines were not searched for the idiom `if command -v X >/dev/null`, which a bare name satisfies.
- How long the manuals are, and what they add to the shell's module and the wheel.
- Whether `man NAME` is typed often enough to answer as `help NAME` does.
- Nothing was prototyped.

## Choices to confirm

1. **`which NAME` for a builtin.** Recommended: nothing printed and status 1, as `which` gives for a builtin that has no file, with `type` and `command -v` as the truthful forms. The other side keeps printing a path so that an agent's habit of `which grep` succeeds, and the path is then one nothing can read.
2. **Where a manual's text lives.** Recommended: beside each builtin's code, printed by `--help` and by `help NAME`, in GNU's layout of a usage line, a description and the options served. A form GNU knows and the shell does not serve is listed as not served.
3. **`man`.** Recommended: `man NAME` prints what `help NAME` prints.
4. **The word for these in the documentation.** Recommended: "builtin" for both kinds, with "spelling of a verb" and "text utility" where the difference matters, and "program" kept for what `exec` runs.

## One line

A command word of the shell is a builtin and says so: `type` names it one, `--help` and `help` print its manual, and `/.vfs/bin` lists only what `exec` runs.
