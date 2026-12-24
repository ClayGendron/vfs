# Code review of "The extension builds on Windows"

2026-12-22, round 1. A fresh review of four commits, `8dca26db..7e6d8bbf`, against [the spec](spec.md), whose own text has had no spec review. The tree was clean at `7e6d8bbf` before and after. The method is one reviewer, lenses in order: five lenses, each finding tried against its own refutation, then the Security lens. The box was 60 minutes and every lens was finished inside it. EXECUTED means it was run, by the source named beside it; READ means the cited file or log was read; INFERRED means reasoning. No Windows and no macOS machine was at hand, so every fact of either is from a log of GitHub's runners.

EXECUTED on Linux x86_64, in a clone of the tip outside the repository: `cargo test --locked -p vfs-core`, 172 passed (170 and 2); `cargo metadata --locked`, exit 0; `uv build --sdist`, and `uv build --wheel` from the unpacked archive, both exit 0; and the probes under [Adversarial](#adversarial). EXECUTED in CI at `7e6d8bbf`, run 51104035371 of the Tests workflow: all eight jobs passed. A second run of the same commit, 51125050599, for pull request 147, had passed `shell`, `engines (windows-latest)` and `engines (macos-latest)` when this was written, with its five `test` jobs still running. `scripts/ci.sh`, the whole suite, `scripts/docs.sh check` and the engine legs were not run here. No database engine was up, since the diff touches no storage.

## Scope

- `929fc060` Build the extension on Windows: take tree-sitter-scss at its author's fix
- `4667fb89` Temporary: run the release workflow's builds on this pull request
- `88494065` Let the release workflow check out on Windows, with each file's stored bytes
- `7e6d8bbf` Take the temporary trigger out, and record what the build found on Windows
- Five files: `.github/workflows/publish.yml` (one step), `.github/workflows/test.yml` (one word of the matrix, and its comment gone), `Cargo.lock` (one source), `crates/vfs-core/Cargo.toml` (one dependency and its comment), and `spec.md`. No drift.
- The set lands on `claude/bold-franklin-fj76za`, which is not `dev`, through pull request 147, squashed.

## Acceptance criteria against evidence

- "`engines (windows-latest)` builds the extension and passes its two test steps": met. EXECUTED in CI. Red at `fcec3d10` with `D8021 : invalid numeric argument '/Wno-unused-parameter'` (job 157393792186). Green at `929fc060` (job 157787701240): the extension built from 15:40:41 to 15:54:23, then 3 passed and 1 skipped, then 92 passed. Green again at `7e6d8bbf` (job 157806530537) with the same counts. The skip is `test_a_worker_forked_after_the_file_system_is_made_runs_a_program`, marked for a platform without `os.fork` (READ, [the test](../../tests/programs/test_two_engines.py), line 114).
- "`wheel windows-x64` of the release workflow makes a wheel": met. EXECUTED in CI. Red at `4667fb89` with "Filename too long" at the checkout (job 157788663169). Green at `88494065` (job 157790175529), which built `vfs_py-0.0.22-cp311-abi3-win_amd64.whl`, uploaded at 15,286,171 bytes. The workflow at the tip differs from the one that ran by the two lines of the temporary trigger and nothing else (EXECUTED, `git diff 88494065..7e6d8bbf`).
- "`sdist` of the same run makes a source archive, and a wheel built from that archive builds on Linux": met. EXECUTED in CI for the archive (job 157790174255), and here for both: the archive names the grammar by `git` and `rev`, its lock holds the full commit, and the wheel built from it in 4 min 35 s.
- "`cargo test -p vfs-core` passes unchanged, 172 tests, one of which loads every grammar": met. EXECUTED here, `chunk::tests::every_registered_grammar_loads` among them.
- Decision 1, no byte of the grammar changes: met. EXECUTED: `src/parser.c`, `src/scanner.c`, `src/node-types.json`, `src/grammar.json`, the three headers, `grammar.js`, the queries and `bindings/rust/lib.rs` of the pinned commit are byte for byte those of the released crate. The build script differs, and the manifest and readme do.
- Decisions 2 to 4: met. READ in the diff.
- Decision 5, the release workflow is read before the pull request is ready: met. EXECUTED in CI, run 51099388293: five wheels and the archive made, `publish` skipped.
- Decision 6: applied to the long path, which is a path of a build.
- Decision 7: met for the long path, by a run seen red and then green. For line endings it is met by a probe and by no test (L5).

## Findings, most severe first

No High and no Medium.

- **L1 (Contract: gap; minor). The clone that the contributor's guide gives still fails on Windows, before any build.** [CONTRIBUTING.md:17](../../CONTRIBUTING.md) says `git clone https://github.com/ClayGendron/vfs.git`, and [spec.md](spec.md), "The problem", says that a person on Windows cannot install vfs from source.
  - The failure: with git's defaults, the checkout of this tree stops at "Filename too long". EXECUTED in CI, job 157788663169, which is a plain checkout on `windows-latest`. The longest path is 253 characters. Both jobs that pass set `core.longpaths` first, so neither shows it. An install from the source archive is not affected: its longest path is 66 characters and it holds nothing of `agents/` or `context/` (EXECUTED).
  - It is Low because the long paths are older than this set, and the wanted outcome, that `uv sync` builds, holds once the tree is checked out.
  - **What closes it**, a sentence after the clone in `CONTRIBUTING.md`: "On Windows, clone with `git clone -c core.longpaths=true -c core.autocrlf=false https://github.com/ClayGendron/vfs.git`: some paths are longer than Windows allows by default." And a line under "Not checked" of the spec: "A clone with git's defaults on Windows. It fails at the same path as the release workflow did."
- **L2 (Contract: growth; minor). An install from the source archive now needs GitHub, and the install guide does not say so.** [docs/how-to/install.md:29](../../docs/how-to/install.md) says the archive "needs a C compiler on the machine; `maturin` bootstraps the Rust toolchain itself". The set adds a need at [crates/vfs-core/Cargo.toml:82](../../crates/vfs-core/Cargo.toml).
  - The failure: with every registry crate at hand and the commit not, cargo ends at once with "failed to load source for dependency `tree-sitter-scss`". EXECUTED with `--offline` and a cargo home that held the registry alone. The spec states the price twice, as INFERRED; this run shows it.
  - It is Low because the price is declared in the first choice to confirm, the wheels need no build, and the message names the cause.
  - **What closes it**, a sentence at the end of that paragraph: "The build fetches its Rust crates from crates.io and one grammar from GitHub, so both must be reachable." The spec's bullet on a build without GitHub can then say EXECUTED for INFERRED.
- **L3 (Contract: decay; minor). The fix is not by the crate's author.** The comment at [crates/vfs-core/Cargo.toml:80](../../crates/vfs-core/Cargo.toml) says "The author's fix", and the spec says "The author fixed it" and "it is the author's own fix". EXECUTED, `git log` in a clone of the grammar's repository: commit `9ab738d2` was committed through GitHub and is not by the one author the crate's manifest names. It is on the default branch, so the project did accept it.
  - The failure: a reader who weighs the pin against `cortexkit-tree-sitter-scss`, whose price is given as "a party that is not the author", is told the wrong difference. The true one is that the project's own repository took the change. The choice stands on that.
  - **What closes it**, the comment's first line: "# The project's own fix to 1.0.0's build script, which Microsoft's compiler refuses; the grammar is the same bytes." The same word in the spec, in the bullet "The author fixed it", in decision 1 and in the last line, and in the subject of the squashed commit.
- **L4 (Contract: decay; minor). Two records say what is no longer so.**
  - [spec.md:3](spec.md) names the branch `claude/relaxed-volta-6rlm4w` and pull request 145. The set lands from `the-extension-builds-on-windows` by pull request 147 (READ, GitHub). **What closes it**: name those two, and say that the runs cited are those of the earlier branch, over the same commits.
  - [Part 2 of spec 6](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md), decision 23, says that the `engines` job runs on `macos-latest` and that the extension does not build on Windows. Its "Not checked" says that neither engine was run there. This set makes all three false. **What closes it**, at the end of decision 23: "Windows went back in on 2026-12-22, by [the extension builds on Windows](../2026-12-22-the-extension-builds-on-windows/spec.md)." And the same pointer on the bullet under "Not checked".
- **L5 (Tests: a contract with no pin; minor). Nothing goes red if the release workflow stops setting `core.autocrlf false`.** [publish.yml:33-38](../../.github/workflows/publish.yml). Its comment says that a wheel built there "holds the same bytes of each file as every other wheel", and the spec says that this was not read.
  - The claim is right as far as it can be tried here. EXECUTED: a clone with `core.autocrlf=true` ends the lines of 246 of the 247 files of `src/`, `README.md` and `LICENSE` with two bytes, and a clone with `false` does so to none. The wheel built here holds all 245 files of `src/` byte for byte. READ: the setting ran before the checkout in the job that made the Windows wheel. So the setting is needed and does what is said; the Windows wheel itself was not opened.
  - It is Low because the harm is the line endings of Python files, which Python reads alike.
  - **What closes it**: nothing is needed to land. A `.gitattributes` with the one line `* -text` would hold the stored bytes for every clone, on any machine, and make the setting unneeded in both workflows. Or the "Wheel size gate" step of `publish`, which opens each wheel already, can refuse a `.py` file that holds a carriage return.

## Lenses

### Contract

The register: the seven decisions, the "What the build found" section, the four commit messages, the two comments of the workflows, the comment beside the pin, `docs/how-to/install.md`, `CONTRIBUTING.md` and `context/standards/release.md`.

Checked and found clean: each CI run and job the spec names exists, at the commit named and with the result named, the older ones (50982534002 and 42326517501) among them. The compiler's message is quoted right. Both Linux wheels were built in a container, and cargo fetched the grammar there (READ, jobs 157790175004 and 157790175455). "No other grammar does this" holds: every C build script of the locked crates was read by a script, 60 in all, and the only flags passed without asking the compiler are `-utf-8`, under a test for Microsoft's compiler, and those of `tree-sitter-less`, on the right side of the same test. `cortexkit-tree-sitter-scss` 1.0.1 is as described, but that it also holds a `Cargo.lock`. The newest commit of the grammar holds the fix and a parser of version 15, where the pin's is 14. The registry holds the one release, 1.0.0.

A note and not a finding: `context/standards/release.md:46` forbids a release after a change to `publish.yml` until the workflow has been run by hand from `main`. This set is such a change. The run from the branch does not stand in for that one, and nothing in the set says that it does.

Not reached: the pull request's text was read, and only its claims that the spec shares were checked.

### Scale

Nothing in the diff has a variable that grows with a batch: no statement, no loop, no collection. The growth is in builds: one fetch of a 1.7 MB repository in each build with an empty cargo cache (EXECUTED), and a Windows job of 15 minutes on each run of the Tests workflow, under its 45-minute limit. No runtime cost: the grammar's C sources are the same bytes. Clean, with nothing left out.

### Tests

The set adds no test of its own; its tests are CI jobs. What each would catch:

- The pin put back to the registry's 1.0.0: `engines (windows-latest)` goes red. EXECUTED in CI at `fcec3d10`.
- `core.longpaths` taken out of the release workflow: `wheel windows-x64` goes red. EXECUTED in CI at `4667fb89`. The workflow runs at a release or by hand alone, so it is seen then and not on a pull request; the rule in `release.md` covers that.
- `core.autocrlf` taken out: nothing goes red (L5). INFERRED.
- A grammar that no longer loads: `every_registered_grammar_loads` goes red.
- The two test steps of the `engines` job cannot pass empty: the first is one file in a run of its own, and the second ran 92.

No test pins the chunks of a stylesheet. This set does not need one, since the sources are the same bytes. The next move of the pin does, and decision 3 asks for that comparison. `context/standards/mutant-ledger.md` was not replayed: the diff touches no file of `src/`.

### Ownership

Layer map: no module of `src/vfs` touched; ladder unchanged.

Size: no module of `src/vfs` touched; allowlist unchanged.

| Logic | Rightful owner | Today |
|---|---|---|
| Which source of the grammar is built | the crate's manifest, with the lock | `crates/vfs-core/Cargo.toml`, `Cargo.lock` |
| Which platforms run both engines | the Tests workflow | `.github/workflows/test.yml` |
| Long paths at a checkout | each job that checks out on Windows | both workflows, one copy each |
| The stored line endings | the repository, by `.gitattributes` | both workflows, one copy each (L5) |

The two copies of the git step are justified: the setting must be made before the checkout, and an action kept in the repository can be used only after one. Clean but for the note in L5.

### Adversarial

Charters run, each with a script or a command outside the repository:

- *A changed grammar behind the same version.* Every file of the pinned commit was compared with the released crate. Held.
- *A lock that does not match the manifest.* `cargo metadata --locked` and `cargo test --locked`. Held.
- *The source archive as an installer meets it.* Built, unpacked, and a wheel built from it. Held.
- *GitHub out of reach.* Failed as declared (L2). Once fetched, the same build needs no network.
- *The chunker on stylesheets, by the built extension.* A nested sheet of 2,381 bytes gave 7 spans; an empty body, one empty span; 500 rules never closed, 19 spans; 300 lines that are not a stylesheet, 3 spans. No crash and no hang.
- *Line endings at a checkout.* Two clones, one with each setting (L5).
- *The temporary trigger.* Gone at the tip, with no trace in the workflow. Held.

Refuted leads: the build script asks for the platform of the machine that builds and not of the target, which is wrong for a cross build to Windows, but no job makes one; and the fixed script prints nothing that the lock or `maturin` reads otherwise. Not probed: anything on Windows by hand, the contents of the Windows wheel, and a cross build.

## Security

Method: the skill at [.claude/skills/security-audit/SKILL.md](../../.claude/skills/security-audit/SKILL.md), in guidance mode, with no run folder. It asks for a sandbox with no network around any run of the target's code, which this machine could not give. The builds above were made for the other lenses with the network on, and no record here rests on them.

Boundaries the diff touches:

- **The writers of the grammar's repository, to the build.** The lower-trust principal is whoever can push there; the input is C sources and a build script that runs on each builder's machine and in the release workflow; the control is the pin; the sink is the published wheel.
- **A pull request, to the release workflow.** The input is the code of a branch; the control is the workflow's triggers and the `if` of `publish`; the sink is the upload to PyPI.

Blocks read: "Obvious things", "Resource and file handling" and "Chained vulnerabilities and trust boundaries" of `ATTACK-CLASSES.md`; and the dependency, CI and release blocks of `SUPPLY-CHAIN-AND-RELEASE.md`, which fits this diff.

Records:

- `rejected`: a later push changes what is built. The manifest and the lock both hold the full 40-character commit, not a branch or a tag, and the archive carries both. A push can take the commit away, which fails the build, and cannot change it.
- `rejected`: the pinned commit holds something the release did not. The build script is the only code that differs, and its change is one test of the platform and one flag (READ, the whole commit).
- `rejected`: the temporary trigger let a pull request publish. `publish` runs on a release alone, and holds the only `id-token: write`. It was skipped in both runs (EXECUTED in CI, 51098964689 and 51099388293), and the trigger is gone at the tip.
- `rejected`: `git config --global` weakens a later step. It sets two values that concern a checkout, on a runner thrown away after the job.

No `confirmed` and no `needs_validation`.

## Standards checks

- *Tests first*: the red was not made again here. Both reds are in CI, before their cures: the build at `fcec3d10` and the checkout at `4667fb89`.
- *The constitution*: no article is touched. Article 1's primitives are not composed or changed.
- *The production posture*: holds. No statement, no engine, no cap and no numpy.
- *The patterns standard*: no named pattern is used or was called for.
- *Tooling*: no Python changed, so `ruff` and `ty` have nothing new to read; both passed in CI at the tip, in `test (3.13)` of run 51104035371. The comments added are at most two lines and name no spec.

## Disposition

- L1: fixed in `a62c0213`: [CONTRIBUTING.md](../../CONTRIBUTING.md) and [docs/contributing.md](../../docs/contributing.md), which holds the same clone, each give the clone that works on Windows, and the spec's "Not checked" holds the line. Not fixed: [documentation/how-to/load-a-folder-of-files.md](../../documentation/how-to/load-a-folder-of-files.md), line 24, gives the same plain clone to a reader who wants the folder as an example; a change under `documentation/` is held by `scripts/docs.sh check`, which was not run where this was built, so it is left for the work that next touches that page. **Confirmed.** READ: both guides and the spec's line. EXECUTED on Linux: `git clone -c` applies `core.autocrlf` to the checkout it makes, and keeps `core.longpaths` in the clone. INFERRED for Windows: the command itself was run on no Windows machine, and the same two settings, made globally, are what let both jobs check out. The page left is as described (READ), and leaving it is accepted for a Low.
- L2: fixed in `a62c0213`: the sentence is in [docs/how-to/install.md](../../docs/how-to/install.md), and the spec holds the offline run as EXECUTED by this review, under "What the build found". **Confirmed.** READ: the sentence, and the spec's bullet, which quotes the message of the offline run as it was.
- L3: fixed in `a62c0213`: the comment beside the pin and the spec say "the project's own fix", and the spec's price of the registry's other crate is now "a party that is not the grammar's project". The commits already made keep their subjects; the squashed commit's subject is written at the merge. **Confirmed.** EXECUTED: a search of the manifest, the workflows, the guides and the spec at `2f37e2bf` finds no "author's fix" left. In the manifest one comment line changed and no dependency did, and `cargo metadata --locked` still exits 0. The subject of the squashed commit stays open until the merge.
- L4: fixed in `a62c0213`: the spec's opening names `the-extension-builds-on-windows` and pull request 147 and says whose runs are cited, and part 2 of spec 6 points here from decision 23 and from its "Not checked". **Confirmed.** READ: the spec's opening, and both pointers in part 2. The two older runs, 50982534002 and 42326517501, are not of the earlier branch, and the bullets that cite them say whose they are.
- L5: not fixed because nothing is needed to land, and each cure is a choice of its own: `* -text` in a `.gitattributes` changes what every clone on Windows holds, and a carriage-return check in the release's gate is a new rule of the release. The spec's "Not checked" already says that the Windows wheel's line endings were not read. **Confirmed as not fixed.** READ: the reason holds, and the spec's "Not checked" says what the Disposition says. The finding asked for nothing before the landing.

## Verdict

Lands: nothing High or Medium stands, since the extension was seen to fail and then build on Windows in both workflows, the grammar is byte for byte the released one, and the five Lows are text.

2026-12-22, re-read on 2f37e2bf: Lands. Four Lows are closed by `a62c0213`, the fifth is left with a reason that holds, and the two commits change text alone: no dependency, no lock, no workflow and no code. No new finding. The Tests run of this commit, 51128379540, was queued when this was signed, and is the gate for the merge.

2026-12-22, re-read on 53bd4da7: Lands. The commit cures a test that failed on the clock, the cause it gives was made to happen again, and both tests still go red for the fault each pins. One Low is new, in text (L6). The two runs of this commit, 51137974760 and 51137974751, were in progress when this was signed, and are the gate for the merge.

## Round 2

2026-12-22, over `2ccca661..53bd4da7`, one commit: `53bd4da7` Count the calls a server was sent, not its client's own listening GET. It changes two assertions and the counts they compare with, in [tests/mcp_servers/test_search.py](../../tests/mcp_servers/test_search.py) and [tests/mcp_servers/test_credentials.py](../../tests/mcp_servers/test_credentials.py). `2ccca661` holds the second signature of this file and nothing else. The tree was clean at the commit. Mutations were tried in a clone outside the repository, with the extension already built.

EXECUTED at the commit, on Linux with Python 3.13: the two files, 22 passed; the two changed tests five times beside four busy processes, passed each time; `ruff check`, `ruff format --check` and `ty check` over the two files, at zero. The whole suite was not run.

### Contract

- **The message's account holds.** READ, job 157880502137 of run 51125050599, `test (3.15)` at `7e6d8bbf`: one failure among 16,788 passes, `assert (9, 1) == (8, 1)` in `test_a_per_caller_server_is_ranked_from_the_callers_own_snapshot`. The first number is the requests, the second is the times the store was asked. The diff touched neither the test nor any file of `src/`.
- **The cause is the real one.** EXECUTED: with a wait of 1.5 s before the last assertion, the old test fails with the same `(9, 1) == (8, 1)`. The requests seen are seven that carry a method and two GETs, the second GET last. The new test passes with the same wait. READ, the installed `mcp` client, `client/streamable_http.py`: a listening GET that fails is tried again after `DEFAULT_RECONNECTION_DELAY_MS`, 1,000 ms, and twice at most; the test's server answers a GET with 405.
- **The second test had the same fault.** EXECUTED: with its wait of 0.05 s made 1.5 s, the old one fails with `8 == 7` and the new one passes.

### Tests

Three faults were put into `src/vfs/mcp_servers/owner.py`, one at a time, under the new tests and under the old. The new tests go red wherever the old did, each at the changed assertion (EXECUTED):

- A search that always starts a listing of the server: the search test fails.
- `maybe_refresh` without its check for the caller's own token, so that `ls` sends a listing: the credentials test fails.
- A refused call that sends a listing before it answers: the credentials test fails.

What the new count no longer sees is a request with no method: a GET or a DELETE. An open for another caller is still seen, since it sends `server/discover` and `initialize`. The comparison is now of the requests themselves and not of their number, which is stricter. No other test under `tests/mcp_servers` compares a bare count of requests over a time in which the GET can come again (READ): the two that count to one do so while the server holds the first request, before any GET.

### The other lenses

- *Scale*: nothing grows.
- *Ownership*: no module of `src/vfs` touched; ladder unchanged, allowlist unchanged. The filter `[seen for seen in server.seen if seen.rpc]` now stands in three tests, beside `rpc_seen` of the recording server, which could own it. A note and not a finding.
- *Adversarial*: the wait, the three faults and the busy machine above. Nothing broke.
- *Security*: the one boundary near the diff is a caller's own token kept from a server. The diff changes how a test looks at it and no code; the second and third faults above show that the test still holds it.

### New finding

- **L6 (Contract: decay; minor). The spec's scope does not name the two tests.** [spec.md](spec.md), "Scope", lists what is in, and the squashed commit will carry two tests of MCP servers that it does not account for. **What closes it**, a sentence at the end of the "In" line: "And two tests under `tests/mcp_servers`, `test_search.py` and `test_credentials.py`, which counted the client's own listening GET as a call; the first of them failed on a slow run of this pull request." The body of the squashed commit can say the same.

### Disposition of round 2

- L6: fixed in the commit that carries this line: the sentence is at the end of the "In" line of the spec's "Scope", word for word, and the pull request's text says the same for the squashed commit.
