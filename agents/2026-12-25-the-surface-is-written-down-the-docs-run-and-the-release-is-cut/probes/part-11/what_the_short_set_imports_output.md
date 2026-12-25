# Output of `what_the_short_set_imports.py`

Run on 2026-12-25 at `0b0dbfda`. The test file stands for the short set, which is not written: it needs a storage and no token.

```
refused distributions' modules include: ['cryptography', 'mcp', 'numba', 'ranx']
a .docx of True bytes is made
........................................................................ [ 91%]
.......                                                                  [100%]
=============================== warnings summary ===============================
tests/conftest.py:70
  /home/user/vfs/tests/conftest.py:70: PytestAssertRewriteWarning: Module already imported so cannot be rewritten; tests.support
    pytest.register_assert_rewrite(*HELPER_PACKAGES)

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
writes of tools' entries: 0
79 passed, 1 warning
pytest exit 0 ; refused and asked for: ['cryptography', 'fontTools']
 /home/user/vfs/.venv/lib/python3.13/site-packages/pytest_asyncio/plugin.py:247: PytestDeprecationWarning: The configuration option "asyncio_default_fixture_loop_scope" is unset.
The event loop scope for asynchronous fixtures will default to the fixture caching scope. Future versions of pytest-asyncio will default the loop scope for asynchronous fixtures to function scope. Set the default fixture loop scope explicitly in order to avoid unexpected behavior in the future. Valid fixture loop scopes are: "function", "class", "module", "package", "session"

  warnings.warn(PytestDeprecationWarning(_DEFAULT_FIXTURE_LOOP_SCOPE_UNSET))
 exit 0
```
