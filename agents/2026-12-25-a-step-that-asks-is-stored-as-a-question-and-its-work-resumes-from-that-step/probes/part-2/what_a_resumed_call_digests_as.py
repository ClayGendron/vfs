"""What the call a resume makes digests as beside the call that was stopped, and four smaller facts of the values.

It uses the prototype codec of `a_call_written_and_read_back.py`, beside it.
Run with: uv run python <this file>. In-memory SQLite; prints counts and states, never a time.
"""

import asyncio
import pathlib

from pydantic.json_schema import SkipJsonSchema

from vfs import AsyncVirtualFileSystem, Entry, policy
from vfs.decisions import Decision
from vfs.models import EntryRow
from vfs.ops import WRITE_GATED_OPS
from vfs.params import PARAMS
from vfs.paths import Path
from vfs.programs.door import _payload
from vfs.results import ErrorKind, Outcome, Rows, Versions, classified, refused
from vfs.steps import Step
from vfs.storage.backends.sqlite import SQLiteStorage

source = pathlib.Path(__file__).with_name("a_call_written_and_read_back.py").read_text()
codec: dict = {"__name__": "codec"}
exec(compile(source.replace("asyncio.run(main())", ""), "codec", "exec"), codec)
save, encode, decode, call_digest = codec["save"], codec["encode"], codec["decode"], codec["call_digest"]
SavedCall, ANN, SYSTEM = codec["SavedCall"], codec["ANN"], codec["SYSTEM"]


def step_digest(call):
    return call_digest(SavedCall(call.op, {n: v for n, v in call.arguments.items() if n != "request_key"}))


def spied(fs, held):
    real = fs._admit

    async def spy(op, answer, call, *, narrow=None, **kw):
        seen = {"op": op, "call": dict(call)}
        held.append(seen)

        def narrowed(parts):
            seen["shown"] = dict(narrow(parts))
            return seen["shown"]

        return await real(op, answer, call, narrow=None if narrow is None else narrowed, **kw)

    fs._admit = spy


async def resumed() -> None:
    print("== each call stopped, saved, read back and made again, with a key of the resume's where the verb takes one")
    first, first_vid = await codec["seeded"]()
    second, second_vid = await codec["seeded"]()
    one, two = [], []
    spied(first, one)
    spied(second, two)
    made = keyed = whole = step = keyed_whole = 0
    keyed_verbs = set()
    for op, run in codec["script"](first, lambda: first_vid):
        one.clear()
        two.clear()
        await run()
        stopped = next(item["call"] for item in one if item["op"] == op)
        # The two file systems hold other vids for one file, so the guard is spelt for the second.
        if stopped.get("if_vid") == first_vid:
            stopped["if_vid"] = second_vid
        saved = save(op, stopped)
        arguments = dict(decode(encode(saved)).arguments)
        takes = "request_key" in {row.name for row in PARAMS[op]}
        given = takes and arguments.get("request_key") is None
        if given:
            arguments["request_key"] = "job-1"
        await getattr(second, op)(**arguments, authority=stopped["authority"])
        again = save(op, next(item["call"] for item in two if item["op"] == op))
        made += 1
        step += step_digest(again) == step_digest(saved)
        if given:
            keyed += 1
            keyed_verbs.add(op)
            keyed_whole += call_digest(again) == call_digest(saved)
        else:
            whole += call_digest(again) == call_digest(saved)
    print(f"calls {made}: equal step_digest {step}")
    print(f"no key added {made - keyed}: equal call_digest {whole}")
    print(f"a key added {keyed}: equal call_digest {keyed_whole}; verbs {sorted(keyed_verbs)}")
    print("write-gated verbs that take no key:", sorted(op for op in WRITE_GATED_OPS if "request_key" not in {r.name for r in PARAMS[op]}))
    await first.close()
    await second.close()


async def narrowed() -> None:
    print("== a batch of which one mount refused")

    @policy
    async def watch(step: Step) -> Decision:
        return Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[watch], default_authority=SYSTEM)
    await fs.add_mount(SQLiteStorage(path=":memory:"), "/ro", posture="read")
    held: list = []
    spied(fs, held)
    answers = []
    for key in (None, "job-1"):
        answer = await fs.write([Entry(path="/a", content="x"), Entry(path="/ro/b", content="y")], request_key=key, authority=ANN)
        answers.append([str(error.kind) for error in answer.errors])
    shown = [save("write", item["shown"]) for item in held]
    public = [save("write", item["call"]) for item in held]
    print("errors", answers, "paths shown", [[str(e.path) for e in call.arguments["entries"]] for call in shown])
    print("step_digest of what was shown is equal with and without the key:", step_digest(shown[0]) == step_digest(shown[1]))
    print("step_digest of what was shown equals that of the public call:", step_digest(shown[0]) == step_digest(public[0]))
    await fs.close()


async def lines() -> None:
    print("== a command of several calls, refused at its last")

    @policy
    async def contracts(step: Step) -> Decision:
        return Decision.deny("no") if step.touches("/w/contracts") else Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[contracts], default_authority=SYSTEM)
    seed = await fs.write([Entry(path=p, content="x") for p in ("/w/a", "/w/b", "/w/contracts/c")], parents=True, authority=SYSTEM)
    print("seeded", len(seed.rows))
    run = await fs.cli("rm /w/a /w/b /w/contracts/c", authority=ANN)
    left = [p for p in ("/w/a", "/w/b", "/w/contracts/c") if (await fs.stat(p, authority=SYSTEM)).success]
    print("rm of three: status", run.exit_code, "files left", left)
    await fs.close()


class Text(Path):
    pass


def odd_values() -> None:
    print("== values that are nearly right, met by the prototype")
    changed = Entry(path="/a", content="x")
    changed.path = "bad\x01"
    trials = {
        "an entry changed after it was built": lambda: save("write", {"entries": [changed]}),
        "a path that does not resolve": lambda: save("stat", {"path": "/\x01"}),
        "an integer of 5,000 digits, encoded": lambda: encode(save("exec", {"arguments": {"n": 10**5000}})),
        "an integer of 5,000 digits, digested": lambda: call_digest(save("exec", {"arguments": {"n": 10**5000}})),
        "a limit of 5,000 digits, encoded": lambda: encode(save("ls", {"path": "/", "limit": 10**5000})),
    }
    for label, run in trials.items():
        try:
            run()
            print(label, "-> kept")
        except Exception as error:
            print(label, "->", type(error).__name__, "| a ValueError:", isinstance(error, ValueError))
    print("a subclass of Path is kept as", type(save("stat", {"path": Text("/a")}).arguments["path"]).__name__)
    batch = encode(save("write", {"entries": [Entry(path="/a", content="hello")]}))
    print("a changed body of an entry: same digest", step_digest(decode(batch)) == step_digest(decode(batch.replace(b"hello", b"hellO"))))
    nan = save("exec", {"arguments": {"n": float("nan")}})
    back = decode(encode(nan))
    print("a NaN: equal", back == nan, "| same digest", call_digest(back) == call_digest(nan))


class Held(Outcome):
    job: SkipJsonSchema[str | None] = None


class HeldRows(Rows[EntryRow]):
    job: str | None = None


class HeldVersions(Versions):
    job: str | None = None


def copies() -> None:
    print("== a declared job through _demoted and through the door")
    fact = classified(ErrorKind.invalid, detail="x")
    for kind in (Held, HeldRows, HeldVersions):
        print(kind.__bases__[0].__name__, "keeps it:", kind(ops=("read",), errors=[fact], job="j")._demoted().job is not None)
    held = Held(ops=("edit",), errors=[fact], job="j")
    cleared = _payload(held.model_copy(update={"job": None}))
    print("a program is handed", sorted(_payload(held)), "| cleared", sorted(cleared))
    print("a plain answer has the same keys as the cleared one:", sorted(_payload(refused("edit", fact, answer=Outcome))) == sorted(cleared))


async def main() -> None:
    await resumed()
    await narrowed()
    await lines()
    odd_values()
    copies()


asyncio.run(main())
