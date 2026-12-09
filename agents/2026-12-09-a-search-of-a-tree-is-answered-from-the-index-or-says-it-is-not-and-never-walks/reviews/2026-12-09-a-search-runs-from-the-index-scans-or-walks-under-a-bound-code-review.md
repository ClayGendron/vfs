# Code review of a search of a tree run from the index, scanned or walked under a bound, or refused in words

A fresh review by one reviewer that did not write the change, of `git diff 24eaace4 695b1563` (ten files, `src/vfs/shell/served.py` at the centre), against the rewritten spec beside this folder and its research memo. Method: the five lenses in order, each finding put through a refutation attempt, then the security lens in guidance mode. Time box 35 minutes, 13:56 to 14:31 EST; the box held the lenses, about 75 executed probe lines and nine mutations.

## Disposition

High, the bounded count reads the whole tree: fixed. The count and the listing behind `-c` and `-L` pass `limit`, one past the bound and the roots, in place of `max_count`; `limit` pages the rows in the statement, so the fetch stops past the bound. `test_a_count_fetches_the_same_rows_whatever_the_tree_holds` counts the rows `merged_statements` returns inside `glob` over 40 and 400 files with the bounds at 5: 40 and 400 before, the same few at both sizes after, for `-v`, `-o`, `-c` and `-L`. With the listing's cap removed the `-c` and `-L` cases fail. No verb or storage was changed.

A count that carries an error: fixed. A counting `glob` that fails or carries an error other than a missing root refuses the line with the verb's words, `grep: could not count the files beneath ROOT: <words>; name a smaller directory` (`entries` for a walk), and keeps the fact; a missing root is left for the program to report.

Low, a refusal drops the lines already written: fixed. A refusal is written through the line's `Out`, after what it holds; `test_a_refusal_keeps_the_lines_written_before_it` pins `grep -rv token /nope /t`.

Low, three refusals end with no noun: fixed. The `-v`, `-c` and `-L` refusals say "more than N files".

Low, the `-i` advice: fixed and widened. `-i` is served for any pattern of ASCII, brackets included. Measured: the verb and the library fold `i` and `k` alike, the Kelvin sign with `k` and the dotless `ı` apart from `i`; GNU grep 3.11 folds the other way; a bracket range under `-i` folds the Kelvin sign in the verb and not in the library. The difference is the fourth one in the module docstring and the shell page, pinned by `test_i_beside_a_dotless_i_or_a_kelvin_sign_is_the_documented_difference`. A pattern not of ASCII under `-i` walks with the advice `drop -i and write both cases in brackets`.

Low, a docstring moved off its constant: fixed; `_GREP_VALUED` and `_LIBRARY_COUNT` each carry their own.

Note, `find` with a depth limit counted on the whole tree: left, as conservative; the spec's "Not built" names it.

## Verdict

Does not land yet. One High: the count that gates every scan, walk and `-c`/`-L` listing is one `glob` passed `max_count=bound+1`, and the storage's `glob` fetches and judges every row beneath the roots before it slices to `max_count`, so the count costs the size of the tree, not the bound. At the reference deployment's 10,000,000 files a refused `grep -ro x /` reads 10,000,000 rows to say no. The fix is one argument (`limit=` in place of `max_count=`), measured below to bound the fetch at the bound plus one. Everything else found is Low.

## Findings

### High: the bounded count reads the whole tree (EXECUTED)

What a caller sees: a line meant to be refused cheaply costs a corpus scan. `_more_than` and the listing behind `-c` and `-L` call `caller.fs.glob("*", paths=roots, kind=..., max_count=bound + 1 ...)`. In `glob_rows` (`src/vfs/storage/backends/database/reads.py`, the unpaged branch near line 532) every root clause is fetched by `merged_statements`, every candidate judged, and only then `served[:max_count]`. Probe `review-grep2-probes/p2.py`: 2,000 files beneath `/t`, both bounds lowered to 5, a spy on `merged_statements`: `grep -ro alpha /t` fetched 2,040 rows, `grep -rE "a|z" /t` 2,000, `grep -rv alpha /t` 2,000, `grep -rc alpha /t` 2,000, each to decide "more than 5". Probe `p3.py`: the same `glob` with `limit=6` instead returns 6 rows having judged 7 candidates, through the keyset streams that carry a per-statement limit. Costed on the reference deployment: every gramless, `-v`, `-c`, `-L`, `-o`, `-i` with `i` or `k`, and `find -empty` line on a large root is one whole-subtree fetch; on `/` that is 10,000,000 rows per verb call, the shape AGENTS.md rejects ("a read must cost in proportion to what it returns, never to the corpus"). A second consequence, READ and not reproduced: the unpaged `glob` judges under a wall and drops what it did not judge with a `truncated` warning, and `_more_than` ignores `found.errors`, so on a tree large enough to hit the wall a count can come back at or under the bound and the walk runs ungated. Smallest fix: in `_more_than` and the `-c`/`-L` listing pass `limit=bound + 1 (+ len(roots))` and no `max_count` (the storage refuses a page beside `max_count`); have `_more_than` treat a count carrying an error as over the bound; pin it with a test that counts rows fetched, not calls. The tests do not see this: mutation M9 below, which removes the listing's cap entirely, passes all 46.

### Low: a refusal drops the "No such file or directory" lines already written (EXECUTED)

`grep -rv token /nope /t` over the bound prints only `grep: -v reads every file beneath /t, which holds more than 5; name a smaller directory`; the `/nope` line `_grep_roots` wrote into `out` is discarded because `_refused` returns a fresh `Ran`. The same holds for the gramless and `-c`/`-L` refusals. Fix: refuse through `out` (`out.err(...)`, `out.done(2)`).

### Low: the `-v`, `-c` and `-L` refusals end "holds more than 25,000;" with no noun (EXECUTED)

`grep: -c prints a line for every file beneath /t, which holds more than 5; use -l ...`. The gramless refusal says "files", the walk refusal "entries". Fix: add "files" to the three `which=True` messages.

### Low: the `-i` advice leads to a second refusal when read with `-i` kept (EXECUTED)

`grep -ri token /t` is refused "or write both cases in brackets"; `grep -ri "[t]oken" /t` is refused again, since any bracket under `-i` walks; only dropping `-i` (`grep -r "[tT]o[kK]en" /t`) is served. Fix: "or drop -i and write both cases in brackets". A note beside it: any `-i` pattern holding `i` or `k` (`config`, `import`, `link`) walks, so over 1,000 entries it is refused. The spec's ruling names this form, so it is not a defect of this change, but it is the most common line the change newly refuses on a large tree and is worth a decision on serving ASCII `-i` with the dotless-i and Kelvin differences documented, as `-w` was.

### Low: a docstring moved off its constant (READ)

`served.py` lines 116 to 120: `_LIBRARY_COUNT` was inserted between `_GREP_VALUED` and its docstring, so `_LIBRARY_COUNT` carries two string literals and `_GREP_VALUED` none. Fix: move the second literal back under `_GREP_VALUED`.

### Note: `find` with a depth limit is counted on the whole tree (EXECUTED)

`find /t -maxdepth 1 -empty` is counted on every entry beneath `/t` and refused, though the library's walk visits one level. Conservative and inside the ruling; recorded for the spec's next pass.

## What held

The walk gate: `-o`, `-U`, `-y` with `k`, `--max-count=0`, `-R`, `--recursive`, options after operands, several roots, a root given six times, `/`, `find` with no start, several starts, `-empty`, `-size`, `-newer`, `-type l`, `-o`, `-depth`, `-name` with a POSIX class and a mid-expression `-maxdepth` are each one `glob` then a refusal in words, with exit 2 for `grep` and 1 for `find`. `-d recurse`, `--directories=recurse`, `-P`, `-z`, `-T`, `--label=`, `--exclude-dir=`, `--null-data`, `--binary-files=`, and `find` predicates `-mtime`, `-exec`, `-regex`, `-perm`, `-ls`, `-printf`, `-delete`, `-user`, `-follow`, `-xdev`, `-L`, `-H` reach no verb at all: the library refuses them before it walks. A directory operand without `-r` prints `grep: /t: Is a directory` after one `stat`. The two forms named as open elsewhere are confirmed in one line: `grep -r token - /t` and `grep -r --regexp token /t` each walked (5 `ls`, 13 `read`) with the walk bound at 5. No other escape was found. The indexed line is `stat` + `grep` and no count. `tests/lint` (58) and `tests/shell/test_search_bounds.py` (46) pass; the layering ladder puts `vfs.shell` above `vfs.storage.backends`, so the re-export of `SCAN_TIER_BUDGET` is allowed.

Mutations, each applied to `served.py` from a backup outside the worktree and restored after, run against `tests/shell/test_search_bounds.py`: M1 `> bound` to `>=` in `_more_than` (9 failed), M2 the count's cap to `bound` (9 failed), M3 `allow_scan=True` on the first call (4 failed), M4 the `find` walk gate skipped (4 failed), M5 `find`'s refusal exit 2 (2 failed), M6 the listing's `>` to `>=` (2 failed), M7 the pattern walk gate skipped (6 failed), M8 the gramless count skipped (3 failed), M9 the `-c`/`-L` listing's cap removed (survived; the High above). The tree was restored and checked byte-equal to HEAD.

## Not reached

`tests/shell/test_programs.py` in full (one run with mutations exceeded ten minutes on the shared machine and was stopped); `-w` parity against the library and GNU beyond the documented difference; a root holding a quote or a newline in the refusal's words; the Postgres leg; `ruff`, `ty`, `scripts/ci.sh` and `scripts/docs.sh check`; the docs pages' prose against the code beyond the module docstring.
