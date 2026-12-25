# Spec review: The embedder is named in one string and its vectors add no unrelated file

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 3](../part-3-the-embedder-is-named-in-one-string-and-its-vectors-add-no-unrelated-file.md) whole, as an uncommitted draft over `0b0dbfda` with a SHA-256 that begins `6de792d13ffa`, then [the plan](../plan.md) whole, stories E1 to E6 and row D20 of [the roadmap](../../../context/standards/roadmap.md), the saved outputs of the part's probes, and the tree. The two potion test specs were not opened, and the part was checked against the plan's ruling on them instead. Six questions came with it, and no answer and no expected verdict. Probes run for this review: the part's own prototype of the slow provider, fed a healthy provider that times out now and then, a provider that works on threads and one that answers a malformed piece (H1, M2, L2); a factory module that fails while it is imported, through the real `open_kernel` (M1); the two model2vec wheels compared; and eleven test nodes under the part's pytest plugin. Two of the eleven failed first. The one of `tests/shell/test_host.py` failed without the plugin too and then passed with it, and the page of tools ran whole under the rule outside pytest, so both failures are put down to the loaded machine and neither is a finding. The box was 45 minutes and every step was reached. Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## The author's questions, answered first

1. **Can any order of timeouts, refusals and waits deadlock, send above the ceiling, or lose an answered vector?** No deadlock: every batch takes a slot and then `turn`, the holder of `turn` waits only for the canary, and a batch gives its slot back before its pieces ask for one (INFERRED from decisions 6 and 7; the prototype ends in every order run). Above the ceiling: yes, by one road. A request that sleeps for a `Retry-After` is sent again by `_embed_with_retry` without a second look at the ceiling or at `ended` (READ, `src/vfs/storage/backends/database/embed.py`, `_embed_with_retry`), L1. A lost vector: yes, where one piece's answer is malformed and raises, L2. The larger fault is another: the ceiling only falls, so a few passing timeouts hold a healthy provider at one text a request for the rest of the pass, H1.
2. **Can a file that holds a word of the query disappear without a record?** Not by an incomplete `hits`. The wall, a cut overlay scan and a word window too short to fill the page each append to `truncations` before `_fuse`, and a moved generation raises `StaleSnapshot`, so the whole read runs again (READ, `search.py:440-565`). One silent case is left and decision 3 names it: a file past the word leg's window while the page is already full. That is what a store with no embedder answers today.
3. **Which other objects would be refused?** None in `tests/` or `documentation/`. Every class with `embed_documents` in `tests/` is `ScriptedProvider`, `Scripted`, `PlantedProvider`, `_Capped` or a subclass of one of them or of `LocalEmbeddingProvider`, and no page defines a provider (READ, a search of both trees). The spec names one class too many: `Provider` in `tests/support/caller_files.py` is no embedder, L3.
4. **Does a repeated text still find its vector on a later page?** Yes on both engines. `cached_vectors` reads every chunk row that has the hash and a vector, and does not limit itself to a refresh's entries (READ, `embed.py`, `cached_vectors`). A page that ended in a failure is the last page, so no later page follows a partial write but the one that recorded refusals, and it wrote its vectors in the same transaction. Where the earlier chunk row was removed in between, the text is embedded once more, which costs one text and loses nothing.
5. **Does the table leave a hole?** Yes. A module that raises anything but `ImportError`, `TypeError` or `ValueError` while it is imported escapes `open_kernel` as a traceback, and one that raises `ValueError` has its message printed, M1. Malformed strings are covered: a keyword as a name is an identifier and ends as a module not found. A coroutine from an `async def` factory is refused by its type.
6. **Does 0.10 install on every Python of the matrix, and does the digest hold?** It installs wherever 0.9.0 does. It asks for Python 3.10 or later, is a pure wheel, and adds one requirement, `huggingface-hub>=1.0.0`, which the lock meets at 1.29.0; `tokenizers` 0.23.1 and `safetensors` 0.8.0 are locked with stable-ABI wheels (READ, the metadata on PyPI, and `uv.lock`). The CI leg for 3.15 installs every extra already (READ, `.github/workflows/test.yml:60-73`). The digest very likely holds: 0.10.0 averages texts of one length together, where 0.9.0 averaged each alone, and the two gave the same bits over 64 texts of 97 tokens at 256 numbers (EXECUTED, on random rows and not on potion). The real pin could not be run.

The questions asked of every review. A builder would guess at the import failures of a factory (M1), at how a piece that raises is joined (L2) and at how `tests/conftest.py` reaches `huggingface_hub` (L5). The facts about the tree hold but for L3 and L6. Nothing contradicts the plan. The costs are multiplied, but the one that matters most is missing (H1). The tests count and read no clock.

## Decisions, one line each

- 1, `ranks_by_meaning`, required: holds, on the plan's ruling and the pre-release stage.
- 2, a storage refuses what is no provider: holds (READ, `src/vfs/url.py:65`, `src/vfs/base.py:7053` do the same).
- 3, the rule in `search_rows`: holds. `hits` is whole or recorded where the filter runs.
- 4, by file and not by passage: holds on its table (READ, the saved output).
- 5, the manuals: holds. `best` is cut to the depth before `fuse_legs` (READ, `src/vfs/manual_search.py`, `rank_parts`).
- 6, a timed-out batch is halved: the halving holds; "never raised within a pass" does not (H1). L1 and L2.
- 7, the canary: holds; L1.
- 8, what a timeout is: holds.
- 9, 256 texts and slices of 32: holds for `LocalEmbeddingProvider`. The local route the docs name beside it is not covered (M2).
- 10, a page borrows from the database: holds.
- 11, manuals cut smaller: holds in shape; it has the fault of H1 in small (L4).
- 12, potion is the default: holds, on D20 and the plan.
- 13, `langchain:`: the shape holds; its table does not close (M1).
- 14, `model2vec>=0.10`: holds; L5 for the lock.
- 15, deselected with a reason: holds; L5.

## Acceptance criteria, countable as written

- The declaration and the refusal: countable.
- `TestVectorsWithoutMeaning`: countable, each names its rows and its records.
- The two tests of manuals: countable.
- `TestSlowProviders`: countable, each names sizes, requests and canaries. No test holds a pass that recovers (H1), a request sent again after a wait (L1) or a malformed piece (L2).
- The slices, the names, the local model and the marker: countable.
- None reads a clock.

## The diagram and the scope

- The diagram: none. The template for specs under `agents/` asks for none, so this is a note.
- The scope: one pull request, wide but green at its end. The search rule, the slow provider and the names share the provider seam.
- Dependencies: none on another part. Parts 2, 4, 5 and 6 are unbuilt and named where they meet it.

## Scale and the production posture

- The rule of the search: per verb call, over at most the vector window's entries, in memory. Bounded.
- The borrowed vectors: per page, at most 4,096, where today they grow with the pass. Bounded.
- The slow provider: per corpus. The Cost table bounds the halvings and not what the pass costs after them. At 100,000,000 chunks a ceiling of 1 is 100,000,000 requests, where 256 is 390,625 (H1).
- No statement is added and no transaction is open across a request.

## Constitution and CLAUDE.md checks

The part changes how an Entry's text is ranked and embedded and adds no primitive. No numpy in vfs's own code, no designed scale cap, no document named in a comment, counts and no clocks. Imports at the top are at risk in one place (L5).

## Premortem

1. The first load of a large store meets eight slow minutes in a week. The pass goes on at one text a request for the rest of the corpus, holds the lease, and says nothing. H1.
2. A host follows the page to fastembed through LangChain. The abandoned batches fill the thread pool, the canary waits behind them, and the pass ends with no vector. M2.
3. `vfs serve --embedder langchain:acme.vectors.embedder` meets a module that reads a missing variable, and prints a traceback. M1.

## Findings, most severe first

**H1. The ceiling only falls, so a few passing timeouts leave a healthy provider at one text a request for the rest of the pass, and nothing says so** ([decision 6](../part-3-the-embedder-is-named-in-one-string-and-its-vectors-add-no-unrelated-file.md#6-a-batch-that-times-out-is-halved-and-the-pass-keeps-the-smaller-size)). The ceiling becomes half of the batch that timed out, not half of the ceiling, and it is never raised. The last batch of a page can hold any number of texts. EXECUTED, on the part's own prototype with a provider that answers 256 texts:

| Timeouts | Chunks | Requests with none | Requests under decision 6 |
|---|---|---|---|
| one, on a last batch of 3 texts | 1,036 in pages of 259 | 8 | 782, of which 780 carry one text |
| eight, spread over the pass | 4,096 in pages of 512 | 16 | 2,526, of which 2,286 carry one text |

Consequence if built: at the reference deployment one pass embeds 100,000,000 chunks in 390,625 requests at 256. Eight timeouts anywhere in it, or one on a short last batch, turn the rest into up to 100,000,000 requests, 256 times as many (INFERRED). The pass answers success with no record and holds the lease meanwhile. Today the step stops at the first timeout and the next rebuild starts at full size, so this is worse than `dev` for a provider that is not slow. The reason given against raising is that a page would alternate and pay a wall each time. A raise that waits longer after each failure does not do that. Fix text, in place of the paragraph that begins "The ceiling is never raised within a pass":

> The ceiling goes back up within the pass. `EmbedPace` has two more members: `steady`, the requests answered in a row that carried exactly the ceiling, and `raise_after`, which starts at `EMBED_RAISE_AFTER`, 64. When `steady` reaches `raise_after`, the ceiling doubles, up to the provider's cap, and `steady` returns to 0. A lowering sets `steady` to 0. Where no request of the raised size was answered before it was lowered again, `raise_after` doubles and does not fall within the pass. Pieces already cut stay as they are and do not count toward the next raise, so the ceiling rises about once a page, and a healthy provider is back at 256 from 1 within about ten pages. A provider that is truly held at 32 meets about 15 failed raises over the 3,125,000 requests of 100,000,000 chunks, since 64 × 2^15 is 2,097,152, and each costs one wall, at most `embed_concurrency` requests and one canary.

"It has four members" becomes "six". The Cost table gains a row for the failed raises. The part's sentence on the next pass, which starts from the provider's cap, stays. Two tests in `TestSlowProviders`, with `EMBED_RAISE_AFTER` set to 4: `test_one_timeout_on_a_short_batch_does_not_hold_the_pass_small`, where a later page is sent at the cap again; and `test_a_raise_that_fails_waits_twice_as_long_for_the_next`, which counts the requests between raises. The counts of the tests already listed do not move, since none that gives its size has 64 answered requests and then another page.

**M1. A factory's module that fails while it is imported escapes as a traceback, or has its message printed** ([decision 13](../part-3-the-embedder-is-named-in-one-string-and-its-vectors-add-no-unrelated-file.md#13-langchaindotted-factory-names-any-provider-a-host-can-build)). The table covers an `ImportError` from the module's own import and covers any exception of the factory, but not another exception of the import. EXECUTED through the real `open_kernel`, with modules that fail at import: `KeyError` from `os.environ["ACME_KEY"]`, `SyntaxError` and `RuntimeError` each escaped. A `ValueError("bad token sk-123")` was caught and printed whole, which the same table forbids for the factory. An `ImportError` of two lines printed two, which breaks "one line". Reading a key at import is common, so this is an ordinary way to fail. The table also does not say how a missing module is told from a missing dependency of it. Fix text, for the rows of the table:

> | the module is not found: a `ModuleNotFoundError` whose `name` is the module or a package above it | `ImportError` that names the module and says it must be installed or on `PYTHONPATH` |
> | the module's import raises another `ImportError` | `ImportError` that names the module and the missing name the exception carries, where it has one, chained, in one line |
> | the module's import raises any other `Exception` | `ValueError` that names the module and the type raised, chained, without the message, which may hold a key |

The row "the factory raises anything but `ImportError`" gains: "an `ImportError` from the factory is answered as one from the module is." Evidence that closes it: the rows, and one test case for each, with a `KeyError`, a `SyntaxError` and a `ValueError` whose message is not repeated.

**M2. The documented local route through LangChain is left with the fault that decision 9 cures, and the canary then ends the pass** ([decisions 9 and 12](../part-3-the-embedder-is-named-in-one-string-and-its-vectors-add-no-unrelated-file.md#9-a-local-batch-is-256-texts-and-is-computed-32-at-a-time), "Left as it is"). LangChain's `aembed_documents` runs the synchronous call on the loop's own pool unless a wrapper overrides it (READ, `langchain_core.embeddings.Embeddings.aembed_documents` as installed). Its batch stays at 1,000 as "hosted", but fastembed, which the page sends readers to, is local. A cancelled call leaves its thread computing 1,000 texts, four at once, and the halves add more. EXECUTED on the prototype, with 4,096 chunks, a provider that answers 32 and abandoned batches that run on: with a pool of 8 threads the second canary waited behind them, and the step ended with 0 embedded; with a pool of 32 it embedded all 4,096. The loop's pool has the processors plus four, so 8 is a host of four processors. The repository's own study measured one fastembed model at about 13 chunks a second (READ, `context/research/studies/2026-08-27-fastembed-models/README.md:48`), so four batches of 1,000 pass the wall of 120 seconds. Consequence if built: the first outcome wanted of a slow provider, "ends with every chunk embedded", fails on a route that the new page recommends. Fix text, a paragraph for decision 9:

> `LangChainEmbeddingProvider` takes `max_batch_inputs: int = DEFAULT_BATCH_INPUTS`, which must be at least 1. A LangChain object that computes in this process cannot be stopped either, and vfs cannot tell it from a hosted one, so the host says so. The page's fastembed factory passes `max_batch_inputs=32`, and says why: a batch that has timed out goes on in its thread.

Evidence that closes it: the paragraph, the sentence of the page under "What the docs must say", the hosted-caps line of "Left as it is" narrowed to "by default", and `tests/embedding/test_adapters.py::TestLangChain::test_a_host_may_name_a_smaller_batch`, with the refusal of 0.

**L1. A request sent again after `Retry-After` looks at neither the ceiling nor `ended`, and the canary honours no `Retry-After`** (decisions 6 and 7). A batch of 256 that slept for a minute is sent again at 256 after the ceiling fell to 32, and is sent after `ended`, against "no batch is sent after that". A canary that is told to wait ends the pass, though a provider that names its wait is not dead. Fix text, for decision 7: "A request that slept for a `Retry-After` takes `turn` and looks at `ended` and the ceiling again before it is sent a second time, and is cut where it is now too large. The canary goes through the same one wait as any request." Test: `test_a_batch_that_waited_is_cut_to_the_size_set_meanwhile`.

**L2. A piece whose answer is malformed can take the answered pieces with it** (decision 6). A count of vectors that is wrong raises past `one`, by the comment in `embed_page`. The page's own `gather` collects exceptions, but the spec does not say that the pieces' `gather` does. In the prototype it does not, and the exception left the page (EXECUTED). The other pieces would also go on unwatched. Fix text, for decision 6, after "with the first failure among them": "The pieces are gathered with `return_exceptions=True`, as the page's batches are, so a piece that raises is a failure like any other, its siblings' vectors are kept, and none outlives the page." Test: `test_a_malformed_piece_keeps_its_siblings_vectors`.

**L3. `Provider` in `tests/support/caller_files.py` is not an embedder** (Tests, "The declaration"). It is the file provider of the program tests and has no `embed_documents` (READ, `tests/support/caller_files.py:125`). Fix text: "The doubles that stand for a model declare `True`: `ScriptedProvider`, `Scripted`, `PlantedProvider` and `_Capped` in `tests/test_manual_search.py`. Their subclasses inherit it."

**L4. The manuals' `inputs` stays small for the life of the process** (decision 11). One timeout on a batch of 2 manuals leaves one manual a request until the process ends. Fix text, for decision 11: "A run that ends with every text answered doubles `inputs`, up to the provider's cap."

**L5. Two commands of the build are left to be found** (decisions 14 and 15). `tests/conftest.py` imports at its top, and `huggingface_hub` comes only with an extra, so a plain import would stop the suite where the extra is absent. And with 0.9.0 outside the new range a plain `uv lock` may take the newest version, 0.13.0. Fix text, for decision 15: "`huggingface_hub` is reached by `importlib.import_module` inside the lookup, as `static_model_loader` reaches model2vec, and an `ImportError` means not cached." For decision 14: "The lock is moved by `uv lock --upgrade-package model2vec==0.10.0`."

**L6. Not every recorded figure rises** ("Existing tests that change"). For `fused/hash` nDCG@10 goes from 0.7692 to 0.7693, but recall@50 falls from 0.7668 to 0.7656 (READ, [the saved output](../probes/part-3/what_the_hash_leg_adds_output.md)). Fix text: "nDCG@10 of both rises; recall@50 of `fused/hash` falls from 0.7668 to 0.7656, since files that share no word are no longer listed."

## Checked and found clean

- The facts under "What the code does today" that name a line were read and hold, and the saved outputs say what the text says of them.
- Every existing test and double that the spec names is where it says, but for L3. `tests/storage/database/test_embed.py::TestStep::test_a_timeout_is_classified_and_the_rest_stays_null` asserts nothing that a second wait changes (READ).
- The rule was tried on tests that the part had not run: three of `tests/base/test_search_merge.py`, the searches of `/bin` in `test_tools.py` and `test_bin_entries.py`, the trash view, two of `tests/shell/test_programs.py`, one of `tests/shell/test_host.py` and the page on connected servers all pass (EXECUTED). The fourteen Python fences of the page on tools, its search among them, run under the rule (EXECUTED, outside pytest).
- `fuse_legs` with an empty vector leg answers the words' order (READ, `src/vfs/manual_search.py:225`).
- The page and the reference files that the docs section names exist, the how-to folder holds 12 pages now and 14 after, and both page lists are named.
- "Choices to confirm": each names its sides and its reason, and each side taken can be changed later. A required member before the first release is the cheaper one to relax.
- Note: the range `model2vec>=0.10` admits 0.13.0, which computes in another package. Two hosts could then make vectors of one `model_id` with different code. Its vectors were not compared here, and "Not checked" says that it was not run.
- Note: a factory's exception is chained, so a host that calls `embedder_from_spec` itself and prints a traceback sees its message. The command prints one line and no traceback.

## Disposition

2026-12-25, after round 1.

- **H1**: taken in decision 6, Cost, Tests, "Left as it is" and "Choices to confirm": the ceiling rises one rung after 64 answered requests, both tests are named, and a prototype was run ([the output](../probes/part-3/what_a_pass_does_when_its_provider_recovers_output.md)). Eight passing timeouts over 102,400 chunks end at 256 with 5,788 requests, and a provider held at 32 is met with ever rarer raises. Three departures from the fix text. The wait doubles for the rung that failed and not for the whole pass, because a stray timeout on a short batch would otherwise climb back from one text at the longest wait. A request counts when it carries more than the rung below, not only exactly the ceiling, because a batch cut by tokens seldom carries exactly the ceiling. So the failed raises at 32 are 14 and not 15, and `EmbedPace` has seven members and not six. The heading of decision 6 changed with its content, so the fragment of the link in H1 no longer matches; the number stands.
- **M1**: taken in the table of decision 13 and Tests: the three rows of the fix text, and a row for an `ImportError` of the factory. Reading the attribute is covered with the import, since a module's `__getattr__` can raise, and a coroutine is closed before it is refused. Fifteen modules and five strings were run through the real `open_kernel`, and every refusal is one line that repeats no message ([the output](../probes/part-3/what_a_factory_that_fails_at_import_says_output.md)).
- **M2**: taken in decision 9, "Left as it is", Tests, "What the docs must say" and "Choices to confirm": `LangChainEmbeddingProvider` takes `max_batch_inputs`, 1,000 by default, and the page's fastembed factory passes 32. With a pool of 8 threads the pass ended with 96 of 4,096 chunks at 1,000, and with all of them at 32 ([the output](../probes/part-3/what_a_pass_does_when_its_provider_recovers_output.md)).
- **L1**: taken in decision 7 and Tests as written, with two tests more: one for a pass that ended during the wait and one for the canary's own wait.
- **L2**: taken in decision 6 and Tests as written, and extended to the two halves of a refused batch, which lose the first half's vectors by the same road.
- **L3**: taken in Tests as written.
- **L4**: taken in decision 11 as written, with a test and the price a slow provider pays.
- **L5**: taken in decisions 14 and 15 as written.
- **L6**: taken in "Existing tests that change" as written.

## Round 2

Dated 2026-12-25, the last round. The amended part, whose SHA-256 begins `ca9ad37ebc4e`, was read whole from the working tree against round 1, its Disposition and the saved outputs of the two new probes, by a fresh reader that did not write the spec. Two things were run. The probe of the factories ran again and gave its saved output line for line. The part's own prototype of the pass was fed timeouts drawn at random in place of timeouts at a fixed period (L7). The box was 45 minutes and every step was reached. The labels are those of the first paragraph.

- **H1: closed.** The ceiling rises again, and both tests are named and countable. The arithmetic holds: 4,096 + 2,048 + ... + 64 is 8,128 requests and 64 more, and 128 × (2^14 − 1) is 2,097,024 (INFERRED). A pass that meets a few passing timeouts returns to 256 (READ, [the saved output](../probes/part-3/what_a_pass_does_when_its_provider_recovers_output.md)). One sentence about frequent timeouts is too strong, L7.
- **M1: closed.** Fifteen modules and five strings each end in one line that repeats no message of the module or the factory (EXECUTED). The rows of the table and the tests agree.
- **M2: closed.** The keyword, its refusal, the page's 32 and the test are in the text. The class holds the cap as a class attribute today, so the keyword only adds (READ, `src/vfs/embedding/langchain.py:39-43`).
- **L1, L2, L3, L4, L5, L6: closed.** Each fix text is where the Disposition says.

**The departures, judged.**

- **The wait doubles for the rung that failed, and not for the whole pass: sound.** Under the first fix text one failed raise at 64 would have slowed every climb from one text. The bound for a provider held at 32 is kept.
- **A request counts when it carries more than the rung below: sound.** Under a token cap few batches carry exactly the ceiling, and the ceiling could never rise. Where the token cap keeps every batch under the rung below, the ceiling stops rising while it no longer binds, so nothing is lost (INFERRED).
- **A half that raises is read as that half's failure: sound.** It is the same road as L2, and it keeps the first half's vectors.
- **The heading of decision 6 changed: harmless.** The number still finds it.

**The questions, asked again of the amended text.**

- **1.** No deadlock, and nothing is sent above the ceiling. Every holder of `turn` already holds a slot and needs no second one, and a batch gives its slot back before its pieces ask. A request that slept takes `turn` again and is judged as a new one, so the road of L1 is shut. A canary that is told to wait holds `turn` for at most 60 seconds and two walls, which delays the pass and blocks nothing for good. No answered vector is lost (INFERRED from decisions 6 and 7, and READ in the prototype).
- **2, 3, 4 and 6.** The amendment changes nothing these answers rest on, and they stand.
- **5.** The table now closes for every `Exception`, as M1 records.

The questions asked of every review. No guess is left to a builder. The new facts about the tree hold. Nothing contradicts the plan, whose cost row of at most 8 halvings from 256 is kept. The new costs are multiplied and bounded: the pace holds one counter of at most 12 rungs, and no statement is added. The new tests count and read no clock.

**L7 (new, Low). "One timeout in 100 leaves the ceiling at the cap or one rung below" holds only for timeouts that come at a fixed period** ("Left as it is"). The probe times out every hundredth request exactly. The ceiling needs 64 answers in a row to rise, so a fixed gap of 100 always lets it, and timeouts drawn at random do not. EXECUTED, on the part's prototype and on a second copy of its rule, with a cap of 256, four at once and pages of 4,096:

| Share of requests that time out, at random | Chunks | Runs that ended early | Chunks embedded |
|---|---|---|---|
| 1 in 100 | 409,600 | 8 of 8 | 18,333 to 195,488 |
| 1 in 200 | 409,600 | 4 of 8 | 67,158 to all |
| 1 in 400 | 409,600 | 0 of 8 | all |
| 1 in 400, the canary always answering | 4,096,000 | 3 of 6 | 1,955,917 to all |
| 1 in 1,000 | 409,600 | 0 of 8 | all |

The road is the same each time. The ceiling reaches one text, a page then holds thousands of single requests, and one stray timeout among them ends the pass. It is a Low because no decision falls with it. Today the first timeout ends the step, so every row is better than `dev`. The vectors are kept, the warning is given, and the next rebuild goes on from there. Fix text, in place of the bullet "A provider that loses many requests whatever their size":

> - **A provider that loses many requests whatever their size** may still end a pass early. The ceiling reaches one text, and one timeout among the single requests ends the pass with the `unavailable` warning. With timeouts drawn at random, one request in 100 ended every run before half of 409,600 chunks was embedded, and one in 400 ended none of them, but ended three of six over 4,096,000 (EXECUTED for [the review](reviews/part-3-spec-review.md), with no saved output). Timeouts at a fixed period are kinder, and the saved output holds only those. The vectors made are kept and the next rebuild goes on from there. Today the first timeout ends the step.

In the page on how to configure an embedder, after "smaller requests, which grow again as they are answered": "and that a rebuild which still ends with the `unavailable` warning keeps what it embedded, so it is run again".

Note: a further rule was tried and is not asked for. Where a batch no larger than the rung below times out and the canary answers, it is sent once more at its own size before it lowers anything. With the canary always answering, no run in six ended early at 1 in 400 over 4,096,000 chunks, where three did without it. At 1 in 100 five of six still ended (EXECUTED). It costs a slow provider one more wall for each such batch, and it lives inside vfs, so it can be added later.

Not reached: nothing. As in round 1, no real provider and no real potion model was reachable.

Disposition of round 2, on 2026-12-25: **L7** taken in "Left as it is", "The outcome wanted", "What the docs must say", "Not checked" and "Choices to confirm". The random draw was run again as a saved probe ([the output](../probes/part-3/pace/what_timeouts_drawn_at_random_do_to_a_pass_output.md)) and agrees. The bullet departs from the fix text in its figures and in one inferred sentence on 100,000,000 chunks: it cites that output, where one request in 400 ended four of eight runs over 4,096,000 chunks, in place of three of six, and adds one in 1,000, which ended none. The further rule of the note is listed as a choice with the side not taken; no third round is held.

## Verdict

**Not yet: H1, M1 and M2.** The search rule, the declaration and the page's borrowing are ready to build. The pass must recover its size after a passing timeout, the table of refusals must cover a module that fails at import, and the local route through LangChain needs a batch size a host can set. On the draft over `0b0dbfda` whose SHA-256 begins `6de792d13ffa`.

2026-12-25, round 2, re-read on the amended draft over `0b0dbfda` whose SHA-256 begins `ca9ad37ebc4e`: **Fit to build.** H1, M1, M2 and L1 to L6 are closed. L7 is a write-in, and its fix text closes it as it stands.
