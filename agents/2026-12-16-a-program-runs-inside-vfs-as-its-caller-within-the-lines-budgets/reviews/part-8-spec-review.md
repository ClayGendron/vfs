# Spec review: each name has one home, and `sed` leaves the shell for wasiverse's in one commit

Reviewed on 2026-12-22, round 1 of at most 2: [the spec](../part-8-each-name-has-one-home-and-sed-leaves-the-shell.md) as rewritten that day, by a fresh reader that did not write it. It replaces the review of the text of 2026-12-17, which git holds. The tree was judged at `c4f27d87`, and wasiverse at its tag `wasiverse-v0.1.0`. No summary, reasoning or expected verdict was given. The box was 30 minutes, and every step was reached.

Probes run, all in a scratch folder and none kept in the repository. The spec's own *the forms*, *the cases* and *the readers* were run again: each printed what is saved, byte for byte. *More forms* ran 203 other forms on the spec's own harness: 151 answered alike and 52 did not. *Loops and races* ran a `sed` in a loop, two edits of one file at once, long names and files with no last newline. No `cargo` build was run, as the machine was in use; *the crate* was read from its saved output and its log. The files over verbs are part 4's prototype, on SQLite in memory, as in the spec's own probes.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Whether to build it: the recommendation

**The evidence supports the second side: keep the shell's `sed`, and do not serve wasiverse's.** It is a recommendation for a person to rule on, since the ruling of 2026-12-15 gave `sed` to wasiverse. What was found since then is below. "One home" is met either way: the shell's `sed` is one home as much as wasiverse's.

**The count is right, and the four are not the whole.** Of 105 forms, 64 are alike and 41 are not (EXECUTED again, the same output). The four rows called wrong with status 0 are each as told. The 105 forms missed at least four more that print another text with status 0 and nothing on standard error. One of them loses the caller's lines in place (H1).

**What is alike.** `sed -n 'A,Bp'`, `-e` twice, `-E`, `$d`, `1,3d`, `s|a|b|`, `/re/d`, `s/[ \t]*$//`, `s/\r$//`, `\|`, `\+`, `\?`, `\x1b`, `\S`, `s/x/y/gp`, `!`, `y`, `G`, characters of two bytes, a pipe, `<`, a here-string, a here-document, `-f -` with one, `xargs` and `find -exec` (EXECUTED). In a log of 9,006 scripts of `sed`, 7,831 are `N,Np` with `-n` (READ, `context/research/studies/2026-10-15-agent-shell/experiments/r168/skeletons.out`).

| | The shell's `sed` | wasiverse's `sed` |
|---|---|---|
| Forms the log shows | all but `-i ''`, 253 of 9,006 scripts | all that were seen three times or more. The 50 rarer shapes are not written out; they are at most 100 scripts |
| GNU's forms (`{p;q}`, `a text`, `:a;N;$!ba;…`, `\U`, options after the file) | served | refused, or wrong with status 0 |
| `sed 'N;s/\n/ /'` on an odd number of lines | keeps the last line | drops it, status 0; with `-i` the line is gone from the file |
| Verb calls: one file, a pipe, `-i` | 2, 0, 3 | 4, 3, 11 (READ, *the costs*) |
| `echo $l \| sed s/1/x/` in a loop of 400 | 35 ms | 16,978 ms |
| The same loop, 2,000 times | 193 ms | stopped at the deadline, 124, nothing printed |
| Places held | none | one of four, for each `sed` |
| Rights for `sed -i` | write on the file | write on the folder too |
| After `sed -i` | one version more | one version more, and a copy in the trash that the folder's readers can read |
| A byte that is not UTF-8 | turned into U+FFFD | kept |
| Two `sed -i` of one file at the same moment, from two bare lines | one edit lost in two rounds of three, status 0 for both | one lands and the other is refused, status 1, in three rounds of three |
| On a host that downloaded nothing | there | not there |
| Code | 2,734 lines of Rust and 61 cases stay | they go |

The three rows of time and the race are EXECUTED for this review.

- **For building it as written.** One name stands for one real program, whose manual and tests are wasiverse's. 2,734 lines go. macOS's `sed -i '' …` works: 253 of the log's 258 uses of `-i` are that form, and the shell's `sed` fails each. An edit in place never erases another caller's change. A byte that is not UTF-8 passes as it is, where the shell's `sed` turns it into the three bytes of U+FFFD, with `-i` in the file (EXECUTED through a pipe; the file is INFERRED).
- **For keeping the shell's and not serving wasiverse's.** `sed` is the fourth word of a line, and it would become the slowest thing in most lines that hold it. A loop that pipes a thousand lines into it, one at a time, would stop at the deadline. Answers that are wrong with status 0 would reach files. An edit in place would need a right it does not need now, and would leave the text of a closed file in the trash. Each gain of the move can be had in the shell's own `sed` for less than the move costs (INFERRED): `-i ''` read as BSD's, the version its read saw sent with its write, and bytes carried as they are. Nothing waits on this part (READ, the plan's order).
- **For waiting on named changes in wasiverse.** The four asks would mend five rows of the table. They would not mend `N`, `\U`, `0,/x/`, `2g` or `1~2`, which are FreeBSD's `sed` as it is meant to be. Nor would they change the cost of a run, the folder's right or the temporary file. So waiting ends at the same question.
- **A caution on the log.** It comes from macOS, where `sed` is FreeBSD's kin and GNU's forms fail (INFERRED, from its 253 `-i ''`). It says how often `N,Np` is typed. It does not say how often a caller on Linux types `{p;q}`.

If the second side is taken, this part becomes a short one. `"sed"` moves from `UNSERVED_PROGRAMS` to `WITHHELD_WORDS`. Part 6's decision 4 then says "names the words that are never served", with a second reason: "`sed` has its home in the shell". Its `test_utils_is_never_a_word` names both. `test_no_word_has_two_homes` compares the served words, and not all of `PROGRAM_WORDS`, with the shell's. `/bin` holds 112 with nothing downloaded and 141 with everything, as the plan says. The production page says that `wasiverse download sed` adds nothing. The three mends to the shell's `sed` are a spec of their own. Choice 1 says that this side costs one line; it is one line of code and these texts.

## The questions, answered first

1. **Should it be built as written?** Not on the evidence: the section above.
2. **Is it buildable from the text alone?** Nearly. Two places leave a builder to choose: what a test asserts (M3), and which rows the page holds (H1, M1). The deletions of decisions 14 to 17 are right and complete for code and tests; five comments are missed (L3). READ: the four files are 1,037, 895, 286 and 516 lines, 2,734; what is left of `Prog` and of the expression engine still has users (`programs/grep.rs:435`, `programs/run.rs:149`, `programs/text/columns.rs:296`, `:514`, `programs/text/sort.rs:521`); no case of the 61 is in `known_failures.txt`, so 3,472 and 3,434 follow.
3. **Are its facts true?** All that were checked but three: that `N` is alike (H1), that the log keeps no scripts (M2), and the words of a refused edit (L1).
4. **Can a caller do, read or learn more?** Nothing is reached that a verb did not reach. What one verb did is now four, and the new text can be read between them and in the trash. Part 8 and part 4 tell that alike, with the same probe (EXECUTED again), but part 8 calls it undecided and part 4 has decided it (M3). `exec` of `/bin/sed` becomes a step that a policy can deny, which is a gain. A root closed to a caller hides `/bin`, and with it every word of the shell as well as `sed`, before and after (EXECUTED). An older database's entry answers 126 with no `sed` downloaded and is written over with it (READ, *the costs*, part G).
5. **Do the tests pin the decisions?** Mostly; the section on them below, and L5 and L6.
6. **Does it contradict the plan or a neighbour?** No count does: 111, 112, 135 and 141 agree with the plan and parts 6, 9 and 11. Part 10's `#!/usr/bin/sed -f` needs `sed` served, and says "once part 8 serves `sed`", so it stands either way.
7. **The premortem** has its own section.

## Decisions, one line each

- 1, one commit: holds.
- 2, no word with two homes: holds as written; it changes if the second side is taken.
- 3, no second table of words: holds.
- 4, no `sed` downloaded: holds; the reason rests on the ruling.
- 5, an older entry: holds.
- 6, a root that holds no `/bin`: holds, and is new for `sed`, as it says.
- 7, judged as any word: holds; the faces are EXECUTED in *the forms*.
- 8, the name check: holds.
- 9, the forms that change: does not hold (H1, M1).
- 10, the folder's right: true.
- 11, what an edit leaves: true but for the words of the refusal (L1), and silent on a long name (L2).
- 12, through a session: holds.
- 13, the bounds: true, and silent on a loop (H2).
- 14 to 17, what is deleted: right; comments missed (L3), and a floor that "may only rise" is lowered (L4).
- 18, no text offers `sed`: holds; the two places and their tests are the whole (READ).

## Acceptance criteria, countable as written

- Each names a test, a count or a state, and none names a clock.
- `test_the_forms_a_line_types_print_what_the_page_says` and the two tests moved from `test_session_lines.py` pass before the code exists, since both programs answer alike (L6).
- `test_what_a_reader_of_the_folder_sees_of_an_edit_of_a_closed_file` has no expected answer (M3).
- No test holds decision 7's `type -t`, `command -v` and `builtin`, decision 8's two messages of `remove_tool`, or a loop's verb calls (L5).

## The diagram and the scope

- The diagram: none, as in the settled parts. The change moves one word between two paths that part 6 draws.
- The scope: one landing, green at its end.
- Dependencies: parts 2, 4, 5 and 6, each named with its state.

## Scale and the production posture

- No statement grows with a batch. A run reads by windows, holds one file, and takes no lock.
- One caller's loop makes a run for each turn, one after another. The verb calls and the deadline bound it, and neither was met by the same loop before (H2).

## Constitution and AGENTS.md checks

- No sixth primitive, no numpy, no designed cap, no clock in a test. The change ends a kernel of vfs's own Rust in favour of a dependency's program, by a ruling.

## Premortem

1. **Most likely: a script that ran `sed` in a `while read` loop stopped at the deadline, and took a place of the four and a line turn for 30 seconds each time.** H2.
2. A caller joined pairs of lines with `sed -i 'N;…'`, and files with an odd number of lines lost their last. Nothing said so. H1.
3. A team that could edit a file in a folder it only reads lost `sed -i`, with no hint of what to use. The page says it; the message does not. Decision 10.

## Findings, most severe first

1. **H1. Decision 9 calls `N` alike. It is not, and with `-i` it deletes the caller's last lines with status 0.** Where no next line is left, GNU's `sed` and the shell's print what they hold, and FreeBSD's drops it. `printf '1\n2\n3\n' | sed 'N;s/\n/ /'` printed `1 2` and `3`, and now prints `1 2`. `sed -i 'N;s/a\nb/ab/' k` on `a`, `b`, `c` left `ab` alone, status 0 and nothing on standard error (EXECUTED, *loops and races*). The page would tell a caller that the form is safe, and the table test holds no row that would fail. Three more were found that are silent with status 0: `sed '$a\'`, the usual way to end a file with a newline, adds none (3 bytes, where the shell's gives 4); `printf 'a\nb' | sed p` joins the last line to itself, `bb`, 6 bytes for 7; and `sed -n l` prints a letter of two bytes as it is, where the shell's gives `\303\251` (EXECUTED). `sed -n 0p` and a directory as the file are also 0 and silent, where the shell's `sed` fails with 1 and 4. Fix text: in the list of what is alike, "`N`" becomes "`$!N`". These rows go first in the table: "`N` with no next line | prints the lines it holds | **status 0, and those lines are dropped, from the file too with `-i`** | `$!N`"; "`$a\` alone, to end a file with a newline | adds it | **status 0, and nothing is added** | `[ -z "$(tail -c 1 f)" ] \|\| echo >> f`"; "`p` on a last line that has no newline | ends the first copy | **status 0, and the two copies are joined** | end the file with a newline first"; and, lower, "`l` on letters outside ASCII | octal | status 0, the letter itself | |" and "a directory as the file, or address `0` | status 4, or 1 | status 0, and nothing | |". "Four rows are wrong with status 0" becomes "Seven rows are wrong with status 0" with these three. "What this part asks" gains "print the lines held where `N` finds no next line".
2. **H2. A `sed` in a loop costs hundreds of times what it did, and a loop of 2,000 no longer ends. The text gives neither.** `seq 400 | while read l; do echo $l | sed s/1/x/; done` took 35 ms and now 16,978 ms; with 2,000 it took 193 ms and now stops at the 30 s deadline, 124, with nothing printed (EXECUTED, one run each, under a load of about 3). A `sed` in a pipe was no verb call at all, and is now three and a run of about 28 to 42 ms. The Cost table measured ten turns that each read a file, 169 ms and 412, so the ratio reads as 2.4. The estimate of 0.36 places takes each run as independent. One such loop holds a place, or asks for one, for 30 seconds, and four of them hold every place, which is the bad case that Cost gives to Python alone (INFERRED). Nothing in the text bounds or mends it, so a person must take it knowingly. Fix text, in decision 13: "A `sed` in a loop is a run for each turn. A loop of 400 that pipes into `sed` took 17 s where it took 35 ms, and one of between 700 and 1,100 meets the default deadline. The page says to hand `sed` the whole input: `while read … done | sed`, and not `sed` within the loop." In the Cost table, a row: "A `sed` in a pipe, 400 times in a loop | 35 ms | 16,978 ms | about 42 ms a turn, three verb calls and a place each". In Cost's bad case: "Four lines that loop over `sed` do the same as four long Python runs." And choice 1 names it among the facts found after the ruling.
3. **M1. Decision 9 says it lists the forms that change, and leaves out common ones.** Each answers status 1 (EXECUTED, *more forms*): an option after the script or the file (`sed s/a/b/ -i f` and `sed s/a/b/ f -i` print the text and leave `f` as it was; `sed 1d -n f` prints all); `t`, `b` or `tx` followed by `;`; a `#` comment after a command; `a\text` on one line; `-e '/x/a\' -e 'text'`; `sed s/a/b/ <(cmd)`; `w /dev/stderr`; `-f /dev/stdin`; `-l 5`; and `F`. The first is the one that matters: a caller who types `-i` last is told only `sed: -i: No such file or directory`. Fix text, rows after "`1i text`": "an option after the script or a file, as `sed s/a/b/ -i f` | read as an option | status 1; it is taken as a file's name, and **the file is not edited** | options first"; "`t`, `b` or `bend` and then `;` | taken | status 1, `undefined label` | a new `-e` after the label"; "`# text` after a command | a comment | status 1 | a comment on its own line"; "`a\text`; and `-e 'a\'` with the text in the next `-e` | taken | status 1 | `a\`, a newline, the text and a newline"; "`<(cmd)` as a file | read | status 1 | a pipe". The rows for `w /dev/stdout`, `-` and "`Q`, `R`, …" gain `/dev/stderr`, `-f /dev/stdin`, and `F`; the row of options gains `-l N`. The probe is extended with these forms and saved with its output, and the counts in "What is so today" and in the tests follow it.
4. **M2. "The measured log keeps flags and not scripts" is false, and the shapes are in the tree.** `context/research/studies/2026-10-15-agent-shell/experiments/r168/skeletons.out` gives 9,006 scripts of `sed` in 78 shapes, and `form_census.out` beside it counts them by kind. No shape seen three times or more is one that decision 9 changes, and 253 are `sed -i ''`, which only wasiverse's `sed` serves (READ). It is the best evidence for the move, and choice 1 is put without it. Fix text, in Not checked: "How often callers type the forms that changed on Linux. The log of 12,627 lines comes from macOS. Its 9,006 scripts hold 7,831 of `N,Np` and 253 of `-i ''`; no shape seen three times or more is in decision 9's table but `-i ''`, and the 50 rarer shapes, at most 100 scripts, are not written out (READ, `experiments/r168/skeletons.out`)." Choice 1 gains the same figures among the facts for the move.
5. **M3. What becomes of the temporary file is called undecided, and a test waits for it.** Security says that choice 6 "puts it to be decided before this part is built", and `test_what_a_reader_of_the_folder_sees_of_an_edit_of_a_closed_file` says that what the caller finds in the trash "is what choice 6 settles". Part 4 has settled it: a `delete`, with the other side "a ruling on rights and is not taken unasked", and each part's choices go as its text takes them. A builder cannot write the assertion. Fix text, in Security: "Nothing here mends it. Part 4 decided it in its choice 6, and the page and the production page say …". In the test: "a caller who reads the folder and not the file reads neither name in the folder after the edit, and reads the new text at `/trash/w/.!42!closed`; a change of part 4's choice 6 changes this line." Choice 6 ends: "It is part 4's choice, taken there as a `delete`; this part follows it."
6. **L1. The refusal of a changed file is not always at the rename.** Of two `sed -i` of one file at the same moment, the second printed `sed: fclose(): Stale file handle`, 1, three times of three (EXECUTED): every run names its temporary file `.!42!f`, so the two meet there first. Fix text, in decision 11: "`sed: rename(): Stale file handle`, or `sed: fclose(): Stale file handle` where the other caller's run was itself editing `f` in place, since both name one temporary file".
7. **L2. A name of 251 bytes or more cannot be edited in place.** The temporary's name is four bytes longer. With 250 it worked; with 251 it answered 1 and the file stood, where the shell's `sed` edited it (EXECUTED). Fix text, in decision 11: "A file whose name is longer than 250 bytes is refused, since the temporary's name is four or more bytes longer."
8. **L3. Comments that name `sed` are left.** Decision 14 adds `manuals/mod.rs:42` (its example becomes `GNU grep`), and decision 16 adds the comments at `tests/linear_regex.rs:5`, `:509` and `:619`. Decision 17 adds the comment at `tests/shell/test_refusal_words.py:842`.
9. **L4. The floor's own comment says "it may only rise"** (`crates/vfs-shell/tests/measured_corpus.rs`), and decision 16 lowers it from 75 to 71. Fix text: "It is lowered once, which its comment forbids: the four lines are served by a program the reference host does not run. The comment says so, and that it may only rise from 71."
10. **L5. Three decisions have no test.** Fix text, in `test_sed.py`: "`test_the_shells_faces_name_sed_as_a_program`: `type -t sed` prints `file`, `command -v sed` prints `/bin/sed`, and `builtin sed` answers 1"; "`test_a_sed_in_a_loop_is_a_run_for_each_turn`: ten turns of `echo | sed` are 30 verb calls and ten runs". In `tests/test_tools.py`: "`remove_tool("sed")` raises with each of decision 8's two texts, served and not".
11. **L6. "Each is written and seen failing before its code" is untrue of three.** The table of forms alike and the two moved tests pass on the shell's `sed`. Fix text: "Each is written and seen failing before its code, but the table of forms alike and the two tests moved, which hold what must not change and pass before and after."

## Checked and found clean

- The saved outputs of *the forms*, *the cases* and *the readers* are what the probes print today (EXECUTED).
- The one warning that *the crate* counts, "warnings of the library: 1", is the probe's own: `WEIGHTED_RUN_FLOOR` is unused once the probe sets its assertion to 0 (READ, its log). "Leaves nothing else unused" stands for private code; public functions raise no such warning, and those that `sed` used were found used elsewhere.
- The 15 failing tests are the ones decision 16 lists: one, two, three, one and eight.
- `[ \t]` in a class, `\x1b`, `\r`, `\|`, letters of two bytes, `I` and `s//Z/` after an address, which FreeBSD's `sed` is often said to refuse, are alike here (EXECUTED).
- A temporary file left by a stopped run is removed by the next edit in place, and that edit lands (EXECUTED).
- The rights of decision 10, the policy at `/bin/sed` and the older database are as *the costs* saved them (READ).
- No page but `documentation/reference/shell.md` names `sed`, and the lines the spec gives there are the whole, with `:329`, which is part 6's hint (READ).
- `head -n 20 f | tail -n +10` is right for a file of ten lines or more.

Not reached: Postgres, a session's guard run again, part 3's and part 4's real code, and a second measure of the loop on a quiet machine.

## Disposition

2026-12-22. Every finding is answered in the spec. Runs marked *the loop* are the new probe `what_a_loop_a_race_and_a_long_name_do_to_sed`, saved with its output.

- **H1**: taken. The seven silent rows stand first in decision 9, "Alike" says `$!N`, and the table test edits a file of an odd number of lines in place. The row of `:a;…` covers any label with a `;` after it, since `:a;s/-/+/;ta;s/x/X/` is also status 0 with nothing done (EXECUTED).
- **H2**: taken, with figures of a saved run in place of the review's: 59 ms and 20,971 ms for 400 turns. The loop of 2,000 stopped at the deadline, 124, after 866 turns; unlike the review's, it printed what those turns had printed. The range of turns that meets the deadline is given as 600 to 1,100.
- **M1**: taken. The forms probe holds 142 forms, 75 alike and 67 not, and is saved again; the counts follow. `R`, `W`, `z` and `v` are now run on this release.
- **M2**: taken, with one limit added: a shape in `skeletons.out` hides the text of a replacement and the order of options, so it cannot show `\U` or an option typed last.
- **M3**: taken. Security, the test and choice 6 follow part 4's choice 6.
- **L1**: taken, and seen again in *the loop*.
- **L2**: taken, seen again in *the loop*, and given a test.
- **L3**: taken, for all five comments.
- **L4**: taken.
- **L5**: taken; the test of `remove_tool` has a name.
- **L6**: taken.
- **The recommendation**: choice 1 sets out both sides with their evidence and says which the review favours. The choice is left open for a ruling. The spec's first paragraph says that the part waits on it.

## Round 2

2026-12-22, the last round, on the amended spec in the working tree over `35135c29`, by the reader of round 1. The text was read again against each disposition, with the outputs saved for *the forms* and *the loop*. No program was run in this round: the figures below are READ from those outputs, or counted from them.

Each earlier finding:

- **H1**: closed. Seven silent rows stand first, "Alike" says `$!N`, and the test reads the file's body after an edit of an odd number of lines.
- **H2**: closed. Decision 13, the Cost table, the bad case, the page and a test all carry it.
- **M1**: closed. 142 forms, 75 alike and 67 not, are what the saved output holds.
- **M2**: closed. The added limit is right: `sed_skeleton` turns a replacement into `S`, and a script's shape says nothing of where its options stood (READ, `skeletons.py:62-68`).
- **M3**: closed. Security, the test and choice 6 agree with part 4.
- **L1 to L6**: closed.

**The loop's two figures agree.** 59 ms and 20,971 ms were taken under a load of 9.3, and 35 ms and 16,978 ms under about 3. The output is no contradiction either: round 1 piped the loop into `wc -l`, which prints only at its end, so a stop left nothing; the saved probe has no `wc`. "With nothing printed" in H2 is true of that line alone.

**Are the two sides put fairly?** Nearly. The cost, the rights, the trash, the lost edit, the host with no download and the upkeep are each there, and each cell but those below is what a probe shows. The text says which side the review favours and does not choose. Three things are missing or too strong, two of them against the move and one for it (L7, L8), and the short form leaves two decisions that contradict it (L9). None changes what is built if the ruling is for the move.

New findings, all write-ins:

1. **L7. Two cells of choice 1's table lean against the move.** "67 answer otherwise" reads as 67 edits lost. 16 of the 67 are no lost edit: four that both programs refuse, five that differ only in a status or a message at a misuse, five about a word's faces, `--version`, and `-i ''`, which is a gain (counted from the saved output). And "served as recorded from GNU's `sed`" is said of 142 forms, where the record holds 61 cases, and the shell's `sed` refuses `s///M` and `e`. The row on macOS's form gives its share of all scripts, and not that it is nearly every edit in place in the log. Fix text. The row of GNU's forms: "of 142 run, 67 answer otherwise; in 51 of them an edit or its output changes, and seven rows of those are wrong with status 0; `N` with `-i` can drop a file's last line" and "all served but `s///M`, `e` and `s///e`; 61 cases are held to a record of GNU's `sed`". The row of the log, second cell: "the same but `-i ''`, 253 of 9,006 scripts and 253 of the 258 uses of `-i`, which it reads as a file's name, so the edit is not made".
2. **L8. Two consequences are not in the table.** A stored script whose first line is `#!/usr/bin/sed -f` runs only where `sed` is a wasiverse word (part 10, decision 1), so the second side leaves it at 126. And wasiverse's expressions have no linear bound, where the shell's do (decision 13). Fix text, two rows: "A stored script that begins `#!/usr/bin/sed -f` | runs, once part 10 lands | does not run, 126" and "A costly expression | can spend the line's whole `fuel`, 137 | linear in the text".
3. **L9. The short form keeps decisions 1 and 2, which say the opposite of it.** It says that decisions 4 to 18 fall. Decision 1 takes `sed` out of the crate, and decision 2 holds every word of `PROGRAM_WORDS` apart from the shell's. Part 6's decision 3 and part 10's decision 1 also name part 8 as the part that serves `sed`, and the plan records the ruling. Fix text, in place of "Decisions 4 to 18 and choices 2 to 6 fall": "Decision 1 becomes the move between the two constants, and nothing leaves the crate. Decision 2 speaks of the served words. Decision 3 stays. Decisions 4 to 18, choices 2 to 6, and the sections on security, cost and wasiverse fall. Part 6's decision 3 says that part 8 moves `sed` to `WITHHELD_WORDS`; part 10's decision 1 adds `sed` to the words not taken and drops its `sed -f` example; the plan's ruling of 2026-12-15 is marked as changed for `sed`, and its rows for part 8 follow, with no `sed` runs in its Cost."
4. **L10. "Both answer 0, and one edit is lost" is a race, and not each time.** In round 1 one round of three lost nothing, and in the saved probe one round of wasiverse's three let both land. Fix text: "both answer 0, and one edit can be lost (three rounds of three)" and "no edit is lost: the second lands, or is refused, 1".

Disposition of round 2, on 2026-12-22: L7 to L10 were applied with their fix text.

## Verdict

2026-12-22, round 1, on the draft as committed at `f15b7ede`: Not yet: H1, H2, M1, M2 and M3, and choice 1, which the evidence now turns toward keeping the shell's `sed`.

2026-12-22, round 2, on the amended draft over `35135c29`, the standing verdict: Fit to build once choice 1 is ruled for the move. No High or Medium stands. L7 to L10 are write-ins, and L7 to L9 should be in the text before the ruling is asked for. If the ruling is for the shell's `sed`, this text is not built, and the short form is written out first.
