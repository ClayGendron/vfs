# Spec review of Extglob lists and `=~` match in time linear in the text

One reader, the spec_review procedure, on the draft at `bad76d43`, read with landing 1's spec, its spec review and its code review (`context/reviews/2026-12-04-the-shell-matches-in-linear-time-code-review.md`), whose standard binds here: every operator has a counted law, and the counter counts all the work the engine does.

## Callers found

The extglob walk (`Pattern::matches_by_walk`, `cut_by_walk`, `find_by_walk` in `crates/vfs-shell/src/machine/pattern.rs`) is reached by any pattern holding a `Node::List`: `[[ == ]]` and `[[ != ]]` in `machine/test.rs`, `case` in `machine/exec.rs`, the eight parameter operators in `machine/expand.rs`, pathname expansion, and `find -name` in `programs/files.rs`. `machine/regex.rs` is reached by `[[ =~ ]]` (`machine/test.rs`, one `Regex::find` per test), `grep` (`programs/grep.rs`, `line_matches` calls `find_at` once per match of each line) and `sed` (`programs/sed.rs`, the address `search` once per line and `substitute` once per match). No other caller.

## Counted today, on the walk

Steps are the walk's own counter (one per node tried), at two sizes each, over a text of n `a`: `a*b` 162,004 at 400 and 644,004 at 800 (quadratic, from one walk per start); `(a|ab)*c` 645,209 at 400 and spent (2,000,001, the budget) at 800; `(a|a)*b` and `(a*)*b` spent at 400 and at 800; `(a?){20}b` spent at 400; `^a*$` 2,005 at 1,000 and 4,005 at 2,000 (linear in steps), and at 4,000 and more it ends as spent, since every matched character stacks one frame and the frame limit is 4,000. Through a line, `x` of 5,000 `a` gives `[[ $x =~ ^a*$ ]]` status 2 with "too complex", and `grep -c '^a*$'` status 2; at 512 `a` `[[ $x =~ ^(a|a)*$ ]]` gives status 2. A spent search is reported as status 2, never as no match, so no wrong answer is given, only no answer. Extglob was not counted in this review: `*(*(a))` is cubic by reading the code, and the walk's 64-list and 2,000-frame limits answer no match.

## The dialect

The parser in `regex.rs` reads POSIX ERE with GNU's `\w`, `\W`, `\s`, `\S`, `\b`, `\B`, `\<`, `\>`, bounded repetition up to 255, bracket classes and named classes. A back-reference does not exist in it: `\1` is read as the character `1`. Every construct is regular, so a program of instructions stepped once per character answers all of it; no backtracking engine is needed for any expression the parser accepts.

## Findings

1. High: the draft is two landings. The regex engine serves three operators and has no answer to settle beyond its own walk; extglob needs a construction for `!(...)` that the draft leaves open, and its cost is not counted. Fix: build the regex engine as this landing, and move extglob to a draft of its own.
2. High: the draft's choice of POSIX subgroup rules would change answers. The walk reports the groups of the first path, in backtracking order, among the paths to the longest end, and every caller reads those groups (`BASH_REMATCH`, `sed`'s `\1`). Fix: decide that the run keeps the walk's group rule, pinned by comparison with the walk on every small expression.
3. Medium: the walk has an empty-iteration rule a plain thread list does not have: an iteration that takes nothing fails from the min-th iteration on, so `a(a|)+` over `a` answers no match (bash matches). A first run without the rule differed from the walk on 35,178 of 248,031 small cases; with the rule held in a register per repetition but threads merged by instruction alone, on 10,826. Fix: merge two threads only when they wait at the same instruction with the same set of iterations begun at the current position, which is their whole future; record bash's divergence as a draft, since changing it changes an answer.
4. Medium: the draft names no counted law at the operators. Fix: a process-wide count of every step the engine takes, read around a whole line, with the doubling law on `[[ =~ ]]`, `grep -c`, `grep -o`, `sed` addresses and `sed s///g`.
5. Low: bounded repetition expands, and `((a{255}){255}){255}` would expand past any budget. Fix: a program limit, past which the walk serves the expression as today, so no answer changes.
6. Low: a match loop that calls the search once per match (`grep -o`, `sed s///g`) costs, per call, the distance to where the last thread dies, not to the match's end, so `a|a.*b` over n `a` is quadratic across calls. It is a cost of the loop, not of one search. Fix: state it under Not checked and leave it to a draft.

## Verdict

Not yet: H1 and H2 decide the landing's scope and its group rule, and M3 decides how the run keeps the walk's answers; each has its fix text above.

2026-12-04, re-read on the amended spec: Fit to build: landing 1 is the regex engine alone with the walk's group and empty-iteration rules, measured as 0 differences in 248,031 small cases; extglob, the `nocasematch` divergence and the empty-iteration divergence from bash are drafts of their own; the program limit and the match-loop profile are stated.
