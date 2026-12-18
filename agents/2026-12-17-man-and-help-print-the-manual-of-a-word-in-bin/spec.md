# `man` and `help` print the manual of a word in `/bin`

A draft, written on 2026-12-17 against the branch `claude/dreamy-clarke-8bngqn`, whose `src/` and `crates/` are those of spec 5's branch at `e47f0f02`. It names no wasiverse commit; its claims about wasiverse were read on 2026-12-18 against wasiverse on `wasiverse-build` at `75c8eeb`, 266 commits after the `b79f2eb` its parent part 7 was checked against, by reading alone; no probe was run, and the text has not been reviewed since. It is not reviewed, and nothing is built. It is work found while [part 7 of spec 6](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/part-7-every-wasiverse-word-is-listed-in-bin-with-its-manual.md) was written and reviewed, and it is outside that spec's parts. Part 7 does not wait for this: a word's manual is reached by `cat /bin/<word>` and `<word> --help`.

## The outcome wanted

`man jq` and `help jq` print the manual `cat /bin/jq` prints, for a wasiverse word and for a host's tool, where today each says no manual exists.

How it is seen:

```
$ man jq          # today: "No manual entry for jq", status 16
$ help jq         # today: "no help topics match `jq'.  Try `help' to list the builtins.", status 1
```

## What the code does today

Read at `e47f0f02`; the two answers are EXECUTED for a host's tool by part 7's probe, [what each face of bin answers today](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-7/part_7_what_each_face_of_bin_answers_today.py).

- `man NAME` prints what `manual_of` answers and, for a name it does not know, "No manual entry for NAME" with status 16 (`crates/vfs-shell/src/programs/man.rs:24-31`).
- `manual_of` knows only the shell's own names: its commands, its builtins, its keywords and its refused words (`crates/vfs-shell/src/manuals/mod.rs:97-105`). It reads a table the host handed the shell when the line began, and asks the host nothing.
- `help NAME` reads the same table and ends "no help topics match" with status 1 (`crates/vfs-shell/src/machine/builtins/mod.rs:509-514`).
- Spec 5's part 19 keeps "`NAME --help`, `help NAME` and `man NAME`, which print what they print today" under "Left as it is", and gives as the reason for `read` of a word's path "one text for a word wherever it is asked for".
- Part 7 of spec 6 gives a wasiverse word its manual by `read` of `/bin/<word>` and by `--help` as the first word, and names neither `man` nor `help`.

## The problem

A caller that knows `man grep` types `man jq` first. It is told no manual exists for a word that has one, at a path it can read. The same holds for a host's tool, whose manual `cat /bin/<tool>` prints. The two shell words that exist to show a manual are the two faces of `/bin` that deny one.

## Decisions

1. **A name the shell does not hold is looked for in `/bin`.** Where `manual_of` answers nothing and the name holds no `/`, `man` and `help` read `/bin/<name>` by the line's own `read`, as the caller, and print the body. Reason: one text for a word wherever it is asked for; the read is the one `cat /bin/<name>` makes, so a policy and the caller's rights judge it the same way.
2. **A name the shell holds is answered as today, and asks the host nothing.** The table handed at the line's start is read first. Reason: no shell word's answer changes, and the common case costs no verb call.
3. **A name found in neither keeps today's words and status.** `man` answers "No manual entry for NAME", 16; `help` answers "no help topics match", 1. A read that is refused answers the same words, so a caller a policy denies learns nothing the listing does not show.
4. **`help`'s pattern form is left as it is.** `help` with a pattern that matches several builtins lists the shell's own; only a name that matches nothing in the table is looked for in `/bin`, as one exact name.
5. **The read counts as the line's verb calls do.** One name is one `read`, bounded by the line's budgets.

## Cost

Per verb call: one `read` of a catalogue path for a name the shell does not hold, which asks no storage question for a wasiverse word (part 7 of spec 6) and one rights question for a host's tool, as `cat` of the same path does. Nothing is added for a name the shell holds. No lock is taken.

## Tests

Written first. Each counts calls and never time.

- `man <tool>` and `help <tool>` print what `cat /bin/<tool>` prints, with one `read` counted.
- `man <wasiverse word>` prints the manual, with a test store holding the word; with the word's program not installed it answers "No manual entry", 16.
- `man grep` and `help cd` print what they print today and make no verb call, counted.
- Under a policy that denies the caller `read` of `/bin/<tool>`, `man <tool>` answers "No manual entry", 16, and the policy's own words appear nowhere.
- `man nosuch` and `help nosuch` answer today's words and statuses.

## Scope

In: `crates/vfs-shell/src/programs/man.rs`, the `help` builtin in `crates/vfs-shell/src/machine/builtins/mod.rs`, and their tests. Out: what `read` of `/bin/<word>` answers, which is spec 5's part 19 for a shell word and a tool and part 7 of spec 6 for a wasiverse word; `--help` as a first word, which is part 7's.

## Not checked

- Nothing was run for this spec beyond part 7's probe of today's two answers.
- Whether a builtin of the machine can make a verb call where `help` runs was read no further than `man`'s `prog`, which can; `help` is a builtin and holds the shell, not a `Prog`.
- How `man -k` and `help -d` treat a word of `/bin` was not read.
- The one claim about wasiverse, that a wasiverse word has a manual `cat /bin/<word>` prints, rests on part 7. At `75c8eeb` wasiverse's specification 224 is built on `wasiverse-build` (`a6ea535`) and not released: each of the 31 names has a manual, 27 texts in all, readable by `manual(name)` whether or not the program is installed (READ, `crates/wasiverse-manifest/artifacts.toml`, `python/wasiverse/_artifacts.py:168-183`); no manual was read through vfs, and no probe was run again. That a word whose program is not installed answers "No manual entry" is part 7's choice to list no such word, not a limit of wasiverse's `manual`.

## Choices to confirm

1. **Whether `help` follows `man`.** The side taken: both, since `help NAME` and `man NAME` print one text today. The other side changes `man` alone and leaves `help` to bash's meaning, the shell's builtins.
2. **What a refused read answers.** The side taken: "No manual entry", decision 3. The other side prints the refusal, which tells a denied caller the word exists; the listing of `/bin` already shows it.

## One line

`man jq` says no manual exists for a word whose manual `cat /bin/jq` prints; let `man` and `help` read `/bin/<name>` as the caller for a name the shell does not hold.
