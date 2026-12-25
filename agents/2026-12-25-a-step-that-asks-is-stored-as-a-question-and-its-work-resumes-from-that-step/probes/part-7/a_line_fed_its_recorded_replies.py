"""Run lines on today's host, record every reply by position, and feed them to a fresh machine.

Three questions. Does a second machine, handed the first one's replies by position, ask the same
requests and give the same bytes, statuses and fuel? What does the host itself add that no reply holds?
In what order do a nested script's requests stand among those of the line that runs it?
"""

from __future__ import annotations

import asyncio
import hashlib
import json

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.shell import host as shell_host

ALICE = Authority.of(Principal("alice"))
Host = shell_host._Host
real_answer = Host.answer

LINES = {
    "pipeline": "cat /w/a.txt /w/b.txt | sort | uniq | head -n 3 | tr a-z A-Z",
    "background": "for i in 1 2 3; do echo $i >> /w/log$i & done; wait; cat /w/log1 /w/log2 /w/log3",
    "substitution": "x=$(grep -c a /w/a.txt); echo $x > /w/n; diff <(cat /w/a.txt) <(cat /w/b.txt); cat /w/n",
    "waits": "sleep 0.01 | sleep 0.02 | cat /w/a.txt; sleep 0.01 & cat /w/b.txt; wait",
    "host programs": "grep -r a /w; find /w -name '*.txt'; edit /w/a.txt alpha ALPHA; cat /w/a.txt",
    "fed program": "printf '/w/a.txt\\n/w/b.txt\\n' | grep a --files-from=-",
    "nested": "cat /w/a.txt; bash /w/in.sh one; /w/x.sh two | wc -l; cat /w/b.txt",
    "nested in a feed": "echo hi | bash /w/in.sh; cat /w/b.txt",
    "refusals": "cat /nope; rm /nope; ls /nope; cat /w/a.txt",
    "tmp hint": "echo x > /tmp/f; cat /tmp/f; echo done",
    "timeout": "timeout 5 cat /w/a.txt; date +%Y > /dev/null; printf '%(%Y)T' -1 > /dev/null; echo $RANDOM$SECONDS",
    "xargs": "ls /w | head -n 2 | xargs -I{} echo got {}",
    "rewrite": "sed -i s/alpha/beta/ /w/a.txt; cat /w/a.txt; rm /w/b.txt; mv /w/a.txt /w/c.txt; cat /w/c.txt",
}


async def seeded() -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem()
    await fs.mkdir("/w", authority=ALICE)
    await fs.write(path="/w/a.txt", content="alpha\nbeta\n", authority=ALICE)
    await fs.write(path="/w/b.txt", content="beta\ngamma\n", authority=ALICE)
    await fs.write(path="/w/in.sh", content="cat /w/a.txt\necho in $1\n", authority=ALICE)
    await fs.write(path="/w/x.sh", content="cat /w/b.txt\necho x $1\n", executable=True, authority=ALICE)
    return fs


def show(op, args):
    clean = {k: (hashlib.sha256(v).hexdigest()[:8] if isinstance(v, bytes) else v) for k, v in args.items()}
    return op, json.dumps(clean, sort_keys=True, default=str)


async def main() -> None:
    verbs = {"n": 0}
    print("| Line | Requests | Nested | Same requests | Same bytes | Same statuses | Same fuel | Verbs in the replay | What no reply holds |")
    print("|---|---|---|---|---|---|---|---|---|")
    orders, values, kinds = {}, {}, {}
    for name, line in LINES.items():
        fs = await seeded()
        hosts: list[object] = []
        log: list[tuple[int, str, tuple, tuple]] = []
        hints: list[str] = []

        async def recording(self, op, args):
            if self not in hosts:
                hosts.append(self)
            depth = hosts.index(self)
            log.append((depth, "ask", args["key"], show(op, args)))
            reply = await real_answer(self, op, args)
            log.append((depth, "got", args["key"], show(op, args), reply))
            return reply

        real_hint = Host.take_hint

        def hinted(self):
            said = real_hint(self)
            if said is not None:
                hints.append(said)
            return said

        Host.answer, Host.take_hint = recording, hinted
        first = await fs.cli(line, authority=ALICE)
        Host.take_hint = real_hint
        outer = [entry for entry in log if entry[0] == 0]
        # The waits of a step finish out of order, so a reply is found by its key, and the order is of the asking.
        by_key = {entry[2]: entry for entry in outer if entry[1] == "got"}
        asked = [entry for entry in outer if entry[1] == "ask"]
        again: list[tuple] = []
        cursor = {"at": 0}

        async def replaying(self, op, args):
            at = cursor["at"]
            cursor["at"] += 1
            again.append((args["key"], show(op, args)))
            return by_key[asked[at][2]][4]

        Host.answer = replaying
        before = {}
        for verb in ("read", "stat", "ls", "write", "delete", "move", "copy", "edit", "glob", "grep", "exec_streams"):
            before[verb] = getattr(fs, verb)

            def counted(verb=verb):
                async def call(*args, **kwargs):
                    verbs["n"] += 1
                    return await before[verb](*args, **kwargs)
                return call

            setattr(fs, verb, counted())
        verbs["n"] = 0
        second = await fs.cli(line, authority=ALICE)
        Host.answer = real_answer
        same = [(e[2], e[3]) for e in asked] == again
        inner = len([e for e in log if e[0] > 0 and e[1] == "ask"])
        print(f"| {name} | {len(asked)} | {inner} | {same} | {(first.stdout, first.stderr) == (second.stdout, second.stderr)} "
              f"| {(first.statuses, first.exit_code) == (second.statuses, second.exit_code)} | {first.fuel_used == second.fuel_used} "
              f"| {verbs['n']} | {len(hints)} hint, {len(first.errors)} facts of which the replay holds {len(second.errors)} |")
        for e in log:
            if e[1] == "got":
                kind = e[4][0]
                kinds.setdefault(e[3][0], set()).add(f"{kind} {e[4][1]}" if kind == "started" else kind)
        if name.startswith("nested"):
            orders[name] = [(d, what, key, shown[0]) for d, what, key, shown, *_ in log]
        values[name] = [json.loads(e[3][1])["name"] for e in outer if e[1] == "ask" and e[3][0] == "value"]
        await fs.close()
    for name, order in orders.items():
        print(f"\nThe order of `{LINES[name]}`, a nested line's requests set in:\n")
        for row in order:
            print("    " * (row[0] + 1) + f"{row[1]} {row[2]} {row[3]}")
    print("\nThe kinds of reply each request was given, over all the lines:\n")
    for op in sorted(kinds):
        print(f"- {op}: {', '.join(sorted(kinds[op]))}")
    print("\nValues asked:", {k: v for k, v in values.items() if v})


asyncio.run(main())
