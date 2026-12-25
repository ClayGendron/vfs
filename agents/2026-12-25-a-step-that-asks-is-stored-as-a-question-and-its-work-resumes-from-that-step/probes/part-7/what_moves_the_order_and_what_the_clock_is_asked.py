"""Whether another slice of fuel moves the order of a line's requests, what a line under `timeout` asks of the
clock, and what a policy's denial prints and exits with inside a line, program by program."""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal, policy
from vfs.decisions import Decision
from vfs.shell import host as shell_host
from vfs.steps import Step

ALICE = Authority.of(Principal("alice"))
Host = shell_host._Host
real_answer = Host.answer
LINES = [
    "sort /w/big | uniq -c | sort -rn > /w/one & (for i in $(seq 1 400); do echo $i; done) > /w/two & sed s/a/b/g /w/big > /w/three & wait; cat /w/one /w/two | wc -l",
    "for i in $(seq 1 300); do echo $i; done | tee /w/p | sort -rn > /w/q & grep -c 1 /w/big > /w/r & wait",
]


async def main() -> None:
    print("## The order of requests under three slices of fuel\n")
    for line in LINES:
        seen = {}
        for slice_ in (200_000, 10_000_000, 100_000_000):
            fs = AsyncVirtualFileSystem()
            await fs.mkdir("/w", authority=ALICE)
            await fs.write(path="/w/big", content="".join(f"a line {n % 97}\n" for n in range(20_000)), authority=ALICE)
            keys = []

            async def note(self, op, args):
                keys.append((args["key"], op))
                return await real_answer(self, op, args)

            Host.answer = note
            run = await shell_host.run_line(fs, line, ALICE, limits={"fuel_slice": slice_})
            Host.answer = real_answer
            seen[slice_] = (keys, run.stdout, run.exit_code)
            await fs.close()
        base = seen[10_000_000]
        for slice_, (keys, out, code) in seen.items():
            print(f"- slice {slice_}: {len(keys)} requests, order as at 10,000,000: {keys == base[0]}, output equal: {(out, code) == base[1:]}")
        print()

    print("## The clock\n")
    fs = AsyncVirtualFileSystem()
    await fs.mkdir("/w", authority=ALICE)
    await fs.write(path="/w/s.sh", content="echo in\n", authority=ALICE)
    asked = []

    async def values(self, op, args):
        reply = await real_answer(self, op, args)
        if op in ("value", "execute"):
            bound = args.get("timeout_ms")
            asked.append((op, args.get("name") or ("the whole bound" if bound in (5000, 9000) else "less than the bound")))
        return reply

    Host.answer = values
    await fs.cli("timeout 5 bash /w/s.sh; timeout 9 xargs -n1 bash /w/s.sh <<< 'a b'", authority=ALICE)
    Host.answer = real_answer
    for row in asked:
        print("-", row)
    await fs.close()

    print("\n## A step a policy denies, inside a line\n")

    @policy
    async def closed(step: Step) -> Decision:
        return Decision.deny("the folder is frozen") if step.touches("/shut") else Decision.allow()

    fs = AsyncVirtualFileSystem()
    for folder in ("/w", "/shut"):
        await fs.mkdir(folder, authority=ALICE)
    for path in ("/w/a", "/shut/a"):
        await fs.write(path=path, content="one\n", authority=ALICE)
    fs.add_policy(closed)
    for line in ("echo x > /shut/a", "cat /shut/a", "cp /w/a /shut/b", "mv /w/a /shut/b", "rm /shut/a", "mkdir /shut/d",
                 "touch /shut/n", "echo x | tee /shut/a", "ls /shut", "sed -i s/o/0/ /shut/a", "chmod +x /shut/a", "edit /shut/a one two",
                 "cd /shut", "bash /shut/a", "/shut/a"):
        run = await fs.cli(line, authority=ALICE)
        print(f"- `{line}`: {run.exit_code}, `{run.stderr.strip()}`, kept {[str(e.kind) for e in run.errors]}")
    await fs.close()


asyncio.run(main())
