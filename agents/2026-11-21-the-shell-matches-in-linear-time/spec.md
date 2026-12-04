# The shell matches patterns and regular expressions in time linear in the text

A draft written on 2026-11-21 from the prior-art memo of the shell (`agents/2026-11-21-the-shell-speaks-bash/research-prior-art.md`, sections 2 and 5), reviewed and amended on 2026-12-04 (`reviews/2026-12-04-spec-review.md`). This spec is landing 1: plain glob patterns in every position that matches them. Extglob lists and `=~` are landing 2, drafted in `agents/2026-12-04-extglob-and-regex-match-in-linear-time/spec.md`.

## The outcome wanted

`[[ $x == *a*a*a*a*a*a*a*a*b ]]` over 100,000 characters and `${x//a*b/}` over 20,000 answer, as bash answers them, instead of spending the line's fuel. No glob pattern without an extglob list makes the shell's matcher take more than its size times the text's length in steps, in `[[ == ]]`, `[[ != ]]`, `case`, `${x#}`, `${x##}`, `${x%}`, `${x%%}`, `${x/}`, `${x//}`, `${x/#}`, `${x/%}`, pathname expansion and `find -name`.

## Builds on

The machine's pattern matcher, `crates/vfs-shell/src/machine/pattern.rs`, and its callers in `machine/expand.rs`, `machine/test.rs`, `machine/exec.rs` and `programs/files.rs`. The shell crate has no dependencies and compiles to WebAssembly (`crates/vfs-shell/tests/source_rules.rs`, `the_crate_has_no_dependencies`), so the glob kernel of `crates/vfs-core/src/glob.rs` cannot be shared and the shell owns its matcher.

## The problem

The matcher is a memoized backtracking walk. One whole-text match costs up to the pattern's stars times the text's length squared, since a star memoized at each position still loops over every later position: `*a*a*a*a*a*a*a*a*b` over 2,000 and 4,000 `a` counts the steps in the table under Tests. The affix and replace operators call the walk once per cut or once per (start, end) pair, so `${x//a*b/}` is cubic. The walk also gives up at 2,000 stacked frames or 64 list levels and answers that as no match, which `!=`, a `case` fall-through and `${x/}` turn into an answer bash does not give.

## Decisions

### 1. A plain glob runs as a set of pattern positions stepped once per text character.

Position `i` waits to match node `i`; a live star keeps itself live on any character a star may take and makes the position after it live at once. One run from the start reports every position where the text read so far is matched, so a whole match, a shortest or longest prefix cut, and (on the reversed pattern, read from the end) a shortest or longest suffix cut each cost one run. The reason: one run answers every cut the affix operators ask, where a single-match algorithm would still be called once per cut.

### 2. `${x/pat/}` and `${x//pat/}` find each match by one leftmost-longest search.

The search injects a new start at each position until a match is found, keeps for each pattern position the earliest start that reached it, drops starts later than the best match found, and stops when nothing earlier is live. A later start at the same position has the same future, so keeping the earliest loses no leftmost match and no longest end. The reason: the replace loop then makes one search per match instead of one walk per (start, end) pair.

### 3. A pattern holding an extglob list keeps the memoized walk in this landing.

The reason: the list operators need their own linear design, which landing 2 holds; this landing changes no extglob answer.

### 4. The walk stays as the reference the run is held to.

`Pattern::matches_by_walk` is public so the tests compare every small pattern's answer from the run against the walk's. The reason: the walk is the readable statement of the answers bash gives that the shell already passes in its corpus.

### 5. Steps are counted in the matcher, not in seconds.

The run keeps its live positions in a list beside a slot per position, so a character costs the live positions and not the pattern's size; it counts one step per slot it sets up, per live position visited, per position made live and per position cleared, which is every slot the run touches. The walk counts one per node tried. `matches_counted`, `cut` and `find` add their steps to a counter the caller passes. The reason: a law on counted steps holds on every runner.

## Choices taken in the build

- A position-set run for globs, not the greedy-star algorithm that backtracks to the last star: the greedy algorithm answers one whole match per call and would leave the affix and replace loops calling it once per cut.
- The earliest start per pattern position for the leftmost-longest search, not one run per start position: one run per start is quadratic on a text with no match.
- Path rules (`/` and a leading `.`) apply only to whole matches, as today, since only pathname expansion and `find -name` set them; `cut` and `find` take `nocase` alone, not the whole options, so a path rule cannot reach a search whose start moves.
- The frame limit of the walk is not reached by a plain glob any more, since the run has no stack; a plain pattern of 3,000 stars answers bash's answer where the walk answered no match. This is the one answer that changes, and it changes to bash's.
- A step budget in the matcher is not added: the run is bounded by the pattern's size times the text's, and the line's fuel bounds the whole line.

## Tests

In `crates/vfs-shell/tests/linear_match.rs`:

- `a_pattern_of_many_stars_costs_steps_linear_in_the_text`: `*a*a*a*a*a*a*a*a*b` over 2,000 and 4,000 `a`; the second count is at most twice the first plus 1,000.
- `replacing_every_match_costs_steps_linear_in_the_text`: the search for `a*b` over 400 and 800 `a`, the same law.
- `cutting_an_affix_costs_steps_linear_in_the_text`: `a*b*a` cut as a shortest and longest prefix and suffix over 400 and 800 `a`, the same law.
- `a_long_literal_before_a_star_costs_steps_by_the_text_not_the_pattern`: a quoted literal of 2,000 and 4,000 `a` then `*` over 20,000 `a` costs at most eight steps per text and pattern character.
- `machine::expand::tests::every_affix_cut_costs_steps_linear_in_the_text`, `every_replace_form_costs_steps_linear_in_the_text` and `replacing_many_matches_costs_steps_linear_in_the_text`, in `crates/vfs-shell/src/machine/expand.rs`: `remove_match` and `replace` take the step counter, and each form of `${x#}`, `${x##}`, `${x%}`, `${x%%}`, `${x/}`, `${x//}`, `${x/#}` and `${x/%}` holds the doubling law on `a*b*a`, `a*b` and `b` over 400 and 800 characters.
- `a_thousand_stars_answer_without_a_frame_limit`: `*a` 3,000 times matches 3,000 `a`.
- `every_small_pattern_answers_as_the_walk_does`: every pattern of up to four pieces from `a`, `b`, `*`, `?`, `[ab]`, `[!a]` over every text of up to five characters from `a`, `b`, `c`: the whole match (with and without `nocase`), the four cuts and the search from every start agree with the walk.
- `a_path_pattern_answers_as_the_walk_does`: patterns of `a`, `.`, `/`, `*`, `?`, `[.a]` in path mode, with and without `dotglob`.
- `the_four_constructs_answer_as_the_manual_says`: lines whose expected output is written from the bash manual's rules for `[[ == ]]`, `case`, `#`, `##`, `%`, `%%`, `/`, `//`, `/#`, `/%`.
- `the_slow_lines_answer`: the two slow lines of the outcome at 20,000 characters, through the machine.

Steps counted, the walk before and the run after (counted by the same tests at `bd9bc4d1` plus the counter, with the walk forced for the before column):

| Case | n | Before | After | 2n | Before | After |
|---|---|---|---|---|---|---|
| `*a*a*a*a*a*a*a*a*b`, whole match | 2,000 | 61,815,229 | 123,804 | 4,000 | 247,630,229 | 247,804 |
| `a*b`, every (start, end) walk, then one search from 0 | 400 | 32,481,802 | 4,004 | 800 | 257,923,602 | 8,004 |
| `a*b*a`, longest prefix cut | 400 | 241,802 | 2,411 | 800 | 963,602 | 4,811 |
| a quoted literal of m `a` then `*`, over 20,000 `a`, counting every slot | m = 2,000 | 40,040,000 (the dense run before the live list) | 118,006 | m = 4,000 | not run | 116,006 |

The walk grows four times (quadratic) for the whole match and the cut and eight times (cubic) for the replace search when the text doubles; the run grows twice. The extglob line `*(*(a))` and the regular expression `^a*$` are landing 2's cases; `^a*$` counts 2n+5 walk steps (2,005 at 1,000), linear, and fails for stack depth, not steps.

## Scope

One landing: `pattern.rs` gains the run, the search and the counted entry points; `expand.rs` routes `remove_match` and `replace` through them; one test file. No host change, no Python change.

## Not checked

The cost of the run against the walk on the corpus's ordinary short patterns, measured in steps; both are bounded by the pattern's size times the text's.

## Choices to confirm

None.

## One line

No glob pattern a line can write without an extglob list makes the shell's matcher take more than its size times the text's length in steps.
