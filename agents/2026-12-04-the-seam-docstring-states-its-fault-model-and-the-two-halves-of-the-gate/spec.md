# The storage seam's docstring states the fault model and the two halves of the gate once, after its atomic-unit section

A draft, written on 2026-12-04 and checked against `d30e320f`, the head of the durability branch `a-mounts-durability-is-read-from-the-live-connection`, which is `dev` at `bd9bc4d1` with unit 179-4 landed on it. It is not reviewed, and nothing is built. It is the remainder of [the atomic-unit spec](../2026-11-25-the-seam-states-its-atomic-unit-and-its-two-atomicity-models/spec.md), whose review of 2026-12-04 ([the review](../2026-11-25-the-seam-states-its-atomic-unit-and-its-two-atomicity-models/reviews/2026-12-04-spec-review.md), finding M3) cut the fault-model and gate sections out of that landing because they share no code or test with the trait and the table, and four sibling units write into them. It serves the same story, criterion 4 of story K7, gate f, of [the roadmap](../../context/standards/roadmap.md). It lands after the atomic-unit spec, whose atomic-unit section it follows in the module docstring.

## The outcome wanted

A backend author reading the module docstring of `vfs.storage.protocol` learns, after its atomic-unit section, which failures the engine owns and how each is classified, and which half of the gate the kernel judges and which the storage judges. No verb's behaviour, statement, argument, result field or error kind changes. It is seen in two places: the docstring's two sections, held by a test that they occur once and in order, and a test that every literal of the fault model is a name the tree declares.

## Builds on

- [The atomic-unit spec](../2026-11-25-the-seam-states-its-atomic-unit-and-its-two-atomicity-models/spec.md), on the open branch `the-seam-states-its-atomic-unit-and-its-two-atomicity-models`: its decision 9 writes the section "The atomic unit" and its test `test_the_seam_docstring_states_the_atomic_unit_once`. This spec waits for it.
- Its decisions 10, 17, 18 and 19, whose text stands in that spec's history at `d30e320f` and is carried here as decisions 2 to 5: the sibling units 179-5, 177-2, 175-1 and 179-10 each write a sentence or a phrase into these sections, and whichever of a pair lands second writes it in.
- The classification on this base: `with_retry` and `classify_failure` live in `src/vfs/storage/backends/database/core.py` (the engine-core move has landed); `_gate_entry` and `_gate_params` in `src/vfs/base.py`; the storage half in `src/vfs/storage/backends/database/rights.py` and `authorized.py`. Each line of the text below is checked against them at the build.

## The problem

The atomic-unit spec states what commits together and nothing else. Which engine failures are retryable, which are refused for good, and which half of the gate each side judges are still written only in the code that does them, so a backend author implementing the seam must read `core.py`, `base.py` and `authorized.py` to learn the contract. The OSTEP memo names them among the promises vfs keeps and has never written down (READ, [the memo](../../context/research/2026-10-24-what-ostep-teaches-vfs-eight-studies-and-what-changes-in-the-kernel-plan.md), line 53).

## Decisions

1. **The module docstring of `protocol.py` gains two sections after "The atomic unit": "The fault model" and "The gate", in that order, each opened by its name in bold.** The text, as the atomic-unit spec wrote it against `27f3d24d`, to be checked sentence by sentence against the landing commit and corrected where the tree has moved:

    ```text
    **The fault model.** The engine owns media faults and the atomic
    commit. The ``durability`` trait says what a commit means on this
    mount. Engines fail in part, not cleanly, by a timeout, a deadlock, a
    lost serialization race or a dropped connection. Each failure is
    classified and returned on the result, and none is raised. A retryable
    outcome discards the session and runs the whole method again from its
    first read. A method that keeps losing returns a retryable
    ``conflict``. A dropped connection is ``backend_unavailable`` and
    retryable. A value over the engine's own limit for one value is
    ``unsupported``. A statement the engine rejects as malformed is
    ``internal`` and is never retried. Any other engine failure is
    ``unavailable`` and retryable. The tables are private to vfs, so a row
    changed outside these methods, by a job or a migration that holds SQL
    credentials, is outside the contract. Identities are never reused. An
    entry id is minted once, and an index epoch that a failed build left
    behind is skipped.

    **The gate.** The gate has two halves. The kernel's half judges the
    arguments, the mount's declared capabilities, the reserved paths and
    the mount's permission maps, before it calls a method here. This
    seam's half judges the caller's rights inside the method's own
    transaction, against the rows the method reads or writes. A mutation
    proves those rights once more before it commits. A front that
    bypassed either half would bypass the gate. In process the gate is a
    convention, because trusted code may hold this object and the system
    authority. A front that serves callers outside the process keeps both
    halves in front of them. It turns what a caller presents into an
    ``Authority``, enters through the kernel, and offers no other door.
    ```

    **The gate.** The gate has two halves. The kernel's half judges the
    arguments, the mount's declared capabilities, the reserved paths and
    the mount's permission maps, before it calls a method here. This
    seam's half judges the caller's rights inside the method's own
    transaction, against the rows the method reads or writes. A mutation
    proves those rights once more before it commits. A front that
    bypassed either half would bypass the gate. In process the gate is a
    convention, because trusted code may hold this object and the system
    authority. A front that serves callers outside the process keeps both
    halves in front of them. It turns what a caller presents into an
    ``Authority``, enters through the kernel, and offers no other door.
    ```

    Reason: the memo's ask, and the rule that a docstring states what the code does at its own commit.
2. **The sibling sentences of the fault model are written by whichever of two units lands second, at the places the atomic-unit spec's decision 10 named.** Unit 179-5's sentence on the engine's code follows "Any other engine failure is ``unavailable`` and retryable."; unit 177-2's three sentences replace "A dropped connection is ``backend_unavailable`` and retryable."; unit 175-1's three sentences follow the sentence that ends "is outside the contract.". Reason: no sentence holds another's anchor, so the landings compose in any order.
3. **Where unit 179-5 has landed, the sentence is "A failure classified from an engine's error carries the engine's own code in ``data["vfs.engine_error"]`` where the driver reports one."** Reason: the docstring is this unit's, and that unit carries the sentence word for word.
4. **A kind is named by its `ErrorKind` member, and `test_the_fault_model_names_only_what_the_tree_declares` holds every double-backquoted literal between `**The fault model.**` and `**The gate.**` to a member name of `ErrorKind`, a key of `TRAIT_KEYS`, or a string that begins `data[`.** Reason: three units write into one paragraph, and two spellings of one kind would read as two kinds.
5. **Where unit 179-10 has landed, the gate section says "the operations the mount serves" where it says "the mount's declared capabilities".** Reason: the kernel's half then judges derived verbs too.

## Tests

- `tests/storage/test_protocol.py::test_the_seam_docstring_states_the_three_contracts_once`: `**The atomic unit.**`, `**The fault model.**` and `**The gate.**` each occur exactly once in the module's `__doc__`, in that order.
- `tests/storage/test_protocol.py::test_the_fault_model_names_only_what_the_tree_declares`: decision 4. Mutant: write ``unavailable.backend`` for ``backend_unavailable``, and the test fails.

## Scope

In: the module docstring of `src/vfs/storage/protocol.py`; two tests in `tests/storage/test_protocol.py`.

Out: the sibling units' own behaviour (179-5, 177-2, 175-1, 179-10); any page under `documentation/`; `src/vfs/base.py`.

## Not checked

- No sentence of decision 1's text was checked against `d30e320f`; the classification moved to `core.py` after the text was written, and the build checks each sentence.
- Whether the docs export draws the module docstring's `:term:` roles was not run.

## One line

The storage seam's docstring gains its fault-model and gate sections after the atomic-unit section, with a test that names every kind by its member, and no verb changes.
