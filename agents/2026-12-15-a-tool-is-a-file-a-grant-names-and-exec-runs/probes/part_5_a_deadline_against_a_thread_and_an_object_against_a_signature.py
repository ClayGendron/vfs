"""What a deadline does to a function in a thread and to a task, and how Pydantic takes an object and writes a return.

Run from the repository root:

    uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_5_a_deadline_against_a_thread_and_an_object_against_a_signature.py

It prints one section a question and asserts nothing: the output is the finding. The questions are
the ones part 5 rests on. What does ``dev`` answer for ``exec`` when the root masks it, and does the
file system list ``exec`` among its capabilities? Does a deadline stop a plain function in a thread, a
task that waits, and a task that swallows its cancellation? What does a pool of one thread do to the
next call while a function that passed its deadline still runs? What does Pydantic answer for an object
checked against a model built from a signature, as JSON text, in the cases a caller gets wrong? What
does it write for each kind of return?
"""

from __future__ import annotations

import asyncio
import inspect
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Literal

import pydantic
from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model
from pydantic_core import to_json, to_jsonable_python

from vfs import AsyncVirtualFileSystem, Authority, Principal

ANN = Authority.of(Principal("ann"))
DEADLINE = 0.05
WORK = 0.3


def answer(result: Any) -> str:
    kinds = [str(failure.kind) for failure in getattr(result, "failures", ())]
    return f"success={result.success}, kinds={kinds}, exit_code={result.exit_code}"


async def what_dev_answers() -> None:
    print("## What `dev` answers for `exec` at a tool's path, and what the file system says it can run\n")
    fs = AsyncVirtualFileSystem()
    try:
        print(f"- a default file system lists `exec` among its capabilities: {'exec' in fs.capabilities()}")
        print(f"- exec /.vfs/bin/word_count as ann: {answer(await fs.exec('/.vfs/bin/word_count', authority=ANN))}")
        both = await fs.exec("/.vfs/bin/word_count", ["a"], arguments={"x": 1}, authority=ANN)
        print(f"- exec with words and an object together: {answer(both)}")
        nul = await fs.exec("/.vfs/bin/word_count", ["a\x00b"], authority=ANN)
        print(f"- exec with a word that holds a NUL: {answer(nul)}")
    finally:
        await fs.close()
    try:
        masked = AsyncVirtualFileSystem(deny_ops=["exec"])
    except ValueError as exc:
        print(f"- a root built with deny_ops=['exec'] raises ValueError: {exc}")
    else:
        try:
            run = await masked.exec("/.vfs/bin/word_count", authority=ANN)
            print(f"- a root built with deny_ops=['exec'] is accepted, and exec there: {answer(run)}")
        finally:
            await masked.close()
    print()


def blocking(done: threading.Event) -> str:
    time.sleep(WORK)
    done.set()
    return "returned"


async def waits() -> str:
    await asyncio.sleep(WORK)
    return "returned"


async def swallows() -> str:
    try:
        await asyncio.sleep(WORK)
    except asyncio.CancelledError:
        await asyncio.sleep(WORK)
    return "returned late"


async def what_a_deadline_stops() -> None:
    print(f"## What a deadline of {DEADLINE} s does to work of {WORK} s\n")
    loop = asyncio.get_running_loop()
    pool = ThreadPoolExecutor(max_workers=1)
    done = threading.Event()
    started = time.monotonic()
    try:
        await asyncio.wait_for(loop.run_in_executor(pool, blocking, done), DEADLINE)
        print("- a plain function in a thread: returned inside the deadline")
    except TimeoutError:
        waited = time.monotonic() - started
        print(
            f"- a plain function in a thread: TimeoutError after about {waited:.2f} s; "
            f"the function had finished: {done.is_set()}"
        )
    second = threading.Event()
    started = time.monotonic()
    try:
        await asyncio.wait_for(loop.run_in_executor(pool, blocking, second), DEADLINE)
    except TimeoutError:
        print(
            f"- the next call on a pool of one thread, sent while the first still runs: TimeoutError; "
            f"its own function had started: {second.is_set()}"
        )
    await asyncio.sleep(2.5 * WORK)
    print(f"- after the first function's own time has passed, it had finished: {done.is_set()}")
    print(f"- the second, whose deadline passed while it waited for the thread, was ever started: {second.is_set()}")
    pool.shutdown(wait=True)

    try:
        await asyncio.wait_for(waits(), DEADLINE)
    except TimeoutError:
        print("- an async function that waits: TimeoutError, and its task was cancelled")
    started = time.monotonic()
    try:
        late = await asyncio.wait_for(swallows(), DEADLINE)
        waited = time.monotonic() - started
        print(f"- an async function that swallows its cancellation: no error, {late!r} after about {waited:.2f} s")
    except TimeoutError:
        waited = time.monotonic() - started
        print(f"- an async function that swallows its cancellation: TimeoutError after about {waited:.2f} s")
    print()


class Target(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    region: Literal["eu", "us"] = "eu"


def model_of(function: Any) -> type[BaseModel]:
    hints = inspect.get_annotations(function, eval_str=True)
    fields: dict[str, Any] = {}
    for name, parameter in inspect.signature(function).parameters.items():
        default = ... if parameter.default is inspect.Parameter.empty else parameter.default
        fields[name] = (hints[name], default)
    return create_model("Arguments", __config__=ConfigDict(extra="forbid", allow_inf_nan=False), **fields)


def publish(title: str, count: int, ratio: float = 1.0, target: Target | None = None, tags: list[str] = []) -> str:  # noqa: B006
    return title


def refusal(model: type[BaseModel], text: str, *, strict: bool | None = True) -> str:
    try:
        value = model.model_validate_json(text, strict=strict)
    except ValidationError as exc:
        errors = exc.errors(include_url=False, include_input=False)
        return "refused: " + "; ".join(f"{'.'.join(map(str, e['loc'])) or '(root)'}: {e['type']}" for e in errors)
    return f"accepted: {value.model_dump()!r}, fields set: {sorted(value.model_fields_set)}"


def what_pydantic_takes() -> None:
    print(f"## What Pydantic {pydantic.VERSION} answers for an object as JSON text against a signature's model\n")
    print("The model forbids extra keys and NaN, and each case is checked strict unless it says lax.\n")
    model = model_of(publish)
    cases = {
        "a right object": '{"title": "a", "count": 2}',
        "an integer past 2**53": '{"title": "a", "count": 9007199254740993}',
        "a missing required argument": '{"title": "a"}',
        "an unknown key": '{"title": "a", "count": 2, "colour": "red"}',
        "a string where an integer is asked": '{"title": "a", "count": "2"}',
        "a float with no fraction where an integer is asked": '{"title": "a", "count": 2.0}',
        "a float with a fraction where an integer is asked": '{"title": "a", "count": 2.5}',
        "NaN where a float is asked": '{"title": "a", "count": 2, "ratio": NaN}',
        "null where the type permits null": '{"title": "a", "count": 2, "target": null}',
        "a nested object": '{"title": "a", "count": 2, "target": {"name": "x", "region": "us"}}',
        "a nested object with a bad choice": '{"title": "a", "count": 2, "target": {"name": "x", "region": "asia"}}',
        "a key given twice": '{"title": "a", "title": "b", "count": 2}',
        "text that is no JSON": '{"title": ',
        "an array, not an object": "[1, 2]",
    }
    for label, text in cases.items():
        print(f"- {label}: {refusal(model, text)}")
    print(
        f"- a string where an integer is asked, lax: {refusal(model, cases['a string where an integer is asked'], strict=False)}"
    )
    deep = '{"title": "a", "count": 2, "tags": ' + "[" * 5000 + "]" * 5000 + "}"
    print(f"- an array nested 5,000 deep where a list of strings is asked: {refusal(model, deep)[:120]}")
    try:
        json.loads("[" * 5000 + "]" * 5000)
        print("- `json.loads` of an array nested 5,000 deep: parsed")
    except RecursionError:
        print("- `json.loads` of an array nested 5,000 deep: RecursionError")
    try:
        text = json.dumps({"x": float("nan")}, allow_nan=False)
    except ValueError as exc:
        text = f"ValueError: {exc}"
    print(f"- `json.dumps` of a NaN with allow_nan=False: {text}")
    exposed = ValidationError
    try:
        model.model_validate_json('{"title": "a", "count": "secret-value"}')
    except exposed as exc:
        print(f"- the error's own text holds the refused value: {'secret-value' in str(exc)}")
        without = exc.errors(include_url=False, include_input=False)
        print(f"- the error's list with include_input=False holds it: {'secret-value' in repr(without)}")
    print()


class Report(BaseModel):
    title: str
    words: int = Field(ge=0)


def what_a_return_becomes() -> None:
    print("## What `pydantic_core.to_json` writes for each kind of return\n")
    returns: dict[str, Any] = {
        "an integer": 7,
        "a float": 0.5,
        "true": True,
        "a dict": {"b": 1, "a": [1, 2], "c": "é"},
        "a list": [1, "two", None],
        "a model": Report(title="t", words=3),
        "a tuple": (1, 2),
        "a set": {1},
        "bytes inside a dict": {"blob": b"\x00\x01"},
        "a NaN": float("nan"),
        "an object of a class of the host's own": object(),
    }
    for label, value in returns.items():
        try:
            print(f"- {label}: {to_json(value)!r}")
        except Exception as exc:  # noqa: BLE001
            print(f"- {label}: {type(exc).__name__}: {str(exc)[:80]}")

    def plain_returning_awaitable() -> Any:
        return waits()

    try:
        text = json.dumps(to_jsonable_python({"x": float("nan")}), allow_nan=False)
    except ValueError as exc:
        text = f"ValueError: {exc}"
    print(f"- a NaN inside a dict, through `to_jsonable_python` and `json.dumps(allow_nan=False)`: {text}")
    compact = json.dumps(
        to_jsonable_python({"b": 1, "c": "é"}), allow_nan=False, separators=(",", ":"), ensure_ascii=False
    )
    print(f"- a dict through the same two calls, compact and not escaped: {compact}")
    made = plain_returning_awaitable()
    print(
        f"- a plain function that returns a coroutine: `inspect.isawaitable` of the return is {inspect.isawaitable(made)}"
    )
    made.close()
    print()


async def main() -> None:
    await what_dev_answers()
    await what_a_deadline_stops()
    what_pydantic_takes()
    what_a_return_becomes()


if __name__ == "__main__":
    asyncio.run(main())
