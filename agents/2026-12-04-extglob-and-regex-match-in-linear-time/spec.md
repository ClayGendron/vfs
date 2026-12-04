# Regular expressions match in time linear in the text

A draft written on 2026-12-04 as landing 2 of `agents/2026-11-21-the-shell-matches-in-linear-time/spec.md`, reviewed and amended the same day (`reviews/2026-12-04-spec-review.md`). This spec is the regular-expression landing; extglob lists moved to `agents/2026-12-04-extglob-lists-match-in-linear-time/spec.md`.

## The outcome wanted

`[[ $x =~ ^a*$ ]]` over 100,000 characters answers as bash answers, and no expression the parser accepts makes `[[ =~ ]]`, `grep` or `sed` take more than the program's size times the text's length in counted steps for one search, or stack anything per text character.

## The problem

`crates/vfs-shell/src/machine/regex.rs` searches by a backtracking walk under a step budget of 2,000,000 and a frame limit of 4,000, tried from every start. `a*b` over n `a` costs about n²; `(a|a)*b` and `(a*)*b` spend the budget at 400 characters; `^a*$` stacks a frame per character and is spent at 4,000. A spent search is status 2 with "too complex", never no match, so the failure is no answer, not a wrong one.

## Decisions

### 1. An expression compiles to a program run as a list of live threads.

A program of instructions (a character, any character, a class, a zero-width test, a group save, a split, a jump, a match) is stepped once per text character. Each thread is an instruction and its saved positions; the instructions that take no character are followed with an explicit stack, so nothing is stacked per character. The reason: every construct the parser accepts is regular (there is no back-reference: `\1` reads as `1`), so no expression needs backtracking.

### 2. The run keeps the walk's answers, groups included.

Threads are kept in the order the walk tries paths (a split tries its first branch first: greedy repetition, alternatives left to right), and new starts join the list last. The match is the earliest start, then the longest end, and its groups are the first thread to reach that end. The reason: `BASH_REMATCH` and `sed`'s `\1` read the groups, and an answer a line sees must not change.

### 3. The empty-iteration rule is kept with a register per repetition.

The walk fails an iteration that takes nothing from the min-th iteration on. Each repetition's checked iteration saves its start position and ends with a check; a register is cleared when its iteration ends. Two threads at one instruction merge only when the same set of iterations began at the current position in both, since that set and the instruction are the thread's whole future. Iterations begun at one position nest, so a set is a chain and an instruction holds at most its nesting depth plus one threads per position. The reason: merging by instruction alone differed from the walk on 10,826 of 248,031 small cases; merging by instruction and set differs on none.

### 4. The walk stays as the reference, and serves a program past its limit.

`Regex::find_at_by_walk` is public so the tests compare the run against it. Bounded repetition expands into copies; an expression whose program would pass 100,000 instructions (`((a{255}){255}){2}`) is served by the walk, under its budget, as today. The reason: no answer changes, and the limit is a cost bound, not a refusal.

### 5. Every step is counted, and the count reaches whole lines.

`find_at_counted` adds to the caller's counter one step per mark set up, per instruction followed, per register compared, per merge key compared, per thread visited and per saved position copied. A process-wide count, `regex::work_done`, adds every search's steps, so a law reads the work of a whole line through `[[ =~ ]]`, `grep` and `sed`.

## Choices taken in the build

- A thread list (Thompson program, Pike-style run) in place of the walk, not a deterministic automaton: an automaton reports no groups and its size can grow exponentially in the expression.
- The walk's group and empty-iteration rules, not POSIX's subexpression rules: POSIX's rules would change groups the shell reports today; bash's divergence on empty iterations is drafted in `agents/2026-12-04-regex-empty-iterations-answer-as-bash/spec.md`.
- A merge key of instruction and the set of iterations begun here, not a register value per thread: register values below the position share a future, and keying on values would keep threads that cannot differ.
- A process-wide atomic count read around a line, not a counter threaded through `grep` and `sed`: the shell crate forbids `thread_local!`, and threading a counter changes every caller's signature; the one test file that reads it runs its tests one at a time.
- Expansion of bounded repetition with a program limit served by the walk, not counters in threads: counters multiply the merge key by the bound, and the walk keeps today's answer past the limit.

## Tests

In `crates/vfs-shell/tests/linear_regex.rs`:

- `every_slow_shape_costs_steps_linear_in_the_text`: `a*b`, `^a*$`, `(a|a)*b`, `(a*)*b`, `(a|ab)*c`, `a{1,5}b`, `(a?){20}b`, `\ba\b`, `a|a.*b` over 400 and 800 `a`; the second count is at most twice the first plus 1,000, and a spent search is broken.
- `a_hundred_thousand_characters_match_with_no_frame_per_character`: `^a*$` over 100,000 `a` matches the whole text.
- `every_step_the_engine_takes_is_counted_in_the_work_done`: the process count grows by the caller's count.
- `every_operator_that_reaches_the_engine_costs_steps_linear_in_the_text`: `[[ =~ ]]`, `grep -c`, `grep -cE`, `grep -o`, a `sed` address, `sed s///g` and `sed -E` over 512 and 1,024 `a`, through a line, the same law.
- `a_long_text_matches_through_the_operators`: 131,072 `a` through `[[ =~ ]]` with groups, `grep -c` and `sed -E`.
- `every_small_expression_answers_as_the_walk_does`: every expression of one or two pieces from 13 atoms and 6 quantifiers, and each pair as `(P|Q)*`, over every text of up to four characters from `a`, `b`, searched from every start: 248,031 cases, all groups equal to the walk's.
- `case_folding_answers_as_the_walk_does`: four expressions with `nocase`.
- `the_operators_answer_as_the_rules_say`: thirteen lines checked against GNU bash 5.2.21, grep and sed.

In `crates/vfs-shell/tests/laws.rs`: `a_regex_search_that_spends_its_budget_fails_and_never_answers_no_match` now spends on an expression past the program limit, and `a_long_text_matches_a_repetition_without_spending_the_budget` holds the 5,000-character line that was status 2.

Steps counted, the walk before and the run after, over n `a`:

| Expression | n | Before | After | 2n | Before | After |
|---|---|---|---|---|---|---|
| `a*b` | 400 | 162,004 | 9,223 | 800 | 644,004 | 18,423 |
| `(a\|ab)*c` | 400 | 645,209 | 18,445 | 800 | spent | 36,845 |
| `(a\|a)*b` | 400 | spent | 18,444 | 800 | spent | 36,844 |
| `(a*)*b` | 400 | spent | 36,456 | 800 | spent | 72,856 |
| `^a*$` | 1,000 | 2,005 | 21,028 | 2,000 | 4,005 | 42,028 |
| `^a*$` | 100,000 | spent (frame limit) | 2,100,028 | | | |

The run counts more than the walk on `^a*$` because it counts every mark, merge key and saved position it touches; it stacks nothing per character.

## Answers that changed

Only searches that were spent: they now answer, and the answer is the walk's where the walk finished. `[[ $x =~ ^a*$ ]]` over 5,000 `a` was status 2 and is now 0.

## Not checked

A loop that searches once per match (`grep -o`, `sed s///g`) pays, per search, the distance to where the last thread dies, so `a|a.*b` over n `a` with `grep -o` is quadratic across searches; one search is linear. The walk past the program limit keeps its budget and frame limit.

## One line

A regular expression costs at most its program's size times the text's length in counted steps, with the answers the walk gave.
