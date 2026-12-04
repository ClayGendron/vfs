# A payload never raises on bytes outside a row's `data`, and carries none of them unless asked

A draft, written on 2026-12-04. It is not reviewed, and nothing is built. Every claim about the tree is checked on the branch `a-bytes-row-renders-a-placeholder-and-leaves-the-payload-only-when-asked` at `25ad3ea9`, which is `dev` at `bd9bc4d1` with the bytes placeholder and the byte-free payload built. It serves roadmap story F1, criterion 2, at gate a ([roadmap](../../context/standards/roadmap.md), line 670), and it is the remainder that [the bytes placeholder spec](../2026-11-25-a-bytes-row-renders-a-placeholder-and-leaves-the-payload-only-when-asked/spec.md) leaves out of its scope in its list Out, item "Bytes outside a row's `data` column".

## The outcome wanted

A host that calls `result.to_payload()` or `result.to_json()` on a result whose error `data` or extra field holds a `bytes` value gets a payload, never an exception, and that payload carries no bytes by default, as the rows already do. Seen in tests that compare exact dictionaries.

## Builds on

- [The bytes placeholder spec](../2026-11-25-a-bytes-row-renders-a-placeholder-and-leaves-the-payload-only-when-asked/spec.md), built on its branch: `to_payload(include_bytes=False)` removes `data` from every row before the serializer runs (`src/vfs/results/envelope.py`, `Result._without_bytes`), and touches nothing else.
- [The wire adapter](../2026-11-25-the-wire-adapter-projects-a-result-to-mcp-blocks-within-budget/spec.md), unit 171-1, specified and not built: its decision 6 removes such values from the copy it serializes for the wire. Whichever lands second keeps one owner for the removal.

## What the code does today

1. An error's open `data` holding `b"abc"` serializes as the text `"abc"`, and one holding `b"\xff\xfe"` makes `to_payload()` raise `PydanticSerializationError` (EXECUTED at `25ad3ea9`).
2. An extra field of a result holding `b"abc"` serializes as `"abc"`, and one holding `b"\xff\xfe"` raises the same error (EXECUTED at `25ad3ea9`).
3. The inbound half, `from_payload`, never raises (`envelope.py`, its docstring), so the two halves of the wire contract disagree on whether a bad value is a refusal.

## The problem

The outbound half of the wire raises on a value a peer or a backend put in an open field, and the same value crosses as text when it happens to decode as UTF-8, so the payload's shape depends on the bytes' content. A host that serializes a result at a boundary has no way to know in advance which results it can send.

## Decisions

1. **Under the default, a `bytes` value anywhere in an error's `data` or an extra field is replaced by the placeholder string `"[bytes <n>B]"`, where `<n>` is its length.** The payload then holds text for every such value whatever its content, and the size says what was left behind. Precedent: the row's `data` is removed under the same default, and the placeholder of the bytes spec names a body by its size.
2. **Under `include_bytes=True`, such a value crosses as URL-safe base64, the encoding `Observation` uses for `data`.** One encoding for every byte on the wire keeps `include_bytes` one sentence. Precedent: `Observation`'s `ser_json_bytes="base64"` (`src/vfs/models/entry.py:453`).
3. **The walk is bounded by the size of the error list and the extra fields, and runs on the copy `to_payload` already builds.** No byte is copied under the default; one encoding per value under `include_bytes=True`.
4. **`from_payload` is unchanged.** A placeholder string restores as a string; the value was not fetched across the wire, and the inbound half never raises.

## Tests

In `tests/results/test_results.py`, class `TestWireContract`:

- `test_bytes_in_an_error_or_an_extra_never_raise`: `to_payload()` of a result whose error `data` holds `b"\xff\xfe"` and whose extra field holds `b"abc"` returns `"[bytes 2B]"` and `"[bytes 3B]"` in their places.
- `test_include_bytes_carries_bytes_outside_a_row_as_base64`: under `include_bytes=True` the same values are their URL-safe base64.

## Scope

In: `src/vfs/results/envelope.py`, `tests/results/test_results.py`. Out: the MCP blocks of unit 171-1.

## Not checked

- Whether a backend puts `bytes` in an error's `data` today; the probes above build the values by hand.
- The line count of `envelope.py`, 992 at `25ad3ea9` under a ceiling of 1000: decision 18 of the bytes spec puts the walk in a leaf module when it does not fit.

## Choices to confirm

1. **Is a stray `bytes` value replaced or refused under the default?** The options are the placeholder string of decision 1, or a classified refusal of the whole payload. Taken: the placeholder, because it is additive (a refusal can be added later behind a keyword) and keeps the outbound half from raising, as the inbound half never does.

## One line

A `bytes` value outside a row's `data` crosses the wire as a size-naming placeholder by default and as base64 under `include_bytes=True`, and `to_payload` never raises on one.
