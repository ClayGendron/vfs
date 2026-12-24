# A pattern `grep` cannot read is refused as invalid input

A draft, written on 2026-12-22. It is not reviewed, and nothing is built. It was checked against `9b968c51`, on the branch `claude/bold-franklin-fj76za` and not on `dev`. It takes up finding L4 of [the code review of part 13](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/code-reviews/part-13-code-review.md) of spec 6, which was found and not built. It rests on three probes kept beside it, all run on Python 3.13: [what each verb and reader does](probes/how_deep_a_pattern_may_nest.txt), called "the first probe"; [what a line and an MCP client get](probes/what_a_line_and_mcp_answer.txt), called "the second probe"; and [the answers with the catches put in place from outside the tree](probes/the_two_catches_in_place.txt), called "the third probe". EXECUTED marks a fact that was run, by the probe named beside it.

## The outcome wanted

A caller who sends `grep` a pattern it cannot read gets a refused answer of kind `vfs.invalid` that says why. That holds however deep its groups nest and however large its numbers are. A line of the shell with such a pattern prints `grep`'s own refusal and goes on to its next command. No such pattern raises out of a verb, and none is logged as a fault of vfs.

## Builds on

- `compile_verifier` and its gate (`src/vfs/pattern_matching/grep.py:162-179`, `:267-281`), and the `grep` verb of the database storage, which turns a `PatternError` into `vfs.invalid` (`src/vfs/storage/backends/database/grep.py:262-266`).
- `verb_regex` of the shell (`src/vfs/shell/patterns.py:53-62`), which answers `None` for a pattern the verb does not serve. The shell's own `grep` then reads it.
- For one test, the door of [part 13](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/part-13-a-program-calls-a-verb-directly-through-the-door.md), built on the branch and not on `dev`. The change itself needs nothing of spec 6.

## What the code does today

Three readers meet a pattern, and two of them call themselves once or more for each group.

- **Python's pattern parser.** The gate calls `sre_parse.parse` and catches `re.error` alone (`src/vfs/pattern_matching/grep.py:275-278`). The parser spends two calls on each group. It raises `RecursionError` from 492 groups, at Python's default limit of 1,000 calls (EXECUTED, the first probe).
- **vfs's walk of the parsed pattern** spends one call on each group (`src/vfs/pattern_matching/grep.py:284-312`). Alone, it fails from 986 groups (EXECUTED, the first probe). The parser always fails before it.
- **The Rust engine** has a limit of its own, the regex crate's default of 250, and answers it with a `ValueError`. `compile_verifier` makes that a `PatternError` (`src/vfs/pattern_matching/grep.py:175-179`). Around a word of several letters it refuses from 249 groups (EXECUTED, the first probe).
- **So the verb has three answers.** To 248 groups it searches. From 249 to 491 it refuses with `vfs.invalid` and the engine's words, "exceed the maximum number of nested parentheses/brackets (250)". From 492 it raises `RecursionError` to the caller. With `word_regexp` the last two begin at 247 and 491 (EXECUTED, the first probe).
- **`fixed_strings` does not meet it.** The same 500 groups sent as plain text find their line (EXECUTED, the first probe).
- **Two more patterns raise at the same call.** `a{99999999999}` raises `OverflowError`. A repeat count of 5,000 digits raises `ValueError`, with advice about a setting of the host's Python (EXECUTED, the first probe).
- **The verb logs nothing.** The error leaves it raw (EXECUTED, the first probe). Its host decides what is written. The door for programs tells the program `tool_error`, puts a `vfs.internal` warning on the run and one `ERROR` in the log (EXECUTED in the code review).
- **The shell's `grep -r` has the same fault in code of its own, and meets it sooner.** `verb_regex` spends five calls on each group of an extended pattern and six on a basic one. A line of `grep -rE` raises from 194 groups, and one of `grep -r` from 162. The whole line is lost: `echo before; grep -rE ... ; echo after` gives no `Run` at all. Over MCP the `cli` tool fails with "maximum recursion depth exceeded", and the log holds one `ERROR` (EXECUTED, the second probe).
- **The shell's other forms do not meet it.** `grep -E` over a named file prints "grep: Regular expression too big" with status 2 from 99 groups. `sed` prints the same words. `grep -F` searches (EXECUTED, both probes).
- **No other verb shares the parser.** `glob`, and the `globs` of `grep` and `search`, refuse a nested brace as `vfs.invalid`. `search` ranks words, and `edit` replaces plain text (EXECUTED at 500 pairs of each, the first probe).

## The problem

A pattern is the caller's input, and a refusal is a classified `Result`. Here the same mistake is refused at 300 groups and raises at 500. A caller that reads `errors` finds none. A host is told that vfs broke, and looks for a fault that is not there. In the shell the cost is higher: the output of the commands that ran before `grep` is lost with it.

No person types such a pattern. A program that builds one from data can, and so can a caller who wants to fill the host's log.

## Decisions

1. **The gate catches what the parser raises, and declares no depth of its own.** `_gate` catches `RecursionError` at the call of `sre_parse.parse` and raises `PatternError`. Reason: the engine already holds a limit, 250, and every pattern that meets Python's at the usual depth of stack is far past it. A second number in vfs would be a cap that nothing asks for. To count groups before the parse would also need a second reader of escapes, sets and comments. The precedent is `src/vfs/binding.py:850`, `src/vfs/turns.py:91` and `src/vfs/models/chunking.py:346`, which catch the same error where they read a caller's text.
2. **The kind is `vfs.invalid`, and the reason is `groups nest too deeply`.** The verb puts it after the pattern as it does every other reason: `grep pattern '...': groups nest too deeply`. Reason: the words name what the caller can change. They name no number, since the depth at which Python stops depends on the stack beneath the call. The answer was seen for 500 groups and for 100,000 (EXECUTED, the third probe).
3. **`OverflowError` and `ValueError` of the same call are refused too, with the reason `a number in the pattern is too large`.** Reason: it is the same fault at the same line, and leaving it would need this work again. Python's own text for the second advises a setting of the host, which a caller cannot change. The parser's `ValueError`s about flags are not reached: `(?au)a` and `(?L)a` are `re.error`, and keep their words (EXECUTED, the first probe).
4. **The `try` holds the parse alone, not the walk.** Reason: the parser spends two calls where the walk spends one, so a pattern that was parsed can be walked from the same place. A `RecursionError` from the walk would be a fault of vfs, and must stay visible.
5. **`verb_regex` answers `None` where its own reader meets `RecursionError`.** It is caught beside `_NotServedError`. The shell's own `grep` then reads the pattern and prints "grep: Regular expression too big" with status 2, and the line goes on. Reason: `None` already means "not served by the verb", and the shell's `grep` refuses such a pattern from 99 groups, well below where the reader fails. With the catches in place, `echo before; grep -rE ... ; echo after` over 500 groups prints both words and that refusal (EXECUTED, the third probe).
6. **The recursion limit of the process is not raised, and no reader is rewritten as a loop.** Reason: the limit belongs to the host. A reader with no recursion would only carry the pattern to the engine, which refuses it.

## Left as it is

- From 249 groups to 491 the refusal keeps the engine's words. They are true, and they name the engine's limit.
- A refusal of `grep` repeats the pattern it was sent, whatever its length. That is so of every refused pattern today. The door already cuts what it keeps for the run's caller (`src/vfs/programs/door.py:575-585`).
- A `grep -rE` of 99 to 193 groups is served by the verb though the shell's own `grep` refuses it. It answers rightly.

## Tests

Each is written first. None measures time. None names the depth at which Python or the engine stops, since both can move with a version: 200 groups stand for a pattern that is served, and 500 and more for one that is not.

- `tests/pattern_matching/test_grep.py::TestCompileVerifier::test_a_pattern_the_parser_cannot_hold_is_refused_with_its_reason`: 500 groups, 500 of `(?:`, 500 that never close, 100,000 groups, `a{99999999999}` and a repeat count of 5,000 digits. Each raises `PatternError`; the first four say decision 2's words and the last two decision 3's.
- `tests/pattern_matching/test_grep.py::TestCompileVerifier::test_deep_groups_that_the_engine_takes_still_match`: 200 groups match their line, and 500 as `fixed_strings` match their own text.
- `tests/storage/database/test_grep.py::TestRefusalGate::test_a_pattern_nested_too_deeply_classifies_invalid`: the verb with 500 groups gives `success` false, no row, and one error of kind `ErrorKind.invalid` that holds the reason. The same with `word_regexp`.
- `tests/shell/test_patterns.py::test_a_construct_the_two_read_apart_is_left_to_gnus_form`: two rows more, 500 groups in each dialect.
- `tests/shell/test_search_plan.py::test_a_line_goes_on_past_a_grep_whose_groups_nest_too_deeply`: `echo before; grep -rE '<500 groups>' /d; echo after`. Standard output holds both words, standard error holds one line that begins with `grep:`, and the `Run` holds no `vfs.internal`.
- `tests/programs/test_door.py::test_a_pattern_grep_cannot_read_is_a_refusal_and_no_fault`: `grep` through the door with 500 groups answers `vfs.invalid`, and `door.faults` is empty.

No statement of the storage changes, and the refusal comes before the first one, so no Postgres leg is needed beyond the one CI runs.

## Scope

In: `_gate` in `src/vfs/pattern_matching/grep.py`; `verb_regex` in `src/vfs/shell/patterns.py`; the docstring below; the five test files above.

Out: a bound on the length of a pattern or of a refusal's message. Out too: a net at the verb or at the line that turns any error into `vfs.internal`, which would hide real faults and is a decision of its own.

## What the docs must say

- The docstring of `AsyncVirtualFileSystem.grep` (`src/vfs/base.py:3324-3327`) says that a pattern in `globs` or `globs_not` that cannot be parsed is refused with `invalid`, and says nothing of `pattern`. It gains: "So is a ``pattern`` that cannot be parsed, or whose groups nest too deeply." The synchronous `grep` has no docstring of its own (`src/vfs/sync.py:841-862`).
- The docstring of `verb_regex` names groups that nest too deeply among what it answers `None` for.

## Not checked

- Pythons other than 3.13. The depths may differ there; the tests name none.
- The `grep` tool over MCP, as opposed to the `cli` tool.
- `rg`, which is a downloaded program with an engine of its own and calls no verb. It was not downloaded where the probes ran.
- Postgres. The gate runs before the storage asks the engine for anything.

## Choices to confirm

1. **Whether a pattern the engine would take may be refused on a deep stack.** Where a host starts its event loop some 700 calls deep, 200 groups raise today (EXECUTED, the first probe), and would be refused as `vfs.invalid`. The side taken: refuse. The caller can act on it, and a call that deep has little stack left for anything else. The other side is to ask the engine after a `RecursionError` and to raise again where the engine takes the pattern. That blames the right party, at the price of a second path that almost nothing reaches.
2. **Whether one reason should serve every depth.** The side taken: two, the engine's words to 491 groups and vfs's past that. One reason would mean reading the engine's message to replace it, which breaks when the crate changes its words.
3. **Whether the shell's `grep -r` belongs to this work.** The side taken: it does. It is one more name in one `except`, and it is the form of the fault that loses the most. It can be dropped without touching the rest.

## One line

`grep` answers `vfs.invalid` for a pattern whose groups nest too deeply or whose numbers are too large, and the shell's `grep -r` leaves such a pattern to its own `grep`, so that neither raises.
