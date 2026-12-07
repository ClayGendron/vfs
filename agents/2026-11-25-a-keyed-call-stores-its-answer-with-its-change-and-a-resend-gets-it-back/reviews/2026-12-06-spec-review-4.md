Fit to build: the amendment answers the third review's High and its five Lows, and what remains is three Lows, written below as fix text, which do not hold the verdict.

# Spec review: A keyed call stores its answer with its change, and a resend gets that answer back (closing check of the third review's amendment)

Reviewed: [the spec](../spec.md) at `ae43f2a5`, the amendment being `git diff e0ca8e2e..ae43f2a5`, which changes only the spec. The check is narrow: the findings of [the third review](2026-12-06-spec-review-3.md), and whether the amendment broke anything. Not read: any account of how the amendment was written. Probes run from the main checkout through `uv run python`, nothing written in the repository: (1) a `Result` whose extra holds a `StrEnum` member, a `Path`, a `str` subclass and an `IntEnum` member, dumped by `model_dump_json` and read back by `Result.model_validate_json`: the four come back `str`, `str`, `str`, `int`, and the list equals the original (EXECUTED); (2) `str.__str__` on a `StrEnum` member, a `(str, Enum)` member and a `str` subclass gives an exact `str` each time (EXECUTED, in the third review's session). No test suite and no database server was run.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## The third review's findings

1. **H1: answered.** Decision 8 takes both sides. `grant` and `revoke` take `principal` and `level` as exact `str` before the key check and the body. `_upsert_grant` writes `granted_by` as an exact `str`. The codec carries a `str` subclass as its plain `str`, and an `int` subclass other than `bool` as its plain `int`. A `float` subclass and a non-string enum are still refused. The list of sites is complete for the eleven verbs' successful answers (READ). The only warning or info records those answers carry with `data` are `rmedge`'s missing-edge record (`edges.py:257`) and `revoke`'s missing-grant record (`rights.py:1067`). The only extra is `grants` (`rights.py:1027`, `:1071`, `:1478-1484`). Every other `Severity.warning` or `Severity.info` site under `src/vfs/storage/` belongs to a rebuild, `destroy`, `refresh`, a read or a search: `segments.py`, `edges.py:593-603`, `trash.py:880`, `maintenance.py`, `indexing.py`, `render.py`, `integrity.py`, `traverse.py`, `point_reads.py`, `grep.py`, `search.py`, `signals.py`, and `backend.py:667-694` (READ, `grep -rn 'Severity.warning\|Severity.info' src/vfs/storage`). Host advisories from `engine.py:350` and `:853` are added after the answer is kept (decision 9). No answer is built by `model_construct`, so `Observation` validates every declared field. In particular, `_observe_edge` builds through `Observation(...)` from an `Edge` that already holds an exact `str` (`edges.py:574-582`; `grep model_construct` finds none) (READ). "The same answer" compares a free-form `str` or `int` subclass as the plain value it is kept as. `Path` defines no `__eq__` (`paths.py:179`), and probe 1 shows the four subclass values come back plain and equal, so `test_the_codec_keeps_every_answer_equal` can pass as written (EXECUTED).
2. **L1: answered.** The detail now reads "write request_key: …", and the reason cites `backend.py:797` (READ).
3. **L2: answered.** "Builds on", decision 5 and the Scope now name pull request 117 at format 30, say this change takes 31, and say the format number and both `allowlist.py` lines are set again when this change is merged up after 117 (READ). One sentence of the Scope that the amendment left unchanged no longer holds (L2 below).
4. **L3: answered.** The two choices are now worded "taken on" the first and second reviews, "neither is a row of the rulings table" (READ).
5. **L4: answered.** Decision 10 states what a renewal that times out behind a reclaim chunk answers (READ).
6. **L5: answered.** Decision 13 names `checked_replay_hours`, `ReplayStore.prepare`, `KeyedCall` with `op`, `request_id` and `fingerprint`, `_mutate(op, fn, options, keyed=None)` and `ReplayStore._clock`. Decision 6 names the lookup's `op_execution_options(profile, writer=False)`. The SQLite test names its monkeypatch. The docs sentence on what is kept is written in (READ).

## What the amendment broke

- Test counts: the first contract test grew from 16 cases to 20, which matches the four cases added. The count of named test functions is unchanged at 29 (READ).
- Names: `KeyedCall`, `prepare` and `_clock` are each used one way. The per-attempt `answer_id` a lookup remembers is not part of `KeyedCall`, which is consistent with decision 6 reading it once per attempt (READ, INFERRED).
- Three Lows follow, each a write-in.

## Findings

1. **L1. A cross-reference points the wrong way** ([Tests](../spec.md#tests), `test_the_codec_keeps_every_answer_equal`): the line says "the four grant cases of the first test below", but that test, `ReplayContract::test_a_resend_gets_the_first_answer_once_marked`, is listed above it. Fix text: "The four grant and revoke cases of `ReplayContract::test_a_resend_gets_the_first_answer_once_marked` are among the cases."
2. **L2. The Scope's last sentence gives a reason that no longer holds** ([Scope](../spec.md#scope)): this change now takes 31 and the executable-bit branch holds 30. Each therefore edits `rows.py:138` to a different value, and git reports that as a conflict (INFERRED). Fix text: "If it lands on `dev` before the executable-bit change, its first lines say that the executable-bit branch must take the next number, 32, when it is merged, and not resolve the conflict on `rows.py:138` to its own 30."
3. **L3. One claim in decision 8 is broader than what was read** ([Decisions](../spec.md#decisions), 8, "Refused"): "every `data=` the database backend writes holds a `str`, an `int`, a list of `str` or `None`". This is not true of every site: `trashed_hint` writes `True` (`descent.py:133-135`), and `render.py:424` writes a `bool`. Both are carried, and neither rides a kept answer, so nothing changes in behaviour. Fix text: "every `data=` on a successful answer of the eleven verbs holds a `str`".

## Verdict

Fit to build. The three Lows above can be written in without a further review. On `ae43f2a5`.
