# Spec review: Grep reads a pattern as its matcher does and refuses one it cannot

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 8](../part-8-grep-reads-a-pattern-as-its-matcher-does-and-refuses-one-it-cannot.md) as an uncommitted draft over `0b0dbfda` (SHA-256 beginning `d6e5aa92e9ee`), whole, with [the plan](../plan.md) whole, the decisions of the five sources by their headings and at the lines on cost and length, the saved outputs of the four probes of this part, the tree at `0b0dbfda`, and `regex` 1.13.1 with `regex-syntax` 0.8.11 at the places named below. Six questions came with it, and no answer and no expected verdict. The box was 45 minutes and every step was reached inside it. Throwaway probes were run on Python 3.13, on the extension as built: 250,000 seeded patterns through the matcher, looking for a refusal by its second parse; 25 hand-made patterns through today's gate and matcher; what the constructor costs for patterns that decision 7 calls brief; the shell's reader and a whole shell line with a 5,000-digit count; and the plan of a pattern whose only word stands late. What each showed is given where it is used. The spec's probes were read and not run again. No Rust was compiled, so nothing about the new walk itself was run. Labels: EXECUTED means run for this review; READ means read in the file cited; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Can the second parse fail for anything but nesting?** Not in anything found. 250,000 seeded patterns of one to eight pieces, half of them with their groups closed, gave 70,714 that compile and no syntax error of the second parse of any other kind (EXECUTED). Nesting is reached there early: `(?:ab|cd)*` at a depth of 51 and `(?:ab|a...c)` at 63, where the first parse allows both (EXECUTED), so the words are still true of the pattern. One path stays open: the crate also answers `Error::Syntax` for a build that fails for a reason that is neither size nor syntax, and says so in a comment (READ, `regex-1.13.1/src/error.rs:35-53`). The rule "every one is nesting" would then be false. See L1.
2. **Does the brief rule exclude every costly piece?** No. It bounds the compiled program and not the work of parsing. Under case folding the parser visits each code point of a class's ranges. A brief pattern can make it visit tens of millions, at the same cost as `\w{200}`. See H2.
3. **Is the partial plan sound at every stop?** Yes, as a rule. A run cut inside a multi-byte character keeps whole three-byte windows of the folded text, and the body is folded to the same bytes. A run that ends in `\r` is normalized to a newline, as the body's `\r` is, whether or not a real newline follows it. A sequence inside a repetition is given broken sides by `standing_alone` whatever it holds. A variant past its share holds a subset of its grams (READ, `crates/vfs-core/src/gram_plan.rs`; INFERRED). Two stops are unsound if the build places them there: inside `cross`, between two of its pairs, and inside an alternation, between two arms, since each would drop a whole variant. The text answers for the second and not for the first. See L2. The plan is sound, but it can lose service: see L3.
4. **Do other patterns lose service?** Yes: a range that ends in a hyphen, such as `[+--]` and `[!--/]`. Both are admitted today and both hold a class difference in the tree. See M2. Flag sets separated by the white space or comments of `(?x)` are safe, since the tree holds neither (EXECUTED for today's answer, INFERRED for the tree). On Python 3.14 the old gate reads `\z` as an anchor and refuses it still, so nothing is lost there (INFERRED).
5. **Does the wrapped meaning equal the wrapped text?** Yes. The parser builds the same concatenation from `\b(?:X)\b`, and both boundaries stand before the stripping of `.*`, so a leading or trailing `.*` is kept in both. An alternation stays one member of the concatenation in both. The order that decision 1 gives, wrap and then strip, is what makes this hold (READ, `crates/vfs-core/src/verify.rs:86-102`, `:372-394`; INFERRED).
6. **Does any other caller build a glob with `..`?** None found. The composers escape a canonical root and join it to a pattern already admitted (READ, `src/vfs/fanout.py`, `storage/backends/database/addressing.py:185-222`, `reads.py:706`, `scope.py:189`). The door, the session, the session guard and the tool context pass on what their caller wrote. The shell's `skills`, the listing of `grep -L` and the bound on a walk use fixed patterns. The shell's `glob` passes its operand, and decision 12 says so; it prints the verb's words and ends 2, as `**x` does today (EXECUTED).

## Decisions, one line each

- 1, one parser, and it is the matcher's: holds, on the plan's ruling and on the precedent of the gram plan.
- 2, the list by name: holds, and matches the plan's list and the saved differential output.
- 3, the newline rule on the tree: holds; one sentence does not say which form is asked (L4).
- 4, what loses service: incomplete (M2, L3).
- 5, the words: hold; L1 for the fallback.
- 6, the word search on the meaning: holds.
- 7, brief on the loop, the rest on a worker: the rule admits costly patterns (H2), and the hop is outside the wall against a law of the module it edits (M1).
- 8, the plan stops and keeps: holds, with its reason for departing from the plan's "gives up" stated; L2 and L3.
- 9, 200 characters quoted: holds.
- 10, the shell's reader: catches one of the two errors that leave it (H1).
- 11, `..` refused in four channels: holds; one function, one place (READ, `src/vfs/pattern_matching/glob.py:658-671`, `:733-748`).
- 12, `find -name '..'` unchanged: holds.

## Acceptance criteria, countable as written

- The Rust tests: countable; each names its rows, and no clock is read.
- `test_no_pattern_raises_but_as_a_pattern_error`: countable; it covers the verb and not the shell's reader (H1).
- `test_a_brief_pattern_is_told_from_a_costly_one`: countable, and it would pass with the wrong rule (H2).
- `test_the_language_is_todays_less_what_is_named`: countable; its exemption for `--` covers `[+--]` once decision 4 names it.
- The glob, storage, verb and mounted-server tests: countable. The modules and classes they join exist (READ).
- `test_a_call_is_answered_while_a_pattern_compiles`: countable; it asserts an order.
- `test_the_matchers_constructor_releases_the_lock` is honestly left out, with what replaces it.
- Each new test fails before its code, but for those marked as pinning today.

## The diagram and the scope

- Diagram: none, and the template for `agents/` asks for none. A note.
- Scope: one pull request, green at its end. Two crate modules, one binding and five small Python edits.
- Dependencies: none waits. The three things it builds on are in the tree (READ). It shares the backend's `grep.py` with parts 6, 9 and 10 and names the lines it touches; the protocol number is 28 and the rule for the next is given (READ, `crates/vfs-core/src/python.rs:45`).

## Scale and the production posture

- Statements: none added, on either engine, and none grows with a batch (READ).
- Per verb call: one parse fewer and at most one hop for each mount, on a share of 150,000 calls a day. Bounded.
- The compile: bounded in memory by the crate's 10 MiB. On the loop it is not bounded as claimed (H2).
- The hop: its wait for a thread is outside the call's wall while the call holds a session (M1).
- The plan: at most 16,384 grams, where today it is 64 times the pattern. An improvement, and no cap on scale.
- No lock is taken, and no read waits on a writer.

## Constitution and AGENTS.md checks

- Primitives: none is added or changed. A pattern is an argument of a verb.
- No numpy, no Python fallback: the Python parser goes to the test oracles, where the rule puts it.
- Imports: `vfs.offload` gains a runtime import of `vfs.pattern_matching`, which imports nothing from it (READ), so no cycle is made.
- Counts and not clocks: holds in every test.
- A decision that departs from a declared law without naming it: one (M1).

## Premortem

- A shell line with a silly repeat count still takes the whole line down, after the release note said that no pattern raises: H1.
- A short pattern over a wide range of characters, under the default case mode, holds the loop, and the predicate says that it cannot: H2.
- A caller's `grep` for a list bullet or a sign, `[+--]`, is refused, and the note of what changed does not mention it: M2.

## Findings, most severe first

1. **H1. A repeat count of thousands of digits still raises out of a shell line** ([decision 10](../part-8-grep-reads-a-pattern-as-its-matcher-does-and-refuses-one-it-cannot.md#10-the-shells-reader-hands-a-pattern-that-nests-past-pythons-stack-to-gnus-form)). `_interval` calls `int` on the digits (READ, `src/vfs/shell/patterns.py`, `lo = int(low)`), and Python refuses more than 4,300 of them. `echo before; grep -rE 'a{<5,000 digits>}' /kb; echo after` raises `ValueError` out of `cli`, and so does the basic form (EXECUTED). Decision 10 catches `RecursionError` alone. Consequence if built: the outcome "No pattern raises, ... in a shell line" is false, for the very pattern that the verb's table lists. With the error caught from outside, both lines print `before`, then `grep: Invalid content of \{\}`, then `after` (EXECUTED). Fix text, for decision 10: "`_interval` refuses a count of more than 4,000 digits with `_NotServedError` before it calls `int`, so `verb_regex` returns `None` for it and the shell's own `grep` answers `grep: Invalid content of \{\}`." The number stands under Python's limit, and any count past 255 is unserved already. Fix text, for Tests: "`tests/shell/test_patterns.py::test_a_count_of_thousands_of_digits_is_left_to_gnus_form`: the low and the high count, in each dialect, answer `None`; and `test_a_line_goes_on_past_a_pattern_too_deep` gains the same line with 5,000 digits." The table of what raises today gains a sentence for it.
2. **H2. The brief rule keeps patterns on the loop that cost as much as the one it was written to move** ([decision 7](../part-8-grep-reads-a-pattern-as-its-matcher-does-and-refuses-one-it-cannot.md#7-a-pattern-compiles-on-the-loop-only-when-it-is-brief-and-on-a-worker-otherwise)). The rule rests on compiled size. When case is folded, `regex-syntax` walks every code point of every range of a class (READ, `regex-syntax-0.8.11/src/hir/mod.rs`, `case_fold_simple` of `ClassUnicodeRange`), and leaves nothing of that in the size. A class from the space to U+10FFFF, written twenty times, is 100 characters and visits about 22 million code points. ASCII alone does it too: `[[^a]b]` folds the wide class again at each level of nesting, 32 levels in 98 characters. Both hold no `{` and no backslash, and both have no capital letter, so the default `smart` case folds them. The constructor's processor time for each was of the same order as for `\w{200}`, the spec's own example of a pattern that must leave the loop: 65 to 100 ms against 71 to 103 ms, on a loaded machine; the same patterns with case kept took under 1 ms (EXECUTED). Consequence if built: "A pattern that is costly to compile does not stop other callers" is false for a hundred characters. Fix text, for the second bullet: "it is a regular expression of at most 100 characters that holds no `{` and no backslash before an ASCII letter, and that either holds no `[`, or is all ASCII and holds exactly one." One class of ASCII cannot nest, so what is folded is at most 128 code points; a literal outside a class folds one. The most costly such patterns tried took about 1 ms or less with case folded (EXECUTED). Fix text, for the reason: "Size is not the whole cost: a folded class is walked by code point, so a wide or a nested class is costly and compiles small." Fix text, for `test_a_brief_pattern_is_told_from_a_costly_one`: "with `[^a-z]x` and `foo[0-9]` brief, and `[a][b]`, `[[^a]b]` and a class with a member past ASCII not." The sentence on what the size probe shows stays, as a statement of size.
3. **M1. The wait for a worker falls outside the call's wall, against a declared law** ([decision 7](../part-8-grep-reads-a-pattern-as-its-matcher-does-and-refuses-one-it-cannot.md#7-a-pattern-compiles-on-the-loop-only-when-it-is-brief-and-on-a-worker-otherwise)). The module that gains the hop says that the deadline crosses absolute, "so time queued behind a busy pool shortens the budget and never extends the wall" (READ, `src/vfs/offload.py:17-22`). Decision 7 starts the wall after the hop, and gives as its reason that the compile is bounded. The compile is, and the queue is not: the pool is as wide as the cores and is shared with every verify batch. "As today" does not hold either, since today nothing waits there. By then the call has resolved the caller's rights on its session (READ, `backend.py`, `run` in `_viewed`), so the wait also holds a connection. `\bfoo\b` takes this hop. Consequence if built: under load a `grep` runs past the wall its host configured. Closes with this text, in place of "so it takes no deadline. The verb's wall starts after it, as today": "so it is never cut short. The wall is read before the hop: `grep_rows` and `_answer_grep` make their `Deadline` before `compile_offloaded`, so time spent queued and compiling shortens what is left for the search and never extends the wall. A call whose wall passed there answers as one whose wall passed at its first batch." And with one test in `tests/test_offload.py`: "`test_the_wait_for_a_compile_counts_against_the_wall`: with a deadline whose clock the test moves while the compile waits, the call answers the wall's truncation record and verifies no body."
4. **M2. A range that ends in a hyphen loses service and is not named** ([decision 4](../part-8-grep-reads-a-pattern-as-its-matcher-does-and-refuses-one-it-cannot.md#4-three-things-served-today-are-refused-and-one-group-is-read-otherwise)). The text says "`--` between two plain ranges" and "These are the only patterns that lose service". `[+--]`, `[ --]`, `[!--/]`, `[*--a]` and `[[:alpha:]--b]` are admitted by both readers today (EXECUTED) and hold a class difference in the tree, so decision 2 refuses them. `[+--]` is Python's range from `+` to `-`, and the matcher reads it as `+` less nothing. Choice 2 puts the loss as `[a-z--aeiou]` alone, so a ruling on it would be made on a short list. Closes with this text for the first bullet: "**`--` after the first member of a class, wherever Python took the hyphens for a range or for plain characters.** `[a-f--c]` is served today, and so is `[+--]`, which Python reads as the range from `+` to `-` and the matcher as `+` alone. `[a--b]` is refused as a bad range. A class that opens with hyphens, such as `[--a]`, holds no difference and stays served." And with "`[+--]` among them" in choice 2.
5. **L1. A failure of the second parse that is not nesting would be called nesting** ([decision 5](../part-8-grep-reads-a-pattern-as-its-matcher-does-and-refuses-one-it-cannot.md#5-the-words-of-a-refusal-are-vfss-own-for-what-it-names-and-short-for-the-rest)). Fix text, in place of "So every syntax error of the second parse is `groups nest too deeply`": "So a syntax error of the second parse whose text holds `nested parentheses/brackets` is `groups nest too deeply`, and any other failure of the compile is `the pattern cannot be compiled`."
6. **L2. Where the walk may stop is not said for a product of variants** ([decision 8](../part-8-grep-reads-a-pattern-as-its-matcher-does-and-refuses-one-it-cannot.md#8-the-gram-plan-stops-at-a-declared-amount-of-work-and-keeps-what-it-has)). Fix text: "The limit is read between the parts of a sequence and between the arms of an alternation, and never inside `cross`, so no stop drops a variant; an alternation that is stopped is one broken variant and never the arms it had read."
7. **L3. A pattern can lose its plan to a limit, and so be refused without `allow_scan`** ([decision 8](../part-8-grep-reads-a-pattern-as-its-matcher-does-and-refuses-one-it-cannot.md#8-the-gram-plan-stops-at-a-declared-amount-of-work-and-keeps-what-it-has)). `[0-7][0-7]`, then `a.` 7,000 times, then `needle` has a plan of 64 branches today (EXECUTED). A share of 16,384 units ends before the word, so the variant holds no gram (INFERRED, at about five units for each `a.`). Fix text, for the end of the third paragraph: "So a pattern of many thousands of characters whose first long run of text stands past a limit is served from the index today and is then scanned, or refused as `unindexable_pattern`. It is the one loss of service that decision 4 does not hold, and it is a matter of length and not of language."
8. **L4. Which form is asked for a class that ends empty is not said** ([decision 3](../part-8-grep-reads-a-pattern-as-its-matcher-does-and-refuses-one-it-cannot.md#3-a-newline-can-still-never-be-matched-and-the-rule-is-read-off-the-tree)). `[\n&&\s]|a` and `[a&&b]{0}c` are served today (EXECUTED), because the meaning has joined or dropped the class. A builder who asks the tree would refuse them. Fix text: "These two are judged on the meaning, where the newline is removed, so `[\n&&\s]|a` and `[a&&b]{0}c` stay served as today."

## Checked and found clean

- (a) Buildable without a guess, but for the places of L1, L2 and L4.
- (b) The facts of the tree hold: the four raising patterns, the lines of `grep.py`, `fanout.py`, `python.rs` and `served.py`, the words of `paths.py`, the protocol number, the existing tests that change (READ), and the counts quoted from the four saved outputs.
- (c) No contradiction with the plan. The plan's "gives up" is departed from by name, and the two signs added to the plan's length are named as added.
- What the shell writes for the verb holds no construct of decision 2: it escapes a hyphen in a class, refuses a quantifier after an anchor and never writes two (READ, `src/vfs/shell/patterns.py`).
- `(foo)|(bar)`-shaped escapes from the text wrapper are ended by decision 6, and a comment under `(?x)` can no longer swallow the wrapper's end.
- A note: the size of a compile on the worker is bounded, and four costly ones fill the pool for their length. The spec says so.

## Disposition

2026-12-25, after round 1. Two probes were added: [what the first review named](../probes/part-8/what_the_first_review_named_output.md) and [what a brief pattern costs](../probes/part-8/what_a_brief_pattern_costs_output.md).

- **H1**: taken in decision 10, "What the code does today" and Tests. `_interval` refuses a count past the ceiling before it calls `int`. Departure: the count is judged by its digits with leading zeros stripped, more than three being refused, and not by a length of 4,000, because a host can lower Python's limit and `a{0002}` is served today. Both tests asked for are named.
- **H2**: taken in decision 7 and Tests, with the rule of the fix text. The cost probe confirms the two costly patterns and finds none among 4,000 seeded patterns that the new rule calls brief.
- **M1**: taken in decision 7, Cost and Tests. Both callers make their deadline before the hop, and the test is named. Added: a refusal is given whatever the clock says, and the wall of the servers now covers the reading of rights.
- **M2**: taken in decision 4 and in choice 2, and run by the first of the two probes.
- **L1**: taken in decision 5. Departure: the last line of the error is read and not its whole text, since the text repeats the pattern; and a program that is too large keeps its own words.
- **L2**: taken in decision 8 as written, with a Rust test.
- **L3**: taken in decision 8 as written, with the example, and in the outcome.
- **L4**: taken in decision 3 as written, and in the test of the newline.

One change was made beside the findings: `test_the_language_is_todays_less_what_is_named` asked the crate's parser from Python, which no binding gives. It now judges a refusal by its words.

## Round 2

Dated 2026-12-25, the last round. By a fresh reader. The amended text (SHA-256 beginning `5420f4e6e3a1`) was read whole from the working tree against round 1, its Disposition, the saved outputs of the two new probes and the tree at `0b0dbfda`. The box was 45 minutes and every step was reached inside it. One throwaway probe was run on Python 3.13: today's plan of long patterns beside a small model of the walk under decision 8's limits; the shell's reader with leading zeros stripped, from outside the tree; and nine more shapes that decision 7 calls brief. No Rust was compiled. The labels are those of the first paragraph.

- **H1: closed.** Decision 10 refuses a count of more than three digits before `int` is called, and both tests are listed. The saved output shows both forms of the line going on to `after` (READ). The amendment opened L6.
- **H2: closed.** The rule of the fix text is in decision 7, with its reason and its test. A class is folded before it is negated, so one ASCII class visits at most 128 code points a fold (READ, `regex-syntax-0.8.11/src/hir/translate.rs:1154-1173`). Nine more brief shapes, 30 nested groups under `+`, `*` or `?` and 23 lazy `.*?a` among them, each cost under a fiftieth of `\w{200}` with case folded (EXECUTED). A repetition from 0 or 1 compiles its body once, so nesting does not multiply it (READ, `regex-automata-0.4.18/src/nfa/thompson/compiler.rs:1250-1309`).
- **M1: closed.** Both callers make the `Deadline` before the hop, and the test is named for both. The words on what follows agree with the code: the storage's batch loop stops before it fetches a body, and the servers' matcher is given a budget of 0.0 seconds and says that it did not finish (READ, `src/vfs/storage/backends/database/grep.py`, the loop over `byte_chunked`; `src/vfs/deadline.py`, `remaining`).
- **M2: closed.** Decision 4 and choice 2 name the kind, and the saved output holds each example (READ).
- **L1, L2, L4: closed.** **L3: closed as asked**, but its sentence does not hold every pattern that loses its plan (L5).

**The departures, judged.**

- **A count is judged by its digits once leading zeros are stripped: sound, and better than a length of 4,000.** `int` counts leading zeros against its limit too (EXECUTED), so it must be given the stripped digits, as the text implies.
- **The last line of the error is read, and not its whole text: sound.** The error repeats the pattern above that line, so a pattern that spells the crate's words cannot pass for nesting (INFERRED). A program that is too large keeps its own row.
- **A refusal is given whatever the clock says: sound.** It costs nothing after the compile, and a bad pattern is not reported as a slow one.
- **The wall of the servers covers the reading of rights: sound.** It shortens a call and never lengthens one.
- **The language test judges a refusal by its words: sound.** It needs no new binding.

**The questions of this round.** The answers of round 1 stand for questions 1, 5 and 6. For 2, the new rule holds, as H2 says. For 3, the plan is sound at every stop: once the work is past its limit it stays past it, so everything after a stop is broken, and a stop never lets a later fork in that the full walk would have broken (INFERRED). What it can lose is L5. For 4, the list of decision 4 is complete against all that was tried.

**L5 (new, Low). A pattern can lose its plan with its long run at the very front** ([decision 8](../part-8-grep-reads-a-pattern-as-its-matcher-does-and-refuses-one-it-cannot.md#8-the-gram-plan-stops-at-a-declared-amount-of-work-and-keeps-what-it-has)). The amended text says that the loss falls on a pattern "whose first long run of text stands past a limit", and that this is the one loss decision 4 does not hold. A variant is a rope joined from the left. `grams` starts at the root and passes one join for each piece before it reads the first text, and each counts as work (READ, `crates/vfs-core/src/gram_plan.rs`, `grams`). `[0-7][0-7](needle` then `a.` 10,000 times then `)` has a plan of 64 branches today (EXECUTED). Its 20,000 joins are more than the share of 16,384, so no gram is kept, though building it cost only about 40,000 units (EXECUTED on the model). It is rare, sound and already a case of length, so the words are what need mending. Fix text, in place of "So a pattern of many thousands of characters whose first long run of text stands past a limit is served from the index today and is then scanned, or refused as `unindexable_pattern`:":

> So a pattern of many thousands of characters can lose its whole plan, and one that is served from the index today is then scanned, or refused as `unindexable_pattern`. It happens when the first long run of text stands past a limit. It also happens when a variant has more pieces than its share, wherever that run stands, because the walk passes a join for each piece on its way down to the first, and each counts: `[0-7][0-7](needle`, then `a.` 10,000 times, then `)`. For the first kind,

and the sentence goes on with its example as it stands.

**L6 (new, Low). A high count of zero must not become no count** ([decision 10](../part-8-grep-reads-a-pattern-as-its-matcher-does-and-refuses-one-it-cannot.md#10-the-shells-reader-hands-a-pattern-that-nests-past-pythons-stack-to-gnus-form)). Stripping the leading zeros of `0` leaves nothing, and `_interval` reads an empty high count as "no upper bound" (READ, `hi = int(high) if high else None`). Stripped in place, `a{0,0}` and `a{,0}` become `a{0,}`, and `a{1,0}`, which is refused today, becomes `a{1,}` (EXECUTED). The shell would then answer with wrong lines and no word. No test named, and none in `tests/shell/test_patterns.py`, holds a high count of zero (READ). Fix text, for decision 10, after "before it calls `int`": "A count that was given and is all zeros is 0: whether a count is absent is judged on what was written, before the zeros are stripped, so `a{0,0}` and `a{,0}` stay `a{0,0}` and `a{1,0}` stays unserved." Fix text, for `test_a_count_of_thousands_of_digits_is_left_to_gnus_form`: "and `a{0,0}`, `a{,0}` and `a{1,0}` answer as they do today."

Disposition of round 2, on 2026-12-25: **L5** taken in decision 8, as a list of three ways in place of the one sentence; the third, an alternation stopped before its last arm, was found while the fix text was checked and is added to the two asked for. **L6** taken in decision 10 and in the test as written, with 5,000 zeros alone added to the test. Both rest on one new probe, [what a zero count and a long tail do](../probes/part-8/what_a_zero_count_and_a_long_tail_do_output.md); no third round is held.

## Verdict

2026-12-25, round 1: Not yet: H1, H2, M1 and M2. On the uncommitted draft over `0b0dbfda`, SHA-256 beginning `d6e5aa92e9ee`.

2026-12-25, round 2, on the amended draft over `0b0dbfda`, SHA-256 beginning `5420f4e6e3a1`: Fit to build. H1, H2, M1, M2 and L1 to L4 are closed. L5 and L6 are write-ins, and their fix text is applied before the build.
