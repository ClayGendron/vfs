# A run read from a payload with a bad field does not read as success

A draft, written on 2026-12-07 while [each verb answers with a type of its own](../2026-12-06-each-verb-answers-with-a-type-of-its-own-on-one-envelope/spec.md) was built. It is not built and not reviewed. It records a fact that work met and did not change, with the choices it leaves.

## The outcome wanted

A `Run` whose payload cannot be read says so with a failure. A caller that reads `exit_code` never reads `0` for a program whose status was lost:

```python
ran = Run.from_payload({"ops": ["exec"], "exit_code": "boom"})
assert not ran.success
assert ran.exit_code != 0
```

## What the code does today

- **The lenient reader salvages what it can.** `Outcome.from_payload` (`src/vfs/results/envelope.py`) never raises. It validates the items an answer holds one at a time, and when a field of the envelope itself fails it records a warning, "Quarantined malformed envelope fields from peer payload", and builds the answer from the items it validated and the errors, with every other field at its default.
- **For an answer of items that is a sound rule.** The rows, nodes, edges, grants or reports are the items, they survive, and the warning says a field beside them was lost.
- **A `Run` holds no items.** Its data are fields of the envelope: `stdout`, `stderr`, `exit_code`. Measured on 2026-12-07: `Run.from_payload({"ops": ["exec"], "exit_code": "boom", "stdout": "out"})` answers a `Run` with `success` true, `exit_code` `0`, `stdout` empty, and the one warning. The program's output and its status are both gone, and the answer reads as a program that ran and succeeded in silence.
- **Nothing reads a `Run` from a payload today.** `cli` and `exec` are not keyed, so the replay codec stores no `Run`, and no transport under `src/` rebuilds one. `Grants`, `Maintenance` and `Graph` validate each grant, member, report, node and edge alone, so a bad one is a warning beside the ones that survive. A `Run`'s data are scalars with defaults, and no such rule reaches them.

## The problem

An exit status of `0` is a claim that a program succeeded. The reader invents that claim from a default when the real status could not be read. A warning beside it does not change what `exit_code` and `success` say, and a caller that branches on either takes the wrong branch. The fault is latent until a `Run` crosses a wire, which is the reason it was left for the work that puts one there.

## Choices

1. **A lost field of a `Run` is a failure.** When a field of a `Run` fails validation, the quarantine is recorded at error severity, so `success` is false, and the `Run` holds the exit status the shell uses for a line it could not run. An answer whose data are items keeps today's rule. Recommended.
2. **A `Run` validates its fields one at a time.** `Run` overrides the reader's per-item hook, as `Graph` does for nodes and edges, so a bad `exit_code` quarantines alone and `stdout` survives. The status still needs a value, so this choice needs choice 1's rule for it as well.
3. **Leave it until a `Run` is put on a wire.** The spec of that work then carries the rule. The fault ships to no caller before then.

## Scale

The change is in a reader that runs once per answer and reads no row beyond the payload it was handed.

## Tests a build would write

- `tests/results/test_execution.py`: a `Run` payload with a malformed `exit_code` reads back failed, with a status that is not `0`, and with one error that carries the payload under `vfs.quarantine`.
- `tests/results/test_results.py`: an answer of rows with a malformed envelope field still reads back with its rows and a warning.

## One line

A `Run` whose status cannot be read from a payload reads as exit 0 and success; it should read as a failure.
