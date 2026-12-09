# A search of a tree runs from the index, scans under a bound, walks under a smaller bound, or is refused in words

Written on 2026-12-09 and rewritten the same day to match what is built on the branch of [the shell of 0.1.0](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/spec.md). Decisions 1 to 10 are built in `src/vfs/shell/served.py`. The limits under "Not built" need the `grep` verb changed and are not built. The counted evidence is in [the research memo](research.md).

## The outcome wanted

On the vfs host a line that searches a tree costs in proportion to what it prints, or it is bounded and says so. Callers get as full an expression as can be served. A limit sits where a type of query does not scale. It is a limit on the work of one line, it says how to narrow, and it is never a limit on the corpus.

## Builds on

- The served `grep` and `find` of `src/vfs/shell/served.py`: `grep -r` is one `stat` and one call of the `grep` verb; `find` is one `glob` for each directory it starts from.
- The `grep` verb of `src/vfs/base.py`, which takes `word_regexp`, `invert_match`, `before_context`, `after_context` and `max_count`, and refuses a pattern with no gram as `unindexable_pattern` unless `allow_scan` is set.
- The verb's scan budget, `SCAN_TIER_BUDGET` (25,000) in `src/vfs/storage/backends/database/scope.py`.
- The line's budgets: 10,000 verb calls, 30 seconds, 64 MB, 16 MB of output.

## Decisions

1. **`rg` is not a program of the shell.** It answers 127 with a hint that names `grep -r`. Reason: it was a walk under a name that promises speed.
2. **`grep -r` serves `-v`, `-w`, `-x`, `-m N` and the context of `-A`, `-B`, `-C` and `-NUM` from the `grep` verb.** Each prints what the library prints over the same tree, but `-w` beside a combining mark or a digit such as `²`. Reason: the verb takes each; only the served layer did not read them.
3. **`-w` is served for one plain word whose first and last characters are a letter, a decimal digit or `_`.** The verb's word character is Unicode's `\w` and the library's a letter, a number or `_`; they part only where a combining mark or a digit such as `²` touches the match, and GNU grep agrees with neither. This is the third written difference of a served `grep -r` from GNU's. `-w` with a pattern that is not a plain word, with more than one pattern, or with `-x` goes to the walk. Reason: `grep -rw` is among the forms typed most, and the difference is confined to rare characters.
4. **A search runs in one of three ways.** From the index: one call of `grep` without `allow_scan`, cost following what matched, with no limit of its own. A scan: a pattern the verb refuses as `unindexable_pattern`, and any `-v`, read every body beneath the roots in one call. A walk: a line handed to the library (`-o`, `-b`, `-Z`, `-a`, `-I`, `-U`, `-f`, `-m 0`, a count not in decimal digits, a pattern `verb_regex` cannot translate, `-i` with a pattern not of ASCII, a `find` test `glob` cannot judge), which lists every directory and reads every file.
5. **The scan is bounded by `SCAN_BOUND`, the verb's own scan budget, imported, not copied.** Reason: a scan over more files than the verb verifies in one call would be cut short anyway; counting first says so before any body is read.
6. **The walk is bounded by `WALK_BOUND`, 1,000 entries.** Reason: a walk is one verb call for each directory and each file, so the bound is the number of calls one line may spend to find a few lines, a tenth of the line's budget of 10,000.
7. **The count is one page of `glob` beneath the directory roots, as the caller, with `limit` one past the bound and the roots.** `limit` stops the fetch in the statement, where `max_count` cut the list only after every row was fetched and judged: over 40 and 400 files with the bound at 5, a count fetches 6 rows at both sizes, where it fetched 40 and 400. A count that fails or is cut short is not a count: the line is refused with the verb's words, `grep: could not count the files beneath ROOT: <words>; name a smaller directory`, and the fact is kept. Files for a scan, entries of any kind for a walk. A caller who sees part of a root is counted on that part. A line that names no directory is never counted, and neither is a misuse, which the library reports in GNU's words whatever the size: `grep` without `-r`, an unknown option, a missing pattern, and a `find` test the shell refuses outright such as `-exec`.
8. **A cut-short or failed index answer is never handed to the walk.** The served `grep` prints the rows it holds, then the verb's words once as `grep: the answer is incomplete: ...`, keeps the fact on the line, and exits 2. A served `find` whose `glob` was cut short prints the reason and exits 1. Reason: the walk of a tree the index could not answer at once spends the line's budget and ends on it.
9. **The listing behind `-c` and `-L` stops at `SCAN_BOUND` files.** Each prints a line for every file beneath the roots, so its output follows the tree; over the bound it is refused, naming `-l`.
10. **`-i` is served for any pattern of ASCII.** The verb folds every ASCII letter as GNU does, in a bracket as outside one and `s` with the long `ſ` included, except at two characters: GNU folds the dotless `ı` with `i` and not the Kelvin sign with `k`, and the verb folds the other way. The difference shows only where the text holds one of those two characters, and is the fourth written difference. The library's own `grep` folds less than either under `-i`: it folds no bracket range and not the long `ſ`, so `grep -i` over one file and the served `grep -ri` differ there, the served one being GNU's answer; the library's fold is a row of the program-options spec. A pattern not of ASCII under `-i` walks, with the advice to drop `-i` and write both cases in brackets. Reason: `-i` over `config`, `import` or `link` is among the commonest lines.

## The words of each refusal

Each is one line on standard error, kept as a `budget_exhausted` fact of the line; `grep` exits 2, `find` 1.

- `grep: 'PATTERN' has no run of 3 characters the index can look up, and ROOT holds more than 25,000 files; add a literal of 3 or more characters, or name a smaller directory`
- `grep: -v reads every file beneath ROOT, which holds more than 25,000 files; name a smaller directory`
- `grep: -c prints a line for every file beneath ROOT, which holds more than 25,000 files; use -l for the files that match, or name a smaller directory`, and the same for `-L`.
- `grep: -o is not served from the index, and ROOT holds more than 1,000 entries; name a smaller directory, or use -n to print the matching lines`
- `grep: a word edge such as \< is not served from the index, and ROOT holds more than 1,000 entries; name a smaller directory, or use -w`
- `grep: a class such as [[:digit:]] is not served from the index, and ROOT holds more than 1,000 entries; name a smaller directory, or write a bracket range such as [0-9]`
- `grep: -w with the pattern 'P' is not served from the index, ...; name a smaller directory, or use -w with a plain word`
- `grep: the pattern 'P' is not served from the index, ...; name a smaller directory` for any other pattern the index cannot read, and `-m 0`, `-b`, `-Z` and the like in the same form.
- `find: -size is not served from the index, and ROOT holds more than 1,000 entries; name a smaller directory, or select by -name first`, and the same for `!`, `-o`, `-newer`, `-empty`, `-prune` and the other tests `glob` cannot judge.

Several roots are named together: `A and B hold`.

## Cost

An indexed line is one `stat` and one `grep` call. A scan adds one refused `grep` call and one `glob` capped at 25,001 rows. A walk under its bound adds one `glob` capped at 1,001 rows before the library's walk; over it, the line ends after that one call. Nothing here adds a statement to a write, an index visit or a lock.

## Tests

`tests/shell/test_search_bounds.py` counts the calls of each way under and over its bound, with the bounds lowered through the module, and pins the `-w` difference by name. `tests/shell/test_programs.py` holds the parity of each served option with the library.

## Not built

These limits need the `grep` verb or its engine changed, and are named by the memo.

- A common rarest gram is not refused from the posting metadata before its list is fetched; the list is fetched whole, past the posting budget.
- The unindexed files beneath the roots are read on every call, whatever the pattern; a literal prefilter in the engine would keep the bodies that cannot match off the wire.
- An alternation of more than 64 arms is refused as having no gram, so it is scanned under the scan bound rather than planned as a union.
- `-m` saves no reads: every candidate is verified.
- `-c` and `-L` still need a listing of the files beneath the roots; the verb could answer a count of zero and the files with no match itself.
- `find` tests other than names, paths and `-type f|d` are not judged over one `glob` call; `-size`, `-newer` and `-empty` need `glob` to filter on size and time.
- `tree` and `ls -R` ask one listing for each directory; one `glob` would serve each.
- The walk's count does not read a depth limit: `find /t -maxdepth 1 -empty` is counted on every entry beneath `/t`, though the walk visits one level.

## One line

A line that searches a tree asks the index once, or scans or walks under a counted bound, or is told in one line what to type.
