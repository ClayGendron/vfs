# The vector page tests pass under coverage of one module

Written on 2026-12-19, found while checking the third and fourth fix passes of the path-ordered search. Nothing here is built.

## What was found

`tests/storage/database/test_embed.py::TestEmbedDialectPaths::test_a_page_of_vectors_binds_one_vector_to_a_row`, in its `postgres-pgvector` and `sqlite-pgvector` cases, fails whenever coverage is given one module by its dotted name, and passes under the project's own `--cov`, which reads `source = ["src/vfs"]` from `pyproject.toml`.

`uv run pytest tests/storage/database/test_embed.py -n 0 -k binds_one_vector --cov=vfs.storage.backends.database.lexical --cov-report=` gives 2 failed and 2 passed, on `fced7269` and on `397c65ee` alike; the same command with `--cov` gives 4 passed. A run of the whole of `tests/storage/database` with two workers under the dotted form fails the same two cases (2 failed, 2,561 passed), so the failure is not an order dependence between tests.

The failure is an import: numpy raises `ImportError: cannot load module more than once per process` while `pgvector` imports it, `src/vfs/models/vector.py` records the import as absent, and `pgvector_sqlalchemy_type` then refuses with "Native Postgres vectors require the 'pgvector' package". The installed package is present; the process loaded numpy's extension twice.

## Why it matters

The project's gate and CI use the configured `--cov` and are green, so no gate is wrong today. The cost falls on the narrower command a contributor or an agent runs to check the coverage of one touched module, which AGENTS.md's checks invite: it reports two failures that do not exist, and two fix passes on 2026-12-19 each reported them as unexplained.

## The choices left

- Find why coverage's dotted source makes numpy load twice (a module imported before the interpreter's own import of numpy completes, or coverage's sysmon core re-entering an import), and decide whether the fix belongs in the test setup, in `vector.py`'s import of `pgvector`, or in a documented form of the one-module coverage command, `--cov=src/vfs/storage/backends/database/lexical.py` or `--cov-config` with a path source, if that form avoids it.
- Whether `vector.py` should keep a failed `pgvector` import's own error, so the refusal names the real cause (numpy loaded twice) rather than a missing package.

## Outcome

The command above, in its dotted form, gives 4 passed on both cases' engines, or the documented one-module coverage command does and the dotted form is named as unsupported; a refusal from `pgvector_sqlalchemy_type` names the import's own error when the package is installed but failed to load.
