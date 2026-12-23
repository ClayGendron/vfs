# The row model builds every stored row

A draft, written on 2026-12-23 against `perf/google-drive-scale-performance` at `e6d4f56a`. It is not reviewed, and nothing is built. It serves no roadmap story: it is work the review of that branch found and did not do. It rests on the row model as it stands on that branch.

## The outcome wanted

One place decides the shape of an entry row built from stored facts: the row model. No answer changes. A rule added to the model later reaches every row that `read`, `stat`, `ls`, `glob`, `grep`, `search`, `traverse` and the changing verbs answer with, and needs no second edit in the storage.

How it is seen: a test builds every subclass of the entry row through the one path and through full validation, for a file, a directory and an unfetched kind, and the two rows are equal.

## Builds on

- `perf/google-drive-scale-performance`, an open branch: its commits `5f823605` (`reads.py`, `serialized.py`), `2f5f42d9` (`grep.py`), `15d5adb9` (`search.py`) and `54040c25` (`traverse.py`) replaced `model_validate` with `model_construct` in the storage's row builders. On `dev` at `29591618` the builders validate, and there is nothing to fix.

## Terms

- **The shape rule**: what `EntryRow._shape_row` does to the values of a row. A row whose kind is known and holds no content has null `size_bytes` and `executable`; a row given no mask gets one, the names of its non-null fields.
- **The mask**: the field `populated`, the names a call fetched.
- **To validate**: `model_validate`, which runs the model's validators and checks each value's type. **To construct**: `model_construct`, which runs neither.

## What the code does today

Read at `e6d4f56a`; paths are under `src/vfs/`.

- **The model claims the rule.** The docstring of `_shape_row` says "the model, not backend discipline, owns the rule" (`models/entry.py:579-604`). It is a validator, so a constructed row never meets it.
- **Three builders hold a copy of the null rule**: `observe` (`storage/backends/database/reads.py:363-366`), `_node_row` (`storage/backends/database/traverse.py:686-689`) and `written` (`storage/backends/database/serialized.py:366-369`). `written` holds a copy of the default mask too (`serialized.py:370-372`).
- **A fourth place states the rule as a table.** `bare_observation` picks the set fields of a bare row by whether its kind holds content (`reads.py:142-143`, `reads.py:1148-1154`).
- **Two builders apply no rule.** `_observe_hit` (`storage/backends/database/grep.py:770-801`) and `_observe` (`storage/backends/database/search.py:952-1001`) construct without it. Only files reach them, so no answer is wrong.
- **Five modules hold the same comprehension** over a model's defaults: `reads.py:144-146`, `grep.py:171-173`, `search.py:177-179`, `traverse.py:89-91` and `serialized.py:353-355`.
- **The comprehension is not needed for a right answer.** `model_construct` fills the default of every absent field itself, a `default_factory` included (read in pydantic 2.14.0, the locked version, and run).
- **The rows agree with the model today.** `EntryRow` and its five subclasses have one model validator, `_shape_row`, and one field validator, on `SearchHit.score`, which turns a null score into not-a-number (`models/entry.py:768-772`); the ranker's score is never null. No row field has a `default_factory`.
- **To construct costs more than to validate.** Run on Python 3.13.18 with pydantic 2.14.0, the best of nine repeats of 20,000 rows, in several runs of two scripts on a shared machine, over shapes of `EntryRow`, `GrepHit`, `SearchHit` and `Node`: 4.5 to 5.5 microseconds to construct a row as the builders do, 1.7 to 4.0 to validate the same values. A `Change`, whose default mask is worked out as it is built, took 5.7 to 8.3 to construct and 4.1 to 4.9 to validate. Every shape was cheaper to validate. `model_construct` is a Python loop over every field of the model; `model_validate` is compiled. No measurement on the branch was found that isolates the change.

## The problem

It is a risk of drift, and not a wrong answer today. The rule has one owner on paper and four copies in the storage. A validator added to `EntryRow`, a change to which kinds hold content, or a new builder that forgets the copy yields rows that differ by the verb that answered them, and nothing fails: the copies are plain statements with no link to the model. The first sign would be a directory that reports a size in one listing and none in another.

## Decisions

1. **One classmethod on `EntryRow` builds a row from stored facts.** It is `EntryRow.stored(values)`, in `models/entry.py`. It applies the shape rule, then constructs, with the shaped values' names as the set fields. Its docstring says that the values are trusted: they come from the vfs tables, typed by their columns, and no type is checked. Reason: the model is where the rule is claimed, and a classmethod gives each subclass its own type and defaults.
2. **The shape rule is one function that both paths call.** The body of `_shape_row` after its `dict` check moves to a private classmethod, and `_shape_row` and `stored` both call it. Reason: two statements of the rule inside the model would drift as four do in the storage.
3. **The five modules call it, and their copies go.** `observe`, `bare_observation`, `_observe_hit`, `_observe`, `_node_row` and `written` each end in `stored`. The three null rules, the default mask in `written`, the two bare field sets and the five default comprehensions are deleted, with the imports of `PydanticUndefined`. The defaults are applied by `model_construct` itself, which already does it.
4. **`written` keeps its own rule and nothing else.** A file's change names `content_hash` in its mask even when the hash is null. A non-null hash is in the default mask already, so only a file with a null hash takes one copy of the row with the wider mask.
5. **A row that is not an entry row is left as it is.** `EdgeRow`, `GrepLine` and `SearchRegion` are constructed with every field named, and share no rule with the entry row.

## Cost

The multiplier is per verb call, 150,000 a day, times the rows the call returns; and per file write, about 1,050,000 a day, for the `Change` each reports.

- No statement, bind, round trip or lock is added or removed.
- The build adds about 0.4 to 1.8 microseconds to a row over the constructed row of today, and about 0.7 to 2.9 to a `Change`: `stored` as decided, with no prepared defaults, was run at 5.4 to 6.9 microseconds against 4.5 to 5.5, and at 8.5 to 9.0 against 5.7 to 8.3 for a `Change`. With the defaults prepared once per class it was run at 4.6 to 5.8, and at 7.4 to 8.0 for a `Change`. The ranges cover two scripts whose rows fill different numbers of fields; the fewer fields a row fills, the more defaults `model_construct` looks up.
- A page of 1,000 rows is about 5 to 7 milliseconds of row building, and the changes of a batch of 10,000 files about 85 to 90. Validating the same rows is about 2 to 4 milliseconds, and about 41 to 49.
- Nothing is held beyond the row.

## Left as it is

- The builders that validate today: the rows of `versions` (`storage/backends/database/history.py:247`), of a read of one version (`storage/backends/database/version_reads.py:708`), the `Change` rows of `chmod`, the trash verbs and an accepted body, and the `Change` of a settled target reported without its hash (`storage/backends/database/serialized.py:337`). They run the rule already.
- The read-time check of a row's rights, which happens before a row is built.

## Tests

Written before the code. The first fails because `stored` does not exist; the second fails on the copies.

- `tests/models/test_models.py::test_a_stored_row_equals_the_validated_row`, over `EntryRow`, `Change`, `VersionRow`, `GrepHit`, `SearchHit` and `Node`, each with the kinds `file`, `directory` and absent, each with a stamped mask and with none. The values hold a size and an executable bit in every case. The rows are equal, and so are their set fields. A second assertion compares the list of classes with the subclasses of `EntryRow`, so a new subclass cannot be left out.
- `tests/lint/test_code_shape.py::test_only_the_row_model_constructs_an_entry_row`: no module under `src/vfs/` other than `models/entry.py` calls `model_construct` on `EntryRow` or a subclass of it.
- `tests/storage/database/test_reads.py::test_a_directory_reports_no_size_by_any_verb`: one directory whose stored row holds a size of zero is answered by `stat`, `ls`, `glob` and `mkdir`, and every row has a null `size_bytes` and a null `executable`. It passes before the change and pins the behaviour across it. It runs on SQLite and on the Postgres leg.
- `tests/storage/database/test_vector_leg.py`, whose existing comparison of a search hit with its validated twin stays.

## Scope

In: `src/vfs/models/entry.py`; `reads.py`, `traverse.py`, `serialized.py`, `grep.py` and `search.py` under `src/vfs/storage/backends/database/`; the tests above.

Out: the rule itself, the fields of any row, and what any verb projects.

## Not checked

- The timings are of row building alone, on one machine that ran other work. No verb was timed, and no other interpreter or pydantic version was measured; `pyproject.toml` admits pydantic 2.0 and later.
- The parity of decision 2's shape with validation was run for the six classes, three kinds and both mask cases, 36 rows, in a throwaway script and not as a test of the repository.
- Nothing was run on Postgres.

## Choices to confirm

1. **Construct behind the classmethod, or validate again.** Decisions 1 to 4 build the classmethod. The other option deletes the copies and returns the six builders to `model_validate`, as on `dev`: no classmethod is needed, the rule runs because the model runs it, and a stored value of the wrong type is refused, not returned. The reason to construct was to save time per row, and the timings above say that it spends time. Side taken: the classmethod, because it keeps each row built as it is today, with no value checked or refused, and one method body turns it into validation later. The timings argue for the other side: validating is about 1.5 to 3.4 microseconds a row cheaper than today's rows, and needs no code of its own. The build waits for this choice. If it is to validate, decisions 1 to 4 fall away except the rule for a null hash in decision 4, the parity test is dropped, and the lint test and the directory test stay.
2. **The defaults: leave them to `model_construct`, or hold them once per class.** Passing a prepared dict of defaults saves about 0.2 to 1.4 microseconds a row. Side taken: leave them to `model_construct`, as decision 3 does, which needs no code. The choice falls away if choice 1 returns to validation.
3. **When it is built: on the branch before it merges, or after.** Side taken: after. No answer is wrong today, and three open branches stacked on this one carry the same modules.

## One line

Give the entry row one way to be built from stored facts, owned by the model, and delete the four copies of its shape rule and the five copies of its defaults from the storage.
