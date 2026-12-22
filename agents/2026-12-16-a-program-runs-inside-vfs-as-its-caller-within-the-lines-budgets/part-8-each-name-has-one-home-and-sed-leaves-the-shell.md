# Each wasiverse word has one home, and `sed` leaves the shell for wasiverse's in one commit

Not yet revised to [the plan](plan.md) of 2026-12-22, which stands where the two disagree: see "What changes in each part" there. This part is revised before it is built.

A draft, written on 2026-12-17, reviewed twice ([the review](reviews/part-8-spec-review.md)) and amended the same day to answer each reading, the second reading's fix text written in as given. Nothing is built. It was checked against the branch `claude/dreamy-clarke-8bngqn` at `37ecb656`, whose `src/`, `tests/` and `crates/` are those of spec 5's branch at `e47f0f02`, and against wasiverse on the branch `wasiverse-build` of `/home/user/wasi-python` at `b79f2eb`. Its claims about wasiverse were read again on 2026-12-18 against wasiverse on `wasiverse-build` at `75c8eeb`, 266 commits later, by reading alone; no probe was run again, and the text has not been reviewed since. It is part 8 of [the plan](plan.md) for spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), written from [spec 5's part 19](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md) decision 21 and the ruling of 2026-12-15 that `sed` and `jq` come from wasiverse. A line marked READ was read in the named file. EXECUTED names a probe under [probes/part-8/](probes/part-8/), each beside its output: [the build of wasiverse's `sed`](probes/part-8/part_8_wasiverses_sed_built_from_its_pinned_sources.sh) (the build probe), [the shell's `sed` cases against wasiverse's](probes/part-8/part_8_the_shells_sed_cases_against_wasiverses_sed.py) (the corpus probe), [what wasiverse's `sed` asks a provider for](probes/part-8/part_8_what_wasiverses_sed_asks_a_provider_for.py) (the provider probe), [what fuel it spends](probes/part-8/part_8_what_fuel_and_memory_wasiverses_sed_spends_on_input.py) (the fuel probe), [what an in-place edit leaves in vfs](probes/part-8/part_8_what_an_in_place_edit_leaves_by_the_shells_sed_and_by_a_rename.py) (the vfs probe), and the review's [GNU forms through wasiverse's `sed`](probes/part-8/review_which_gnu_forms_wasiverses_sed_answers_otherwise.py) (the forms probe).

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

- **All 31 wasiverse words are wasiverse's**, in one table.
- **`sed` is wasiverse's FreeBSD 14.2.0 `sed`**, and the shell's own `sed` is gone, in one commit.
- **A line that pipes into `sed` or uses `sed -i` keeps working**, and each form that changes is listed with what the caller sees.
- **Where the host installed no `sed`, a line has none**: `sed` answers 127, "command not found".

## Builds on

- **[Part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md)**, fit to build, not built: decisions 1, 4, 5, 7, 8 and 20.
- **[Part 7](part-7-every-wasiverse-word-is-listed-in-bin-with-its-manual.md)**, fit to build, not built: decisions 1, 4, 7, 10 and 12.
- **[Part 4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md)**, reviewed, amended 2026-12-17, not built: decisions 9 to 11 and 17, and 16: a rename of a file the run made over a file the record holds is one `copy` with `replace=True` and one `delete`, and a backup suffix leaves the file's entry with the backup.
- **[Part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md)**, reviewed, not built: decisions 5, 7, 9, 11 to 13 and 23.
- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**, reviewed, not built: decisions 6, 7 and 22 to 26.
- **Spec 5's part 19**, drafted, not built, waited on: decisions 4, 7, 16 and 21: "`sed` is the shell's until wasiverse's is run, and is removed from the library by the part that lists wasiverse's. No commit leaves a line without `sed`."
- **wasiverse's specification 224**, built on `wasiverse-build` by commit `a6ea535` and not released: decision 1, `catalog()` names `sed` with no alias; decision 5, "Every name has a manual". A release that names `sed` otherwise fails the test of decision 2. Both hold at `75c8eeb` (READ): `sed`'s entry has `aliases = []` and one manual, `sed.txt`, 1,774 bytes (`crates/wasiverse-manifest/artifacts.toml:306-319`); `catalog()` returns `Program` values whose fields changed after the build (commit `6c83806`) to `name`, `aliases`, `version`, `licence`, `description`, `installed`, `sessions`, `snapshots`, `tools`, `packages` (`tests_wasiverse/public_api.txt:38`).
- **The plan's Cost table**, whose row "`sed` runs, part 8" and Runs assumption, "a run of a word other than `sed`", the Cost below prices against.
- **The order**: after parts 6 and 7 reach `dev` together, and after spec 5's part 19; one pull request.

## What this part asks of wasiverse

Nothing beyond part 2's item 4 (the release publishes `sed`'s files) and part 7's (a manual for `sed`). The forms FreeBSD's `sed` lacks (decision 14) are its behaviour as the ruling of 2026-12-15 chose it, and none is asked for. wasiverse's repository is changed by its own work; this part edits nothing there.

## Terms

The plan's terms hold, and those of parts 2 to 7. This part adds three.

- **The shell's `sed`**: the GNU-style `sed` in `crates/vfs-shell/src/programs/sed/`, run inside a line's machine.
- **wasiverse's `sed`**: FreeBSD 14.2.0's `sed` with one patch, `sed.wasm`, 132,617 bytes, pinned by SHA-256 `6c38ede8…` (`crates/wasiverse-manifest/artifacts.toml:306-339` at `75c8eeb`). At `b79f2eb` it was 131,147 bytes, pinned `9ddb4900…` (`artifacts.toml:282-301`); the patch is the same file at the same digest, `db50d174…`, and the only change to its build is the link of 222's working-directory step, `guests/common/start_dir.c` (`guests/sed/build.sh:45`, `:60-64`, commit `a6ea535`).
- **A `sed` case**: a case of the shell's corpus (`tests/shell/README.md`) whose script types `sed`.

## What the code does today

### vfs

EXECUTED, the vfs probe:

- **Of the 31 words, only `sed` is held by a table of the shell**: `_shell_clash` answers for `sed` alone.
- **The shell's `sed` answers as a builtin**: `type -t sed` prints `builtin`; `which sed` prints nothing, status 1; `stat /bin/sed` answers `vfs.not_found`.
- **The shell's `sed -i` is one `write`**: the file keeps its versions and bit, and nothing goes to `/trash`.

READ:

- **The shell's `sed` reads its input whole.** `run_sed` reads standard input by `stdin_all` and each file by one `stat` and one `file` (`crates/vfs-shell/src/programs/mod.rs:636-723`); it does not stream. Its `-i` result is one `write_file` a file, and a backup a `write_file` of a copy (`:686-707`).
- **61 cases type `sed`**: 56 under `tests/shell/cases/programs/sed/`, and five more under `pipelines/` and `cp-mv-rm-mkdir-touch/`. The crate runs each on its reference host (`crates/vfs-shell/tests/corpus.rs:26`). One more, `which/names-programs`, types `which sed` and runs no `sed`.

### wasiverse

EXECUTED at `b79f2eb`. None of it was run again at `75c8eeb`, where `sed.wasm` is rebuilt with 222's step and has a new pin, and the run passes through wasiverse's Rust front door (commit `7d40fea`); the patch that gives `sed` its behaviour is unchanged (Terms).

- **wasiverse's `sed` ran here at its pinned digest of `b79f2eb`.** The build probe built `sed.wasm` from the pinned FreeBSD files, wasiverse's patch and wasi-sdk 34.0: its SHA-256 equalled the pin of then, `9ddb4900…`, and `run_async(program="sed")`, at `75c8eeb` `run_async("sed", ...)`, ran it from a store of its own. A build of `75c8eeb`'s recipe was not made here.
- **It loads once**: `stats()["loaded"]` stayed 1 and `compiled` 0 across nineteen runs; a warm `sed -n 2p` spent 15,862 fuel and about 2.6 ms. `stats()` keeps both keys at `75c8eeb` (`tests_wasiverse/public_api.txt`, `stats_keys`).
- **`e` and `s///e` are refused** with "command 'e' is not available in the sandbox", status 1 (the provider probe, G). At `75c8eeb` the patch that refuses them is unchanged, and the documentation says each fails "with an error that names the sandbox" (READ, `docs/wasiverse/programs.md:89`).

## The problem

Parts 6 and 7 serve each wasiverse word the shell does not hold. `sed` is held by both, so `/bin/sed` would have two homes; the ruling of 2026-12-15 gives it to wasiverse. `sed` is the fourth word a caller types most: 8,180 pipeline segments, 12.1% of all, in a measured log of 12,627 lines, 7,739 of them `sed -n` and 242 `sed -i` (READ, `context/research/studies/2026-10-15-agent-shell/experiments/e2/commands.md:12`, `:207`, `:245`). Moving it changes a common line's cost and every GNU-only form's answer.

## Decisions

### The 31 names

1. **Each of the 31 wasiverse words has one home, wasiverse, and this table is that home's record.** It answers the ten specs' choice for spec 8, "whether each is a builtin or comes from wasiverse", for these 31 names; spec 8 decides only names wasiverse does not ship. No served word leaves `/bin`.

    | Words | Program | Why wasiverse | What it does in vfs |
    |---|---|---|---|
    | `python`, `python3` | `python` | CPython with numpy and pandas has no shell form | part 9 |
    | `js`, `node`, `bun`, `qjs` | `js` | the promise names a JavaScript program | part 11; never built here, READ; at `75c8eeb` it has sessions, snapshots and tools by name (commits `d86b998`, `42b46a6`; `artifacts.toml:56-69`) |
    | `perl` | `perl` | an interpreter | `-pi` edits by rename, as `sed -i` does (decision 10) |
    | `jq`, `jaq` | `jq` | ruled 2026-12-15; the `jq` spec of 2026-12-06 is not built | input gathered whole (part 6 decision 8) |
    | `awk` | `awk` | onetrueawk, shipped; a second `awk` would be a second home | part 6 decides; `system()` returns -1 and command pipes fail, each with a message on standard error (READ at `75c8eeb`, `docs/wasiverse/programs.md:21`, `:67`; `docs/wasiverse/guests.md:22` at `b79f2eb`, a page that no longer exists) |
    | `sed` | `sed` | ruled 2026-12-15 | decisions 3 to 15 |
    | `sqlite3` | `sqlite3` | a database engine | a database is a caller's file, held whole until its close: past `hold_bytes`, 64 MiB, a write answers `EFBIG` (part 4 decision 6) |
    | `rg`, `ripgrep` | `rg` | ripgrep, shipped | reads every file beneath its root, one `read` each, and ends at `verb_calls` on a tree of more than about 10,000 files; `grep -r` reads the index (`documentation/reference/shell.md:315`) |
    | `utils` | `utils` | the multi-call program's own name | `utils rev x` runs `rev x`; alone it prints a usage line, status 2 (READ, `guests/utils/src/main.rs:106-113`) |
    | `comm`, `paste`, `column`, `rev`, `base64`, `md5sum`, `sha256sum`, `diff`, `cmp` | `utils` | small text words the shell lacks | each file one `read`, `-` the gathered input |
    | `readlink` | `utils` | as above | vfs has no symbolic link: every `readlink` call answers `EINVAL` (part 3 decision 18), so it prints nothing, status 1 |
    | `realpath` | `utils` | as above | resolves `.` and `..` by `stat` calls; no link to follow (part 3 decision 24) |
    | `ln` | `utils` | as above | vfs keeps no link: `ln` and `ln -s` answer "Not supported (os error 58)", status 1 (EXECUTED, part 4's provider probe) |
    | `du` | `utils` | as above | walks its operand, a listing a page and a `stat` a file; ends at `verb_calls`, 137, past about 10,000 entries (part 5 decision 7) |
    | `df` | `utils` | as above | walks `/` and prints a 64 MiB quota, unless the run's environment names another in `WASIVERSE_FS_QUOTA_BYTES` (READ, `guests/utils/src/fs_cmds.rs:284-300`, unchanged at `75c8eeb`); at the reference deployment it ends at `verb_calls`, 137 |
    | `yes` | `utils` | as above | part 5's output meter ends it at 16 MiB; `yes \| head -3` runs `yes` to that end first, and answers `head`'s status |
    | `less` | `utils` | as above | no terminal: prints each file whole, as `cat`; `-N` numbers lines (READ, `text.rs:299-330`) |

    Reason: the plan's seam "Parts 6 and 7 against part 8"; a surprising word (`df`, `yes`, `ln`) is recorded, not removed, since part 6 serves every installed word by one rule. The table's 31 words and their programs were checked on 2026-12-18 against the catalogue at `75c8eeb` (READ, `crates/wasiverse-manifest/artifacts.toml:7-8`, `:57-58`, `:97-98`, `:144-145`, `:179-180`, `:210-211`, `:241-242`, `:272-273`, `:307-308`): nine names and 22 aliases, the same as at `b79f2eb`, with `utils`'s 16 aliases those of the last eight rows. The `utils` sources the rows cite are unchanged since `b79f2eb`; only its build script changed, to link 222's step.
2. **After this part no table of the shell holds any of the 31 words.** `library_programs()`, `PROGRAMS`, `SPELLINGS`, the builtins, the keywords and `REFUSED_PROGRAMS` hold none, and `shell_clash` answers `None` for each; a test pins it. Reason: one predicate decides the served set (part 6 decision 1), so this is the whole of "one home".

### `sed` leaves the shell

3. **The shell's `sed` is removed from the crate.** Deleted: `crates/vfs-shell/src/programs/sed/`, four files, 2,734 lines; `pub mod sed;` and the `preparsed_prog!("sed", …)` row of `programs/mod.rs`; `run_sed`, `sed_failed` and `sed_input` (`:636-723`); `SED` (`specs/search.rs:164`) and its two uses (`specs/mod.rs:13`, `:41`); the manual at `manuals/search.rs:57-74`. The regex engine stays: `grep` uses it (`programs/grep.rs:5`). Reason: part 19 decision 21.
4. **wasiverse's `sed` is served by part 6's rule, with no code of this part, in the same commit.** Once the crate holds no `sed`, `shell_clash("sed")` is `None`, so `served_words` holds `sed` where it is installed (part 6 decision 1), and parts 6 and 7 answer every face of `/bin/sed`. No commit gives `/bin/sed` two homes, and no commit leaves a host that installed `sed` without one (choice 1). Reason: the plan's row, "removed in the commit that serves wasiverse's at `/bin/sed`"; one predicate makes the two halves one change.
5. **The commit is one pull request, after parts 6 and 7 are on `dev`, and after spec 5's part 19.** Its CI holds `sed` (part 2 decision 24), so every `sed` test runs on the gate. Reason: before part 19 `/bin/sed` is nothing, and before part 6 no wasiverse word runs, so the removal would leave every line without `sed`.
6. **The name check refuses `sed` as a wasiverse word.** `add_tool` of a tool named `sed` raises "cannot register tool 'sed': clashes with a wasiverse program", part 6 decision 4's words, where it raised "a library shell program"; `remove_tool("sed")` raises "'sed' is shipped with vfs". Reason: the plan's row, "where `sed` moves from the shell's names to wasiverse's"; part 6 decision 4 already lists all 31.
7. **Where `sed` is not installed, a line answers as for any name nothing serves.** `sed` answers 127, "command not found", with no hint; `sed` is not added to the hint table. `type -t sed` prints nothing, status 1; `which sed` prints nothing, status 1; `stat` and `read` of `/bin/sed` answer `vfs.not_found`. Reason: part 6 decisions 3 and 5; part 2 decision 6, a default install holds no program. Choice 1 gives the other side.
8. **Where `sed` is installed, `/bin/sed` answers as every served word.** `type -t sed` prints `file`, `which sed` `/bin/sed`, `read /bin/sed` and `sed --help` print wasiverse's manual (part 7 decisions 7, 10 and 12). `sed --version` is handed to the program and answers "unrecognized option", status 1 (EXECUTED at `b79f2eb`; not run again at `75c8eeb`, where wasiverse's documentation says `--version` is not accepted, `docs/wasiverse/programs.md:89`). This amends part 7 decision 12's last sentence and test: `type -t sed` prints `file`.

### A line that pipes into `sed` or edits in place

9. **Input piped into `sed` is gathered whole and bounded at 16 MiB.** By part 6 decision 8; input past `DEFAULT_STDIN_BYTES` answers 137 before the run (part 5 decision 12). The shell's `sed` also reads whole, within 64 MiB (READ, `crates/vfs-shell/src/machine/mod.rs:69`), so no streaming is lost; the bounds change: 16 MiB in, `output_bytes` 16 MiB out (part 5 decision 9), and `fuel`, which `sed` spends at 221,000,000 to 809,000,000 a MiB for typical scripts and 2,148,000,000 for a substitution of every byte (EXECUTED at `b79f2eb`, the fuel and provider probes; not run again on the `sed.wasm` of `75c8eeb`). So `s/a/b/g` over 10 MiB of `a` ends at `fuel`, 137, and output grown past 16 MiB ends at `output_bytes`, 137. Reason: ruled 2026-12-16; part 5 owns every figure.
10. **`sed -i` writes the caller's file through part 4's provider, as FreeBSD's `sed` makes its calls.** For each file (EXECUTED, the provider probe, A to C): a `stat` of the file; an `unlink` of `<dir>/.!42!<name>`, which is a `stat` answered `not_found`; an open creating that name, one `stat`; reads of the file, one `read` (part 3 decision 9); a `write` of the new name at its close, with `if_absent`; and a `rename` onto the file, whose vid the record holds, so one `copy` with `replace=True`, `if_vid` from the write and `if_dest_vid` from the read, then one `delete` of the temporary with `if_vid` from the write (part 4 decisions 9 to 11, 16 and 17). `42` is wasiverse's fixed `getpid` (the build still links `-lwasi-emulated-getpid`, `guests/sed/build.sh` at `75c8eeb`). The calls were EXECUTED at `b79f2eb` and not run again on `75c8eeb`'s build, which adds 222's step before `main`; for a `cwd` other than `/` that step adds one `stat` of the directory at the run's start (222 decision 7), which part 6 decision 14 charges (choice 5). With `-i.bak` the file is first renamed to `<name>.bak`, one `move`, since the run did not make it, and the temporary then onto `<name>`, now recorded `absent`, one `move` (EXECUTED, the provider probe, B; READ, part 4 decision 16). A file changed by another caller after the read refuses the `copy` with nothing changed (EXECUTED, [part 4's rename probe](probes/part-4-rename/part_4_what_a_copy_over_and_a_delete_leave_where_a_move_over_loses_the_entry.py), B: `vfs.conflict`); `sed` prints "sed: rename(): …", removes its temporary and exits 1 (READ, `main.c:391-395`), and the refusal is a warning of the `Run` (part 6 decision 20). Two runs editing one path at once share the temporary's name; one fails so, and nothing is lost, since each `copy` carries the version its run read. The `copy` needs `contribute` on the file, and the `delete` the mount's `delete` capability (part 4 decision 16). Reason: part 4 owns the provider.
11. **Without a backup suffix, an in-place edit keeps the file's entry: its history, edges, owner and executable bit.** One replacing `move` put the file's entry in the trash (EXECUTED, the vfs probe, B); part 4's decision 16, amended for this fact, makes the rename a `copy` and a `delete`, which leaves three versions, the bit true and the temporary alone in the trash (EXECUTED, [part 4's rename probe](probes/part-4-rename/part_4_what_a_copy_over_and_a_delete_leave_where_a_move_over_loses_the_entry.py), A). An edit is eight verb calls, where the shell's made three, and one deleted row, the temporary's. With `-i.bak` the backup takes the file's versions, edges, owner and bit, and `<name>` is a new entry without the bit, POSIX's outcome, listed in decision 14 (READ, part 4 decision 16). This part re-decides none of it; `test_sed_i_keeps_the_files_entry` holds it for `sed`. Reason: a lost history for each of 242 measured edits is a change no caller asked for.
12. **Through a session, `sed` passes the session's guard.** Its file calls go through `SessionRouter(guard)` (part 6 decision 7), so `cat /a.md; sed -i … /a.md` in a session's lines is held to what the session's read showed, as the shell's `sed -i` is today (`tests/shell/test_session_lines.py:94-111`). Reason: spec 5 part 19 decision 14.
13. **`xargs sed …`, `env … sed …` and `timeout N sed …` start one run for each command they start.** Each is resolved as a command word (spec 5 part 9 decision 32). Reason: no new rule; stated because each start is a run, priced under Cost.

### What changes for a caller

14. **The differences between the shell's `sed` and wasiverse's are these, and the docs list them.** Of the 61 `sed` cases, 49 answer the same and 12 differ (EXECUTED at `b79f2eb`, the corpus probe; not run again at `75c8eeb`, whose `sed.wasm` is the same sources and patch with 222's step linked, Terms); the host's GNU `sed` matched 11 of the 12, and the harness also changes `options-through-one-reader`, whose record is replaced. The last column names the probe that ran each row (EXECUTED) or the source it was read in (READ); the shell's column is READ in `crates/vfs-shell/src/programs/sed/` (`compile.rs:241-339`, `:603`).

    | Form | Shell's `sed` | wasiverse's `sed` | What a caller's line sees | By |
    |---|---|---|---|---|
    | `0,/re/` (case `address-zero-regex-range`) | GNU's range from line 0 | prints nothing for it, status 0 | silently fewer lines | corpus |
    | `1i\text`, `1a text`, `2c text` on one line (`append-insert-change-one-liners`) | taken | "command a expects \ followed by text", status 1 | the line fails; write `a\` and the text on its own line | corpus |
    | `{s/x/y/;p}` with no `;` before `}` (`braces-group-commands-under-an-address`) | taken | "extra characters at the end of p command", status 1 | write `p;}` | corpus |
    | `\U`, `\L`, `\u`, `\E` in a replacement (`case-conversion-escapes`) | GNU's case conversion | read as the letters `U`, `L`, `u`, `E` | silently wrong text, status 0 | corpus |
    | `-s` (`line-numbers-continue-across-files-without-s`) | separate files | "unrecognized option: s", status 1 | the line fails | corpus |
    | a missing file among others (`missing-file-fails-but-processes-others`) | status 2 | status 1 | the status alone | corpus |
    | `-` as an operand (`reads-stdin-and-dash`) | standard input | "sed: -: No such file or directory", status 1 | the line fails | corpus |
    | `first~step` (`step-address-first-tilde-step`) | GNU's step | "invalid command code ~" | the line fails | corpus |
    | `s/x/y/2g` (`substitute-nth-occurrence`) | from the second match on | "more than one number or 'g'", status 1 | the line fails | corpus |
    | an error's words (`unterminated-s-is-an-error`) | `sed: -e expression #1, char 5: unterminated `s' command` | `sed: 1: "s/a/b": unterminated substitute in regular expression` | the words; the status is the same | corpus |
    | `-z` (`z-separates-on-nul`) | NUL-separated lines | "unrecognized option: z", status 1 | the line fails | corpus |
    | long options: `--quiet`, `--expression=`, `--in-place`, `--regexp-extended` (`options-through-one-reader`) | taken, by any unique prefix | "unrecognized option", and BSD's usage, status 1 | the line fails; use `-n`, `-e`, `-i`, `-E` | corpus |
    | `--version`, `--sandbox`, `--posix` | taken | "unrecognized option", status 1 | the line fails | forms |
    | `--help` | the shell's manual | wasiverse's manual | another text | READ, part 7 decision 10 |
    | `Q`, `T`, `R`, `W`, `v`, `z`, `F` | GNU's commands | "invalid command code", status 1 | the line fails; `q` then, or `t`, `r`, `w` | forms |
    | `addr,~N`, the `M` flag, `q` or `Q` with an exit code | taken | refused at compile, status 1 | the line fails | forms |
    | `w /dev/stdout`, `w /dev/stderr` | the line's own streams | "No such file or directory", status 1; vfs holds no such path | the line fails; print with `p` | forms |
    | `-i` | one `write` | a temporary, a `copy` over the file and a `delete` (decisions 10, 11) | `.!42!<name>` exists for two calls and stays in the trash; the file keeps its entry | provider; READ, part 4 decision 16 |
    | `-i.bak` | the file keeps its entry; the backup is a copy | the backup takes the file's versions, edges, owner and bit; the file is a new entry without the bit | `chmod +x` again; `versions` of the file shows one | provider, B; READ, part 4 decision 16 |

    Unchanged, EXECUTED by the corpus, provider and forms probes: `-n`, `-E`, `-r`, `-u`, `--`, `-e` given twice, `-f`, `-i ''`, `-i -e`, `w` to a file, `y`, `=`, `l`, `N`, `n`, `q`, the hold space, `\n` and `\t`, `\w`, `\s` and `\+` in a regex, `/re/,+N`, `I`, back-references, `$`, multibyte text taken as one character (the provider probe, K), and the five pipelines. The measured log's commonest forms, `sed -n 'A,Bp'` and `sed -n '/re/p'`, are unchanged. Reason: the plan's row, "the list of differences"; part 19 decision 21.
15. **The `sed` cases keep bash's records and run on the vfs host with wasiverse's `sed`.** Each of the 61 gains the header line `# wasiverse: sed`. The crate's `support::Case` gains `wasiverse: Option<String>` from that header; `corpus.rs`'s `corpus_matches_the_known_failures_list` and `examples/score.rs` leave out such a case, since the reference host runs no program; `the_deltas_list_is_exhaustive` keeps every case, so each line of `deltas.txt` that names a `sed` case still names a case, and each such case's `.shell.json` is still named in `deltas.txt`; `parse_corpus.rs` still parses it. `tests/programs/test_sed_cases.py` runs exactly those cases through `cli` on the vfs host, marked `programs("sed")`, and judges each as the crate does. The helper becomes `_cases(*, with_deltas: bool = False)`; the runner calls it with `with_deltas=True` and judges a delta case against its `<name>.shell.json`. Each of the 11 other cases of decision 14 gains `<name>.shell.json`, and `options-through-one-reader.shell.json` is replaced: each is the runner's answer, written under `VFS_RECORD_SHELL_ANSWERS=1` and never by hand, and must show the change decision 14's row names; each gains a line in `tests/shell/deltas.txt` beginning "wasiverse's sed:" with that row's words. `README.md` documents the header; `test_corpus_shape.py` holds its value one of the nine programs. `which/names-programs` stays a crate case. The helpers `_seeded`, `_stream`, `_as_written` and `_cases` move from `tests/shell/test_host.py` to `tests/support/shell_cases.py`, imported by both. Reason: a record is bash's and never written by hand (`tests/shell/README.md`), and moving a case gains nothing.
16. **Tests that ran the shell's `sed` for another purpose are changed.** Crate: `linear_regex.rs:450-452` drops its three `sed` bodies, and its five `grep` and `[[ =~ ]]` bodies keep the engine's pin; `laws.rs:666` becomes `head -n 1 a.txt`, `:801` and `:829` use `tr 0 1`; `safety.rs`'s two `sed --sandbox` tests and their helper go; `manuals.rs:92`, `:820` and `:844` lose `sed`; `measured_corpus.rs`'s `WEIGHTED_RUN_FLOOR`, 75, becomes the rate measured after the removal, since lines 3 and 6 of the sample type `sed` and nothing else missing (READ), with a comment saying `sed` left for wasiverse's program, and the commit states the rate. Python: `test_a_sandboxed_sed_writes_no_file_through_the_router` (`tests/shell/test_host.py:1497`) and the `sed --version` assertion (`tests/shell/test_programs.py:728`) go; the two `sed` tests of `tests/shell/test_session_lines.py` move to `tests/programs/test_sed.py`, marked `programs("sed")`, assertions unchanged; spec 5 part 19's `test_exec_of_a_word_through_a_session` expects, for `exec /bin/sed -i` of a changed file, status 1, the file unchanged and a warning `vfs.conflict.changed` from the refused `copy` (decision 10). Reason: a removed test pinned only the shell's `sed`.
17. **No text of vfs offers `sed` as the way to do something.** The hint "narrow it with head, tail or sed -n" becomes "narrow it with head or tail" in `src/vfs/mcp/schemas.py:126` and `src/vfs/mcp/line_tool.py:67`, and their tests (`tests/mcp/test_schemas.py:884`, `tests/mcp/test_line_tool.py:105`) follow; `documentation/reference/shell.md:91` drops "and `sed -n`". Reason: on a host with no program installed, a hint naming `sed` sends a caller to a word that answers 127.

## Cost

The multipliers are the verb call, about 150,000 a day and 20 a second at peak, and the plan's row "`sed` runs, part 8": at most 97,500 runs a day, 13 a second at peak, an upper bound that takes every verb call as a line of the measured log's 0.65 `sed` a line.

| What | Multiplier | Arithmetic | Figure |
|---|---|---|---|
| Added rows and policy steps | per `sed` | one `exec` row each; a file read is one `read`, as the shell's `stat` and `read` were | at most 97,500 a day, 65% over 150,000 |
| Provider calls | per run | 1,024 bytes a read call (EXECUTED at `b79f2eb`, the provider probe, H: 1,025 for 1 MiB; not run again at `75c8eeb`): about 6 for a 4 KB file | about 585,000 hops between threads a day, 78 a second at peak; `fuel` ends a read near 90 MiB, before `max_file_calls` near 156 MiB |
| Places held | per run | 13 a second × about 2.6 ms warm (research) | about 0.03 of `RUN_PLACES` at peak |
| Fuel | per MiB of input | 221,000,000 to 809,000,000, worst 2,148,000,000 | bounded by `fuel`, 20,000,000,000 a run |
| `sed -i` | per file edited | 8 verb calls (the `exec`, three `stat`, one `read`, one `write`, one `copy`, one `delete`), where the shell's made 3 | 242 in 12,627 lines: at most about 2,875 edits, 23,000 verb calls and 2,875 deleted rows a day; at the 90-day retention about 259,000 deleted rows standing beside the deployment's 450,000, one name `.!42!<name>` a file edited |
| A 10,000-file `sed -i` | per run | 7 verb calls a file past the `exec` | ends at `verb_calls` after about 1,428 files, 137, the earlier edits kept; `xargs sed -i` starts one run a batch |
| Loads | per process | the module, 132,617 bytes at `75c8eeb` (131,147 at `b79f2eb`), once (EXECUTED at `b79f2eb`) | no compile at a run |

- **A `sed` waits for a place** behind any run, at most its deadline (part 5 decision 13), where the shell's ran in the line; at part 5's 0.4 places in use, a wait is rare on four cores or more.
- **No lock is held across a run.** Each of `sed -i`'s calls commits on its own; a read never waits on it.

## Security

`sed` is code a caller typed, run as that caller.

- **What it reaches**: the caller's files through part 3's provider at `/`, each call a verb as the caller, every policy and a session's guard (parts 3, 4 and 6). It has no door (`has_host_door = false`, `crates/wasiverse-manifest/artifacts.toml:313` at `75c8eeb`, `:288` at `b79f2eb`; its `Program.tools` is false).
- **What it cannot reach**: a host directory, the network, a process; `e` is refused (EXECUTED at `b79f2eb`; READ at `75c8eeb`, `docs/wasiverse/programs.md:89`).
- **`w` and `-i`** write only where the caller may write, so `--sandbox` guards nothing more. The temporary `.!42!<name>` is visible from its `write` to its `delete` to whoever may list its directory, then in the caller's trash.

## Left as it is

- **`man` and `help` for a wasiverse word**: [their own spec](../2026-12-17-man-and-help-print-the-manual-of-a-word-in-bin/spec.md).
- **GNU forms FreeBSD's `sed` lacks**: vfs runs the program as shipped.

## Tests

Each is seen failing before its code, and reads no clock.

In `tests/programs/test_names.py`, with no program's files (part 2 decision 27):

- `test_no_table_of_the_shell_holds_a_wasiverse_word`: for each of the 31 words, `shell_clash` answers `None`, and `library_programs()` holds none.
- `test_every_wasiverse_word_is_served_once_installed`: with a double of `wasiverse.catalog` installing all nine programs, `served_words` holds the 31 words, each mapped as decision 1's table says.
- `test_sed_not_installed_is_command_not_found`: over an empty store, the line `sed p` answers 127, "command not found", with no hint; `type -t sed` and `which sed` print nothing, status 1; `stat /bin/sed` answers `vfs.not_found`.
- `test_the_name_check_refuses_sed_as_a_wasiverse_word`: `add_tool` of a tool named `sed` raises "clashes with a wasiverse program"; `remove_tool("sed")` raises "is shipped with vfs".
- `test_sed_installed_is_a_served_word`: with `sed` installed by the double, `type -t sed` prints `file`, `which sed` `/bin/sed`, and `read /bin/sed` answers the double's manual, with `run_word` counted zero times.
- `test_no_hint_names_sed`: the texts of `schemas.py` and `line_tool.py`, and every value of `_HINTS`, hold no word `sed`.

In `tests/programs/test_sed.py`, marked `programs("sed")`:

- `test_a_piped_sed_is_handed_its_input_whole`: `printf 'x1\nx2\n' | sed s/x/X/` prints `X1\nX2\n`; the line made one `exec` row and one run, counted.
- `test_input_past_16_mib_is_refused_before_the_run`: 16 MiB and one byte piped into `sed p` answers 137 with zero runs.
- `test_sed_i_edits_through_the_provider_with_eight_verb_calls`: `cd /work; sed -i s/TODO/FIXME/ a.txt` stores the edit; the call log holds the `exec` row and, beneath it, three `stat`, one `read`, one `write`, one `copy` and one `delete`, counted.
- `test_sed_i_keeps_the_files_entry`: after `sed -i` by `alice` of `bob`'s file with the bit and two versions, `versions` answers three, the bit is true, and `/trash` holds the temporary alone; with `-i.bak`, `a.txt.bak` holds the old body, two versions and the bit, `a.txt` one version and no bit, and `/trash` is empty.
- `test_sed_i_of_a_changed_file_changes_nothing`: a router double writes the file as another caller just before the run's `copy`; the line answers status 1, that body stands, the `Run` holds one `vfs.conflict` warning, and `/work` holds no `.!42!` file.
- The two tests moved from `tests/shell/test_session_lines.py`, unchanged.
- `test_sed_refuses_e`: `sed 'e date'` answers status 1 with "command 'e' is not available in the sandbox".

In `tests/programs/test_sed_cases.py`, marked `programs("sed")`: `test_a_sed_case_runs_on_the_vfs_host_as_recorded`, one node for each of the 61 cases (decision 15), marked `slow`: about 14 s of one worker's time, at the existing vfs-host runner's 0.23 s a case (EXECUTED by the review).

In the crate: `crates/vfs-shell/tests/standing_programs.rs::the_library_has_no_sed`: `type -t sed` prints nothing, status 1, and `sed p` answers 127.

## Scope

In: the crate files of decisions 3, 15 and 16; the 61 cases' headers, 11 new `.shell.json` files and one replaced, `crates/vfs-shell/tests/measured_corpus.rs`, `tests/shell/deltas.txt`, `README.md` and `test_corpus_shape.py`; `tests/support/shell_cases.py`, new; the Python tests of decision 16; the files of decision 17; part 7's `test_which_and_type_name_a_words_path` for `type -t sed`; the three new test files; the docs below. After the Rust edit, `uv sync --all-extras --group dev --reinstall-package vfs-py`. The pull request runs the test files it touches, `cargo test -p vfs-shell`, `ruff check`, `ruff format --check`, `ty check` and `scripts/docs.sh check`; its CI is the gate.

Out:

- How a rename keeps or moves an entry: part 4's decision 16, as amended (decision 11).
- Every face of a served word: parts 6 and 7.
- Names wasiverse does not ship: spec 8.

## What the docs must say

- `documentation/reference/programs.md` (part 6's) gains "`sed`": FreeBSD 14.2.0's `sed` as wasiverse ships it; decision 14's table; what `-i` writes; present only where the host ran `wasiverse download sed`, or `wasiverse.download(["sed"])` in Python (`sed.wasm`, 132,617 bytes at `75c8eeb`; READ, `docs/wasiverse/cli.md:107-112`; at `b79f2eb` the command was `wasiverse-py download --programs sed` and the file 131,147 bytes), 127 otherwise. It gains decision 1's table as "What each word does in vfs".
- `documentation/reference/shell.md`: `sed` leaves the list of builtins at `:144`, and "grep, sed and findutils" becomes "grep and findutils"; the heading "`cp`, `mv`, `rm` and `sed`" becomes "`cp`, `mv` and `rm`", and the `sed` paragraph at `:304` moves to `programs.md`; `:91` as decision 17.
- `documentation/get-started.md` (part 2's paragraph): a file system made with no program installed has no `sed`, `jq`, `awk` or `python3`, and a line answers each 127; `sed -n 'A,Bp' f` is `head -n B f | tail -n +A`.
- The glossary's "Wasiverse word" (part 6's) gains `sed` among its examples.

## Earlier decisions this reverses

- Spec 5 part 19 decision 7 for `sed`: `read /bin/sed` answers wasiverse's manual, not the shell's.
- Spec 5 part 19 decision 16 for `sed`: `type -t sed` prints `file`, not `builtin`.
- Part 7 decision 1's sentence "`sed` is the shell's until part 8", and decision 12's "`sed` keeps the shell's answer, `builtin`, until part 8": fulfilled here.

## Not checked

- The release's `sed.wasm` was not fetched; one built here at the digest of `b79f2eb` was run. At `75c8eeb` the pin is another (`6c38ede8…`), no release exists, and that file was neither built nor run here.
- The pass of 2026-12-18 against `75c8eeb` ran no probe: the build, corpus, provider, fuel and forms probes were not run again, and every EXECUTED line about wasiverse's `sed` holds at `b79f2eb` only. `docs/wasiverse/guests.md`, cited at `b79f2eb`, does not exist at `75c8eeb`; its fact is cited in `docs/wasiverse/programs.md`.
- The 61 cases ran under the host's bash 5.2 with a stand-in, not through vfs, which cannot import wasiverse here.
- `sed -i` through part 4's provider was not run, with or without `-i.bak`: a recording provider ran it, and the rename probe the verbs it maps to.
- The memory a `sed` instance takes was not measured.
- A `sed` waiting for a place behind another run was not run.
- A pathological regex was not run: wasiverse's `sed` uses wasi-libc's regex, bounded only by `fuel` and the deadline (part 5), where the shell's engine is linear; it is in no row of decision 14.
- `sqlite3`, `rg` and `awk` were not run; their rows are READ.
- The share of verb calls that are lines is not known; the Cost takes the upper bound.

## Choices to confirm

1. **Whether a file system with no wasiverse files has no `sed`.** The side taken: yes. The ruling of 2026-12-15 and part 2 decision 6, no program by default; one home is one answer for `/bin/sed`. The other side keeps the shell's `sed` as a fallback where wasiverse's is absent, at the price of two homes whose behaviours differ in decision 14's 19 rows. Part 19 decision 21 is read as applying to hosts that installed `sed`. The docs say plainly that `sed`, like every program, needs the fill step. On a file system made with no program installed, `sed` is 12.1% of the measured pipeline segments and its commonest form, `sed -n 'A,Bp'`, answers 127; `head`, `tail` and `grep -n` remain.
2. **What an in-place edit leaves.** The side taken: part 4's amended decision 16, a `copy` over the file and a `delete` of the temporary, which keeps the file's entry without a backup suffix at the price of eight verb calls and one deleted row an edit (decision 11). The other side is one `move`, which is cheaper by a call and puts the file's history, edges, owner and bit in the trash at every `sed -i` and `perl -pi`.
3. **Where the `sed` cases live.** The side taken: in place, with a header (decision 15), so one recorder and one image serve them. The other side moves them to `tests/programs/cases/`, which needs a second recorder root.
4. **Whether a hint names `sed`.** The side taken: no (decision 17). The other side keeps "head, tail or sed -n", which is true only where `sed` is installed.
5. **How many verb calls a `sed -i` run makes once 222's step is built.** Found on 2026-12-18: at `75c8eeb` every catalogue program, `sed` among them, enters the call's `cwd` before `main` with one `stat` of it, a file call, and makes none for `/` (wasiverse 222 decision 7, built by `a6ea535`; `guests/common/start_dir.c:12-13`; `tests_wasiverse/test_cwd.py:339-355`). Decision 11 and the Cost count eight verb calls an edit, and `test_sed_i_edits_through_the_provider_with_eight_verb_calls` runs `cd /work; sed -i …` and counts three `stat`; with the step, that run makes a fourth `stat`, of `/work`, beneath the same `exec` row, and nine in all. The step is one call a run, not a file: a run that edits N files makes 7N + 2 verb calls with a `cwd` other than `/`. The options: the test counts the step's `stat` apart and the per-file count stays eight; or the decision and the Cost count nine for a one-file edit in a directory. The side this text still takes: decision 11's eight a file edited, as reviewed, with the step stated here as one more call a run; the test is the one place that must change, and stating the step apart is the cheaper to reverse, since part 6 decision 14 already charges it to the run.

## One line

Each of the 31 wasiverse words has one home, wasiverse, recorded with what it does in vfs; the shell's GNU-style `sed` is removed in the commit that serves wasiverse's FreeBSD `sed` at `/bin/sed`, so a piped `sed` gets its input whole up to 16 MiB, `sed -i` writes through part 4's guarded provider and keeps the file's entry without a backup suffix, 12 of the 61 recorded cases change as listed, and a host with no program installed has no `sed`.
