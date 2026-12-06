# A keyed batch across two database mounts replays only the mount that committed

A draft, written on 2026-12-06. It is not reviewed, and nothing is built. Checked against `dev` at `57c61c88` for roadmap story K5, gate b. It holds the end-to-end tests and the pages that [the request-key spec](../2026-11-25-request-key-is-an-argument-of-every-keyed-verb-at-the-router/spec.md) cut out of its own landing, because they need a storage that keeps answers. It is built after that spec and after [177-3, the stored answer](../2026-11-25-a-keyed-call-stores-its-answer-with-its-change-and-a-resend-gets-it-back/spec.md).

## The outcome wanted

A caller that sends one keyed `write` over two database mounts, loses the answer, and sends it again, sees each mount answer for itself: the mount that committed returns its first answer with one `vfs.replayed` record, and the mount that rolled back runs its part once. A second caller that guesses the key learns nothing of the first. The README shows a named caller sending an append twice and reading one tail.

## Builds on

- The request-key spec, decisions 7 to 9: the router sends each mount its own slice under the same key, refuses a mount without the `replay` trait before dispatch, and merges the answers by the existing rules.
- 177-3, decisions 1, 2, 3 and 9: each storage keeps its own slice's answer in its own commit, the SQLite and Postgres storages declare `replay: keyed`, a key is private to the authority that sent it, and a hit carries one `vfs.replayed` record.

## Decisions

1. **The router's promise over two mounts is pinned on real storages, on both engines.** The test below uses two separate backing stores, so the two slices commit apart. Reason: the request-key spec pins the router with doubles; only a storage that keeps answers shows that a partial batch replays per mount.
2. **The README gains "Sending a call twice" after "The verb surface" (`README.md:64`).** An executable example: a named caller appends to a file with `request_key=`, sends the same call again, reads one appended tail, and finds one `vfs.replayed` record on the second answer. Reason: the README's examples are run by the docs fences in `scripts/ci.sh`, so the example is a test.
3. **The glossary gains "Request key"**, in the six parts `documentation/reference/glossary.md` sets, with its entry in `glossary.json`, and the router's "Sending a call twice" paragraph marks the term. Reason: the term is then used across the router, the sessions and the storage pages.

## Tests

- `tests/base/test_dispatch.py::test_a_keyed_batch_replays_only_its_committed_mounts[sqlite]` and `[postgres]`. Two mounts over separate stores. A two-mount `write` under a named caller, with one injected rollback on the second mount; the same call sent again, unchanged; then sent a third time. Counts: one committed change per mount in all; the second send's first-mount answer equal to the first send's, with one `vfs.replayed` record sourced at that mount; the third send carries two such records and issues zero mutation statements on either store. A keyed `grant` at a child mount sent twice returns the same rebased `grants` extra, its original timestamp included.
- `tests/base/test_authority.py::test_a_key_discloses_no_other_callers_receipt`. A second named caller sends the same call with the same key on a subtree it may not write: it gets its own ordinary refusal and no row, grant extra or replay record of the first caller.

## Scope

In: the two tests, `README.md`, `documentation/reference/glossary.md` and `glossary.json`, and the `AsyncVirtualFileSystem` docstring's term mark. Out: everything the request-key spec and 177-3 build.

## Not checked

Nothing was run: neither the router argument nor the stored answer exists on this tree.

## One line

Two database mounts under one key each replay their own committed slice and run their missing one once, and the README shows a keyed append sent twice landing once.
