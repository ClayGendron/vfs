Captured at `0b0dbfda` on 2026-12-25 by `timeout 120 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-9/part_9_a_traceback_with_no_words_still_says_where.py`. Times, ids and temporary paths differ on each run.

### chained

- the standard library's text holds the planted text 3 times, logging's 3
- the text with no words holds it 0 times:

```
  File "/home/user/vfs/agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-9/part_9_a_traceback_with_no_words_still_says_where.py", line 53, in <module>
    made(PLANTED)
    ~~~~^^^^^^^^^
  File "/home/user/vfs/agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-9/part_9_a_traceback_with_no_words_still_says_where.py", line 44, in chained
    raise RuntimeError(f"no note in {text}") from exc
RuntimeError
raised while handling:
  File "/home/user/vfs/agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-9/part_9_a_traceback_with_no_words_still_says_where.py", line 41, in chained
    Note.model_validate({"count": text})
    ~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^
  File "/home/user/vfs/.venv/lib/python3.13/site-packages/pydantic/main.py", line 790, in model_validate
    return cls.__pydantic_validator__.validate_python(
           ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~^
        obj,
        ^^^^
    ...<5 lines>...
        by_name=by_name,
        ^^^^^^^^^^^^^^^^
    )
    ^
pydantic_core._pydantic_core.ValidationError
```

### grouped

- the standard library's text holds the planted text 3 times, logging's 3
- the text with no words holds it 0 times:

```
  File "/home/user/vfs/agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-9/part_9_a_traceback_with_no_words_still_says_where.py", line 53, in <module>
    made(PLANTED)
    ~~~~^^^^^^^^^
  File "/home/user/vfs/agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-9/part_9_a_traceback_with_no_words_still_says_where.py", line 48, in grouped
    raise ExceptionGroup(f"many {text}", [ValueError(text), KeyError(text)])
ExceptionGroup of ValueError, KeyError
```

