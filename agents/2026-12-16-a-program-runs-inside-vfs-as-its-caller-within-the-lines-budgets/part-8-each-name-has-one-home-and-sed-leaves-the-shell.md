# Each wasiverse word has one home, and `sed` leaves the shell for wasiverse's in one commit

A draft, written on 2026-12-17. It is not reviewed, and nothing is built. It was checked against the branch `claude/dreamy-clarke-8bngqn` at `37ecb656`, whose `src/`, `tests/` and `crates/` are those of spec 5's branch at `e47f0f02`, and against wasiverse on the branch `wasiverse-build` of `/home/user/wasi-python` at `b79f2eb`. It is part 8 of [the plan](plan.md) for spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), written from [spec 5's part 19](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-every-caller-may-run-them.md) decision 21 and the ruling of 2026-12-15 that `sed` and `jq` come from wasiverse. A line marked READ was read in the named file. EXECUTED names a probe under [probes/part-8/](probes/part-8/), each beside its output: [the build of wasiverse's `sed`](probes/part-8/part_8_wasiverses_sed_built_from_its_pinned_sources.sh) (the build probe), [the shell's `sed` cases against wasiverse's](probes/part-8/part_8_the_shells_sed_cases_against_wasiverses_sed.py) (the corpus probe), [what wasiverse's `sed` asks a provider for](probes/part-8/part_8_what_wasiverses_sed_asks_a_provider_for.py) (the provider probe), [what fuel it spends](probes/part-8/part_8_what_fuel_and_memory_wasiverses_sed_spends_on_input.py) (the fuel probe), and [what an in-place edit leaves in vfs](probes/part-8/part_8_what_an_in_place_edit_leaves_by_the_shells_sed_and_by_a_rename.py) (the vfs probe).

## The outcome wanted

Every name in `/bin` has one home, and a caller learns which by `type`.

```
$ type -t sed; which sed
file
/bin/sed
$ printf 'x1\nx2\n' | sed s/x/X/
X1
X2
$ sed -i 's/TODO/FIXME/' notes.txt     # FreeBSD's sed, writing notes.txt as the caller
$ echo 'a-b-c' | sed 's/-/+/2g'        # a GNU form FreeBSD's sed refuses
sed: 1: "s/-/+/2g": more than one number or 'g' in substitute flags
```

- **All 31 wasiverse words are wasiverse's**, each in one table with its reason and what it does in vfs.
- **`sed` is wasiverse's FreeBSD 14.2.0 `sed`**, and the shell's own `sed` is gone, in one commit.
- **A line that pipes into `sed` or uses `sed -i` keeps working**, and each form that changes is listed with what the caller sees.
- **Where the host installed no `sed`, a line has none**: `sed` answers 127, "command not found".

## Builds on

- **[Part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md)**, fit to build, not built: `served_words` leaves out a word `shell_clash` answers for (decision 1); the name check (4); no hint for a word (5); `SessionRouter(guard)` (7); input gathered whole (8); kept refusals as warnings (20).
- **[Part 7](part-7-every-wasiverse-word-is-listed-in-bin-with-its-manual.md)**, fit to build, not built: a served word's row, `read` as its manual (decisions 4 and 7), `--help` printing the manual (decision 10), and `which` and `type` (decision 12, whose last sentence says "`sed` keeps the shell's answer, `builtin`, until part 8").
- **[Part 4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md)**, reviewed, not built: an open to write is one `stat` (decision 9), the run's record of versions (10), every change guarded inside its verb (11), `rename` is one `move` with `replace=True` (16), `unlink` reads the kind first (17).
- **[Part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md)**, reviewed, not built: `fuel` (decision 5), `verb_calls` (7), `output_bytes` (9), `hold_bytes` (11), input (12), places (13), ends (23).
- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**, reviewed, not built: no program by default (decision 6); the fill step (7); the marker `programs(*names)` (22, 23); every program on the gate (24 to 26).
- **Spec 5's part 19**, drafted, not built, waited on: the shell's words in `/bin` (decision 4), read as `NAME --help` prints (7), `which` naming a shell word's path (16), and decision 21: "`sed` is the shell's until wasiverse's is run, and is removed from the library by the part that lists wasiverse's. No commit leaves a line without `sed`."
- **wasiverse's specification 224**, not built: decision 1, `catalog()` names `sed` with no alias; decision 5, "Every name has a manual". If the release names `sed` otherwise, the table of decision 1 changes and the test of decision 2 fails on it.
- **An amendment of part 4 that no part has written**, waited on by decision 11 alone: an in-place edit by rename keeps the file's entry. Choice 2 gives the side taken.
- **The order**: after parts 6 and 7 reach `dev` together, and after spec 5's part 19; one pull request.

## What this part asks of wasiverse

Nothing beyond part 2's item 4 (the release publishes `sed`'s files) and part 7's (a manual for `sed`). The forms FreeBSD's `sed` lacks (decision 14) are its behaviour as the ruling of 2026-12-15 chose it, and none is asked for. wasiverse's repository is changed by its own work; this part edits nothing there.

## Terms

The plan's terms hold, and those of parts 2 to 7. This part adds three.

- **The shell's `sed`**: the GNU-style `sed` in `crates/vfs-shell/src/programs/sed/`, run inside a line's machine.
- **wasiverse's `sed`**: FreeBSD 14.2.0's `sed` with one patch, `sed.wasm`, 131,147 bytes, pinned by SHA-256 `9ddb4900…` (`artifacts.toml:282-301`).
- **A `sed` case**: a case of the shell's corpus (`tests/shell/README.md`) whose script types `sed`.

## What the code does today

### vfs

EXECUTED, the vfs probe:

- **Of the 31 words, only `sed` is held by a table of the shell**: `_shell_clash` answers "a library shell program" for `sed` and nothing for the other 30.
- **The shell's `sed` answers as a builtin**: `type -t sed` prints `builtin`; `which sed` prints nothing, status 1; `stat /bin/sed` answers `vfs.not_found`; `sed --version` prints `sed (vfs shell) 0.1.0`; `add_tool` of a tool named `sed` raises "clashes with a library shell program".
- **The shell's `sed -i` is one `write`**: after `sed -i` by `alice` of `bob`'s file with the bit, the file keeps its two earlier versions and a third, its bit, and nothing goes to `/trash`.

READ:

- **The shell's `sed` reads its input whole.** `run_sed` reads standard input by `stdin_all` and each file by one `stat` and one `file`, then runs the script once over the bytes (`crates/vfs-shell/src/programs/mod.rs:636-723`). It does not stream. Its `-i` result is one `write_file` a file, and a backup a `write_file` of a copy (`:686-707`).
- **61 cases type `sed`**: 56 under `tests/shell/cases/programs/sed/`, and five more under `pipelines/` and `cp-mv-rm-mkdir-touch/`. The crate runs every case on its reference host (`crates/vfs-shell/tests/corpus.rs:26`); none is in `known_failures.txt`. One more, `which/names-programs`, types `which sed` and runs no `sed`.

### wasiverse

EXECUTED:

- **wasiverse's `sed` runs here at its pinned digest.** The build probe built `sed.wasm` from the FreeBSD files `guests/SHA256SUMS` pins, wasiverse's patch and recipes and the local wasi-sdk 34.0, in a scratch directory: its SHA-256 equals the pin. `run_async(program="sed")` found and verified it in a store of its own. The built wheel's store holds no `sed`.
- **It loads once**: `stats()["loaded"]` stayed 1 and `compiled` 0 across nineteen runs; a warm `sed -n 2p` spent 15,862 fuel and about 2.6 ms, a clock reading that binds no test.
- **`e` and `s///e` are refused** with "command 'e' is not available in the sandbox", status 1 (the provider probe, G).

## The problem

Spec 5's part 19 puts every shell word and every wasiverse word in `/bin`, and parts 6 and 7 serve each wasiverse word the shell does not hold. One name is held by both: `/bin/sed` would have two homes, two manuals and two behaviours. The ruling of 2026-12-15 gives it to wasiverse, and part 19's decision 21 says no commit leaves a line without `sed`. `sed` is the fourth word a caller types most: 8,180 pipeline segments, 12.1% of all, in a measured log of 12,627 lines, 7,739 of them `sed -n` and 242 `sed -i` (READ, `context/research/studies/2026-10-15-agent-shell/experiments/e2/commands.md:12`, `:207`, `:245`). Moving it changes the cost of a common line and every GNU-only form's answer; both are stated here.

## Decisions

### The 31 names

1. **Each of the 31 wasiverse words has one home, wasiverse, and this table is that home's record.** It answers the ten specs' choice for spec 8, "whether each is a builtin or comes from wasiverse", for these 31 names; spec 8 decides only names wasiverse does not ship. No served word leaves `/bin`.

    | Words | Program | Why wasiverse | What it does in vfs |
    |---|---|---|---|
    | `python`, `python3` | `python` | CPython with numpy and pandas has no shell form | part 9 |
    | `js`, `node`, `bun`, `qjs` | `js` | the promise names a JavaScript program | part 11; never built here, READ |
    | `perl` | `perl` | an interpreter | `-pi` edits by rename, as `sed -i` does (decision 10) |
    | `jq`, `jaq` | `jq` | ruled 2026-12-15; the `jq` spec of 2026-12-06 is not built | input gathered whole (part 6 decision 8) |
    | `awk` | `awk` | onetrueawk, shipped; a second `awk` would be a second home | part 6 decides; `system()` and pipes are refused by the program (READ, `docs/wasiverse/guests.md:22`) |
    | `sed` | `sed` | ruled 2026-12-15 | decisions 3 to 15 |
    | `sqlite3` | `sqlite3` | a database engine | a database is a caller's file, held whole until its close: past `hold_bytes`, 64 MiB, a write answers `EFBIG` (part 4 decision 6) |
    | `rg`, `ripgrep` | `rg` | ripgrep, shipped | reads every file beneath its root, one `read` each, and ends at `verb_calls` on a tree of more than about 10,000 files; `grep -r` reads the index (`documentation/reference/shell.md:315`) |
    | `utils` | `utils` | the multi-call program's own name | `utils rev x` runs `rev x`; alone it prints a usage line, status 2 (READ, `guests/utils/src/main.rs:106-113`) |
    | `comm`, `paste`, `column`, `rev`, `base64`, `md5sum`, `sha256sum`, `diff`, `cmp` | `utils` | small text words the shell lacks | each file one `read`, `-` the gathered input |
    | `readlink` | `utils` | as above | vfs has no symbolic link: every `readlink` call answers `EINVAL` (part 3 decision 18), so it prints nothing, status 1 |
    | `realpath` | `utils` | as above | resolves `.` and `..` by `stat` calls; no link to follow (part 3 decision 24) |
    | `ln` | `utils` | as above | vfs keeps no link: `ln` and `ln -s` answer "Not supported (os error 58)", status 1 (EXECUTED, part 4's provider probe) |
    | `du` | `utils` | as above | walks its operand, a listing a page and a `stat` a file; ends at `verb_calls`, 137, past about 10,000 entries (part 5 decision 7) |
    | `df` | `utils` | as above | walks `/` as the caller sees it and prints a fixed 64 MiB quota, not a figure of vfs (READ, `fs_cmds.rs:284-300`); at the reference deployment it ends at `verb_calls`, 137 |
    | `yes` | `utils` | as above | never ends on its own; part 5's output meter ends it at 16 MiB, 137; `yes \| head -3` runs `yes` to that end before `head` reads, and the line answers `head`'s status |
    | `less` | `utils` | as above | no terminal: prints each file whole, as `cat`; `-N` numbers lines (READ, `text.rs:299-330`) |

    Reason: the plan's seam "Parts 6 and 7 against part 8"; a surprising word (`df`, `yes`, `ln`) is recorded, not removed, since part 6 serves every installed word by one rule.
2. **After this part no table of the shell holds any of the 31 words.** `library_programs()`, `PROGRAMS`, `SPELLINGS`, the builtins, the keywords and `REFUSED_PROGRAMS` hold none, and `shell_clash` answers `None` for each; a test pins it. Reason: one predicate decides the served set (part 6 decision 1), so this is the whole of "one home".

### `sed` leaves the shell

3. **The shell's `sed` is removed from the crate.** Deleted: `crates/vfs-shell/src/programs/sed/`, four files, 2,734 lines; `pub mod sed;` and the `preparsed_prog!("sed", …)` row of `programs/mod.rs`; `run_sed`, `sed_failed` and `sed_input` (`:636-723`); `SED` (`specs/search.rs:164`) and its two uses (`specs/mod.rs:13`, `:41`); the manual at `manuals/search.rs:57-74`. The regex engine stays: `grep` uses it (`programs/grep.rs:5`). Reason: part 19 decision 21.
4. **wasiverse's `sed` is served by part 6's rule, with no code of this part, in the same commit.** Once the crate holds no `sed`, `shell_clash("sed")` is `None`, so `served_words` holds `sed` where it is installed (part 6 decision 1), and parts 6 and 7 answer every face of `/bin/sed`. In the commit before, `/bin/sed` is part 19's shell entry; in this commit it is a served word or, where `sed` is not installed, nothing. No commit gives it two homes. Part 19's "no commit leaves a line without `sed`" holds on every host that installed `sed`; a host that installed none has none from this commit on (choice 1). Reason: the plan's row, "removed in the commit that serves wasiverse's at `/bin/sed`"; one predicate makes the two halves one change.
5. **The commit is one pull request, after parts 6 and 7 are on `dev`, and after spec 5's part 19.** Its CI holds `sed` (part 2 decision 24), so every `sed` test runs on the gate. Reason: before part 19 `/bin/sed` is nothing, and before part 6 no wasiverse word runs, so the removal would leave every line without `sed`.
6. **The name check refuses `sed` as a wasiverse word.** `add_tool` of a tool named `sed` raises "cannot register tool 'sed': clashes with a wasiverse program", part 6 decision 4's words, where it raised "a library shell program"; `remove_tool("sed")` raises "'sed' is shipped with vfs". Reason: the plan's row, "where `sed` moves from the shell's names to wasiverse's"; part 6 decision 4 already lists all 31.
7. **Where `sed` is not installed, a line answers as for any name nothing serves.** `sed` answers 127, "command not found", with no hint; `sed` is not added to the hint table. `type -t sed` prints nothing, status 1; `which sed` prints nothing, status 1; `stat` and `read` of `/bin/sed` answer `vfs.not_found`. `man sed` and `help sed` print "No manual entry for sed" and "no help topics match", since the crate's manual is gone (part 7's Left as it is). Reason: part 6 decisions 3 and 5; part 2 decision 6, a default install holds no program. Choice 1 gives the other side.
8. **Where `sed` is installed, `/bin/sed` answers as every served word.** `type -t sed` prints `file`, `which sed` `/bin/sed`, `read /bin/sed` and `sed --help` print wasiverse's manual (part 7 decisions 7, 10 and 12). `sed --version` is handed to the program and answers "unrecognized option", status 1 (EXECUTED). This amends part 7 decision 12's last sentence and test: `type -t sed` prints `file`.

### A line that pipes into `sed` or edits in place

9. **Input piped into `sed` is gathered whole and bounded at 16 MiB.** A line hands `sed` its connected input by part 6 decision 8, and input past `DEFAULT_STDIN_BYTES` answers 137 before the run (part 5 decision 12). The shell's `sed` also reads its input whole, bounded by the line's `memory_bytes`, 64 MiB (READ, `crates/vfs-shell/src/machine/mod.rs:69`), so no streaming is lost; the bounds change: 16 MiB in, `output_bytes` 16 MiB out (part 5 decision 9), and `fuel`, which `sed` spends at 221,000,000 to 809,000,000 a MiB for typical scripts and 2,148,000,000 for a substitution of every byte (EXECUTED, the fuel and provider probes). So `s/a/b/g` over 10 MiB of `a` ends at `fuel`, 137, and output grown past 16 MiB ends at `output_bytes`, 137. Reason: ruled 2026-12-16, input is whole bytes; part 5 owns every figure.
10. **`sed -i` writes the caller's file through part 4's provider, as FreeBSD's `sed` makes its calls.** For each file (EXECUTED, the provider probe, A to C): a `stat` of the file; an `unlink` of `<dir>/.!42!<name>`, which is a `stat` answered `not_found`; an open creating that name, one `stat`; reads of the file, one `read` (part 3 decision 9); a `write` of the new name at its close, with `if_absent`; and a `rename` onto the file, one `move` with `replace=True`, `if_vid` from the write and `if_dest_vid` from the read (part 4 decisions 9 to 11, 16 and 17). `42` is wasiverse's fixed `getpid`. With `-i.bak` the file is first renamed to `<name>.bak`, then the new body onto `<name>`. A file changed by another caller after the read refuses the `move` (EXECUTED, the vfs probe, C: `vfs.conflict`); `sed` prints "sed: rename(): …", removes its temporary and exits 1 (READ, `main.c:391-395`), and the refusal is a warning of the `Run` (part 6 decision 20). Two runs editing one path at once share the temporary's name; one fails so, and nothing is lost, since each `move` carries the version its run read. The `move` needs the mount's `delete` capability (`src/vfs/base.py:2752-2756`). Reason: part 4 owns the provider.
11. **An in-place edit keeps the file's entry: its history, edges, owner and executable bit.** A replacing `move` keeps the temporary's entry and puts the file's entry, with its versions, edges and bit, in the trash (`base.py:2752-2755`). EXECUTED, the vfs probe, B: after `sed -i` mapped that way, `versions` answered one version where the shell's `sed -i` leaves three, the bit was false, and `/trash/work/a.txt` held the old file. Part 4's decision 16 was amended on 2026-12-17 for this fact: a rename of a file the run made, over a file, is one `copy` with `replace=True` and one `delete` of the temporary, which leaves three versions, the bit true and the temporary alone in the trash (EXECUTED, [part 4's rename probe](probes/part-4-rename/part_4_what_a_copy_over_and_a_delete_leave_where_a_move_over_loses_the_entry.py), A). This part relies on that decision and re-decides none of it; `test_sed_i_keeps_the_files_entry` holds it for `sed`. Reason: a line that uses `sed -i` must keep working; a lost history for each of 242 measured edits is a change no caller asked for. What remains different from the shell's `sed -i` is four verb calls where it made one `write`, and one deleted row, the temporary's, an edit.
12. **Through a session, `sed` passes the session's guard.** Its file calls go through `SessionRouter(guard)` (part 6 decision 7), so `cat /a.md; sed -i … /a.md` in a session's lines is held to what the session's read showed, as the shell's `sed -i` is today (`tests/shell/test_session_lines.py:94-111`). Reason: spec 5 part 19 decision 14.
13. **`xargs sed …`, `env … sed …` and `timeout N sed …` start one run for each command they start.** Each is resolved as a command word (spec 5 part 9 decision 32). Reason: no new rule; stated because each start is a run, priced under Cost.

### What changes for a caller

14. **The differences between the shell's `sed` and wasiverse's are these, and the docs list them.** EXECUTED, the corpus probe: of the 61 `sed` cases, 49 answer the same and 12 differ; the host's GNU `sed` matched each of the 12, so the harness changed none. The other rows are EXECUTED by the provider and vfs probes, or READ where marked.

    | Form | Shell's `sed` | wasiverse's `sed` | What a caller's line sees |
    |---|---|---|---|
    | `0,/re/` (case `address-zero-regex-range`) | GNU's range from line 0 | prints nothing for it, status 0 | silently fewer lines |
    | `1i\text`, `1a text`, `2c text` on one line (`append-insert-change-one-liners`) | taken | "command a expects \ followed by text", status 1 | the line fails; write `a\` and the text on its own line |
    | `{s/x/y/;p}` with no `;` before `}` (`braces-group-commands-under-an-address`) | taken | "extra characters at the end of p command", status 1 | write `p;}` |
    | `\U`, `\L`, `\u`, `\E`, `\w` (`case-conversion-escapes`) | GNU's case conversion and word class | read as the letters `U`, `L`, `u`, `w` | silently wrong text, status 0 |
    | `-s` (`line-numbers-continue-across-files-without-s`) | separate files | "unrecognized option: s", status 1 | the line fails |
    | a missing file among others (`missing-file-fails-but-processes-others`) | status 2 | status 1 | the status alone |
    | `-` as an operand (`reads-stdin-and-dash`) | standard input | "sed: -: No such file or directory", status 1 | the line fails |
    | `first~step` (`step-address-first-tilde-step`) | GNU's step | "invalid command code ~" | the line fails |
    | `s/x/y/2g` (`substitute-nth-occurrence`) | from the second match on | "more than one number or 'g'", status 1 | the line fails |
    | an error's words (`unterminated-s-is-an-error`) | `sed: -e expression #1, char 5: unterminated `s' command` | `sed: 1: "s/a/b": unterminated substitute in regular expression` | the words; the status is the same |
    | `-z` (`z-separates-on-nul`) | NUL-separated lines | "unrecognized option: z", status 1 | the line fails |
    | long options: `--quiet`, `--expression=`, `--in-place`, `--regexp-extended` (`options-through-one-reader`) | taken, by any unique prefix | "unrecognized option", and BSD's usage, status 1 | the line fails; use `-n`, `-e`, `-i`, `-E` |
    | `--version` | `sed (vfs shell) 0.1.0` | "unrecognized option", status 1 | the line fails |
    | `--help` | the shell's manual | wasiverse's manual (part 7 decision 10) | another text |
    | `--sandbox` | refuses `e`, `r`, `w` | "unrecognized option", status 1 | the line fails; every file call is a verb as the caller anyway |
    | `-i` | one `write` | a temporary and a rename (decisions 10, 11) | `.!42!<name>` exists for one call; the file's entry kept once decision 11 holds |
    | a pathological regex | the shell's linear engine, bounded by steps | wasi-libc's regex, bounded by `fuel` and the deadline | 137 or 124 where the shell answered |

    Unchanged, EXECUTED: `-n`, `-E`, `-r`, `-e` given twice, `-f`, `-i ''` and `-i.bak`, `w` targets, `y`, `=`, `l`, `N`, `n`, `q`, the hold space, `\n` and `\t`, `I`, back-references, `$`, multibyte text taken as one character (the provider probe, K), and the five pipelines. The measured log's commonest forms, `sed -n 'A,Bp'` and `sed -n '/re/p'`, are unchanged. Reason: the plan's row, "the list of differences"; part 19 decision 21.
15. **The `sed` cases keep bash's records and run on the vfs host with wasiverse's `sed`.** Each of the 61 gains the header line `# wasiverse: sed`. The crate's `support::Case` gains `wasiverse: Option<String>`, read from that header; `corpus.rs` and `examples/score.rs` leave out a case where it is set, since the reference host runs no program, and `the_deltas_list_is_exhaustive` counts the deltas of the cases they run; `parse_corpus.rs` still parses every case. `tests/programs/test_sed_cases.py` runs exactly those cases through `cli` on the vfs host, marked `programs("sed")`, and judges each as the crate does: standard output and status exactly, standard error exactly under `# stderr: exact` and as empty or not otherwise. Each of the 12 of decision 14 gains `<name>.shell.json`, the runner's answer on the gate's machine, which must show the change decision 14's row names, and a line in `tests/shell/deltas.txt` beginning "wasiverse's sed:" with that row's words; `options-through-one-reader.shell.json` is replaced. `tests/shell/README.md` documents the header, and `tests/shell/test_corpus_shape.py` holds that its value is one of the nine program names. `which/names-programs` stays a crate case: the crate's `which ls sed` still prints nothing. The helpers `_cases`, `_seeded`, `_stream` and `_as_written` move from `tests/shell/test_host.py` to `tests/support/shell_cases.py`, imported by both. Reason: a record is bash's and never written by hand (`tests/shell/README.md`), and moving a case gains nothing.
16. **Tests that ran the shell's `sed` for another purpose are changed.** Crate: `linear_regex.rs:450-452` drops its three `sed` bodies, and its five `grep` and `[[ =~ ]]` bodies keep the engine's pin; `laws.rs:666` becomes `head -n 1 a.txt`, `:801` and `:829` use `tr 0 1`; `safety.rs`'s two `sed --sandbox` tests and their helper go; `manuals.rs:92`, `:820` and `:844` lose `sed`. Python: `test_a_sandboxed_sed_writes_no_file_through_the_router` (`tests/shell/test_host.py:1497`) and the `sed --version` assertion (`tests/shell/test_programs.py:728`) go; the two `sed` tests of `tests/shell/test_session_lines.py` move to `tests/programs/test_sed.py`, marked `programs("sed")`, assertions unchanged; spec 5 part 19's `test_exec_of_a_word_through_a_session` expects, for `exec /bin/sed -i` of a changed file, status 1, the file unchanged and a warning `vfs.conflict.changed` (decision 10). Reason: a removed test pinned only the shell's `sed`.
17. **No text of vfs offers `sed` as the way to do something.** The hint "narrow it with head, tail or sed -n" becomes "narrow it with head or tail" in `src/vfs/mcp/schemas.py:126` and `src/vfs/mcp/line_tool.py:67`, and their tests (`tests/mcp/test_schemas.py:884`, `tests/mcp/test_line_tool.py:105`) follow; `documentation/reference/shell.md:91` drops "and `sed -n`". The docstrings at `src/vfs/session_guard.py:11` and `src/vfs/session.py:724` stand, since they stay true where `sed` is installed. Reason: on a host with no program installed, a hint naming `sed` sends a caller to a word that answers 127.

## Cost

The multipliers are the verb call, about 150,000 a day and 20 a second at peak, and, for runs, one *assumption*: a line holds 0.65 `sed` commands, the measured log's 8,180 in 12,627 lines, and at most every verb call is a line.

| What | Multiplier | Arithmetic | Figure |
|---|---|---|---|
| `sed` runs | per verb call | 150,000 × 0.65 | at most 97,500 a day, 13 a second at peak |
| Added rows and policy steps | per `sed` | one `exec` row each; a file read is one `read`, as the shell's `stat` and `read` were | at most 97,500 a day, 65% over 150,000 |
| Places held | per run | 13 a second × about 2.6 ms warm (research) | about 0.03 of `RUN_PLACES` at peak |
| Fuel | per MiB of input | 221,000,000 to 809,000,000, worst 2,148,000,000 | bounded by `fuel`, 20,000,000,000 a run |
| `sed -i` | per file edited | 7 verb calls (the `exec`, three `stat`, one `read`, one `write`, one `move`), where the shell's made 3 | 242 in 12,627 lines: at most about 2,900 edits and 20,000 verb calls a day |
| Loads | per process | the 131,147-byte module, once (EXECUTED) | no compile at a run |

- **The plan's run figure grows.** The plan assumed 1,500 runs a day; `sed` alone is up to 65 times that. Runs are short, so places stay free; the `exec` rows are the cost. This is reported to the plan, not amended here.
- **No lock is held across a run.** Each of `sed -i`'s calls commits on its own; a read never waits on it.
- **Before decision 11 holds**, each `sed -i` would add a deleted row, about 2,900 a day beside the deployment's 5,000 deletes.

## Security

`sed` is code a caller typed, run as that caller.

- **What it reaches**: the caller's files through part 3's provider at `/`, each call a verb as the caller, every policy and a session's guard (parts 3, 4 and 6). It has no door (`has_host_door = false`, `artifacts.toml:288`).
- **What it cannot reach**: a host directory, the network, a process; `e` and `s///e` are refused (EXECUTED), and wasiverse starts no process.
- **`w` and `-i`** write only where the caller may write, so `--sandbox` guards nothing more. The temporary `.!42!<name>` is visible for one call to whoever may list its directory.

## Left as it is

- **`man` and `help` for a wasiverse word**: [their own spec](../2026-12-17-man-and-help-print-the-manual-of-a-word-in-bin/spec.md).
- **GNU forms FreeBSD's `sed` lacks**: vfs runs the program as shipped.

## Tests

Each is written and seen failing before its code, counts or states, and reads no clock.

In `tests/programs/test_names.py`, with no program's files (part 2 decision 27):

- `test_no_table_of_the_shell_holds_a_wasiverse_word`: for each of the 31 words, `shell_clash` answers `None`, and `library_programs()` holds none.
- `test_every_wasiverse_word_is_served_once_installed`: with a double of `wasiverse.catalog` installing all nine programs, `served_words` holds the 31 words, `sed` among them, each mapped to the program decision 1's table names.
- `test_sed_not_installed_is_command_not_found`: over an empty store, the line `sed p` answers 127, "command not found", with no hint; `type -t sed` and `which sed` print nothing, status 1; `stat /bin/sed` answers `vfs.not_found`.
- `test_the_name_check_refuses_sed_as_a_wasiverse_word`: `add_tool` of a tool named `sed` raises "clashes with a wasiverse program"; `remove_tool("sed")` raises "is shipped with vfs".
- `test_sed_installed_is_a_served_word`: with `sed` installed by the double, `type -t sed` prints `file`, `which sed` `/bin/sed`, and `read /bin/sed` answers the double's manual, with `run_word` counted zero times.
- `test_no_hint_names_sed`: the texts of `schemas.py` and `line_tool.py`, and every value of `_HINTS`, hold no word `sed`.

In `tests/programs/test_sed.py`, marked `programs("sed")`:

- `test_a_piped_sed_is_handed_its_input_whole`: `printf 'x1\nx2\n' | sed s/x/X/` prints `X1\nX2\n`; the line made one `exec` row and one run, counted.
- `test_input_past_16_mib_is_refused_before_the_run`: 16 MiB and one byte piped into `sed p` answers 137 with zero runs.
- `test_sed_i_edits_through_the_provider_with_seven_verb_calls`: `cd /work; sed -i s/TODO/FIXME/ a.txt` stores the edit; the call log holds the `exec` row and, beneath it, three `stat`, one `read`, one `write` and one `move`, counted.
- `test_sed_i_keeps_the_files_entry`: after `sed -i` by `alice` of `bob`'s file with the bit and two versions, `versions` answers three, the bit is true, and `/trash` holds the temporary alone; with `-i.bak`, `a.txt.bak` holds the old body.
- `test_sed_i_of_a_changed_file_changes_nothing`: a router double writes the file as another caller just before the run's `move`; the line answers status 1, that body stands, the `Run` holds one `vfs.conflict` warning, and `/work` holds no `.!42!` file.
- The two tests moved from `tests/shell/test_session_lines.py`, unchanged.
- `test_sed_refuses_e`: `sed 'e date'` answers status 1 with "command 'e' is not available in the sandbox".

In `tests/programs/test_sed_cases.py`, marked `programs("sed")`: `test_a_sed_case_runs_on_the_vfs_host_as_recorded`, one node for each of the 61 cases (decision 15).

In the crate: `crates/vfs-shell/tests/standing_programs.rs::the_library_has_no_sed`: `type -t sed` prints nothing, status 1, and `sed p` answers 127.

## Scope

In: the crate files of decisions 3, 15 and 16; the 61 cases' headers, 12 `.shell.json` files, `tests/shell/deltas.txt`, `README.md` and `test_corpus_shape.py`; `tests/support/shell_cases.py`, new; the Python tests of decision 16; the files of decision 17; part 7's `test_which_and_type_name_a_words_path` for `type -t sed`; the three new test files; the docs below. After the Rust edit, `uv sync --all-extras --group dev --reinstall-package vfs-py`. The pull request runs the test files it touches, `cargo test -p vfs-shell`, `ruff check`, `ruff format --check`, `ty check` and `scripts/docs.sh check`; its CI is the gate.

Out:

- How a rename onto a file keeps its entry: part 4's decision 16, as amended (decision 11).
- Every face of a served word: parts 6 and 7.
- Names wasiverse does not ship: spec 8.
- The plan's Cost figure for runs: reported, not amended here.

## What the docs must say

- `documentation/reference/programs.md` (part 6's) gains "`sed`": FreeBSD 14.2.0's `sed` as wasiverse ships it; decision 14's table; what `-i` writes; present only where the host ran `wasiverse-py download --programs sed` (131,147 bytes), 127 otherwise. It gains decision 1's table as "What each word does in vfs".
- `documentation/reference/shell.md`: `sed` leaves the list of builtins at `:144`, and "grep, sed and findutils" becomes "grep and findutils"; the heading "`cp`, `mv`, `rm` and `sed`" becomes "`cp`, `mv` and `rm`", and the `sed` paragraph at `:304` moves to `programs.md`; `:91` as decision 17.
- `documentation/get-started.md` (part 2's paragraph): a file system made with no program installed has no `sed`, `jq`, `awk` or `python3`, and a line answers each 127.
- The glossary's "Wasiverse word" (part 6's) gains `sed` among its examples.

## Earlier decisions this reverses

- Spec 5 part 19 decision 7 for `sed`: `read /bin/sed` answers wasiverse's manual, not the shell's.
- Spec 5 part 19 decision 16 for `sed`: `type -t sed` prints `file`, not `builtin`.
- Part 7 decision 12's sentence "`sed` keeps the shell's answer, `builtin`, until part 8": fulfilled here.

## Not checked

- The release's `sed.wasm` was not fetched; one built here at its digest was run.
- The 61 cases ran under the host's bash 5.2 with a stand-in mounting the case's directory at `/`, not through vfs, which cannot import wasiverse here, and 222's `cwd=` is not built.
- A `sed -i` through part 4's provider over vfs verbs was not run: the provider probe ran a recording provider, and the vfs probe ran the verbs it maps to.
- The memory a `sed` instance takes was not measured.
- `sqlite3`, `rg` and `awk` were not run; their rows are READ.
- The share of verb calls that are lines is not known; the Cost takes the upper bound.

## Choices to confirm

1. **Whether a file system with no wasiverse files has no `sed`.** The side taken: yes. The ruling of 2026-12-15 gives `sed` to wasiverse, part 19 decision 21 removes the shell's, and part 2 decision 6 installs no program by default; one home means one answer for `/bin/sed`. The other side keeps the shell's `sed` as a fallback where wasiverse's is absent, at the price of two homes whose behaviours differ in decision 14's 17 rows. Part 19 decision 21's "no commit leaves a line without `sed`" is read as: no commit leaves a host that installed `sed` without it. The docs say plainly that `sed`, like every program, needs the fill step.
2. **What an in-place edit leaves.** The side taken: part 4's amended decision 16, a `copy` over the file and a `delete` of the temporary, which keeps the file's entry at the price of one verb call and one deleted row an edit (decision 11). The other side is one `move`, which is cheaper by a call and puts the file's history, edges, owner and bit in the trash at every `sed -i` and `perl -pi`.
3. **Where the `sed` cases live.** The side taken: in place, with a header (decision 15), so one recorder and one image serve them. The other side moves them to `tests/programs/cases/`, which needs a second recorder root.
4. **Whether a hint names `sed`.** The side taken: no (decision 17). The other side keeps "head, tail or sed -n", which is true only where `sed` is installed.

## One line

Each of the 31 wasiverse words has one home, wasiverse, recorded with what it does in vfs; the shell's GNU-style `sed` is removed in the commit that serves wasiverse's FreeBSD `sed` at `/bin/sed`, so a piped `sed` gets its input whole up to 16 MiB, `sed -i` writes through part 4's guarded provider once a rename keeps the file's entry, 12 of the 61 recorded cases change as listed, and a host with no program installed has no `sed`.
