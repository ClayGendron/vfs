# What `uv publish --dry-run` does with trusted publishing

Run on 2026-12-25 with uv 0.11.32, on one made wheel of 555 bytes, against a host that does not exist. The proxy of the machine refused the connections; nothing was sent to any package index.

```
$ uv publish --dry-run --trusted-publishing always --publish-url https://upload.invalid/legacy/ dist/*.whl
Checking 1 file against https://upload.invalid/legacy/
error: Failed to obtain token for trusted publishing
  Caused by: Failed to fetch: `https://upload.invalid/_/oidc/audience`
exit 2

$ uv publish --dry-run --trusted-publishing never --publish-url https://upload.invalid/legacy/ dist/*.whl
Checking 1 file against https://upload.invalid/legacy/
Checking vfs_py-0.0.22-py3-none-any.whl (555.0B)
Uploading vfs_py-0.0.22-py3-none-any.whl (555.0B)
```

- With `--trusted-publishing always`, a dry run asks the index for a token first, and ends in failure where it gets none. So a dry run proves the setting.
- With `never`, the dry run prints "Uploading" and made no connection: the host does not exist, and no failure was reported.
- `uv export --frozen --no-emit-project --no-hashes --extra postgres --extra documents --extra mcp --group dev` wrote 136 pinned packages and no line for vfs itself, and left `uv.lock` unchanged. Every one of the 136 has a wheel in the lock, on at least one platform.
