# Spec review: The shell matches patterns and regular expressions in time linear in the text

A single reader who did not write the draft reviewed [the spec](../spec.md) as drafted on 2026-11-21, at `bd9bc4d1`, against the live tree and sections 2 and 5 of [the prior-art memo](../../2026-11-21-the-shell-speaks-bash/research-prior-art.md); no author summary, transcript or expected verdict was given. The box was 20 minutes and was reached at the premortem. Probes: the matchers were read in `crates/vfs-shell/src/machine/pattern.rs` and `crates/vfs-shell/src/machine/regex.rs`; their call sites were found by search in `machine/exec.rs` (`case`), `machine/test.rs` (`[[ == ]]`, `[[ =~ ]]`), `machine/expand.rs` (`${x#}`, `${x%}`, `${x/}`, pathname expansion, case conversion), `programs/files.rs` (`find -name`), and `programs/grep.rs` and `programs/sed.rs` (the regex engine); the four slow cases were counted by a step counter added to each engine. Labels: EXECUTED means it was run; READ means the file cited was read; INFERRED means reasoning.

## Decisions, one line each

1. Greedy-star backtracking to the last star (READ): sound for one whole-text match, but `${x#}`, `${x%}` and `${x/}` call the matcher once per cut or per (start, end) pair (READ `expand.rs` `remove_match` and `replace`), so a linear single match leaves `${x//pat/}` quadratic in calls; the decision needs a search that answers every cut, or the leftmost-longest range, in one pass.
2. Extglob over a memo of (node, position) (READ): the tree already memoizes (sequence, node, position, end) in a `BTreeMap`, and `*(...)` and `+(...)` still compute reachability by calling each alternative for every (from, to) pair, which is cubic and worse when nested; the decision restates what exists and does not name the change.
3. A Pike simulation for `=~` (READ): sound and needed; the claim that the walk could stay "for back-references only, should they be added" is a choice the build would have to make, since glibc's ERE accepts `\1` and the parser today reads `\1` as the character `1`.
4. The step budget as a backstop that never answers no match (READ): false for `pattern.rs` today: `at` returns `false` when 64 list levels or 2,000 frames are passed (`pattern.rs`, `MATCH_DEPTH`), and `!=`, `case` fall-through and `${x/}` turn that false into an answer; `regex.rs` does return `Spent`.

## Acceptance criteria, countable as written

The one criterion, "below a declared bound that grows linearly", names no test, no bound and no input size; it is countable only once the law is written as steps on a text and its double.

## The diagram and the scope

Diagram: none; the change is inside two files of one crate and redraws no architecture page (INFERRED). Scope: three landings, not one: plain globs and every glob consumer, then extglob lists, then the `=~` engine shared with `grep` and `sed`. Dependencies: [filters and matching](../../2026-11-22-shell-filters-and-matching/spec.md), active and not built, owns the same files and sequences its decision 4 after this spec.

## Scale and the production posture

A matcher's cost is per verb call; at about 150,000 calls a day a cubic matcher on one crafted line holds an offloaded worker for the line's whole fuel (INFERRED from `AGENTS.md`, "Per verb call"). Counted today (EXECUTED, steps of the memoized walk; regex steps of the walk and its frames):

| Case | Size n | Steps | Size 2n | Steps | Growth |
|---|---|---|---|---|---|
| `[[ $x == *a*a*a*a*a*a*a*a*b ]]`, `a`×n | 2,000 | 61,815,229 | 4,000 | 247,630,229 | ×4.0, quadratic |
| `${x//a*b/}` search, `a`×n | 400 | 32,481,802 | 800 | 257,923,602 | ×7.9, cubic |
| `${x##a*b*a}`, `a`×n | 400 | 241,802 | 800 | 963,602 | ×4.0, quadratic |
| `*(*(a))`, `a`×n | not counted | | | | at least cubic (INFERRED from `list`) |
| `^a*$`, `a`×n | 1,000 | 2,005 | 2,000 | stack overflow natively in a test thread | steps linear, frames one per character |

The `=~` case is not slow in steps: it fails for depth, one frame per matched character under `SEARCH_DEPTH` 4,000, and a debug test thread overflows its stack before that (EXECUTED).

## Constitution and CLAUDE.md checks

No primitive is touched; the crate has no dependencies (`tests/source_rules.rs`, `the_crate_has_no_dependencies`) and builds for wasm, so `crates/vfs-core/src/glob.rs` cannot be shared and the shell owns its own matcher (READ). Count, never clock: the draft's outcome is written in seconds of bash; the tests must count.

## Premortem

1. The linear single match lands and `${x//pat/}` stays quadratic in calls: found, finding H1.
2. A faithful automaton changes an answer bash gives, in path mode at a leading dot, or in the empty match of `${x//}`: covered by pinning every small pattern against the walk.
3. The extglob rewrite lands with the glob rewrite and the one landing is too large to review: finding M1.

## Findings, most severe first

H1. [Decisions](../spec.md#decisions) 1: the affix and replace call sites are not named; a linear single match leaves `${x//a*b/}` superlinear. Fix: a position-set run that reports every accepting cut in one pass, and a leftmost-longest search that keeps the earliest start per pattern position.
H2. [Decisions](../spec.md#decisions) 4 and [Builds on](../spec.md#builds-on): the glob matcher answers a spent search as no match today; the spec states the opposite. Fix: say so, and remove the frame limit for plain globs, whose run has no stack.
M1. [Scope](../spec.md#scope): three landings in one; cut as above.
M2. [Tests](../spec.md#tests): no test named, no bound declared. Close with the named tests of the amended spec.
L1. [Decisions](../spec.md#decisions) 3: say that back-references stay out, since the parser does not read them today, and that adding them is a separate change.

## Checked and found clean

The four constructs and their call sites exist as the draft says (READ). `regex.rs` returns `Spent` and never a false no match (READ). The prior-art memo's numbers are cited correctly (READ).

## Disposition

H1: fixed; decision 1 now names one position-set run for whole matches and cuts and a leftmost-longest search for `${x/}`. H2: fixed; the problem now says the walk answers no match at its frame limit, and plain globs leave the walk. M1: fixed; landing 1 is plain globs and every glob consumer, and extglob and `=~` are landing 2 in their own spec. M2: fixed; the tests are named in `crates/vfs-shell/tests/linear_match.rs`. L1: fixed in the landing 2 draft.

## Verdict

Not yet: H1, H2, M1, M2.
2026-12-04, re-read on the amended draft of this branch: Fit to build. H1, H2, M1 and M2 are answered in the amended spec's decisions 1 and 2, its problem, its scope and its named tests; L1 is carried by the landing 2 draft. READ, confirmed.
