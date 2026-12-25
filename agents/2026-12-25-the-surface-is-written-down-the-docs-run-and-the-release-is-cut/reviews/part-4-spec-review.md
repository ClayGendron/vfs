# Spec review: every op sits in one group in one order, and a storage implements small families

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. Read: [part 4](../part-4-every-op-sits-in-one-group-and-a-storage-implements-small-families.md) whole, as an uncommitted draft over `0b0dbfda` (SHA-256 beginning `e7083134c13b`); [the plan](../plan.md) whole; the decisions and choices of [the groups spec](../../2026-11-25-every-routed-op-sits-in-one-group-and-every-face-lists-the-verbs-in-that-order/spec.md), [the families spec](../../2026-11-25-the-storage-protocols-are-regrouped-into-families-before-the-freeze/spec.md) and [the derived-verbs spec](../../2026-11-25-a-backend-that-lacks-a-derivable-verb-is-still-served-it/spec.md), by their headings and first lines; story K9 of [the roadmap](../../../context/standards/roadmap.md); the four saved probe outputs; and the tree. Six questions came with it, with no answer and no expected verdict. Probes run, all on SQLite or in-memory doubles. The regrouping script was run again on a fresh copy and printed the saved output. On that copy a storage of three methods was asked for `tree` over a parent, at a depth of 1, by page, under `/trash`, by a named caller and through a session, and for `exec` and `copy`. On the checkout a storage that withholds `tree` was given a mount beneath it, and one that withholds `restore` and `destroy` was rewound. Last, two families of the copy were given one method too many and the Tests section's assertions on `storage_ops` were written out against them. `ty`, Postgres and the docs build were not run. One command, `git fetch --dry-run`, was run against the rule that nothing is fetched; it moved no ref (`origin/dev` is still `0b0dbfda`). The time box was 45 minutes; every step was reached inside it.

Labels: EXECUTED means a command was run for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Yes, all of them, and each belongs where it is put.** Between `read` and `remove_member` the class holds 28 verbs, `cli`, 16 private helpers, the two of `LINE_METHODS` and the four named public members, and the table with the sentence under it names every one (EXECUTED, a listing of the class body). `_closed_run` and `_programs_elsewhere` are called by `_exec_core` and `_bin_entry` alone. `_with_saved_output` is the one helper two verbs share: `cli`, `_session_cli` and `_exec_call` call it (READ, `src/vfs/base.py:3730`, `:3784`, `:4126`). It stays with `cli`, which is where it stands today. Pull request 140 adds no member to the class and removes none (EXECUTED), so the table holds after it.
2. **Not complete, and nothing in it is wrong at full depth.** The third row holds only where depth is left beneath the mount. Three cases are missing: a call under `/trash`, a storage that declares `tree` and lacks it beneath a parent, and a mount beneath the thin one (L1). A session and a named caller get the same answers as the system (EXECUTED). Over MCP the tools listed are `AGENT_OPS & fs.capabilities()`, the union over the mounts (READ, `src/vfs/mcp/serve.py:736`, `src/vfs/base.py:1695`), so `tree` leaves the list only when no mount has it, as `glob` does today.
3. **One path relies on it: the undo of a rewind that stops part way.** Removing a mount deletes an empty directory and asks for no restore (EXECUTED: it succeeds on a storage that withholds `restore`). A rewind that must restore a file is refused whole by the gate before any step (EXECUTED: "operation 'restore' is not declared", and nothing changed). But a rewind that only deletes and writes passes that gate, and if it stops part way its undo restores what its own steps deleted (READ, `src/vfs/rewind.py:1157-1190`). Without a trash family those files stay gone, and the report names them as left (INFERRED). See L2. The ends of a session's folder and of a tool need protocols that only a full root storage has.
4. **None was found.** No class in `tests/` or `src/` sets a verb to `None`. One sets `read = 5`, and its test still names `read` alone (`tests/base/test_mount_admin.py:437`). The `monkeypatch.setattr` calls on a storage replace a method with another. The `__getattr__` doubles are of file systems, sessions, connections and modules, and none is mounted (EXECUTED, searches; READ at the hits). A storage outside the tree whose `tree` is no function was refused at `add_mount` and will now raise at the call, as one whose `glob` is no function does today.
5. **Yes.** The copy's diff of `base.py` is about 960 lines out and 960 in, and 160 to 200 each way for the other three faces (EXECUTED). They are whole-method moves in a commit of their own, with a mechanical check. Since pull request 140 adds no member, the script needs no change for it.
6. **The literal set, yes. The family test, no.** `REGISTERED_GROUPS` holds the 28 names and their order, which is more than the old set held. The old family test also showed that the ten methods are enough to claim the family. Nothing in the new list shows that for `SupportsEdges` or `SupportsTrash` (M2).

## Decisions, one line each

- 1, three names in `vfs.ops`: holds, on the plan's seam.
- 2, `chmod` in `filesystem`: holds; the plan rules it.
- 3, three tables rewritten: holds; `tests/test_steps.py:94` keeps `STEPS` in `Op`'s order.
- 4, lookups keep their order: holds, with its reason.
- 5, one banner a group: holds.
- 6, helpers and four public members: holds; question 1.
- 7, no body changes: holds (EXECUTED, the script's comparison on a fresh copy).
- 8, fifteen families, no alias: holds, on the plan.
- 9, the minimum: holds; its table is short of three cases (L1).
- 10, the message of `require_storage`: holds; the three tests match "read family" still.
- 11, `_FAMILY_OPS`: holds.
- 12, the layout of `protocol.py`: holds; the fourteen protocols that are no family are counted right. L2 asks for one sentence in one of them.
- 13, the docstrings: the paragraph added to the module's docstring is false in two cases (M1); the example's last line is not given (L3).
- 14, the two axes in `vfs.ops`: holds.
- 15, no verb is derived: holds as a ruling on `tree`, `glob`, `grep` and `edit`; its words on `copy` need M1's distinction.
- 16, what is not carried over: holds.

## Acceptance criteria, countable as written

- `tests/test_ops.py`: countable, each a tuple, a set or a count. The module fails to import before the code.
- `tests/storage/test_protocol.py`: countable. A family that asks for one method too many passes every one (M2).
- `tests/base/test_dispatch.py`: countable; 25 cases is right, 28 ops less three. The mount of a three-method storage is a `TypeError` today, so each new test fails first.
- The changed doubles and contracts: named by file, and the search test catches a file that is missed.
- None reads a clock.

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) for specs under `agents/` asks for none, so this is a note.
- The scope: one pull request, three commits, squashed. The first is green alone, since it moves methods and no test pins their order.
- Dependencies: pull request 140, open and named, with the build held until it closes. Its changes to `protocol.py` are two docstrings (EXECUTED).

## Scale and the production posture

No statement, loop over input, lock or stored column is added. The multiplier is the verb call, 150,000 a day, with one family check of a fixed size. A 10,000-file batch makes one check a storage call, as today. Both engines are served by one class that has every family, so neither changes.

## Constitution and AGENTS.md checks

The part works on the Mount and on what a storage declares, and adds no sixth primitive. No numpy, no designed cap, no assertion that validates, no clock in a test, no document named in a docstring. The minimum moves to the side that can still grow by an additive protocol.

## Premortem

1. The docs page says a storage is never called for a verb it does not declare, and a storage author finds its `read` called by `exec` and `copy`: M1.
2. A family is written with one method too many, `storage_ops` leaves out verbs a small storage has, and no test is red: M2.
3. The moves conflict with an open request: answered by the order the plan sets.

## Findings, most severe first

1. **M1. A verb the storage does not declare is served in two cases, and three texts say it never is** ([decision 13](../part-4-every-op-sits-in-one-group-and-a-storage-implements-small-families.md#13-the-docstrings-say-what-each-family-holds), "The outcome wanted", "What the docs must say"). On the regrouped copy, `exec` of a script stored on the three-method storage ran it and exited 0, with one `read` of the storage. `copy` of a file from that storage to the root succeeded with two reads, and a file copied into a mount that has `write` and no `copy` also succeeded (EXECUTED). The code means both: `capabilities()` adds `exec` wherever a mount serves `read` (READ, `src/vfs/base.py:1695-1717`), and a file crosses a mount as a read and a write (READ, `src/vfs/pairs.py:1-12`). So these are false: "Every other verb is refused with `vfs.unsupported`, and the storage is not called"; "the kernel composes no verb out of the others"; and the page's "A verb it does not declare is refused with `vfs.unsupported`, and the backend is not called". Consequence if built: a docstring and a published page state what the code does not do. Closes with these four texts.
   - The first outcome's last two sentences: "A script stored on it runs by `exec`, and a file copies from it to another mount, because both are made of its `read`. Every other verb at its paths is refused with `vfs.unsupported`, and the storage is not called."
   - The paragraph of the module's docstring: "A storage is asked only for the families it declares. Two verbs reach it through the families it has: ``exec`` of a stored script is a ``read`` of the script, which the :term:`kernel` then runs, and a ``copy`` of a file from one mount to another is a ``read`` of the first and a ``write`` of the second. Any other verb of a family it lacks, called at its paths, is refused with ``unsupported`` and the storage is not called."
   - The page's last sentence: "A verb it does not declare is refused at its paths with `vfs.unsupported`, and the backend is not called, but for two: `exec` of a stored script reads the script, and a copy of a file to or from another mount is a read of one and a write of the other."
   - The docstring of `SupportsCopy` gains: "It copies within one mount. A file that crosses to another mount is read from the first and written to the second, and needs neither storage to have this family." Decision 15 gains, after its first sentence: "The copy of a file across two mounts and the `exec` of a stored script, which the kernel makes from `read` and `write` today, stay as they are."
2. **M2. No test shows that a family's own methods are enough to claim it** ([Tests](../part-4-every-op-sits-in-one-group-and-a-storage-implements-small-families.md#tests), `tests/storage/test_protocol.py`). On the copy, `SupportsTrash` was made to ask for `delete` as well and `SupportsEdges` for `write`. A storage with the three reads, `restore` and `destroy` then derived three ops, and so did one with `mkedge` and `rmedge`. Every assertion that the section makes through `storage_ops` still passed: `Everything` has every method, the partial doubles stay partial, and the tables compare `_FAMILY_OPS` and not the protocols (EXECUTED). The test this part replaces did show it for its ten methods. Consequence if built: the promise that a storage has all of a family or none of it, with nothing else asked, rests on no test. Closes with one test in the list: "`test_each_family_is_claimed_by_its_own_verbs_and_by_no_fewer[<family>]`, new, one case for each row of `_FAMILY_OPS`: a double built with `type` that has the methods of that row and nothing else derives exactly the row's ops; the same double less any one method derives none." It covers `test_a_family_of_one_verb_is_claimed_by_that_verb` and the added doubles of `test_families_are_all_or_nothing`, which may then go.
3. **L1. The table of a mount without `tree` lacks three cases and one condition** ([decision 9](../part-4-every-op-sits-in-one-group-and-a-storage-implements-small-families.md#9-storagebackend-is-supportsfileread-with-name-description-and-capabilities)). At `max_depth=1` a `tree` of `/` gives the row of `/docs` and no record. A `tree` of `/trash` gives `/trash/docs` and the record at `/docs`, with no storage call. A storage that declares `tree` and lacks it gives a `warning` beneath a parent, not `info` (all EXECUTED). Fix text: the third row's case reads "`tree` over a parent reaches such a mount with depth left beneath it", and after the table: "Where `max_depth` ends at the mount, its row is given and no record. Under `/trash` the answer has the mount's trash directory and the same record at the mount's path, and the storage is not called. A storage that declares `tree` and lacks it is a `warning` beneath a parent, as any mount that fails there is. A mount beneath the thin one is still listed by a `tree` of a parent of both, and a `tree` of the thin mount's own path is refused whole."
4. **L2. A storage that records session changes and has no trash cannot undo a rewind that stopped** ([decision 13](../part-4-every-op-sits-in-one-group-and-a-storage-implements-small-families.md#13-the-docstrings-say-what-each-family-holds), question 3). The old write family brought `restore` with `write`, and the split lets the two part. No storage vfs ships is touched. Fix text: decision 12's sentence becomes "None of the fourteen changes its name or its methods, and one docstring gains a sentence: `SupportsSessionChanges` ends its first paragraph with 'Such a storage has the trash family too: a rewind that stops part way restores what its own steps deleted.'"
5. **L3. The end of the docstring's example is not given** ([decision 13](../part-4-every-op-sits-in-one-group-and-a-storage-implements-small-families.md#13-the-docstrings-say-what-each-family-holds)). The block at the top of the page ends in two calls with comments on today's error, which a docstring cannot carry. Fix text: "The example becomes the class of the block at the top of this page, with the comment 'the file read family = the verb minimum' beside its name. Its last line stays `fs = AsyncVirtualFileSystem(storage=SnapshotStorage())`, and the two calls of that block are left out."

## Checked and found clean

- **Buildable from this page, the plan and the tree.** The one guess found is L3.
- **The facts of the tree.** The ten families and fourteen other protocols, the five files of `src/vfs` and nine test files that name the old two, the lines cited in `protocol.py`, `dispatch.py`, `listing.py`, `mounts.py`, `steps.py` and `params.py`, the five lookups with an order of their own, and the six public members among the verbs of `base.py` are as stated (READ and EXECUTED).
- **The plan's table** is copied without a change of name, op or order, and the three new names stay out of `vfs.__all__`.
- **The refusals** at the mount's path hold for a path deeper in the mount too, and no storage call is made (EXECUTED).
- **`read(version=)` on the thin storage** is refused before the storage is called, so the three-method signatures of the example are enough (EXECUTED).
- A note: `validate_deny_ops` says "may not mask read-family ops" of `glob` and `grep` today, and will say it of `tree`. The words are loose already, and this part need not change them.
- A note: a first try of `exec` on the thin mount passed the line's deadline on the loaded machine. Later runs exited 0, and nothing is concluded from the slow ones.

## Disposition

2026-12-25, after round 1.

- **M1**: taken in the first outcome, decisions 13 and 15, What the code does today, Tests and What the docs must say: `exec` of a stored script and a copy of a file across mounts are named as the two verbs made of `read` and `write`. The departures from the fix texts are these. "At its paths" reads "within its mount", because a move or a directory copy to another mount is `vfs.cross_mount` and not `vfs.unsupported`, and the directory copy reads its source first. The outcome says the script's row carries the executable bit, without which `exec` exits 126. The last clause for `SupportsCopy` reads "and neither storage needs this family". Two tests are added. All of it was EXECUTED in [a new probe](../probes/part-4/which_verbs_reach_a_storage_that_lacks_them_output.md).
- **M2**: taken in Tests as written: `test_each_family_is_claimed_by_its_own_verbs_and_by_no_fewer` has fifteen cases and replaces the test of one-verb families and the two added doubles. [A new probe](../probes/part-4/which_test_shows_that_a_family_asks_for_its_own_verbs_alone_output.md) shows it red on each widened family where the other assertions stay green.
- **L1**: taken in decision 9 and Tests: the third row carries its condition and the other cases follow the table as a list. One addition: a mount beneath the thin one needs a storage with `mkdir`, since `add_mount` makes the mount point's directory, so the case never arises on a storage of three methods (EXECUTED).
- **L2**: taken in decision 12 as written, with the reason beside it. That such a rewind was read and not run is under Not checked.
- **L3**: taken in decision 13 as written.

## Round 2

Dated 2026-12-25, the last round. The amended text (SHA-256 beginning `01deb4db7ca4`) was read whole from the working tree against round 1, its Disposition and the saved outputs of the two new probes. The regrouping script was run on a fresh copy and printed its saved output. On that copy the two new probes were run again, the first of them twice. Four small checks were added: a listing of the class body before and after the move, and on the branch of pull request 140; a search for verbs assigned in a class body; a thin storage mounted above a mount that stands already; and `accept_body` by the system and by a named caller. `ty`, Postgres, the docs build and a rewind that stops part way were not run. The labels are those of the first paragraph.

- **M1: closed.** The outcome, decisions 13 and 15, the page and the tests name `exec` of a stored script and the copy of a file across mounts as the two verbs made of `read` and `write`. One refusal of another kind is left out of the new sentences (L4).
- **M2: closed.** The new test has a case for each of the fifteen families. The probe, run again, shows it red on each of the three widened families while the other assertions pass (EXECUTED).
- **L1: closed.** The condition and the four cases are in decision 9, and the saved output shows each of them.
- **L2: closed**, in decision 12, with its reason. **L3: closed**, in decision 13.

**The departures, judged.**

- **"Within its mount" for "at its paths": sound.** A move or a directory copy to another mount is `vfs.cross_mount`, and the text says so.
- **The executable bit in the outcome: sound.** Without it the line exits 126 after one `read` (EXECUTED).
- **"Neither storage needs this family": sound**, and plainer than the text it replaces.
- **Nothing is mounted beneath a storage of three methods: true in the other order too.** A thin storage is refused at `/a` when a mount already stands at `/a/b`, because the directory of the mount point is not empty (EXECUTED).

**The questions, where this round adds to round 1.**

- Question 1: the class body was listed again. Every private helper between two verbs is in the table of decision 6 or in the sentence under it, and after the move the public members past the first verb are the verbs, `cli` and the two of `LINE_METHODS` (EXECUTED).
- Question 4: round 1 said that no class sets a verb to `None`. Two do: `NoModeStorage` and `NoModeEcho` in `tests/base/test_chmod.py` set `chmod = None`. The answer stands, since `SupportsModes` does not change: on the regrouped copy `NoModeStorage` derives every op but `chmod` (EXECUTED).
- Question 5: pull request 140 adds no method to the class, removes none and keeps their order (EXECUTED), so one pull request of three commits stays readable.
- Question 6: yes, now that M2 is closed.

**L4 (new, Low). One verb is refused with another kind, and three new sentences say `unsupported` of every verb** ([decision 13](../part-4-every-op-sits-in-one-group-and-a-storage-implements-small-families.md#13-the-docstrings-say-what-each-family-holds), "The outcome wanted", "What the docs must say"). `accept_body` by a named caller is `vfs.permission_denied`, because it is refused to every caller but the system before the mount is looked at (READ, `src/vfs/base.py:2855`; EXECUTED, and in the saved output). No storage is called, so the promise that matters holds. Fix texts:

- The last sentence of the paragraph added to the module's docstring: "Any other verb of a family it lacks, called within its mount, is refused and the storage is not called. The refusal is ``unsupported``, but for ``accept_body``, which is ``permission_denied`` to every caller but the system on any storage."
- The first outcome's last sentence: "Every other verb called within its mount is refused with `vfs.unsupported`, and the storage is not called; `accept_body` alone is `vfs.permission_denied` first, to any caller but the system."
- The page's last sentence keeps its words and is followed by: "`accept_body` is refused with `vfs.permission_denied` to every caller but the system, whatever the backend declares."
- Decision 13, "All 24 verbs ... no call reached the storage (EXECUTED)" gains: "Each was `vfs.unsupported`, but for `accept_body` by the named caller, which was `vfs.permission_denied`."

**L5 (new, Low). The saved output shows the `exec` failing where the text says it succeeded** ("What the code does today", and [the output](../probes/part-4/which_verbs_reach_a_storage_that_lacks_them_output.md)). The text says "read once by an `exec` and twice by a copy out, and both succeeded (EXECUTED)". The saved line reads `exit=124`, "the line's deadline passed". The claim is true: the same probe, run twice for this round, gave `exit=0 stdout='hello\n'` with one `read` both times, and no other line of its output differed (EXECUTED). The saved run was taken on a loaded machine. Fix text, for that line of the output file, from a run made again: "- exec /docs/hello.sh by a named caller: exit=0 stdout='hello\n' success=True rows=[] errors=[]; calls of the thin storage {'read': 1}".

Disposition of round 2, on 2026-12-25: **L4** taken in the first outcome, decision 13 and What the docs must say, with the four fix texts as written; decision 13 also cites the line that makes the refusal and `tests/base/test_authority.py:384`, which holds it today. **L5** taken in the saved output: the probe was run twice more on a fresh regrouped copy, the `exec` gave `exit=0 stdout='hello\n'` with one `read` both times, no other line differed, and the output of the first run is saved whole in place of the old one. Nothing is left outstanding; no third round is held.

## Verdict

Not yet: M1 and M2. On the draft whose SHA-256 begins `e7083134c13b`, 2026-12-25.

2026-12-25, round 2, re-read on the amended draft whose SHA-256 begins `01deb4db7ca4`: Fit to build. M1, M2 and L1 to L3 are closed. L4 and L5 are write-ins, and their fix texts close them as they stand.
