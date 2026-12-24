# Each name has one home, and `sed` leaves the shell for wasiverse's in one commit

A draft, written on 2026-12-16 and rewritten on 2026-12-22 for the release of wasiverse 0.1.0 and for `/bin` as spec 5 built it. It is part 8 of [the plan](plan.md). It was [reviewed twice](reviews/part-8-spec-review.md) on 2026-12-22 and amended for every finding. The review's standing verdict is "Fit to build once choice 1 is ruled for the move". Nothing is built. **The part waits on that ruling, whether `sed` leaves the shell at all: the text is written for the ruling of 2026-12-15 that it does, and the review's evidence, found since, favours keeping the shell's `sed`.** It was checked against spec 5's follow-up branch, `spec-5-side-specs`, at `14eed554`, and against wasiverse 0.1.0, tag `wasiverse-v0.1.0`, commit `08726512`. READ marks a fact read in the named file. EXECUTED marks a fact run by a probe under [probes/release-0.1.0/](probes/release-0.1.0/), each beside its output. Six probes were written for this part: *the cases* is `the_shells_sed_cases_through_lines_with_wasiverses_sed`, *the forms* is `which_sed_forms_answer_otherwise_in_a_line`, *the costs* is `what_a_line_pays_and_meets_once_sed_is_a_program`, *the crate* is `what_the_shells_crate_loses_with_its_sed`, which takes about two minutes, *the readers* is `who_can_read_what_an_edit_in_place_leaves`, and *the loop* is `what_a_loop_a_race_and_a_long_name_do_to_sed`. *The review* marks a fact run for the review alone, whose probes are not kept. All but *the crate* take `sed` out of the shell's tables of names in one process and run wasiverse's through `cli`, over part 4's prototype of the files.

## The outcome wanted

A caller types `sed` as before, and one program answers it, whether the word is typed in a line or run by `exec`.

```
$ type -t sed; which sed
file
/bin/sed
$ printf 'x1\nx2\n' | sed s/x/X/
X1
X2
$ sed -i 's/TODO/DONE/' notes.txt       # writes notes.txt as the caller; its history stays
$ sed -n '/x/{p;q}' notes.txt           # a GNU form that FreeBSD's sed refuses
sed: 1: "/x/{p;q}": extra characters at the end of q command
```

- **Each of the 31 wasiverse words has one home, wasiverse.** `sed` is the one that has two today.
- **`sed` is FreeBSD's `sed` 14.2.0, as wasiverse ships it**, and the shell's own is gone in the same commit.
- **The common forms keep their answers, and each form that changes is on a page** with what to write in its place.
- **Where the host downloaded no `sed`, there is none.** A line answers 127, `command not found`, and `/bin` of a new database holds 111 entries.

## Builds on

- **Ruled 2026-12-15**: `sed` and `jq` come from wasiverse, and a program's manual is the text wasiverse ships.
- **[Part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md)**, not built, and the one part this waits for: `ShippedWord.program` (its decision 1), `served_words` (2), `UNSERVED_PROGRAMS` (3), the counts of `/bin` (6), `run_program` (8), the answers (13 to 16), a pipe (17), the hints (18), the name check (20), an entry whose program is gone (22), and the fixture that hides every program from a test that names none (23).
- **[Part 4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md)**, not built: `rename` (its decision 19), which keeps the entry of a file edited in place, `hold_bytes` (8), and a session's guard handed as it is, as `ProgramRouter` (25, 26).
- **[Part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md)**, not built: the figures of a run (its decisions 3 to 13), and the places on `RouterLines.run_places` (14 to 16).
- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**: `PROGRAM_WORDS`, `downloaded_programs()`, `shared_wasiverse()` and the marker `programs(*names)`.
- **The order**: after part 6, in any order with parts 9 to 13. Nothing waits on this part, and this part waits on choice 1.

## Terms

The plan's terms hold. This part adds two.

- **The shell's `sed`**: the `sed` in GNU's style in `crates/vfs-shell/src/programs/sed/`, which runs inside a line's own machine.
- **A form**: one way of writing a `sed` command, such as `sed -n '2,4p' f`.

## What is so today

### The names

- **Of the 31 words, `sed` alone is also one of the 112 shell words**, and none is a builtin or a keyword of bash (EXECUTED on this tree, by comparing `PROGRAM_WORDS` with `shipped_words()`).
- **19 of the 31 have a hint for a line that cannot find them** (`src/vfs/shell/unavailable.py`). Part 6 removes 17 of them and part 9 the other two, so no word is left that is both served and called absent.

### The shell's `sed`

- **It is 2,734 lines of Rust in four files**, with its entry point in `crates/vfs-shell/src/programs/mod.rs:643-730`, its options in `specs/search.rs:164-232` and its manual in `manuals/search.rs:57-75` (READ). The names, `/bin` and the manuals of Python are all drawn from the crate's list, so no Python code names it.
- **Taking it out leaves nothing else unused in the crate, and 15 tests fail**, in five files, with 61 cases of the corpus. The measured sample of 100 lines runs 71 where it ran 75 (EXECUTED, *the crate*).
- **61 cases type `sed`**: 56 in `tests/shell/cases/programs/sed/`, and five more. Through `cli` each answers as recorded today (EXECUTED, *the cases*).

### wasiverse's `sed`

- **Of the 61 cases, 49 answer the same and 12 do not** (EXECUTED, *the cases*). Of 142 forms, 75 answer the same. The other 67 include those that only print a manual, a version or an error in other words (EXECUTED, *the forms*).
- **It is small.** `sed -n 1p` spends 13,803 instructions and took 0.7 ms, and a run holds 1.1 MiB (EXECUTED, *the costs*). It reads a file 1,024 bytes a file call, so 1,024 calls for each MiB (EXECUTED, `how_many_file_calls_a_large_read_takes`).
- **It edits in place by a temporary file.** It writes `.!42!<name>` beside the file and renames it over the file (EXECUTED, *the costs*).
- **`e` and `s///e` are refused** with status 1 and a message that names the sandbox (EXECUTED, *the forms*).

## The problem

`/bin/sed` would have two homes once part 6 serves wasiverse's words, and the ruling of 2026-12-15 gives it to wasiverse. `sed` is also the fourth word agents type most. A log of 12,627 lines held 8,180 pipeline segments of it, 12.1% of all: 7,739 of `sed -n` and 242 of `sed -i` (READ, `context/research/studies/2026-10-15-agent-shell/experiments/e2/commands.md:12`, `:207`, `:245`). So the move changes what a common line costs, what some lines answer, and who may edit in place. Each of those must be stated before it is met.

## Decisions

### One home

1. **`"sed"` leaves `UNSERVED_PROGRAMS` in `src/vfs/programs/words.py`, in the commit that takes `sed` out of the crate.** Where it is the last name there, the constant and its use in `served_words` go too, as part 6's decision 3 says. No other Python code serves the word: `shipped_catalogue()` no longer holds it, since the crate's list does not, and `with_programs` adds it where the program is downloaded. Reason: one commit, so that `/bin/sed` never has two homes and a host that downloaded `sed` is never without one.
2. **After this commit no word of `PROGRAM_WORDS` is a shell word, a builtin, a keyword or a refused program, and a test holds it.** Reason: this is the whole of "one home". A later pin of wasiverse that adds a name the shell has then fails the test and is decided, not met. The table of hints joins the test for every word but those of a program still in `UNSERVED_PROGRAMS`.
3. **The table of words stays part 6's and part 6's page holds it.** This part writes no second record of what each word does. Reason: the earlier text's table of 31 words repeated what the page, the manuals and parts 9 and 11 say.

### What `/bin` holds, and what a line answers with no `sed`

4. **Where the host downloaded no `sed`, a new database's `/bin` holds 111 entries, and `sed` in a line answers 127, `command not found`, with no hint and no warning.** `type -t sed` prints nothing, `which sed` exits 1, `stat /bin/sed` answers `vfs.not_found`, and `exec` of it 127 (EXECUTED, *the costs*). The rest of the line goes on, as after any command not found.

    | Programs downloaded | Entries of `/bin`, this part and part 6 | With parts 9 and 11 |
    |---|---|---|
    | none | 111 | 111 |
    | `sed` alone | 112 | 112 |
    | every one | 135 | 141 |

    The shell's `sed` is not kept as a second answer for that host. Reason: ruled 2026-12-15. One name that answers as GNU's on one host and as FreeBSD's on another would be the two homes this part removes, and a caller could not tell which it had. No hint is added, since part 6's decision 18 gives none to any word a host did not download. Choices 1 and 2 give the other sides.
5. **A database that an earlier version wrote keeps its entry at `/bin/sed`, and nothing removes it.** Where `sed` is downloaded, the start writes wasiverse's manual there. Where it is not, the entry holds the old manual, `/bin` holds 112, and a line's `sed` answers 126, `sed: the tool is not available in this process` (EXECUTED for both, *the costs*). It is part 6's decision 22 for any program no longer downloaded. Reason: a second rule for one word is worth less than the entry costs, and vfs is not released, so no one's database holds one.
6. **`sed` is met only where `/bin` can hold it.** Where the root's permission is `read`, where `write` is masked on it, or where its storage keeps no tool entries, a line still runs the shell's words and has no `sed`, 127. Reason: part 6's decision 6, for every wasiverse word. It is new for `sed`, and the production page says so.

### What a caller meets

7. **`sed` is judged as every wasiverse word is.** `type -t sed` prints `file` and `command -v sed` prints `/bin/sed`, where they printed `builtin` and `sed`. `builtin sed` answers `not a shell builtin`, 1. `sed --help` prints wasiverse's manual. `man sed` answers 16, `No manual entry for sed`, until [its own spec](../2026-12-17-man-and-help-print-the-manual-of-a-word-in-bin/spec.md) is built (EXECUTED, *the forms*). **A `sed` typed in a line is now one `exec` step**, so a policy that denies `exec` of `/bin/sed` refuses it there, 126, where the shell's was no step (EXECUTED, *the costs*). Reason: part 6 adds no second rule for a word, and neither does this.
8. **The name check says that `sed` is a wasiverse program.** `add_tool` of a tool named `sed` raises "cannot register tool 'sed': clashes with a wasiverse program", where it said "a library shell program". `remove_tool("sed")` raises "'sed' is shipped with vfs" where it is served, and "is not registered" where it is not. Reason: part 6's decision 20, met with no code here.
9. **These forms change, and the page lists them.** Nothing is translated: vfs hands `sed` the words it was given. All were run (EXECUTED, *the forms*, *the cases* and part H of *the costs*).

    | Form | The shell's `sed` | wasiverse's `sed` | Write instead |
    |---|---|---|---|
    | `N` with no next line, as `N;s/\n/ /` on an odd number of lines | prints the lines it holds | **status 0, and those lines are dropped, from the file too with `-i`** | `$!N` |
    | `$a\` alone, to end a file with a newline | adds it | **status 0, and nothing is added** | `[ -z "$(tail -c 1 f)" ] \|\| echo >> f` |
    | `p` on a last line that has no newline | ends the first copy | **status 0, and the two copies are joined** | end the file with a newline first |
    | `1i\`, a newline, and text that the script's end cuts off | a whole line | **status 0, and the next line is joined to the text**: `topa1 b2` | end the text with a newline |
    | `:a;N;$!ba;s/\n/,/g`, or any label with a `;` after it | runs the commands | **status 0, and none of them is run**; standard error says `unused label` | `-e ':a' -e 'N;$!ba' -e 's/\n/,/g'`, or `tr` |
    | `\U`, `\L`, `\u`, `\l`, `\E` in a replacement | change the case | **status 0, and the letters `U`, `L` and the rest are put in the text** | `tr`, or `awk`'s `toupper` |
    | `0,/x/` | from line 0 | **status 0, and no line is selected** | `1,/x/`, which looks for the end from line 2 |
    | `{p;q}`, `{s/x/y/}`: a `}` straight after a command | taken | status 1, `extra characters at the end of q command` | `{p;q;}` |
    | `1i text`, `$a text`, `2c text` | taken | status 1, `expects \ followed by text` | `i\`, a newline, the text **and a newline** |
    | `a\text`; and `-e 'a\'` with the text in the next `-e` | taken | status 1 | `a\`, a newline, the text and a newline |
    | an option after the script or a file, as `sed s/a/b/ -i f` | read as an option | status 1, `-i: No such file or directory`; it is taken as a file's name, and **the file is not edited** | options first |
    | `t`, `b` or `bend` and then `;` | taken | status 1, `undefined label` | a new `-e` after the label |
    | `# text` after a command | a comment | status 1 | a comment on its own line |
    | `s/a/b/2g` | from the second on | status 1 | `awk`, or `perl` |
    | `1~2`, `2,~4` | GNU's steps | status 1 | `awk 'NR%2'` |
    | `2q5`, `Q`, `R`, `W`, `F`, `z`, `v` | GNU's commands | status 1, `invalid command code` for each but `2q5` | `q`, `r`, `w` |
    | `-s`, `-z`, `-l N`, and each long option but `--help` | taken | status 1 | `-n`, `-e`, `-E`, `-i`, `-f` |
    | `-` or `/dev/stdin` as a file; `-f /dev/stdin` | standard input | status 1 | leave the name out; `-f -` |
    | `<(cmd)` as a file | read | status 1 | a pipe |
    | `w /dev/stdout`, `w /dev/stderr` | the line's streams | status 1 | `p` |
    | a missing file among others | status 2 | status 1; the others are still read | |
    | a directory as the file, or address `0` | status 4, or 1 | status 0, and nothing | |
    | no script | status 1 and the usage | status 0, and the input is copied | |
    | `l` on letters outside ASCII | octal | status 0, the letter itself | |
    | `\d` in an extended expression | the letter `d` | status 0, a digit | |
    | `sed -i '' s/a/b/ f`, as on macOS | reads `s/a/b/` as a file, and changes nothing | **edits `f`** | |

    Alike are `-n`, `-E`, `-r`, `-e` given twice, `-f`, `-f -`, `-i`, `-i.bak`, `-Ei`, `w` to a file, `y`, `=`, `l` on ASCII, `n`, `$!N`, `G`, `h`, `x`, `/x/I`, `,+N`, `$`, `!`, `\n` and `\t`, `\b`, `\<`, `\w`, `\s`, `\+`, and `sed` under `xargs`, `find -exec`, `env`, `timeout`, `command` and `$(...)`. So `sed -n 'A,Bp'`, the commonest form, is alike. Reason: ruled 2026-12-15. **The first seven rows are wrong with status 0**, and six of them say nothing on standard error, so the page keeps them first.
10. **`sed -i` needs the right to write in the file's folder, not only to the file.** A caller who may write `/w/f` and only read `/w` edited it in place with the shell's `sed`, and now gets `sed: f: Permission denied`, 1, with the file as it was. A caller with `contribute` on the folder edits, and no temporary file is left behind (EXECUTED for each, *the costs*). Reason: the program makes a file beside the one it edits, as on any system. Giving it another way would be a rule for one word. `>`, `edit` and `tee` still write such a file.
11. **`sed -i` keeps the file's history, owner and bit, and puts one temporary file in the trash.** The rename is part 4's `copy` over the file and `delete` of `.!42!<name>`. With `-i.bak` the history and the bit go to the backup, and the file is a new entry, where the shell's `sed` left the entry in place. Part 4 owns both. Another caller's change between the read and the rename refuses the edit: `sed: rename(): Stale file handle`, or `sed: fclose(): Stale file handle` where the other caller's run was itself editing `f` in place, since both name one temporary file (EXECUTED, `what_a_program_sees_when_a_write_is_refused` and *the loop*). The status is 1, with one warning of kind `vfs.conflict.changed` or `vfs.conflict`, and the other caller's text stays. The shell's `sed` answers 0 to both of two such edits, and one can be lost (EXECUTED, *the loop*). A file whose name is longer than 250 bytes is refused, `Filename too long`, since the temporary's name is four bytes longer; the shell's `sed` edited it (EXECUTED, *the loop*).
12. **Through a session `sed -i` is held as it is today.** `cat f`, another caller's change, then `sed -i` edits the changed text, since `sed` reads the file itself; two edits in one line both land (EXECUTED, *the costs*). The docstring of `Session.cli` (`src/vfs/session.py:723-729`) stays true.
13. **The bounds are part 5's.** Piped input past 16 MiB answers 137 before a run begins (EXECUTED, *the costs*); the shell's `sed` took what the machine's memory held. An edited body past `hold_bytes`, 64 MiB, is refused with `EFBIG` and the file stays. A back-reference inside a repeated group can cost without end: `\(a*\)*\1b` over 60 characters spent the whole `fuel` budget in 2.2 s and was stopped, 137 (EXECUTED, *the costs*). The shell's expressions were linear, and `grep` and `[[ =~ ]]` still are. **A `sed` in a loop is a run for each turn.** A loop of 400 that pipes a line into `sed` took 21 s where it took 59 ms, and one of 2,000 stopped at the deadline, 124, after 866 turns (EXECUTED, *the loop*); the review measured 17 s and 35 ms for the 400. So a loop of somewhere between 600 and 1,100 turns meets the default deadline, by the host's load. The page says to hand `sed` the whole input: `while read … done | sed`, and not `sed` within the loop. The 2,000 lines handed so took 83 ms. No bound is added for `sed`.

### What is deleted

14. **From the crate**: `crates/vfs-shell/src/programs/sed/`; in `programs/mod.rs`, the module line, the row of `PROGRAMS`, `run_sed`, `sed_failed`, `sed_input` and the import of `BTreeMap`; `SED` in `specs/search.rs` with the import of `optional`, and its two uses in `specs/mod.rs`; and the manual in `manuals/search.rs`. The comments that name `sed` at `programs/mod.rs:56`, `machine/regex/mod.rs:1`, `specs/mod.rs:212` and `manuals/mod.rs:42` lose it. The third names `date -I` in its place and the fourth `GNU grep`, since `CommandSpec.attached` still serves `date`. Reason: *the crate* built and ran with exactly these taken out.
15. **From the corpus: the 61 cases that type `sed`, with their records, and the one line of `tests/shell/deltas.txt` that names one.** They are the whole of `tests/shell/cases/programs/sed/`, four under `programs/pipelines/` (`extract-ids-from-errors`, `find-type-f-sorted-basenames`, `replace-in-copies-of-many-files`, `sed-then-sort-then-uniq`), and `programs/cp-mv-rm-mkdir-touch/workflow-make-copy-edit-move-remove`. `programs/which/names-programs` stays, since it runs no `sed` and its answer does not change. The page's counts are written by `scripts/shell_page_counts.py --fix`: 3,472 cases, of which 3,434 pass. Reason: the corpus holds the shell to bash's record, and `sed` is no longer the shell. wasiverse tests its own program, and vfs's own table (decision 17) holds the forms a line types. Choice 4 gives the other side.
16. **From the crate's tests**, the 15 that fail and three more lines:
    - `tests/safety.rs`: its eight `sed` tests go, and the helper `writes` with them.
    - `tests/linear_regex.rs`: the six bodies that pipe into `sed` go from their three tables. The bodies of `grep` and `[[ =~ ]]` stay and hold the expression engine. The comments that name `sed` at `:5`, `:509` and `:619` go.
    - `tests/laws.rs`: the `sed` rows of the two laws of a slice go, and `sed -n 1p a.txt` becomes `head -n 1 a.txt`.
    - `tests/manuals.rs`: `sed` leaves the list of the group `search`, and the assertion on `sed --he` and the banned text `GNU sed) 4` go. `tests/standing_programs.rs:238` asks for `ls tr`.
    - `tests/measured_corpus.rs`: `WEIGHTED_RUN_FLOOR` becomes 71, the rate measured, and its comment says that the four lines which type `sed` need a program the reference host does not run. The floor is lowered once, which its comment forbids: the four lines are served by a program outside the crate. The comment says so, and that it may only rise from 71.
17. **From Python's tests**:
    - `tests/shell/test_host.py::test_a_sandboxed_sed_writes_no_file_through_the_router` goes, since the program has no `--sandbox`. So do the `sed --version` line of `tests/shell/test_programs.py:728` and the `sed` lines of `tests/shell/test_refusal_words.py:847-849`, and the comment at `:842` loses `sed`.
    - In `tests/shell/test_session_lines.py` the two tests whose names hold `sed` move to `tests/programs/test_sed.py`, assertions unchanged. The three others that use it only as a change use `edit /a.md first mine`; each passed so (EXECUTED on this tree).
18. **No text of vfs offers `sed` as the way to do something.** "narrow it with head, tail or sed -n" becomes "narrow it with head or tail" in `src/vfs/mcp/schemas.py:127` and `src/vfs/mcp/line_tool.py:67`, and in their tests. The two hints that name `sed`, for `awk` and `perl`, leave with part 6. Reason: a hint must hold on a host that downloaded nothing.

## Security

- **What `sed` reaches**: the caller's files through one provider, each call a verb as the caller. It reaches no folder of the host, no process and no network. `e` is refused.
- **`--sandbox` is gone, and nothing it guarded is open.** `r` and `w` read and write only what the caller may.
- **To close it**, close `/bin/sed`. It has no other name. Part 6's table on the production page gains it beside `awk`, `perl` and `sqlite3`.
- **An edit in place can show a closed file's text to the readers of its folder, and the text stays in the trash.** The temporary file takes the folder's rights, not those of the file it replaces. With `/w` open to every reader and `/w/closed` closed to bob, ann's `sed -i` of `/w/closed` left `/trash/w/.!42!closed`, and bob read the new text there (EXECUTED, *the readers*). It is readable beside the file for two or three verbs, and then in the trash for as long as the trash keeps rows. The shell's `sed -i` wrote in one verb and left nothing. Any program that saves by a rename does the same, so the cause is part 4's rename and Perl meets it first, under part 6. Nothing here mends it. Part 4 decided it in its choice 6, a `delete`, and states the exposure in its Security. So the page and the production page say that a file closed to its folder's readers is changed with `edit`, `write` or `>`, or kept in a folder closed as it is.

## Cost

The multiplier is the verb call. The plan's *assumption* is at most 97,500 `sed` a day, 13 a second at peak, which takes every verb call as a line of the measured log. Verb calls were counted (EXECUTED, *the costs*). The milliseconds are medians of nine on a shared machine of four cores under a load of 11, and bind no test.

| What | The shell's `sed` | wasiverse's | At the deployment |
|---|---|---|---|
| Verb calls of `sed -n 1p f` | 2 | 4: the lookup's `stat`, the `exec`, a `stat` of the working directory, a `read` | at most 195,000 more a day |
| Verb calls of a `sed` in a pipe | 0 | 3 | at most 292,500 more a day, 39 a second at peak |
| Verb calls of `sed -i` on one file | 3 | 11: the lookup, the `exec`, five `stat`, `read`, `write`, `copy`, `delete`; 7 for each file more in one folder | 242 in 12,627 lines, so 2,875 edits and 23,000 more calls a day |
| Deleted rows of `sed -i` | none | one, the temporary | 2,875 a day beside the deployment's 5,000; at 90 days 259,000 beside 450,000, so 7% of the live rows where the table says under 5% |
| A line's time | 28 ms, or 24 in a pipe | 44 ms, or 52 in a pipe | 16 to 28 ms more for each `sed`; ten in a loop took 169 and then 412 |
| A `sed` in a pipe, 400 times in a loop | 59 ms | 20,971 ms | 52 ms a turn, three verb calls and a place each (*the loop*, one run) |
| A 1 MiB file | 92 ms | 205 ms | 1,024 file calls, each a turn of the event loop; at the median file of 4 KB, five |
| Places | none | one, for at most the 28 ms | 13 × 0.028 = 0.36 of the 4 places at peak |
| Memory | the line's own | 1.1 MiB a run | nothing beside a Python fork |

- **A `sed` now waits where every place is held, and its line keeps its turn while it waits.** The shell's `sed` never waited for anything. With Python's 0.4 places and this 0.36, about 0.8 of 4 are in use at peak. If runs begin independently of one another, all four are held under 1% of the time. The wait is then for the shortest of the four runs, and the line's deadline bounds it.
- **The bad case is four long Python runs at once.** Then every line that types `sed` waits, most lines do, and soon every line turn is held by one that waits. A verb called directly never waits. A host whose Python runs are long raises `program_runs`, and `lines` with it. Four runs that wait for Python's image at the same moment do this once a process, so a host saves the image to a file (part 9). **Four lines that loop over `sed` do the same as four long Python runs**: each holds a place, or asks for one, until its loop or its deadline ends, so the 0.36 above does not count them.
- **`sed` takes a place all the same.** It is small as a rule and not by any bound: its hold space can grow to `program_memory_bytes`. Choice 5 gives the other side.
- **A 10,000-file `sed -i` ends at `verb_calls` after about 1,428 files**, 137, with those files edited. The shell's ended after about 3,333. `xargs sed -i` starts a run for each of its batches.
- **No lock is held across a run**, and nothing is added to a listing, an index pass or a rebuild.

## What this part asks of wasiverse

None blocks the build. Each would shorten decision 9's table, and is behaviour many callers type.

1. Print the lines held where `N` finds no next line. FreeBSD's `sed` means to drop them, so this is a change of what it is, and not a repair.
2. End the text of `a`, `i` and `c` with a newline where the script ends without one. This is one that silently joins two lines.
3. Take a `}` straight after a command, and a `;` after a label.
4. Take `a text`, `i text` and `c text` on one line.
5. Read standard input for `-`.

## Tests

Each is written and seen failing before its code, but the table of forms alike and the two tests moved, which hold what must not change and pass before and after. Each counts or states, and never times.

- `tests/programs/test_words.py`:
  - `test_no_word_has_two_homes`: `PROGRAM_WORDS` shares no name with `shipped_words()`, bash's keywords or `REFUSED_PROGRAMS`, nor with `UNKNOWN_PROGRAMS` once the words of `UNSERVED_PROGRAMS` are left out.
  - Part 6's `test_the_served_words_are_23_and_the_words_of_unserved_programs_are_not_listed` gains `sed` among the served, and its counts are those of decision 4 for the parts that have landed. `UNSERVED_PROGRAMS` no longer names it.
  - Part 6's `test_bin_holds_112_entries_with_no_program` becomes `test_bin_holds_111_entries_with_no_program`.
  - `test_a_line_with_no_sed_downloaded_answers_127_and_goes_on`: `sed p; echo $?`, `type -t sed`, `which sed`, `stat` and `exec` of `/bin/sed`, as decision 4 says, with no warning and no hint.
  - `test_an_entry_of_sed_from_an_earlier_start_answers_126_or_is_written_over`: one storage with a tool's entry at `/bin/sed` that holds another text; a start with no program leaves it, and one with `sed` writes wasiverse's manual.
- `tests/programs/test_sed.py`, new, marked `programs("sed")`:
  - `test_the_forms_a_line_types_print_what_the_page_says`: a table of a line, its standard output and its status, over one file system. It holds the 75 forms alike in *the forms*, but those that only name a path, and the scripts of the five cases of decision 15 that lie outside `programs/sed/`.
  - `test_the_forms_that_changed_answer_as_the_page_says`: a row for each row of decision 9's table, the seven that are wrong with status 0 among them, `N` with `-i` on an odd number of lines too, with the file's body read after it. A pin of wasiverse that mends one fails here, and the page is corrected with it.
  - `test_a_sed_in_a_line_is_one_exec_step_and_a_policy_can_deny_it`, for one caller and not another; counted by the steps the policy sees.
  - `test_a_piped_sed_makes_three_verb_calls_and_one_on_a_file_four`, counted on the file system's verbs.
  - `test_a_sed_in_a_loop_is_a_run_for_each_turn`: ten turns of `echo | sed` are 30 verb calls and ten runs.
  - `test_the_shells_faces_name_sed_as_a_program`: `type -t sed` prints `file`, `command -v sed` prints `/bin/sed`, and `builtin sed` answers 1.
  - `test_an_edit_in_place_keeps_the_files_entry`: three versions, the bit and the owner after two edits, the call counts of the Cost table, and the temporary alone in the trash; with `-i.bak`, the backup has them.
  - `test_an_edit_in_place_needs_the_folder`: a caller with `read_write` on the file and `read` on its folder answers 1, and the body and the versions stay; one with `contribute` on the folder edits, and the folder holds no `.!42!` file.
  - `test_what_a_reader_of_the_folder_sees_of_an_edit_of_a_closed_file`: a caller who reads the folder and not the file reads neither name in the folder after the edit, and reads the new text at `/trash/w/.!42!closed`. A change of part 4's choice 6 changes this line.
  - `test_an_edit_of_a_file_another_caller_changed_is_refused`: a policy writes the file as another caller just before the run's `copy`; status 1, that body stands, one warning of a conflict, and no `.!42!` file in the folder.
  - `test_a_name_past_250_bytes_is_not_edited_in_place`: 250 bytes is edited; 251 answers 1 and the body stays.
  - `test_a_costly_expression_ends_at_the_fuel_budget`: decision 13's, with a `fuel` of 1,000,000, 137.
  - The two tests moved from `tests/shell/test_session_lines.py`.
- `tests/test_tools.py`: part 6's `test_add_tool_refuses_every_wasiverse_word_with_nothing_downloaded` holds that the message for `sed` names a wasiverse program. `test_remove_tool_of_sed_says_whether_it_is_served`, marked `programs("sed")`: `remove_tool("sed")` raises with each of decision 8's two texts, served and not.
- `tests/mcp/test_schemas.py:885` and `tests/mcp/test_line_tool.py:105` hold the new words, and the second also that neither text holds the word `sed`.
- The crate: the suite of `cargo test -p vfs-shell` passes with decision 16's edits, and the corpus test with decision 15's.

## Scope

In: the crate's files and tests of decisions 14 and 16; the cases and the line of decision 15; `src/vfs/programs/words.py`; `src/vfs/mcp/schemas.py` and `src/vfs/mcp/line_tool.py`; the Python tests named; the docs below. After the Rust edit, `uv sync --all-extras --group dev --reinstall-package vfs-py`. The build runs `cargo test -p vfs-shell`, `cargo test -p vfs-shell-wasm`, the Python test files it touches, `tests/lint`, and `ruff` and `ty`; the pull request's CI is the gate.

Out:

- How a rename keeps an entry: part 4. The figures: part 5. Every face of a word: part 6.
- `man sed` and `help sed`: [their own spec](../2026-12-17-man-and-help-print-the-manual-of-a-word-in-bin/spec.md).
- Translating GNU's forms for wasiverse's `sed`. vfs changes no word it is handed.
- Any other program of the shell. None of them is a wasiverse word.

## What the docs must say

- `documentation/reference/programs.md`, part 6's, gains a section "`sed`": it is FreeBSD's; decision 9's table, the seven silent rows first; that a `sed` within a loop is a run for each turn, with the form of decision 13; that `-i` needs the folder, what it leaves in the trash, what `-i.bak` does to the history, and Security's third point.
- `documentation/reference/shell.md`: `sed` leaves the list of builtins at `:155`, and "GNU coreutils, grep, sed and findutils" loses it; the heading at `:309` becomes "`cp`, `mv` and `rm`", and the paragraph on `sed --sandbox` at `:319` goes; "`cat`, `tail` and `sed -n` read it" at `:95` becomes "`cat` and `tail`"; the counts at `:456`.
- `documentation/get-started.md`, in part 2's paragraph on programs: with none downloaded, a line has no `sed`, and `sed -n '10,20p' f` is `head -n 20 f | tail -n +10`.
- `documentation/how-to/take-vfs-to-production.md`: the row for `sed` in part 6's table of words to close; that `sed` is one of the programs to download, 132,617 bytes with `wasiverse download sed`; decision 6; and Security's third point.

## Earlier decisions this reverses

- Of the text of 2026-12-17: the 61 cases kept in place under a header `# wasiverse: sed`, with a second runner and twelve new records; its table of the 31 words; its count of eight verb calls for an edit; and the advice to write `a\` and the text on its own line, which joins two lines unless the text ends in a newline.
- Of spec 5 as built, for `sed` alone: that a line runs the word with no lookup and no `exec` step, and that `/bin/sed` holds the shell's manual.

## Not checked

- `sed` over part 3's and part 4's code, which is not built. The probes ran part 4's prototype, with no place and no budget of part 5's, on SQLite in memory. Part 5's `within` and a wait for a place were not run with `sed`.
- Postgres, macOS and Windows.
- How often callers type the forms that changed on Linux. The log of 12,627 lines comes from macOS. The study of it beside [the shell's coverage](../../context/research/studies/2026-10-15-agent-shell/experiments/r168/skeletons.out) counts 9,006 scripts of `sed`: 7,831 are `N,Np` and 253 are `-i ''`. No shape seen three times or more is in decision 9's table but `-i ''`. The 50 rarer shapes, at most 100 scripts, are not written out. A shape hides the text of an expression and of a replacement, and the order of options and files, so `\U`, `\d`, an odd number of lines and an option typed last cannot be seen in it (READ, `skeletons.py:62-68`).
- The 0.8 places in use rests on the plan's *assumptions* and on a loaded machine's milliseconds.
- `cargo test -p vfs-core` and the build of the shell's WebAssembly module without `sed`. *The crate* built and tested `vfs-shell` alone.

## Choices to confirm

1. **Whether the shell's `sed` is given up at all. This part waits on it.** The ruling of 2026-12-15 gave `sed` to wasiverse, before the evidence below was found. Each side gives the word one home. Where the two differ:

    | | `sed` leaves the shell | The shell's `sed` stays, and wasiverse's is withheld |
    |---|---|---|
    | What the text is | this part as written | the short part below |
    | Forms in the macOS log | every shape seen three times or more | the same but `-i ''`, 253 of 9,006 scripts and 253 of the 258 uses of `-i`, which it reads as a file's name, so the edit is not made |
    | GNU's forms | of 142 run, 67 answer otherwise; in 51 of them an edit or its output changes, and seven rows of those are wrong with status 0; `N` with `-i` can drop a file's last line | all served but `s///M`, `e` and `s///e`; 61 cases are held to a record of GNU's `sed` |
    | A stored script that begins `#!/usr/bin/sed -f` | runs, once part 10 lands | does not run, 126 |
    | A costly expression | can spend the line's whole `fuel`, 137 | linear in the text |
    | A line's time | 16 to 28 ms more for each `sed`; a loop of 400 took 21 s, and one of 2,000 meets the deadline | 59 ms and 213 ms for the same loops |
    | Verb calls: a file, a pipe, `-i` | 4, 3, 11, and one of the four places | 2, 0, 3, and no place |
    | `sed -i`: the right it needs | write on the file and in its folder | write on the file |
    | `sed -i`: what it leaves | a copy in the trash that the folder's readers can read | nothing |
    | Two `sed -i` of one file at once | no edit is lost: the second lands, or is refused, 1 | both answer 0, and one edit can be lost (three rounds of three) |
    | A byte that is not UTF-8 | kept | turned into U+FFFD (*the review*) |
    | A policy at `/bin/sed` | holds in a line | does not see a `sed` typed in a line |
    | A host that downloads nothing | has no `sed` | has it |
    | Whose program it is | wasiverse's: its manual, its tests, its mends | vfs's: 2,734 lines of Rust and 61 cases stay |

    **For the first side**: one name stands for one real program that vfs does not maintain, macOS's form works, and an edit in place never erases another caller's change. **For the second**: `sed` is the fourth word of a line, no line that works today changes or slows, and no answer turns wrong in silence. The review holds that the gains of the first side can be had in the shell's own `sed` for less, as a spec of its own: `-i ''` read as BSD's, the version it read sent with its write, and bytes carried as they are (INFERRED there; not built or costed). Waiting for wasiverse's mends would close some rows of decision 9 and not the cost, the folder's right or the temporary file.

    **The review's evidence favours the second side, and its author recommends it. The choice is not made here.** If the second is taken, this part becomes a short one, one line of code and its texts:

    - `"sed"` moves from `UNSERVED_PROGRAMS` to `WITHHELD_WORDS`.
    - Part 6's decision 4 says "names the words that are never served", with a second reason: `sed` has its home in the shell. Its `test_utils_is_never_a_word` names both.
    - `test_no_word_has_two_homes` compares the served words, and not all of `PROGRAM_WORDS`, with the shell's.
    - `/bin` holds 112 entries with nothing downloaded and 141 with everything, once parts 9 and 11 land.
    - The production page says that `wasiverse download sed` adds nothing to vfs.
    - Decision 1 becomes the move between the two constants, and nothing leaves the crate. Decision 2 speaks of the served words. Decision 3 stays. Decisions 4 to 18, choices 2 to 6, and the sections on security, cost and wasiverse fall.
    - Part 6's decision 3 says that part 8 moves `sed` to `WITHHELD_WORDS`; part 10's decision 1 adds `sed` to the words not taken and drops its `sed -f` example; the plan's ruling of 2026-12-15 is marked as changed for `sed`, and its rows for part 8 follow, with no `sed` runs in its Cost. None of these edits is made until the ruling.

    Nothing waits on this part, so the choice can be made at any time at no cost to the others. Until it is made, part 6 keeps the shell's `sed`.
2. **Whether a host with no `sed` downloaded falls back to the shell's.** The side taken: no (decision 4). The other side keeps both programs, and one name then answers in two ways.
3. **Whether a line says why `sed` is missing.** The side taken: `command not found` alone (decision 4), as for every other word. The other side adds a hint for `sed`, since it is the one word a shell is expected to have. It can be added later.
4. **What becomes of the 61 cases.** The side taken: deleted, with their forms held by one table of vfs's own (decision 15). The other side keeps them beside bash's records with a second runner, which holds more of a program that is not vfs's.
5. **Whether `sed` takes one of the four places.** The side taken: yes (Cost). The other side gives small programs places of their own, with a small memory limit, so that no `sed` waits behind Python. It is additive, and is worth building if the first deployment shows lines waiting.
6. **What becomes of the temporary file of an edit in place.** It is part 4's choice 6, taken there as a `delete`; this part follows it. The other side, which destroys the temporary, is a ruling on rights and is told there.

## One line

`sed` leaves the shell and its corpus in the commit that serves wasiverse's FreeBSD `sed` at `/bin/sed`, so that no name has two homes; the common forms answer alike, those that do not are on a page and in a test, an edit in place keeps the file's entry and needs its folder, and a host that downloaded no `sed` has none.
