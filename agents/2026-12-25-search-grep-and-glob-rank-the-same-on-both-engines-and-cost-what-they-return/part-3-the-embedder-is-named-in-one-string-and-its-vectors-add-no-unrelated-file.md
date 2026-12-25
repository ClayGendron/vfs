# The embedder is named in one string and its vectors add no unrelated file

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was reviewed twice on 2026-12-25; every finding of [the review](reviews/part-3-spec-review.md) is answered in the text. Nothing is built. It is part 3 of [the plan](plan.md), which cuts the first half of spec 9 of the [ten specs of 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It serves the roadmap's stories E1, E2, E3 and E6 (`context/standards/roadmap.md:593-632`). Its sources are [the roadmap](../../context/standards/roadmap.md), [the check of the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/check.md), and two test specs listed in [folded.md](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/folded.md): [the potion tests fail where the model is cached](../2026-12-06-the-potion-tests-fail-where-the-model-is-cached/spec.md) and [the cached potion model tests pass where the model is cached](../2026-12-01-the-cached-potion-model-tests-pass-where-the-model-is-cached/spec.md). It rests on no other part.

## The outcome wanted

- A search on a store that uses the hash embedder answers only files that hold a word of the query. A query whose words no file holds answers nothing. The same is true of the manuals of connected tools.
- A rebuild with a provider too slow for its batches ends with every chunk embedded. A healthy provider that times out once in a long while is soon sent full batches again, and a pass that still ends early keeps what it embedded. A provider that answers nothing ends the step after two waits, not after dozens.
- `vfs serve --embedder <one string>` can start with any embedding provider, a host's own among them.
- A cached local model loads with no request to the Hub. The test suite is green where the model is cached and says what it left out where it is not.
- Two how-to pages show how to choose an embedder and how to read a search answer.

## Builds on

- The provider seam, `src/vfs/embedding/`, with its four providers and `embedder_from_spec`. All of it is built.
- The embed step: `_embed_step` in `src/vfs/storage/backends/database/maintenance.py:831` and `embed_page` in `embed.py:450`. Built.
- The fusion of the two legs, `_fuse` in `search.py:1055`, and the fusion of tool manuals, `rank_parts` in `src/vfs/manual_search.py:566`. Built.
- Part 5 of the plan waits on this part. It sets the quality gate once this part and part 4 have moved the numbers. It owns the choice of tier where `embed.py` builds the `VectorLeg`; this part adds one argument to that call and changes nothing else in it.
- Parts 2, 4 and 6 edit other pieces of `search.py`. The later to land merges the earlier.
- [Part 2](part-2-the-index-of-a-mount-is-built-with-one-call-from-either-face.md) edits `embed_page` and the records of the embed step too, and the later to land merges the earlier. It runs `truncated_for` and `list(token_batched(...))` of `embed_page` inside its handling, so what a provider raises while it counts tokens ends the page as its failure; a text the provider can never count still stops the step at its page on every pass. A record of the step names files only in `path` and `data["paths"]`, puts a provider's words only in `data["words"]`, and ends its message with the exception's type name. `report.refusal` and `report.stopped_by` are each a type name and a text.
- The lease and the transactions of a pass belong to part 5 of [the other half](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md). This part changes neither.

## Terms

- **Provider**: an object that turns text into vectors, an `EmbeddingProvider`.
- **Hash embedder**: `HashEmbeddingProvider`. It hashes the words of a text into a vector. It needs no model.
- **Potion**: `minishlab/potion-base-8M`, the default local model, run by the library model2vec.
- **Leg**: one of the two rankings that `search` joins. The word leg scores by words, the vector leg by distance between vectors.
- **Region**: one passage of a file that a hit shows.
- **Wall**: the longest one embedding request may take, `embed_timeout_seconds`, 120 seconds by default.
- **Ceiling**: the most texts one request of a pass may carry. This part adds it.
- **Rung**: one of the sizes the ceiling may take: the provider's cap, half of it, a quarter, and so on down to 1.
- **Canary**: the fixed short text that `embed.py:98` holds, sent to learn whether a provider answers at all.

## What the code does today

- The hash embedder's own module says that it "cannot rank by meaning and never pretends to" (READ, `src/vfs/embedding/hashing.py:6`). The search does not know this. Its vector leg joins the fusion as any other does.
- Over four files, a query for words of one file answers all four. A query whose words no file holds also answers all four, the first with score 1.0 (EXECUTED, [output](probes/part-3/what_the_hash_leg_adds_output.md)). Four tool manuals behave the same way (EXECUTED, [output](probes/part-3/what_a_hash_embedder_adds_to_the_manuals_output.md)).
- A batch that times out ends the step. A provider that answers at most 32 texts leaves all 1,024 chunks of a store with no vector (EXECUTED, [output](probes/part-3/pace/what_a_slow_provider_ends_with_output.md)). The next rebuild sends the same batches again.
- A provider that answers nothing is still sent every batch of the page: 16 requests for 4,096 chunks at 256 each (EXECUTED, same output). At four at once and 120 seconds each that is eight minutes (INFERRED).
- `LOCAL_BATCH_INPUTS` is 2,048 (READ, `src/vfs/embedding/provider.py:42`), and a local batch runs as one call on a worker thread. A request that has timed out leaves the thread computing the whole batch (EXECUTED, same output: 256 of 256 texts).
- The step keeps every vector it has made or read until it ends, so that a repeated text can borrow one (READ, `maintenance.py:880-885`; EXECUTED, same output: 0, 100, 200, then 300 vectors held as each page begins).
- `embedder_from_spec` knows `hash`, `model2vec` and `openai` (READ, `src/vfs/embedding/spec.py:24`).
- `DatabaseStorage` does not check that its `embedder` is a provider. `kernel_from_url` and the file system's `tool_embedder` do (READ, `src/vfs/url.py:65`, `src/vfs/base.py:7053`).
- `Model2VecEmbeddingProvider` loads with the library's defaults (READ, `src/vfs/embedding/model2vec.py:53`). Under them a cached model still asks the Hub once (EXECUTED, [output](probes/part-3/what_the_library_leaves_open_output.md)).
- model2vec 0.9.0, the version in `uv.lock`, leaves the model's config file open. The suite turns that warning into an error, so four tests fail where the model is cached. Version 0.10.0 closes the file (EXECUTED, same output). One of the four is the hash case of `TestHybridArms`, which loads potion only to see whether it is there (READ, `tests/ranking/test_harness.py:229`).

## The problem

An agent reads a search answer as evidence. A file that shares nothing with the question, at score 1.0, is false evidence, and nothing in the answer says so. The in-memory store, `hash:64` in the served examples and every first trial of the product use the hash embedder, so a newcomer meets this first.

A slow provider never finishes. At the reference deployment there are about 100,000,000 chunks. One batch that takes too long stops the pass, and every later pass stops at the same place.

A server started from one command cannot use a provider that is not one of three. The tests that exercise the real local model fail on exactly the machines that can run them.

## Decisions

### What a provider declares

#### 1. A provider says whether its vectors rank by meaning

Decided 2026-12-25: `EmbeddingProvider` gains a required member, `ranks_by_meaning: bool`. Its docstring says: "Whether nearness in this space means likeness of meaning. Where it is false, `search` uses the vectors only to reorder the files that the words of the query found." `LocalEmbeddingProvider` sets it to `True` as a class attribute, since every local model but one does. `HashEmbeddingProvider` sets it to `False`. The OpenAI, LangChain and model2vec providers are `True`.

It is a property of the space, so it is declared where `model_id` and `dimension` are. A test of the class would miss a host's own hash. A test of the `hash/` prefix would hide the rule in a string.

It is required, with no default read by `getattr`, because the project is before its first release and a provider that forgets it should be told so.

#### 2. A storage refuses an embedder that is not a provider

Decided 2026-12-25: `DatabaseStorage.__init__` raises `TypeError("embedder must be an EmbeddingProvider, got <type>")` where `embedder` is neither `None` nor an `EmbeddingProvider`. The check is `isinstance` against the runtime-checkable protocol, as `src/vfs/base.py:7053` does. Without it, an object that lacks the new member would build an index and then fail inside a search. The file system would also drop its tool vectors in silence, because `_tool_vectors_of` answers `None` for a root embedder that is not a provider (READ, `src/vfs/base.py:7060`).

### What such vectors may do in a search

#### 3. Vectors that carry no meaning reorder the files the words found, and add none

Decided 2026-12-25: `VectorLeg` gains a last field, `ranks_by_meaning: bool`, filled from the provider where `embed.py:704` builds it. In `search_rows`, directly before `_fuse` is called (`search.py:565`), where the field is false, `vector_hits` keeps only the entries that are also in `hits`. By then `hits` holds the word leg over the index and the word leg over files not yet indexed, so a file just written is treated alike.

The hash embedder hashes the word index's own words. A file that only it finds shares no word with the query, so it is a collision. The plan rules this shape over a cosine floor, because no floor separates a collision from a weak match at 64 dimensions.

Three results follow.

- A query with no word in any file answers no row. The answer is a success with no record, as an empty word search is today.
- A file that holds a word of the query and falls outside the word leg's own window is not added by the vector leg either. The rule is membership in what the word leg ranked, not a second look at the text.
- A host whose fusion gives all its weight to the vector leg still sees only the files the words found, in the vectors' order.

`legs["vector"]["hits"]` counts the entries after the rule. A reader who sees an empty answer beside "4 hits" would look for a fault.

#### 4. The rule is by file and not by passage

Decided 2026-12-25: a file that the words found keeps all its vector passages. A stricter rule was tried, which also drops each passage that the word leg did not rank. On the golden corpus the two compare as follows (EXECUTED, [output](probes/part-3/what_the_hash_leg_adds_output.md)).

| Rule | Files with no query word, in 40 top tens | Queries whose top ten moves | nDCG@10 of `fused/hash` |
|---|---|---|---|
| today | 8 | 0 | 0.7692 |
| by file | 0 | 2 | 0.7693 |
| by passage | 0 | 30 | 0.7633 |

The harness allows a fall of 0.005 from the recorded 0.7692, so the rule by passage fails the gate and the rule by file passes. nDCG@10 is the usual measure of a top ten, where 1.0 is a perfect order. A hit may therefore still show a passage with no word of the query in it, inside a file that has one. The how-to page says so.

Both engines gave the same ordered top tens under each rule (EXECUTED, same output, SQLite and Postgres 16).

#### 5. The same rule holds for the manuals of connected servers

Decided 2026-12-25: in `rank_parts` (`src/vfs/manual_search.py:603`), where the provider's `ranks_by_meaning` is false, `near` keeps only the manuals in `best` before `fuse_legs` joins them. `best` is the word leg cut to the search's depth. The provider is that of the parts' `ManualVectors`, which one file system makes from one provider. `legs["vector"]["hits"]` counts after the rule here too.

The manuals beneath `/bin` are files of the root storage, so decision 3 covers them.

Under an embedder that ranks by meaning, both legs may still add a manual. That is choice 11 of the plan and is not changed here.

### How a pass meets a slow provider

#### 6. A batch that times out is halved, and the size rises again as requests are answered

Decided 2026-12-25: a pass holds one value, `EmbedPace`, in `embed.py`. `_embed_step` makes it once and hands it to `embed_page` in place of the semaphore. It has seven members.

- `slots`, the semaphore of `embed_concurrency`.
- `cap`, the provider's `max_batch_inputs`.
- `halvings`, the rung in use, 0 at the start. The ceiling is the property `inputs`, which is `max(1, cap >> halvings)`.
- `steady`, the requests that counted at this rung since the ceiling last moved.
- `failed`, a `Counter` from a rung to how often it was left with no request answered at it.
- `turn`, an `asyncio.Lock` held while the ceiling is lowered.
- `ended`, the failure that ended the pass, or `None`.

**Falling.** When a batch of `n` texts times out and `n` is at most the ceiling, the ceiling falls to the first rung that is at most `max(1, n // 2)`. A batch above the ceiling times out late, after another lowered it, and lowers nothing. The batch gives its slot back, is cut into pieces of the ceiling, and all the pieces are started together, each waiting for a slot as any batch does. Sent one after another they would use one slot of four. The batch's outcome is the pieces' vectors and refused rows joined in order, with the first failure among them.

The pieces are gathered with `return_exceptions=True`, as the page's batches are. A piece that raises, as one with a malformed answer does, is a failure like any other. Its siblings' vectors are kept, and none outlives the page. The two halves of a refused batch follow the same rule: a half that raises is read as that half's failure, so the vectors of the half before it are kept.

A batch that takes a slot looks at the ceiling first. One that is now too large gives the slot back unsent and is cut the same way. `token_batched` takes the ceiling as a keyword `inputs`, by default the provider's own cap, so later pages are cut to size at once.

**Rising.** An answered request counts when it carries at most the ceiling and more than the rung below it. A smaller one shows nothing about the ceiling, and neither adds nor resets. When `steady` reaches the wait of the rung above, the ceiling rises one rung and `steady` returns to 0. That wait is `EMBED_RAISE_AFTER`, a constant of `embed.py`, 64 requests, doubled once for each time `failed` holds for the rung above. A lowering first adds one to `failed` for the rung it leaves where `steady` is 0, and then sets `steady` to 0. `failed` never falls within the pass.

Pieces and batches already cut keep their size and do not count at the new rung, so the ceiling rises about once a page. The wait belongs to a rung and not to the pass. So a provider that cannot answer 64 texts is seldom asked for 64, and one stray timeout far below still climbs back quickly.

A ceiling that only fell was the first shape. It was not kept, because one timeout on a page's last batch of three texts would hold a healthy provider at one text a request for the rest of the pass. The next pass starts from the provider's cap.

EXECUTED on a prototype of this shape, with a provider that has a cap of 256 ([output](probes/part-3/what_a_pass_does_when_its_provider_recovers_output.md)):

| Case | Requests | What is lost | Ceiling at the end |
|---|---|---|---|
| 102,400 chunks, no timeout | 400 | nothing | 256 |
| the same, eight passing timeouts | 5,788 | 8 requests | 256 |
| the same in pages of 4,099, one timeout on a batch of three | 8,478 | 1 request | 256 |
| held at 32 for good, 409,600 chunks | 12,836 | 36 requests in 9 walls, 6 of them failed raises | 32 |

Vectors already answered are written as today. The halving for an input the provider refused (HTTP 400, 413 or 422) keeps its own path and does not touch the ceiling, because the fault there is one text and not the size.

EXECUTED on the same prototype: a provider that answers at most 32 of a cap of 256 embeds all 1,024 chunks, with one request at each of 256, 128 and 64 and then 32 requests of 32. With four at once and a limit of 50, at most four requests are lost at each size. A provider that answers only one text at a time also finishes.

#### 7. After each lowering the canary is asked, and a dead provider ends the step

Decided 2026-12-25: the batch that lowers the ceiling sends the canary once, inside the slot it already holds and while it holds `turn`. No new batch is sent until the canary returns, because a batch takes `turn` for a moment before it is sent. The canary goes through `_embed_with_retry`, so it honours one `Retry-After` as any request does. If it fails in any way after that, `ended` is set to the timeout, no batch is sent after that, and the step ends as it does today: one `unavailable` warning, the rest left without a vector.

A slow provider and a dead one look alike from one timeout. Without the canary a dead provider would be sent nine sizes from 256 down to 1, one wall after another, which is 18 minutes at 120 seconds. With it the step ends after two waits. In the prototype a dead provider met `embed_concurrency` requests and one canary (EXECUTED, same output).

The canary is asked at every lowering and not only at the first, so a provider that dies halfway is found as fast. It is not counted in `requests`, as the existing canary is not.

A request that was told to wait looks again before it is sent a second time. After the sleep of its `Retry-After`, which it spends in its slot as today, it takes `turn` and reads `ended` and the ceiling. Where the pass has ended it is not sent. Where it is now too large it is cut as in decision 6. EXECUTED ([output](probes/part-3/what_a_pass_does_when_its_provider_recovers_output.md)): two batches of 256, one told to wait while the other timed out, were followed by four of 128 and no third of 256.

A single text that times out sets `ended` with no canary. There is nothing smaller to send.

#### 8. A timeout is `TimeoutError`, or an HTTP 408 or 504 with no `Retry-After`

Decided 2026-12-25: `timed_out(exc)` lives in `src/vfs/embedding/provider.py`, and `embed.py` and `manual_search.py` both use it. It reads the status the way `_input_refusal` does (`embed.py:623`). A 504 is a gateway that gave up waiting, which is the same fact from the other side. With `Retry-After` the provider named its own wait, and that path stands.

The docstring of `embed_documents` in the protocol says: a provider that gives up on time by itself raises `TimeoutError`. A client library's own class is not known to vfs. OpenAI's client waits ten minutes by default, so vfs's wall of two minutes ends the request first (READ, `openai/_constants.py:9` in the installed package; no request was made). A host that wants a shorter wait sets `embed_timeout_seconds`, and the how-to page says so.

#### 9. A local batch is 256 texts and is computed 32 at a time

Decided 2026-12-25: `LOCAL_BATCH_INPUTS` becomes 256, as E2 states. `LocalEmbeddingProvider.embed_documents` sends the worker thread slices of `LOCAL_HOP_INPUTS`, 32 texts, one after another, and joins the vectors in order.

A thread cannot be stopped from outside. A call that has been cancelled sends no further slice, so what runs on is one slice of 32 and not the batch (EXECUTED, [output](probes/part-3/pace/what_a_slow_provider_ends_with_output.md): 32 of 256 texts). Each text is embedded alone by `embed_batch`, so the slices change no vector.

Decided 2026-12-25: `LangChainEmbeddingProvider` takes a keyword `max_batch_inputs: int = DEFAULT_BATCH_INPUTS`, 1,000, and raises `ValueError("max_batch_inputs must be at least 1, got <n>")` below 1. LangChain's `aembed_documents` runs the synchronous call on the event loop's own thread pool unless a wrapper overrides it (READ, `langchain_core/embeddings/embeddings.py:58` as installed). An object that computes in this process therefore cannot be stopped either. vfs cannot tell it from a hosted one, so the host says so. The page's fastembed factory passes `max_batch_inputs=32`, because a batch that has timed out goes on in its thread and holds it.

EXECUTED, over 4,096 chunks with a pool of 8 threads, an object that computes in its thread, and a wall that 32 texts can meet and 1,000 cannot ([output](probes/part-3/what_a_pass_does_when_its_provider_recovers_output.md)): at 1,000 the abandoned batches filled the pool, the canary waited behind them, and the pass ended with 96 chunks embedded. At 32 all 4,096 were embedded and nothing was lost.

#### 10. A page borrows vectors from the database and not from the whole pass

Decided 2026-12-25: `_embed_step` makes `known` afresh for each page, from `cached_vectors` over that page's hashes. The page before it has already written its vectors, so a repeated text finds them there. The statements are the same two chunked reads a page.

Today the dictionary grows for the whole pass. At 100,000,000 chunks and 256 numbers each, held as Python floats at about 32 bytes, it would reach hundreds of gigabytes (INFERRED). One page is at most 4,096 vectors, about 34 MB at that width.

#### 11. Tool manuals are cut smaller after a timeout too

Decided 2026-12-25: `ManualVectors` holds `inputs`, which starts at the provider's cap. A timed-out batch of `n` lowers it to `max(1, n // 2)`, and the run then ends and waits as it does today. The next run cuts its batches at `inputs`. A run that ends with every text answered doubles `inputs`, up to the provider's cap, so one passing timeout does not hold the manuals small for the life of the process. A provider that is truly slow then loses one request in some later runs, and the manuals of that run are ranked by words until the next. There is no canary here, because the wait between runs already bounds what a dead provider costs. Without this a slow provider would leave every manual without a vector for the life of the process.

### How an embedder is named

#### 12. Potion through model2vec is the default local model

Decided 2026-12-25: `model2vec` with no model names `minishlab/potion-base-8M`, as the code has it (READ, `src/vfs/embedding/model2vec.py:25`). The earlier decision for fastembed is amended. The default is built, runs on one core and needs no model runtime. Fastembed is reached through decision 13 with LangChain's own wrapper for it.

No storage but the in-memory one gains an embedder by default. A default would download a model that nobody asked for. The in-memory store keeps the hash embedder, which decision 3 makes harmless.

#### 13. `langchain:<dotted factory>` names any provider a host can build

Decided 2026-12-25: `embedder_from_spec("langchain:acme.vectors.embedder")` imports the module `acme.vectors`, reads the attribute `embedder` and calls it with no argument. The result must be an `EmbeddingProvider`. A LangChain object is wrapped by the factory in `LangChainEmbeddingProvider`, which is where its `model_id` is given:

```python
def embedder():
    return LangChainEmbeddingProvider(make(), model_id="acme/small")
```

A bare LangChain object is refused. It carries no model name, so vfs could not tell when the model changed, and vectors of two models would be mixed in one index with no error. Any `EmbeddingProvider` is accepted and not only the LangChain one, because the factory is then the one door for a provider that vfs does not know.

| What is wrong | What is raised |
|---|---|
| no dot, an empty part, or a part that is not an identifier | `ValueError` that shows the form `langchain:<module>.<factory>` |
| the module is not found: a `ModuleNotFoundError` whose `name` is the module or a package above it | `ImportError` that names the module and says it must be installed or on `PYTHONPATH` |
| the module's import raises another `ImportError` | `ImportError` that names the module, and the import that failed where the exception or its direct cause carries a `name`; chained, one line |
| the module's import, or reading the attribute, raises any other `Exception` | `ValueError` that names the module and the type raised, chained, without the message, which may hold a key |
| no such attribute, or it cannot be called | `ValueError` that names the module and the attribute |
| the factory raises an `ImportError` | `ImportError` that names the factory, and the import that failed as above; chained, one line |
| the factory raises any other `Exception` | `ValueError` that names the factory and the type raised, chained, without the message, which may hold a key |
| the result is not an `EmbeddingProvider` | `ValueError` that names the type and `LangChainEmbeddingProvider`; a coroutine is closed first, so no warning follows |

`open_kernel` already turns `ImportError`, `TypeError` and `ValueError` into exit code 78 with one line. Each row was run through it with a resolver of this shape, and each ended in one line that repeats no message (EXECUTED, [output](probes/part-3/what_a_factory_that_fails_at_import_says_output.md)). Reading a key from the environment at import is common, so a `KeyError` there is an ordinary way to fail.

The current folder is not searched. The installed `vfs` command is a script in the environment's `bin` folder, and Python looks beside the script (EXECUTED, [output](probes/part-3/what_a_dotted_factory_meets_output.md)). vfs does not add the current folder, because a server started in a folder it serves would then run a file from that folder. The page shows `PYTHONPATH=. vfs serve ...` for a local module.

The string comes from the host's command line, environment or code. No verb, tool or served call reaches `embedder_from_spec`; `kernel_from_url` is its one caller (READ, `src/vfs/url.py:64`).

`SUPPORTED_EMBEDDER_SCHEMES` gains `langchain`. The help of `--embedder` (`src/vfs/command_line.py:98`) names the four schemes.

#### 14. A cached model loads with no request, from a version that closes its files

Decided 2026-12-25: the `embed-local` extra becomes `model2vec>=0.10`, and `uv.lock` moves to 0.10.0 by `uv lock --upgrade-package model2vec==0.10.0`. A plain `uv lock` could take the newest version. Of the versions looked at, 0.5.0, 0.9.0, 0.10.0 and 0.13.0, it is the first that closes the config file (READ and EXECUTED, [output](probes/part-3/what_the_library_leaves_open_output.md)). A warning filter was not chosen, because it would hide the same open file in a host's process. The lock stops at 0.10.0 because 0.13.0 adds a second compiled package, `model2vec-rs` (READ, its wheel's metadata); the range allows it.

The provider passes `force_download=False`. A cached model then loads offline, and a missing one is downloaded as before.

On a tiny model built in the probe, both versions gave the same vectors.

#### 15. The potion tests are deselected, with a reason, where the model is absent

Decided 2026-12-25: a marker `potion` is added to `pyproject.toml`: "reads minishlab/potion-base-8M from the local Hub cache". `pytest_collection_modifyitems` in `tests/conftest.py` deselects marked tests where the model is not cached, as it does for `programs`. The end of the run prints `<n> tests of minishlab/potion-base-8M were deselected: the model is not in the local Hub cache`. Under parallel workers the count travels as the count of tool writes does (`tests/conftest.py:234-251`), and the largest worker's figure is printed, because each worker collects every test.

Whether it is cached is asked of `huggingface_hub.try_to_load_from_cache` for `config.json`, `tokenizer.json` and `model.safetensors`, only where a collected test carries the marker. Nothing is downloaded or loaded. `huggingface_hub` comes only with an extra, so it is reached by `importlib.import_module` inside the lookup, as `static_model_loader` reaches model2vec. An `ImportError` there means not cached. Where model2vec is not installed the answer is no.

The four tests lose their `pytest.skip` branches and their setting of `HF_HUB_OFFLINE`, which decision 14 makes unneeded. `_embedders()` in `tests/ranking/test_harness.py` goes, and each case builds its own provider, so the hash case never touches potion.

If the pinned digest or the two potion baselines move under 0.10.0, they are recorded again in the same pull request, with the library version in the message.

## Cost

| What | Rides on | Arithmetic and bound |
|---|---|---|
| the rule of decision 3 | per verb call | one pass over the vector leg's entries, already in memory; no statement |
| a slow provider | per pass | from 256, at most 8 halvings, since 2^8 = 256; from OpenAI's 2,048, at most 11; from LangChain's 1,000, at most 9 |
| lost requests | per halving | at most `embed_concurrency`, 4, that time out together, and one canary |
| recovery after a passing timeout | per timeout | at worst from 1 text back to 256: 4,096 + 2,048 + ... + 64 and 64 more, about 8,200 requests over nine pages of 4,096, beside the 390,625 of a corpus |
| a provider held at 32 for good | per pass | 3,125,000 requests hold at most 14 failed raises, since their waits, 128 doubling, sum to 128 × (2^14 − 1) = 2,097,024 and the next would add as many again; each costs one wall, at most 4 requests and one canary, so about 28 minutes in all |
| a dead provider | per pass | at most `embed_concurrency` requests and one canary, so two walls: 4 minutes at the default, and up to 60 seconds and a third wall where the canary is told to wait |
| local requests at 256 | per corpus | 100,000,000 chunks make 390,625 requests with no network, and 3,125,000 slices |
| borrowed vectors | per page | at most 4,096 in memory; the same two chunked reads |

No statement is added, and none grows. No lock of the database is held longer: requests are made with no transaction open, as today. The lease of the pass is held while the provider is slow, as it is for a provider that answers.

## Left as it is

- **A single text that always times out** ends the pass at the same place each time, as today. A text is cut to the provider's input cap before it is sent, so one text is close to the least a provider can be asked. Recording it as refused would leave a file without a vector because of one slow minute.
- **A failure that is neither a timeout nor a refused input** ends the step as today, and the other batches of its page are still sent.
- **The passages shown** under the hash embedder, by decision 4.
- **The stored format.** No table, column or stamp changes. No index has to be rebuilt.
- **Hosted caps.** OpenAI stays at 2,048 inputs, and LangChain at 1,000 by default.
- **A provider that loses many requests whatever their size** may still end a pass early. The ceiling reaches one text, and one timeout among the single requests ends the pass with the `unavailable` warning. With timeouts drawn at random, one request in 100 ended all eight runs before half of 409,600 chunks was embedded. One in 400 ended none of eight, but ended four of eight over 4,096,000 chunks, though every canary was answered. One in 1,000 ended none at either size (EXECUTED, [output](probes/part-3/pace/what_timeouts_drawn_at_random_do_to_a_pass_output.md)). At 100,000,000 chunks, one in 400 will therefore end most passes early (INFERRED). Timeouts at a fixed period are kinder: one request in every 100 exactly ended no pass, and one in every 50 did (EXECUTED, [output](probes/part-3/what_a_pass_does_when_its_provider_recovers_output.md)). The vectors made are kept and the next rebuild goes on from there. Today the first timeout ends the step.

## Tests

Each is written first and seen failing. SQLite is the default leg. Tests that need Postgres take the file's own engine-leg fixture.

**The declaration.**
- `tests/embedding/test_provider.py::TestProtocol::test_every_provider_satisfies_the_seam` gains the expected `ranks_by_meaning` per provider: false for `hash` alone.
- `tests/embedding/test_provider.py::TestProtocol::test_an_object_that_does_not_declare_its_ranking_is_no_provider`.
- `tests/storage/database/test_vector_leg.py::TestRecords::test_a_storage_refuses_an_embedder_that_is_no_provider`.
- The doubles that stand for a model declare `True`: `ScriptedProvider`, `Scripted`, `PlantedProvider` and `_Capped` in `tests/test_manual_search.py`. Their subclasses inherit it.

**The rule in a search**, in `tests/storage/database/test_vector_leg.py`, class `TestVectorsWithoutMeaning`, on SQLite and on Postgres.
- `test_a_file_that_shares_no_word_is_not_answered`: four files, words of one; one row, and `legs["vector"]["hits"]` is 1.
- `test_a_query_no_file_shares_a_word_with_answers_nothing`: no row, success, no record.
- `test_the_vectors_still_reorder_the_files_the_words_found`: a planted provider that declares false; two files tie by words and the vectors decide.
- `test_a_file_not_yet_indexed_is_judged_alike`: one pending file with a word and one without, after a rebuild.
- `test_vectors_with_meaning_still_add_a_file`: the same planted provider declaring true adds the file.

**The rule over manuals**, in `tests/test_manual_search.py`.
- `test_vectors_without_meaning_add_no_manual` and `test_vectors_with_meaning_still_add_a_manual`.

**The slow provider**, in `tests/storage/database/test_embed.py`, class `TestSlowProviders`. `ScriptedProvider` gains a dial `answers_at_most`, over which it raises `TimeoutError`, and a dial that makes the canary fail. No test waits.
- `test_a_slow_provider_ends_with_every_chunk_embedded`: a cap of 256 and a limit of 32, one at a time, 1,024 chunks in pages of 512: sizes sent are 256, 128, 64, then 32 of 32; three canaries; `unembedded == 0`; no record.
- `test_batches_in_flight_together_lower_the_size_once`: four at once, a limit of 50: nothing smaller than 32 is sent, and at most four requests are lost at each size.
- `test_a_provider_that_answers_one_text_at_a_time_finishes`.
- `test_one_timeout_on_a_short_batch_does_not_hold_the_pass_small`: `EMBED_RAISE_AFTER` set to 4, a cap of 256, one at a time, 12 pages of 259 chunks, the second request times out: one canary, and the last page is sent as 256 and 3.
- `test_a_raise_that_fails_waits_twice_as_long_for_the_next`: the same setting, a cap of 4 and a limit of 2, one at a time, 200 chunks in pages of 10: the requests answered between one request of 4 and the next are at least 8, then 16, then 32.
- `test_a_batch_that_waited_is_cut_to_the_size_set_meanwhile`: two batches in flight, the first told to wait by `Retry-After` and the second timed out: the first is sent again in halves, and never whole.
- `test_a_batch_that_waited_is_not_sent_once_the_pass_has_ended`.
- `test_a_canary_told_to_wait_is_asked_once_more`: the pass goes on.
- `test_a_malformed_piece_keeps_its_siblings_vectors`: a batch is halved after a timeout and the first half answers one vector: the other half is stored. A second case halves a batch refused for its input, and its second half is malformed.
- `test_a_provider_that_answers_nothing_is_asked_once_more_and_left`: 4,096 chunks, four at once: at most four requests and one canary; `unavailable`, retryable.
- `test_one_text_that_times_out_ends_the_step`: a cap of 1: one request, no canary.
- `test_a_gateway_timeout_is_halved_and_one_with_retry_after_waits`: 408 and 504.
- `test_a_refused_text_does_not_lower_the_size`.
- `test_the_next_pass_starts_from_the_providers_cap`.
- `test_vectors_are_lent_from_one_page_to_the_next_and_not_held`: a spy on `embed_page` sees no more hashes than the page has, and a text repeated on a later page is sent once.
- `test_a_slow_provider_finishes_on_a_server`, the first of these on Postgres.
- `tests/embedding/test_provider.py::TestLocalBase::test_a_cancelled_batch_computes_no_further_slice`: `embed_batch` waits on the suite's `thread_gate`; the call is cancelled, the gate is opened, and one call of 32 was counted.
- `tests/embedding/test_provider.py::TestLocalBase::test_slices_join_in_order`: 70 texts, calls of 32, 32 and 6.
- `tests/test_manual_search.py::test_a_batch_of_manuals_that_timed_out_is_cut_smaller_on_the_next_run`, and `test_a_run_of_manuals_answered_whole_doubles_the_next_batch`.
- `tests/embedding/test_adapters.py::TestLangChain::test_a_host_may_name_a_smaller_batch`: 32 is held as `max_batch_inputs`, the default is 1,000, and 0 is refused.

**The name**, in `tests/embedding/test_spec.py`.
- `test_embedder_from_spec_resolves_scheme_to_provider` gains the `langchain` case, whose `model_id` equals the object form's.
- `test_a_factory_may_return_any_provider` and `test_a_bare_langchain_object_is_refused_naming_the_wrapper`.
- `test_a_malformed_or_missing_factory_is_refused`, one case for each row of the table in decision 13. The failures at import are a `KeyError`, a `SyntaxError`, a `ValueError` whose message is not repeated, an `ImportError` of two lines, a missing dependency named, and a module whose `__getattr__` raises. The case of the factory that raises holds that its message is not repeated.
- `tests/test_cli.py::test_a_factory_that_cannot_be_imported_exits_78_with_one_line`.

**The local model.**
- `tests/embedding/test_adapters.py::TestModel2Vec::test_a_saved_model_loads_and_leaves_no_file_open`: a tiny model is built and saved under `tmp_path`, then loaded by its folder through the provider. The suite's strict warning filter is the assertion. It needs no cache and is skipped only where model2vec is not installed.
- `tests/embedding/test_adapters.py::TestModel2Vec::test_a_named_model_is_loaded_without_forcing_a_download`: the loader is given `force_download=False`.
- `tests/test_suite_guards.py::test_a_potion_test_is_deselected_with_its_reason_where_the_model_is_absent`, and its twin where the model is present, both with the lookup replaced, beside the `programs` cases.

**Existing tests that change.** With the rule laid over `dev` by [a pytest plugin](probes/part-3/the_rule_as_a_pytest_plugin.py), 30 runs of single nodes were made. Three tests fail, beside the pins (EXECUTED, [output](probes/part-3/the_rule_as_a_pytest_plugin_output.md)). Others are read to change. Those of `TestTheLeg` are in `tests/storage/database/test_vector_leg.py`.
- `tests/storage/database/test_search.py::TestBudgets::test_an_unfinished_vector_judgement_records_the_wall` asks for words the index never saw and expects rows from the vectors alone. It takes a planted provider.
- `TestTheLeg::test_scores_stay_on_the_unit_scale_best_first` expects files that share no word. It takes a planted provider.
- `TestTheLeg::test_the_wide_rung_deepens_once_when_the_gate_starves_it` expects a file found by the hash alone. It takes a planted provider.
- `TestTheLeg::test_a_prelude_runs_before_the_statement` expects the vector leg's hits to be every file. It takes a planted provider (READ).
- `tests/embedding/test_adapters.py::TestModel2Vec::test_loading_by_name_goes_through_from_pretrained` and `_FakeStaticLoader` in `test_spec.py` accept `force_download`.
- `tests/embedding/test_provider.py::TestLocalBase::test_the_declared_caps` holds the name of the constant and passes; it gains the figure 256.
- `tests/storage/database/test_embed.py::TestStep::test_a_timeout_is_classified_and_the_rest_stays_null` passes unchanged: the canary times out too.
- `tests/fixtures/ranking/vfs_native/top10_hybrid.json` is recorded again. Two of its 40 queries move (EXECUTED). The `vector/hash` and `fused/hash` rows of `baselines.json` are recorded again. nDCG@10 of both rises. recall@50 of `fused/hash` falls from 0.7668 to 0.7656, since files that share no word are no longer listed (EXECUTED, [output](probes/part-3/what_the_hash_leg_adds_output.md)). No other baseline is touched.

## Scope

In:
- `src/vfs/embedding/`, every module.
- `src/vfs/storage/backends/database/embed.py`, `_embed_step` in `maintenance.py`, the `VectorLeg` type and the line before `_fuse` in `search.py`, and the check in `DatabaseStorage.__init__` in `backend.py`.
- `src/vfs/manual_search.py`: `rank_parts` and `ManualVectors`.
- `src/vfs/command_line.py`: the help of `--embedder`.
- `pyproject.toml` (the extra and the marker) and `uv.lock` (model2vec alone).
- The tests, doubles and fixtures named above, and `tests/conftest.py`.
- The documentation named below.

Out:
- The choice of tier, the walk of the vector index and the quality gate: part 5.
- The word leg's scores and its window: part 4.
- Which manuals a model with meaning may add: choice 11 of the plan.
- Changing an embedder's width on a store that has vectors: roadmap story E7, after 0.1.0.
- Holding potion in the cache of the CI machines, so that its tests run there: spec 10, which owns the release's workflows.
- Embedding at write time and any second bundled local model: not in 0.1.0.

## What the docs must say

- **`documentation/how-to/configure-an-embedder.md`**, new. It says what an embedder is for and that search works by words without one. It gives the four forms of the string in one table with what each installs, sends and needs. It shows `vfs serve --embedder model2vec`, `openai:...` and `langchain:...` as commands. It shows, in Python that runs offline, a host's own provider in full with `ranks_by_meaning`, and a factory. It says that the hash embedder is for trials and tests and adds no file. It says that SQLite has nothing to install and that Postgres needs `install_extensions` once. It says that a change of model needs a `rebuild`, what a slow provider does to a pass (smaller requests, which grow again as they are answered, and that a rebuild which still ends with the `unavailable` warning keeps what it embedded, so it is run again), that `embed_timeout_seconds` is the setting for the wait, and that fastembed is reached through LangChain. The factory it shows for fastembed passes `max_batch_inputs=32`, and the page says why: a model that computes in this process goes on with a batch that has timed out, so its batches must be small enough to finish. It says that the first use of a model2vec name downloads the model.
- **`documentation/how-to/read-a-search-answer.md`**, new. It shows one answer and reads it: rows, scores, regions, `legs`. It says that an empty answer with no record means that nothing matched. It has a table of the records a search may add, with what to do for each: `no_provider`, `stale_identity`, `embed_failed` and a truncated search. It says that under the hash embedder a region may hold no word of the query.
- Both pages join `documentation/navigation.json` after "Load a folder of files", and `PAGES` in `tests/documentation/test_page_fences.py`. The how-to folder then holds at most 16 children, counting the edge guide of part 7 and the folder `files-and-notebooks/` of part 8 of [the surface plan](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/plan.md), whichever lands first. Where the three guides of that folder already follow "Load a folder of files" in `navigation.json`, these two go after them.
- `documentation/reference/python-api/results.md`, in its part on `Ranking`: the reasons a record's `data["reason"]` may hold, and that the vector leg's `hits` counts what joined the answer.
- `documentation/reference/python-api/embedding.md`: the four schemes, `ranks_by_meaning`, `max_batch_inputs` of `LangChainEmbeddingProvider`, and links to the how-to page.
- `documentation/how-to/expose-over-mcp.md:217`: one sentence that names `langchain:` and links to the page.
- `README.md:119`: one sentence after "With no embedding provider configured" that gives `--embedder model2vec` as the way to turn meaning on. It is prose, because a Python fence would download a model when the README is tested.
- Docstrings: `embedding/__init__.py`, `provider.py` (the example class gains the member), `hashing.py`, `spec.py`, `langchain.py`, `model2vec.py`, `embed_page`, `_embed_step`, `VectorLeg`, `rank_parts` and `ManualVectors`.

`scripts/docs.sh check` is part of this part's gate.

## Earlier decisions this reverses

- The earlier choice of fastembed as the default local embedder. The roadmap records it with its proposed amendment at decision D20 (`context/standards/roadmap.md:1231`).
- E1's wish for a fence in the README that shows the opt-in, for the reason given above.
- E6's list of SQL Server and Oracle prerequisites. Neither engine is supported now.
- E1's skip of the potion test. It is deselected, as the plan rules.

## Not checked

- Nothing here was run with the real potion model. Its host is not reachable from the machine used. So it is not known whether the pinned digest holds under model2vec 0.10.0, or that the four tests then pass. Over random rows 0.9.0 and 0.10.0 gave the same bits for 64 texts (EXECUTED for [the review](reviews/part-3-spec-review.md), with no saved output).
- Versions of model2vec between 0.5.0 and 0.9.0, and 0.11 and 0.12, were not looked at. 0.13.0 was read and not run.
- No hosted provider was called. The timeouts were raised by a double.
- The rule was run through single tests and not the whole suite. More tests that count on a collision may exist.
- The figure of 32 texts a slice was chosen and not measured against a slow model.
- The CI leg for Python 3.15 was not run with model2vec 0.10.0. That leg installs every extra already (READ, `.github/workflows/test.yml:60`), and 0.10.0 is a pure wheel for Python 3.10 or later (READ, its metadata on PyPI).
- fastembed itself was not run through LangChain. A double that sleeps in its thread stood for it.
- `EMBED_RAISE_AFTER`, 64, was chosen on counts from the prototype, and not against a real provider. How often a real provider times out, and whether its timeouts come alone or in runs, was not measured.

## Choices to confirm

- **The passage rule** (decision 4). Side taken: a file keeps every passage. The other side drops passages the words did not rank, fails the recorded quality gate, and moves 30 of 40 pinned answers.
- **What a factory may return** (decision 13). Side taken: any `EmbeddingProvider`, and never a bare LangChain object. Accepting a bare one later, with a name in the string, adds to this and breaks nothing.
- **A dead provider ends the step after one canary** (decision 7). Side taken: yes. The other side goes on halving, and holds the pass for up to nine walls.
- **The size of a request rises again within a pass** (decision 6). Side taken: yes, after 64 answered requests, and twice as many after each raise that failed. The other side keeps the smaller size until the next pass, and leaves a healthy provider at one text a request after one stray timeout. The rule is inside vfs and can be changed later.
- **A small batch that times out lowers the size at once** (decision 6). Side taken: yes, one rule for every batch. The other side sends a batch no larger than the rung below once more at its own size, where the canary answered, before it lowers anything. It ends fewer passes early where timeouts are rare and random (EXECUTED for [the review](reviews/part-3-spec-review.md), with no saved output), and costs a slow provider one more wall for each such batch. It is inside vfs and can be added later.
- **`LangChainEmbeddingProvider` gains `max_batch_inputs`** (decision 9). Side taken: a keyword with today's 1,000 as its default. The other side lowers the default for every LangChain object, and a hosted one then sends about 31 times as many requests.
- **Tool manuals are also cut smaller after a timeout** (decision 11). Side taken: yes. The plan names only the join of the legs in that module.
- **The floor of model2vec is 0.10** (decision 14). Side taken: yes. The other side keeps 0.5 and hides the warning in the tests.
- **`ranks_by_meaning` is required** (decision 1). Side taken: yes, with a plain refusal. A default of true would let a host's own hash bring the fault back unseen.

## One line

An embedder is named in one string, a slow one finishes, and one that hashes words may reorder what the words found and never add to it.
