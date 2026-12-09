# Spec review: A builtin of the shell prints its own manual

Standing verdict: Fit to build, on `6f5d1c2f` (re-read after the amendment, below); the first verdict, Not yet on `aac48250`, stands beneath it.

Reviewed: [the spec](../spec.md), at commit `aac48250`, the fourth review, by a reader that did not write it. Read with it: [AGENTS.md](../../../AGENTS.md), [the spec template](../../templates/spec.md), [the review template](../../templates/review.md), [the third review](2026-12-06-spec-review-3.md) by its findings only, [the scope spec of 0.1.0](../../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/spec.md) at its decisions 3 and 4, [the one option reader](../../2026-12-04-the-shell-has-one-option-reader/spec.md) and [the rest of the program table](../../2026-12-04-the-shell-runs-the-rest-of-the-program-table/spec.md) at the lines that name this spec. Not read: any summary of the spec, any account of how it was written, any expected verdict. Rulings set for the review and treated as bounds: every builtin prints its manual through `--help`, `help` and `man`, and `--version` answers alike everywhere; `eval`, `source`, `trap`, `exec` with redirections and job control stay refused; `awk` and fifteen programs answer 127; manuals are the project's own words; no GNU banner. A finding against a ruling is a note.

Probes run: bash 5.3.15 in `debian:pinned` (EXECUTED): `cd`, `kill`, `local`, `type`, `command`, `help`, `enable`, `eval`, `exec`, `trap`, `source`, `jobs`, `alias` each with `--help` print the help on standard output and exit 2; `true --help` exits 0 printing nothing; `echo --help` prints `--help`, 0; `cd --he` is `--: invalid option`, 2; `help nosuch` and `help then` exit 1 with `no help topics match`; `help cd nosuch` prints `cd`'s help, exits 0 and prints nothing on standard error; `help -x` prints `-x: invalid option` and a usage line, 2; `help -d cd` prints `cd - Change the shell working directory.`; `help -s cd` prints `cd: cd [-L|[-P [-e]]] [-@] [dir]`; `compgen -b` counts 61; GNU `sort --help` lists 31 long forms, `--stable`, `--check`, `--output` and `--human-numeric-sort` among them; `sort --h` is ambiguous between `--human-numeric-sort` and `--help`. The tree (READ): `BUILTINS` 61 names at `crates/vfs-shell/src/machine/builtins.rs:21`, `KEYWORDS` 22 at `:89` with `coproc`; the `not supported` arm at `:347` to `:351` names `help` and nine others; `syntax::REFUSED` twelve words at `crates/vfs-shell/src/syntax/parser.rs:19` to `:47`, `coproc` at `:644`; `mod builtins` private at `crates/vfs-shell/src/machine/mod.rs:8`; `programs::NAMES` 26 names at `crates/vfs-shell/src/programs/mod.rs:27`; `Forms` and `Long` private at `crates/vfs-shell/src/programs/pure.rs:36` to `:69`, declared for seven programs only (`BASENAME`, `DIRNAME`, `SEQ`, `NL`, `PRINTENV`, `ENV`, `WHICH`); `sort`'s own reader at `crates/vfs-shell/src/programs/text.rs:1048`; `programs.py` 488 lines; `PROGRAMS` at `src/vfs/shell/programs.py:295`; `SHELL_PROGRAMS` at `crates/vfs-core/src/python.rs:709`; version `0.1.0` at `crates/vfs-shell/Cargo.toml:3`; the wheel budget at `scripts/ci.sh:25`; the test to be replaced at `tests/shell/test_programs.py:502`. Not reached: decision 4's paragraph was not checked clause by clause against `served.py`; decision 13's count of seven `invalid option` sites was not recounted; man-db's messages were not run (no `man` in the image).

The box was 25 minutes; the review was finished inside it, every step reached but the two checks named under "Not reached".

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Does the spec state what it relies on from the one option reader and the program table, so a disagreement can be read off the page?** In part. It states one requirement of the reader, a `static` `Forms` reachable by name, with a fallback (READ, "Builds on"). It does not state the second thing test 4 relies on: that each program's declared unserved forms are exactly the GNU forms its `Not served` paragraph must list, and that the reader refuses them as `not supported` rather than as `unrecognized option` (INFERRED from decision 7 and test 4); the reader's spec says nothing on either (READ, its 48 lines). Both dependent specs cite this spec by stale numbers: the reader's spec names "its decision 6" for `touch`, `mkdir` and `tee` (now decision 7) and "its tests 10 and 14" for option lists (now test 4); the program-table spec names "tests 1, 9 and 12" and says "whichever lands second writes them", the manuals, where this spec says the later of the two writes a stub and part B writes the text (READ). See H1 and M1.
2. **Does the three-part split hold?** Not as written. B and C own disjoint files (READ, the table), and every name of `NAMES` and the eleven new ones fall in exactly one of B's four files (READ, counted 26 plus 11). But A's skeleton cannot be green with stubs, since tests 6, 8 and 12 read text that only B and C write; and test 5's literal count changes with each of B's and C's texts, so both edit `crates/vfs-shell/tests/manuals.rs`, which A owns. See H2. A third concurrent branch, the program table, may add stubs to B's files while B edits them. See M1.

## Decisions, one line each

1. Decision 1: holds; one compiled table gives one text three ways by construction and removes the host contract, on the third review's findings and ruling 2.
2. Decision 2: holds as a layout; its `Not served` rule ("each refused form, short and long" of the counterpart) disagrees with test 4 and test 9, see H1.
3. Decision 3: holds, on AGENTS.md "Reference repos for research" and the ruled own-words bound.
4. Decision 4: holds as a choice; the paragraph's clauses were not checked against `served.py` here (Not reached).
5. Decision 5: does not hold with tests 6, 8 and 12 as written, see H2.
6. Decision 6: holds for `--help` and `--version` as served long forms; its claim that `sort --h` stays ambiguous holds only if `--human-numeric-sort` is a declared form, which ties it to H1 (EXECUTED: GNU's ambiguity comes from `--human-numeric-sort`).
7. Decision 7: holds for `touch`, `mkdir`, `tee`; its `unrecognized option` for `sort --stable`, `cat --number`, `ls --size` contradicts decision 2's `Not served` rule, see H1.
8. Decision 8: holds; `USAGE` stays for misuse, `_HELP` moves, test 11 is named for line 1 but the check is in test 14 (L3).
9. Decision 9: holds, on the ruled no-banner bound; the reason for keeping `GNU` in line 2 is given.
10. Decision 10: holds; the listing is bounded at 2,048 bytes and names are counted from four fixed sets.
11. Decision 11: holds on statuses (EXECUTED); its standard-error line for an unmatched NAME beside a matched one departs from bash unnamed, see L2.
12. Decision 12: holds; statuses are INFERRED from man-db and said so.
13. Decision 13: holds on bash 5.3's answers (EXECUTED: exit 2, whole word only, `true` and `echo` read no options); the set "every name of `BUILTINS` the shell runs" is not given as a list, see L1.
14. Decision 14: holds; `help then` answers no topic as bash does (EXECUTED).
15. Decision 15: holds; its twenty-two names are the twelve of `REFUSED`, `coproc`, and the nine of the `not supported` arm (READ); `eval --help` stays refused against bash's exit 2, which the ruling bounds (note).
16. Decision 16: holds; a budget with one named exception and a rule for what gives.
17. Decision 17: holds; the extension already links `vfs-shell` (READ).

## Acceptance criteria, countable as written

1. Test 1: countable, three outputs and three statuses per name.
2. Test 2: countable once "the names of `BUILTINS` the shell runs" is a list (L1).
3. Test 3: countable.
4. Test 4: countable, but its equality with the declared unserved set contradicts decision 2's rule and test 9 (H1).
5. Test 5: countable, but its literal is owned by A and moved by B and C (H2).
6. Test 6: countable; red on every stub, since a stub's line 1 is not `Usage: NAME ` (H2).
7. Test 7: countable.
8. Test 8: countable; `help -d sort`, `help -s cd`, `man cd` and `cd --help` read texts of B and C and are red or meaningless on stubs at A (H2); `help cd nosuch`'s expected no-topics line departs from bash (L2).
9. Test 9: countable; its `sort --stable`, `cat --number`, `ls --size` expectations conflict with decision 2 (H1).
10. Test 10: countable.
11. Test 11: countable.
12. Test 12: countable; red on refused stubs at A, since a stub's purpose line holds no reason (H2).
13. Tests 13 to 17: countable; requests, verbs, statuses and equalities, none a clock.

## The tests and the scope

- Scope: three pull requests, A then B and C; each is claimed green at its end, and A's is not as the tests stand (H2).
- Depends on: the one option reader, active and being built, which this spec follows; the rest of the program table, active and being built, concurrent; the naming spec, landed. The reader's shape relied on is half stated (H1, M1).

## Scale and the production posture

- Nothing grows with input: the table is static read-only data of about 150 KB (INFERRED), no statement, no lock, no request; a line that prints no manual pays nothing, and the build records `true`'s fuel to show it.

## Constitution and AGENTS.md checks

- Primitives: none manipulated; manuals are compiled data of the shell, not a sixth first-class thing, and no manual is served at a path (ruling 2).
- Articles touched: none of storage or permissions.
- Posture: no statement, no numpy, no designed cap (the 2,048-byte budget bounds a text an agent reads, not the corpus), counts and never clocks in every test, no copied prior art (decision 3).

## Premortem

1. Part A's skeleton lands red: tests 6, 8 and 12 read the stub as if it were a written manual. Became H2.
2. Part B cannot turn test 4 green: the reader's unserved tables do not hold every GNU form the `Not served` rule requires, B may not edit them, and adding one turns test 9's `unrecognized option` into `not supported`. Became H1.
3. The program-table branch lands between A and B and adds stubs to `manuals/system.rs`, `files.rs` and `search.rs` while B rewrites them, and its spec still says it writes the manuals itself. Became M1.

## Findings, most severe first

1. **H1. What a `Not served` paragraph holds is decided two ways** ([Decisions 2, 3, 7](../spec.md#decisions), tests 4 and 9): decision 2 lists "each refused form, short and long" of GNU's or bash's counterpart, test 4 holds the paragraph equal to the reader's declared unserved forms, and test 9 requires `sort --stable`, `cat --number` and `ls --size`, all GNU forms (EXECUTED for `sort`), to answer `unrecognized option`, which decision 7 gives only to a form the reader does not declare. Consequence if built: either `sort`'s manual omits `--stable` (and `--check`, `--output`, `--human-numeric-sort` and the rest of GNU's long forms of served letters, none of which the example lists) and breaks decision 2, or part B declares them unserved, which is reader code it may not touch and which flips test 9's message to `not supported`; and decision 6's `sort --h` ambiguity exists only if `--human-numeric-sort` is declared. Fix text: "Every form GNU's or bash's counterpart lists in the corpus image and the reader does not serve is declared unserved in that program's table, one line a form, by part A in its skeleton; a declared unserved form, long or short, takes part in prefix resolution and is refused as `NAME: option 'FORM' is not supported`, status 1; `unrecognized option` is kept for a form the counterpart does not have. Test 9 runs `sort --nosuch`, `cat --nosuch` and `ls --nosuch` for `unrecognized option`, and `sort --stable`, `cat --number` and `ls --size` for `not supported`. The one option reader is relied on for this table shape, and part A completes the tables if it lands without it."
2. **H2. Part A cannot land green with stubs, and part A's test file is edited by B and C** ([The build in three parts](../spec.md#the-build-in-three-parts), [Tests](../spec.md#tests)): test 6 requires every entry's line 1 to begin `Usage: NAME ` and a purpose line, test 12 requires every `refused.rs` entry's purpose line to hold the shell's reason, and test 8 asks `help -d sort`, `help -s cd`, `man cd` and `cd --help` for text that only B and C write, while decision 5's stub is one line `NAME: the manual of NAME is not written yet.`; and test 5's "literal the build sets" counts forms written by C (`bash.rs`) and by B (`find`, `sed`), so both must edit `crates/vfs-shell/tests/manuals.rs`, against "B and C change none". Consequence if built: A's skeleton is red by design, or B and C conflict in A's file. Fix text: "Tests 5, 6 and 12 skip a stub, as test 4 does. Test 8 asks its `help -d`, `help -s`, `man NAME` and `--help` cases of names A writes (`help -d man`, `help -s help`, `man help`, `help --help`) and asserts only status and channel for `cd --help`, `type --help` and `command --help`. Test 5's expected count is the sum of a `pub(super) const FORMS_RUN: usize` in each group file, owned by that file's part, set to 0 with its stubs."
3. **M1. The concurrent program-table build and the dependent specs disagree with this spec on the page** ([Builds on](../spec.md#builds-on)): the program-table spec says the later of the two builds "writes" the manuals of its eleven names and cites this spec's tests 1, 9 and 12; the reader's spec cites "its decision 6" and "its tests 10 and 14", numbers that now name other things; and the program-table build, if it lands after A's skeleton, adds stubs to `manuals/system.rs`, `files.rs` and `search.rs` while B owns and rewrites them. Consequence if built: two branches edit B's files at once, and a builder reading either dependent spec acts on a test or decision that no longer says what it cites. Closes with: this spec naming, in "Builds on", the stale citations and the reading that governs ("decision 7 and test 4 here; the program-table build adds a stub only, never a text"), and the stubs for the eleven names written by A's skeleton under a list `PENDING` that test 2 accepts until each name reaches `NAMES`, so no later branch edits B's files.
4. **L1. The names of `manuals/bash.rs` are not listed** (decision 13, test 2): "every name of `BUILTINS` the shell runs" leaves the build to compute the set. Fix text: "`bash.rs` holds the 39 names of `BUILTINS` that are neither `help` nor one of decision 15's names; `BUILTINS` holds 61 = 39 + `help` + 12 refused at parse + 9 refused at run."
5. **L2. `help cd nosuch` departs from bash unnamed** (decision 11, test 8): bash 5.3 prints `cd`'s help, nothing on standard error, status 0 (EXECUTED); the spec prints the no-topics line for `nosuch`. Fix text: "Unlike bash, which prints no line for an unmatched NAME when another matched, `help` prints the no-topics line for each unmatched NAME, so a mistyped name is not silent; bash's status is kept."
6. **L3. Decision 8 names the wrong test** (decision 8): it says test 11 holds line 1 equal to `USAGE[name]`; that check is in test 14, and test 11 is `--version`. Fix text: "test 14 holds each manual's line 1 equal to `USAGE[name]`."

## Checked and found clean

Bash 5.3's `--help` statuses, whole-word reading, `help` statuses for no match, `-x`, `-d` and `-s` shapes, and `compgen -b`'s 61, against the spec's "What the code does today" (EXECUTED). Every `path:line` probed in "Builds on" (READ, listed above). The partition of library names across B's four files and C's three (READ). Decision 15's twenty-two names against `REFUSED`, `coproc` and the `not supported` arm (READ). The cost section: no request, no statement, no lock, a fuel record (READ). No `[NEEDS CLARIFICATION`, no placeholder, no open question in the spec (READ). The rulings' bounds: `eval --help` staying refused although bash answers it with status 2 (EXECUTED) is a note under ruling 4, not a finding.

## Disposition

The answers are in the spec's table "Answers to the fourth review" at `6f5d1c2f`; each is confirmed or not in the section below.

## Re-read after the amendment, 2026-12-09

Re-read: [the spec](../spec.md) at `6f5d1c2f`, against H1, H2, M1 and L1 to L3 only, with `git diff ce7edbb2 6f5d1c2f -- agents/` (READ). Box 12 minutes, finished inside it. One ruling was set for the re-read and is treated as a bound: a manual's `Not served` paragraph equals the forms the one option reader declares known and unserved, and an undeclared form is `unrecognized option` whatever GNU has; H1 is judged for consistency with that ruling, not against the fix this review proposed.

1. H1, answered. Decision 2's `Not served` now lists exactly the reader's declared-unserved forms and says no manual must list every counterpart form; decision 3 takes no text of GNU's or bash's; decision 7 gives `not supported` to a declared form and `unrecognized option` to an undeclared one; decision 6 no longer claims `sort --h` ambiguous; decision 13 gives a builtin of bash no `Not served` paragraph; test 4 compares with the declared-unserved set; test 9 runs `--nosuch` for `unrecognized option` and `touch --date=x`, `mkdir --mode=755` for `not supported`; the worked example's list is marked illustrative and holds no form that test 9 contradicts (READ). One stale sentence remains, as L4 below.
2. H2, answered. Decision 5 adds `FORMS_RUN` per group file, owned by that file's part; tests 4, 5, 6 and 12 skip stubs; test 8 asks only of `help` and `man` and of status and channel for `cd`, `type`, `command`; the section "The build in three parts" says B and C edit no test file and no reader table, and a table gives each test's owner and why it is green at the skeleton (READ).
3. M1, answered. "Builds on" names the stale citations and says this spec governs; both dependent specs' citation lines are amended to say the same, the program-table spec now adding no stub, no text and no file under `manuals/`; A's skeleton writes the eleven stubs under `PENDING`, and test 2 accepts them (READ).
4. L1, answered. Decision 13 lists the 39 names and the sum 61 = 39 + 1 + 12 + 9 (READ; the 39 match the count in this review's first pass).
5. L2, answered. Decision 11 now follows bash 5.3: nothing on standard error when another NAME matched, one line for the last NAME and status 1 when none did (EXECUTED: `help nosuch1 nosuch2` prints one line naming `nosuch2`, status 1).
6. L3, answered. Decision 8 names test 14 (READ).
7. **L4, new, a write-in.** The table "Answers to the third review", row H1, still says "Test 9 pins `sort --stable`, `cat --number`, `ls --size`", which test 9 no longer runs. Fix text: "Test 9 pins `sort --nosuch`, `cat --nosuch`, `ls --nosuch` as `unrecognized option`, and two declared forms as `not supported`." A note with no fix required: test 5 still names "a `Not served` form", which now arises only for `find` or `sed` if their parsers declare one; the clause is harmless.

## Verdict

Not yet: H1, the `Not served` paragraph decided two ways against the reader's table and test 9; H2, part A's skeleton red on stubs and its test file edited by B and C; M1, the concurrent specs' stale citations and edits to B's files. On `aac48250`.

2026-12-09, re-read on `6f5d1c2f`: Fit to build. H1, H2, M1 and L1 to L3 are answered; L4 is a write-in that does not hold the verdict.
