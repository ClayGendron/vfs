# A line refuses a wrong-typed argument, as every verb does

A draft, written on 2026-12-07 while [each verb answers with a type of its own](../2026-12-06-each-verb-answers-with-a-type-of-its-own-on-one-envelope/spec.md) was built. It is not built and not reviewed. It records a fact that work met and did not change, with the choices it leaves.

## The outcome wanted

`cli` answers a `Run` for every call, a refused one included. A caller that hands it an argument of the wrong type reads `exit_code` and `errors`, as it does after any other verb:

```python
ran = await fs.cli("ls /", authority="nobody")
assert not ran.success
assert ran.errors[0].kind is ErrorKind.invalid
```

## What the code does today

- **Every routed verb refuses a wrong-typed argument.** `_gate_params` (`src/vfs/base.py`) judges each argument against the verb's parameter table before any storage is called. `ls("/", authority="nobody")` answers `Rows[EntryRow]` with `invalid: ls authority must be an Authority, got str`, and `exec("/x", authority="nobody")` answers a `Run` with the same refusal.
- **`cli` is not routed, and judges one argument.** `cli` (`src/vfs/base.py`) resolves the caller and calls `run_cli` (`src/vfs/shell/host.py`), which refuses `limits` that is no mapping of known names and refuses the system actor. It judges no other argument.
- **Measured on 2026-12-07**, on one in-memory storage, as a named caller unless said otherwise: `cli("ls /", authority="nobody")` raised `AttributeError: 'str' object has no attribute 'actor'` from `run_cli`; `cli("cat", stdin=3)` raised `TypeError: 'int' object is not an instance of 'Sequence'`; `cli("cat", stdin="text")` raised `TypeError: Can't extract str to Vec`; `cli("cat", cwd=3)` and `cli(3)` raised `TypeError: 'int' object is not an instance of 'str'`. The last four are raised by the extension when the machine is built. `cli("cat", limits=3)` answered a `Run` with exit status 2 and `invalid`.

## The problem

Article 2.1 of the constitution has every public operation return an `Outcome`, and the documentation tells a caller that no verb raises for a refusal. `cli` is the verb a model is most likely to call with an argument it built itself, and it is the one verb that raises for a wrong type. The exception is a Python traceback, where every other verb answers a classified error with a hint.

## Choices

1. **`cli` has a parameter table, and `_gate_params` judges it.** `line`, `cwd`, `stdin`, `limits` and `authority` get a kind each, as `exec`'s parameters have, and `cli` refuses through `refused("cli", ...)` before `run_cli` is called. One rule then holds for every verb, and `tests/test_params.py` holds the table. Recommended.
2. **`run_cli` judges its own arguments.** The checks sit beside the one for `limits`. It is a smaller change, and it leaves `cli` outside the table that the documentation and the parameter tests read.
3. **Leave it.** A wrong type is a fault in the caller's code, and an exception is how Python reports one. This is what a caller of a plain Python library expects, and it is not what every other verb does.

## Scale

A refusal returns before the machine is built, so it costs no slice of the process pool. The checks are per call and read no row.

## Tests a build would write

- `tests/base/test_gates.py`: `cli` with a wrong-typed `line`, `cwd`, `stdin` or `authority` answers a `Run` that failed with one `invalid` error, exit status 2, and runs nothing.
- `tests/results/test_answers.py::test_a_refusal_of_a_verb_is_an_empty_answer_of_its_type` calls `cli` with `authority="no authority"` beside every routed verb, in place of its one case for `limits`.
- `tests/test_params.py`: `cli` is in the parameter table.

## One line

Every verb answers a refusal for an argument of the wrong type, and `cli` raises; it should answer a `Run`.
