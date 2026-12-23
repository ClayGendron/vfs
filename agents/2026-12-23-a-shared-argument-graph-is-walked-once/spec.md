# A shared argument graph is walked once

A draft, written on 2026-12-23 and checked against the branch `spec-5-side-specs` at `14eed554`. It is not reviewed, and nothing is built. Kind: fix. It serves no story of the roadmap: the fault was found by the work on [two tests that pass or fail by the load on the machine](../2026-12-17-two-tests-pass-or-fail-by-the-load-on-the-machine/spec.md), which changed the test that showed it and left the code as it was.

## The outcome wanted

A call of a connected server's tool, given an `arguments=` object in which one part is held in many places, is answered or refused in a time that follows the parts it holds and not the ways to reach them. What is accepted, what is refused and the words of each refusal stay as they are.

## Builds on

- [The tool plan](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/plan.md), parts 5, 9 and 12, built on `a-tool-is-a-file-a-grant-names-and-exec-runs` and not on `dev`: it owns `src/vfs/tool_input.py` and `src/vfs/mcp_servers/call.py`.

## Terms

- **Container**: a dict, a list or a tuple.
- **Shared container**: one container object that an argument object holds in more than one place, such as `d` in `{"a": d, "b": d}`. It is not a cycle: no container holds itself.

## What the code does today

- `walk_arguments` (`src/vfs/tool_input.py:92`) visits every value of an argument object before it is sent or checked. It remembers only the containers that are open above the value it is at, which is how it finds a cycle. A shared container is therefore walked again at each place that holds it.
- The connected-server path walks an `arguments=` object twice at most (`src/vfs/mcp_servers/call.py:526` and `:582`). The first walk runs on the event loop and stops at 4,096 values. The second runs on a tool thread and has one bound, `TOOL_INPUT_BYTES`, 64 MiB of counted text. It passes no `check_budget`.
- The host-tool path passes `check_budget=TOOL_CHECK_BYTES` (`src/vfs/catalogue.py:451` and `:758`), which weighs each value visited and so stops the same walk early.

Run on 2026-12-23 at `14eed554`, on Python 3.13 and four shared cores, by calling `walk_arguments` with the arguments each path passes. The object is `{"x": "a"}` wrapped 30 times as `d = {"a": d, "b": d}`:

| Walk | Answer | Time |
|---|---|---|
| connected server, on the event loop | goes to a thread, at 4,096 values | 0.004 s |
| connected server, on the thread | `input_budget`, after 9 to 11 million values | 9.1 s |
| host tool | `check_budget` | 0.04 s |

With 14, 15, 16 and 17 levels the connected-server walk accepts the object, in 0.04, 0.08, 0.17 and 0.33 s: the time doubles with each level. A list of 130,000 numbers read from 260 KB of JSON text is walked in 0.03 s, and two equal objects in JSON text are read as two objects and not one.

## The problem

Thirty nested dicts, each holding the one below it twice, are 31 small objects in memory and about three billion values when written out. The walk goes on until it has counted 64 MiB. The answer is right, `vfs.budget_exhausted` with status 137, and it is late: seconds of pure Python spent on an object of a few kilobytes.

The work holds one of the file system's 32 tool places, and it takes the interpreter's lock from the event loop. Its thread is not stopped when the call's deadline passes, 30 s by default, so on a slow machine the caller is told `vfs.timeout` in place of the budget, and the place is held until the walk ends.

Only Python code in the host's own process reaches it, by passing such an object as `arguments=`. JSON text has no way to write a shared container, so what an agent sends costs in proportion to its length. The fault is a cost and a wrong word under load. It is not a hole.

## Decisions

A draft of the side to take. Neither is ruled.

1. **The walk on the thread, the one given `max_bytes`, remembers each container it has finished, by identity, with the bytes counted beneath it.** Met again, the container's bytes are charged again and its values are not visited. The bytes must be charged at each place, because `json.dumps` writes the container out at each place after the walk: a walk that only skipped a known container would pass an object whose text has no bound. Only a container found good is remembered, since the first fault ends the walk, so a second visit could find nothing new. The refusals and the paths they name are the same.
2. **Every other walk stays as it is.** The walk on the event loop must go on counting each visit, since that count is what sends a shared object to the thread: a walk that skipped known containers there would leave `json.dumps` to write the whole object out on the event loop. In a walk with a `check_budget` the weight of a value depends on its depth and on the keys above it, so one remembered number does not serve two places, and the budget already bounds the walk.

## Cost

Per call of a connected server's tool with `arguments=`: one entry of a dict for each distinct container, held for the walk alone and bounded by the object the caller already holds. No statement and no lock is added.

## Tests

Written first, in `tests/base/test_tools.py` beside the other tests of `walk_arguments`. They count values visited and never read a clock.

- `test_a_shared_container_is_visited_once`: 30 nested dicts, each holding the one below twice, are refused with `input_budget` after a number of visits that grows by a constant for each level.
- `test_a_shared_container_is_charged_at_each_place`: with `max_bytes` just below and just at the length counted for the object written out, the walk refuses and accepts.
- `test_a_cycle_through_a_shared_container_is_refused`: the refusal is still `circular_reference`, with the same path.

## Scope

In: `walk_arguments` in `src/vfs/tool_input.py` and its tests.

Out: the budgets themselves, the host-tool path, and stopping a tool thread at its deadline.

## Not checked

- Neither remedy was built or measured.
- No call was made to a connected server. What was run is the walk, with the arguments that path passes.
- A budget asked of JSON text before it is parsed, on the connected-server path, would not bound this walk: an `arguments=` object has no text when it is walked.

## Choices to confirm

1. **Remember finished containers, or count the values visited.** The other remedy is a second bound on the connected-server path: a number of values, or the host path's `check_budget`. It is one argument at one call and stops this walk in a fraction of a second. It also refuses wide objects that are accepted today: under `check_budget` a list of 250,000 numbers of one digit is refused, though it is half a megabyte of text. The side taken is to remember, because it refuses nothing that is accepted now.
2. **Whether to build it.** Only the host's own code can cause the cost, to itself. Leaving it is a fair answer, and then this directory is the record of it.

## One line

Remember each finished container of an `arguments=` object with its counted bytes, so that an object which holds one part in many places is refused at once and not after seconds of walking.
