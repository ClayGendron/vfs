Captured at `0b0dbfda` on 2026-12-25 by `timeout 120 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-9/part_9_a_group_needs_its_members_frames.py`. Temporary paths differ on each run.

### flat

- the standard library: 2348 characters, words of an exception 2 times, functions named ['the_task_that_fails']
- the group's own frames: 1337 characters, words of an exception 0 times, functions named []
- each member walked: 1901 characters, words of an exception 0 times, functions named ['the_task_that_fails']

### nested

- the standard library: 3533 characters, words of an exception 3 times, functions named ['the_task_that_fails', 'the_other_task']
- the group's own frames: 1341 characters, words of an exception 0 times, functions named []
- each member walked: 2837 characters, words of an exception 0 times, functions named ['the_task_that_fails', 'the_other_task']

```
Traceback (most recent call last; each exception's message is left out):
  File "/home/user/vfs/agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-9/part_9_a_group_needs_its_members_frames.py", line 106, in <module>
    asyncio.run(case())
    ~~~~~~~~~~~^^^^^^^^
  File "/usr/local/lib/python3.13/asyncio/runners.py", line 196, in run
    return runner.run(main)
           ~~~~~~~~~~^^^^^^
  File "/usr/local/lib/python3.13/asyncio/runners.py", line 119, in run
    return self._loop.run_until_complete(task)
           ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~^^^^^^
  File "/usr/local/lib/python3.13/asyncio/base_events.py", line 726, in run_until_complete
    return future.result()
           ~~~~~~~~~~~~~^^
  File "/home/user/vfs/agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-9/part_9_a_group_needs_its_members_frames.py", line 71, in nested
    async with asyncio.TaskGroup() as group:
               ~~~~~~~~~~~~~~~~~^^
  File "/usr/local/lib/python3.13/asyncio/taskgroups.py", line 71, in __aexit__
    return await self._aexit(et, exc)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.13/asyncio/taskgroups.py", line 173, in _aexit
    raise BaseExceptionGroup(
    ...<2 lines>...
    ) from None
ExceptionGroup of ExceptionGroup
  a member of the group:
    File "/home/user/vfs/agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-9/part_9_a_group_needs_its_members_frames.py", line 67, in inner
      async with asyncio.TaskGroup() as group:
                 ~~~~~~~~~~~~~~~~~^^
    File "/usr/local/lib/python3.13/asyncio/taskgroups.py", line 71, in __aexit__
      return await self._aexit(et, exc)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^
    File "/usr/local/lib/python3.13/asyncio/taskgroups.py", line 173, in _aexit
      raise BaseExceptionGroup(
      ...<2 lines>...
      ) from None
  ExceptionGroup of RuntimeError, KeyError
    a member of the group:
      File "/home/user/vfs/agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-9/part_9_a_group_needs_its_members_frames.py", line 53, in the_task_that_fails
        raise RuntimeError(f"no number in {text}") from exc
    RuntimeError
    raised while handling:
      File "/home/user/vfs/agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-9/part_9_a_group_needs_its_members_frames.py", line 51, in the_task_that_fails
        int(text)
        ~~~^^^^^^
    ValueError
    a member of the group:
      File "/home/user/vfs/agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-9/part_9_a_group_needs_its_members_frames.py", line 57, in the_other_task
        raise KeyError(text)
    KeyError
```

### wide

- the standard library: 6850 characters, words of an exception 15 times, functions named ['the_other_task']
- the group's own frames: 1483 characters, words of an exception 0 times, functions named []
- each member walked: 5323 characters, words of an exception 0 times, functions named ['the_other_task']

### deep

- the standard library: 2302 characters, words of an exception 10 times, functions named []
- the group's own frames: 974 characters, words of an exception 0 times, functions named []
- each member walked: 2294 characters, words of an exception 0 times, functions named []

### cyclic

- the standard library: 1170 characters, words of an exception 2 times, functions named []
- the group's own frames: 973 characters, words of an exception 0 times, functions named []
- each member walked: 1011 characters, words of an exception 0 times, functions named []

### mute

- the standard library: 1164 characters, words of an exception 1 times, functions named ['__str__']
- the group's own frames: 1191 characters, words of an exception 0 times, functions named ['__str__']
- each member walked: 1191 characters, words of an exception 0 times, functions named ['__str__']

```
Traceback (most recent call last; each exception's message is left out):
  File "/home/user/vfs/agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-9/part_9_a_group_needs_its_members_frames.py", line 106, in <module>
    asyncio.run(case())
    ~~~~~~~~~~~^^^^^^^^
  File "/usr/local/lib/python3.13/asyncio/runners.py", line 196, in run
    return runner.run(main)
           ~~~~~~~~~~^^^^^^
  File "/usr/local/lib/python3.13/asyncio/runners.py", line 119, in run
    return self._loop.run_until_complete(task)
           ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~^^^^^^
  File "/usr/local/lib/python3.13/asyncio/base_events.py", line 726, in run_until_complete
    return future.result()
           ~~~~~~~~~~~~~^^
  File "/home/user/vfs/agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-9/part_9_a_group_needs_its_members_frames.py", line 101, in mute
    str(Mute())
    ~~~^^^^^^^^
  File "/home/user/vfs/agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-9/part_9_a_group_needs_its_members_frames.py", line 97, in __str__
    raise RuntimeError("no words")
RuntimeError
```

