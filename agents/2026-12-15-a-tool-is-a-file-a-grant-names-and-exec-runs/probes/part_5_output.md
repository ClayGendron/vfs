# Output of `part_5_a_deadline_against_a_thread_and_an_object_against_a_signature.py`

Run on 2026-12-15 on the branch `a-tool-is-a-file-a-grant-names-and-exec-runs` at `031a1936`, whose `src/` and `crates/` equal `dev` at `c279eb26`, with `uv run --no-sync python <the probe>` from the repository root, on Python 3.13 with Pydantic 2.14.0. The times are printed to say which side of the deadline a thing fell on, and no finding rests on their size.

## What `dev` answers for `exec` at a tool's path, and what the file system says it can run

- a default file system lists `exec` among its capabilities: False
- exec /.vfs/bin/word_count as ann: success=False, kinds=['vfs.unsupported'], exit_code=126
- exec with words and an object together: success=False, kinds=['vfs.invalid'], exit_code=2
- exec with a word that holds a NUL: success=False, kinds=['vfs.invalid'], exit_code=2
- a root built with deny_ops=['exec'] is accepted, and exec there: success=False, kinds=['vfs.unsupported'], exit_code=126

## What a deadline of 0.05 s does to work of 0.3 s

- a plain function in a thread: TimeoutError after about 0.05 s; the function had finished: False
- the next call on a pool of one thread, sent while the first still runs: TimeoutError; its own function had started: False
- after the first function's own time has passed, it had finished: True
- the second, whose deadline passed while it waited for the thread, was ever started: False
- an async function that waits: TimeoutError, and its task was cancelled
- an async function that swallows its cancellation: no error, 'returned late' after about 0.35 s

## What Pydantic 2.14.0 answers for an object as JSON text against a signature's model

The model forbids extra keys and NaN, and each case is checked strict unless it says lax.

- a right object: accepted: {'title': 'a', 'count': 2, 'ratio': 1.0, 'target': None, 'tags': []}, fields set: ['count', 'title']
- an integer past 2**53: accepted: {'title': 'a', 'count': 9007199254740993, 'ratio': 1.0, 'target': None, 'tags': []}, fields set: ['count', 'title']
- a missing required argument: refused: count: missing
- an unknown key: refused: colour: extra_forbidden
- a string where an integer is asked: refused: count: int_type
- a float with no fraction where an integer is asked: refused: count: int_type
- a float with a fraction where an integer is asked: refused: count: int_type
- NaN where a float is asked: refused: ratio: finite_number
- null where the type permits null: accepted: {'title': 'a', 'count': 2, 'ratio': 1.0, 'target': None, 'tags': []}, fields set: ['count', 'target', 'title']
- a nested object: accepted: {'title': 'a', 'count': 2, 'ratio': 1.0, 'target': {'name': 'x', 'region': 'us'}, 'tags': []}, fields set: ['count', 'target', 'title']
- a nested object with a bad choice: refused: target.region: literal_error
- a key given twice: accepted: {'title': 'b', 'count': 2, 'ratio': 1.0, 'target': None, 'tags': []}, fields set: ['count', 'title']
- text that is no JSON: refused: (root): json_invalid
- an array, not an object: refused: (root): model_type
- a string where an integer is asked, lax: accepted: {'title': 'a', 'count': 2, 'ratio': 1.0, 'target': None, 'tags': []}, fields set: ['count', 'title']
- an array nested 5,000 deep where a list of strings is asked: refused: (root): json_invalid
- `json.loads` of an array nested 5,000 deep: parsed
- `json.dumps` of a NaN with allow_nan=False: ValueError: Out of range float values are not JSON compliant: nan
- the error's own text holds the refused value: True
- the error's list with include_input=False holds it: False

## What `pydantic_core.to_json` writes for each kind of return

- an integer: b'7'
- a float: b'0.5'
- true: b'true'
- a dict: b'{"b":1,"a":[1,2],"c":"\xc3\xa9"}'
- a list: b'[1,"two",null]'
- a model: b'{"title":"t","words":3}'
- a tuple: b'[1,2]'
- a set: b'[1]'
- bytes inside a dict: b'{"blob":"\\u0000\\u0001"}'
- a NaN: b'NaN'
- an object of a class of the host's own: PydanticSerializationError: Unable to serialize unknown type: <class 'object'>
- a NaN inside a dict, through `to_jsonable_python` and `json.dumps(allow_nan=False)`: ValueError: Out of range float values are not JSON compliant: nan
- a dict through the same two calls, compact and not escaped: {"b":1,"c":"é"}
- a plain function that returns a coroutine: `inspect.isawaitable` of the return is True

