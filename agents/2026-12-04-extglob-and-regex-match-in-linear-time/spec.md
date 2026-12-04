# Regular expressions match in time linear in the text

A draft written on 2026-12-04 as landing 2 of `agents/2026-11-21-the-shell-matches-in-linear-time/spec.md`, reviewed and amended the same day (`reviews/2026-12-04-spec-review.md`), and amended again on its code review (`context/reviews/2026-12-04-regular-expressions-match-in-linear-time-code-review.md`). This spec is the regular-expression landing; extglob lists moved to `agents/2026-12-04-extglob-lists-match-in-linear-time/spec.md`.

## The outcome wanted

`[[ $x =~ ^a*$ ]]` over 100,000 characters answers as bash answers. For every expression and text, either the run answers within its budget, or the walk runs with its old budget and frame limit and gives the answer it gave before (a match, no match, or spent with status 2). No line ends in a trap, an abort, a stack overflow or an allocation failure where it answered before.

## The problem

`crates/vfs-shell/src/machine/regex.rs` searches by a backtracking walk under a step budget of 2,000,000 and a frame limit of 4,000, tried from every start. `a*b` over n `a` costs about n²; `(a|a)*b` and `(a*)*b` spend the budget at 400 characters; `^a*$` stacks a frame per character and is spent at 4,000. A spent search is status 2 with "too complex", never no match, so the failure is no answer, not a wrong one.

## Decisions

### 1. An expression compiles to a program run as a list of live threads.

A program of instructions (a character, any character, a class, a zero-width test, a group save, a split, a jump, a match) is stepped once per text character. Each thread is an instruction and its saved positions; the instructions that take no character are followed with an explicit stack, so nothing is stacked per character. The reason: every construct the parser accepts is regular (there is no back-reference: `\1` reads as `1`), so no expression needs backtracking.

### 2. The run keeps the walk's answers, groups included.

Threads are kept in the order the walk tries paths (a split tries its first branch first: greedy repetition, alternatives left to right), and new starts join the list last. The match is the earliest start, then the longest end, and its groups are the first thread to reach that end. The reason: `BASH_REMATCH` and `sed`'s `\1` read the groups, and an answer a line sees must not change.

### 3. The empty-iteration rule is kept with a register per repetition whose body can match nothing.

The walk fails an iteration that takes nothing from the min-th iteration on. Only a repetition whose body can match nothing needs the rule, and it takes one register, shared by all the copies its bounds expand to, since those copies run one after another; each checked iteration saves its start position and ends with a check, and a register is cleared when its iteration ends. A merge key is one 64-bit word, a bit per register. Two threads at one instruction merge only when the same set of iterations began at the current position in both, since that set and the instruction are the thread's whole future. Iterations begun at one position nest, so a set is a chain and an instruction holds at most its nesting depth plus one threads per position. The reason: merging by instruction alone differed from the walk on 10,826 of 248,031 small cases; merging by instruction and set differs on none.

### 4. The run is used only where it is provably cheap; the walk serves everything else exactly as before.

`Regex::find_at_by_walk` is public so the tests compare the run against it. An expression goes to the walk, unchanged, when any of these holds: its tree is deeper than `TREE_DEPTH` (256 levels, checked with an explicit stack, so stacked quantifiers cannot overflow the builder: `a` and 10,000 `*` answers on a 2 MiB thread as the walk does); building passes `PROGRAM_LIMIT` (100,000 instructions, or 200,000 instructions and calls together, checked on every push and call, so building stops before it allocates more: `a{1,100000000}` stops after 150,004 and answers `(0, 3)` over `aaab` in 6 steps of the walk); or it needs more than `REGISTER_LIMIT` (8) repetition registers. A search goes to the walk, with the walk's own budget, when the run passes `RUN_BUDGET` (5,000,000 steps) or `LIVE_LIMIT` (2,000,000 saved positions and thread headers alive). One search therefore costs at most 5,000,000 plus 2,000,000 steps, plus one visit's overshoot and the marks of at most 100,000 instructions. The reason: the run's cost per character is its program's size times the keys an instruction can hold, and these limits bound both, while the walk keeps every answer it gave.

### 6. A run has one way out short of an answer: the hand-over to the walk.

Every limit the run keeps (its step budget, its live limit, and any added later) makes the closure stop and answer false, and the run then answers nothing, before it reads a list again; `find_at_limited` then asks the walk. No branch is dropped and no partial list is answered from. The limits are fields of `RunLimits`, so the tests reach the hand-over with small values, and the callers use the real ones. The reason: a run that went on with a pending branch dropped answered no match where the walk matched (the chain of 1,000 `(|x)` then `y|`).

### 7. A search costs the text it reads, not the program's size.

The marks and their generation counter live in the compiled `Regex`, allocated once with the program; each list takes a new generation, so a search clears nothing up front, and a mark from an earlier search, or from one handed to the walk, is never read as current. The lists and the closure stack start empty. The reason: `grep` and `sed` search once per line or match, and a per-search setup in the program's size made a 2,000-line `grep -c 'x\{1,30000\}'` count 120,172,000 steps where it now counts 168,000.

### 5. Every step is counted, and the count reaches whole lines.

`find_at_counted` adds to the caller's counter one step per instruction followed, per register scanned, per merge key compared (a key is one word), per thread visited and per saved position copied, and then the walk's steps if the run handed the search over. A process-wide count, `regex::work_done`, adds every search's steps, so a law reads the work of a whole line through `[[ =~ ]]`, `grep` and `sed`.

## Choices taken in the build

- A thread list (Thompson program, Pike-style run) in place of the walk, not a deterministic automaton: an automaton reports no groups and its size can grow exponentially in the expression.
- The walk's group and empty-iteration rules, not POSIX's subexpression rules: POSIX's rules would change groups the shell reports today; bash's divergence on empty iterations is drafted in `agents/2026-12-04-regex-empty-iterations-answer-as-bash/spec.md`.
- A merge key of instruction and the set of iterations begun here, not a register value per thread: register values below the position share a future, and keying on values would keep threads that cannot differ.
- A process-wide atomic count read around a line, not a counter threaded through `grep` and `sed`: the shell crate forbids `thread_local!`, and threading a counter changes every caller's signature; the one test file that reads it runs its tests one at a time.
- Expansion of bounded repetition with a program limit served by the walk, not counters in threads: counters multiply the merge key by the bound, and the walk keeps today's answer past the limit.
- A register limit of 8, from measurement, not a restructure that scans only the registers of the enclosing loops: with registers per repetition node, `((a*){40}){40}b` needs 2 and `(a{1,30}){1,30}b` none, and both run within the budget or hand over; an expression with more (stacked quantifiers past 9) is the walk's, as before.
- A run budget of 5,000,000 steps, from measurement in WebAssembly: `(a|ab)*c` over 8,192 `a` cost 29,210,318 fuel for 229,408 counted steps (127 fuel a step), and `((a|)*(b|)*(c|)*)*c` cost 221,557,464 fuel for 4,235,544 steps (52 a step), each less a line without the search; at 127 a step the budget is about 635,000,000 fuel, a thirty-first of a line's 20,000,000,000. The budget is not lower because `^a*$` over 131,072 characters needs about 2,750,000 steps.
- A live limit of 2,000,000 saved positions and thread headers: every thread holds the same number of saved positions, so live memory is the live threads times that number; at 8 bytes a position in WebAssembly (16 natively) the current list, the next list and the closure stack hold at most about 3 times 16 MiB, under the module's 256 MiB, where a bound by steps alone allowed about 200 MB.

## Tests

In `crates/vfs-shell/tests/linear_regex.rs`:

- `every_slow_shape_costs_steps_linear_in_the_text`: `a*b`, `^a*$`, `(a|a)*b`, `(a*)*b`, `(a|ab)*c`, `a{1,5}b`, `(a?){20}b`, `\ba\b`, `a|a.*b` over 400 and 800 `a`; the second count is at most twice the first plus 1,000, and a spent search is broken.
- `a_hundred_thousand_characters_match_with_no_frame_per_character`: `^a*$` over 100,000 `a` matches the whole text.
- `every_step_the_engine_takes_is_counted_in_the_work_done`: the process count grows by the caller's count.
- `nested_bounded_repetitions_cost_at_most_the_two_budgets`: `((a*){k}){k}b` at k of 5, 10, 20 and 40, and `(a{1,30}){1,30}b`, over 200 `a`: one search costs at most the run's budget plus the walk's plus 100,000, and answers as the walk does wherever the walk answered.
- `stacked_quantifiers_cost_at_most_the_two_budgets`: `a` and 50, 100, 200, 400, 1,000 and 10,000 `*` over `aa`, the same law.
- `ten_thousand_stacked_quantifiers_answer_on_a_small_stack`: 10,000 and 20,000 `*` on a 2 MiB thread answer as the walk does (spent, past its frame limit, as before).
- `a_huge_upper_bound_stops_the_builder_before_it_allocates`: `a{1,100000000}` builds at most 200,002 instructions and calls, is not compiled, and answers `(0, 3)` over `aaab`.
- `the_counter_charges_every_register_a_visit_scans`: an expression with eight registers over 50 `a` counts at least 80,000 steps (94,349; 45,902 with the register charge removed, which turns it red).
- `a_run_past_its_live_limit_hands_the_search_to_the_walk`, `random_expressions_answer_as_the_walk_does_at_small_limits` (1,500 random expressions, 469,500 cases, at 300 steps and 60 live positions: 0 differences, 4,477 before the hand-over was made the only exit), `a_search_after_a_hand_over_answers_as_a_fresh_expression`, `one_search_costs_the_text_not_the_program` (at most 8 steps a text position on a text that never starts a match: two seeded positions, one closure visit, one thread visit) and `grep_over_many_lines_costs_steps_in_proportion_to_the_lines`.
- `the_review_lines_answer_as_the_walk_did`: `[[ $x =~ ((a*){40}){40}b ]]` over 256 `a` answers what the walk answers, and `p=a$(printf "*%.0s" {1..1000}); [[ a =~ $p ]]` answers `0 a`, each within the two budgets.
- `every_operator_that_reaches_the_engine_costs_steps_linear_in_the_text`: `[[ =~ ]]`, `grep -c`, `grep -cE`, `grep -o`, a `sed` address, `sed s///g` and `sed -E` over 512 and 1,024 `a`, through a line, the same law.
- `a_long_text_matches_through_the_operators`: 131,072 `a` through `[[ =~ ]]` with groups, `grep -c` and `sed -E`.
- `every_small_expression_answers_as_the_walk_does`: every expression of one or two pieces from 13 atoms and 10 quantifiers (stacked ones among them: `**`, `+?`, `{1,2}*`, `{0,1}{2}`), each pair as `(P|Q)*`, and four nested bounds, over every text of up to four characters from `a`, `b`, searched from every start: 248,031 cases, all groups equal to the walk's.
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

The code review's expressions, the previous run and this one, in counted steps of one search:

| Expression | Text | Previous run | This run |
|---|---|---|---|
| `((a*){5}){5}b` | 200 `a` | 2,052,568 | 209,272 |
| `((a*){10}){10}b` | 200 `a` | 23,734,838 | 683,592 |
| `((a*){20}){20}b` | 200 `a` | 318,144,253 | 2,397,457 |
| `((a*){40}){40}b` | 200 `a` | 4,479,621,083 | 7,000,004 (run's budget, then the walk spent: status 2, as the base) |
| `(a{1,30}){1,30}b` | 200 `a` | 31,148,629 | 1,404,220 |
| `a` and 50 / 100 / 200 / 400 `*` | `aa` | 673,659 / 5,192,309 / 40,764,609 / 323,049,209 | 65,077 / 510,152 / 2,000,001 / 2,000,001 (the walk, as the base) |
| `a{1,100000000}` | `aaa` | a 1 GiB allocation | 150,004 built, 6 searched |

## Answers that changed

Only searches the walk spent, and only where the run is compiled and finishes within its budget and live limit: they now answer, and the answer is the walk's wherever the walk finished. `[[ $x =~ ^a*$ ]]` over 5,000 `a` was status 2 and is now 0; so are `(a|a)*b`, `(a*)*b` and `(a?){20}b` over 400 `a`, and `(a|ab)*c` over 800, which now answer no match. A search the run hands over answers as before, spent included.

## Not checked

A loop that searches once per match (`grep -o`, `sed s///g`) pays, per search, the distance to where the last thread dies, so `a|a.*b` over n `a` with `grep -o` is quadratic across searches; one search is linear. A search sets up nothing in the program's size: the marks live with the compiled expression and are reused through a generation counter, so one search costs what it reads and visits (48 steps for `x{1,30000}` over `hello world`, where the walk takes 36). The walk's fuel per step was not measured, so the share of a line's fuel the walk's 2,000,000 steps may take after a hand-over is not stated. The walk past the program limit keeps its budget and frame limit.

## One line

A regular expression runs as live threads where that is provably cheap, and goes to the walk, with the walk's old answer, everywhere else.
