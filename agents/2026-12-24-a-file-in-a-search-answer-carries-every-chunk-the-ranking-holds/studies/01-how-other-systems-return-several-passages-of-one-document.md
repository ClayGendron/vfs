# Grouped search caps the passages of a document almost everywhere, and every system that drops that cap keeps one bound over the whole answer

This study asks what a retrieval system returns when several passages of one document rank well, how it bounds that, and what it lets a caller set. The answer has four parts. Search engines and vector stores that group by document cap the passages in each group, and three is the commonest default. Systems without a cap for each document exist and are in production use: zoekt, Sourcegraph, and the grep tools given to agents. Each of those bounds the total instead, by a count of matches or passages, by bytes, or by both. No system studied ships neither bound as its default, except zoekt as a library, where the caller is expected to set the display limits. In nearly every grouped search the document keeps the score of its best passage, whatever the number of passages it carries.

READ means read in a file or a published page, cited by path and line at the commit in section 2, or by address. READ (search summary) means that the page itself could not be opened from this machine and that the claim rests on a web search engine's summary of it; it is weaker evidence. EXECUTED means a command was run and its output is quoted. INFERRED means reasoning from what was read.

## 1. The answer

- **A cap for each document is the norm in grouped search.** Elasticsearch, OpenSearch, Qdrant and Vespa's examples use three. Weaviate and Milvus make the caller choose, and Milvus gives one unless asked for more.
- **Where no cap for each document exists, a total bound does.** Zoekt cuts the answer at a total of matches. Gemini CLI, opencode and deepagents cut at 100, 100 and 1,000 matches, and the last two also cut at a size in bytes or characters.
- **Groups are ordered by their best passage.** Qdrant, Weaviate, Elasticsearch, Vespa, Lucene and Milvus all do this by default. The sum and the mean are options in Milvus and in nested queries.
- **Passages inside a group come in one of two orders.** Search engines give them best first. Highlighters and grep tools choose by score or by arrival and then print in document order.
- **Joining touching passages is common where text is shown to a reader or a model, and absent where hits are rows.** Zoekt, Lucene's highlighter, Haystack and deepagents join. The vector stores do not.
- **The measured case for changing the score is weak for lexical search.** The best passage is the baseline that the sum did not beat on the standard collections. An average of the top three helped dense retrieval in one patent study.

## 2. Sources, commits and licences

READ, from each clone's log and licence file on 2026-12-24. The clones that were already on the machine were fetched and compared with the upstream default branch; none was dirty. Elasticsearch, Milvus and LanceDB had moved and were checked out at the new commit. All clones are shallow, and several are partial checkouts. No code was copied.

| Clone | Commit, date | Licence |
|---|---|---|
| elasticsearch (partial) | 819fbaa8, 2026-12-24 | AGPL-3.0, SSPL or ELv2 |
| OpenSearch (partial) | 4e852f8, 2026-12-23 | Apache-2.0 |
| lucene | 022ac71, 2026-12-23 | Apache-2.0 |
| tantivy | 472077a, 2026-12-23 | MIT |
| qdrant | 59dc45d, 2026-12-21 | Apache-2.0 |
| milvus (partial) | f97bb5e, 2026-12-24 | Apache-2.0 |
| milvus-docs (partial) | a69e693, 2026-12-24 | Apache-2.0 |
| weaviate | 734db69, 2026-12-22 | BSD-3-Clause and the Weaviate licence |
| lancedb | cbb4d9e, 2026-12-24 | Apache-2.0 |
| zoekt | 5405482, 2026-12-21 | Apache-2.0 |
| sourcegraph-public-snapshot (`sgp`, partial) | c864f15, 2024-08-22 | Sourcegraph Enterprise; an archived snapshot |
| llama_index | 84453fa, 2026-12-21 | MIT |
| haystack | 604d296, 2026-12-23 | Apache-2.0 |
| langchain | 5abfa68, 2026-12-23 | MIT |
| continue | 5522c6f, 2026-07-20 | Apache-2.0 |
| gemini-cli | 6506765, 2026-12-23 | Apache-2.0 |
| opencode | da459356, 2026-12-24 | MIT |
| deepagents | 585440d, 2026-12-23 | MIT |
| ripgrep | 496a9db, 2026-12-23 | MIT or Unlicense |
| pyserini | 9bf6b0f, 2026-12-19 | Apache-2.0 |
| SIGIR19-BERT-IR | 4b418af, 2020-01-03 | BSD-3-Clause |
| PARADE | f330f12, 2020-12-03 | Apache-2.0 |
| capreolus | 789288c, 2023-04-07 | Apache-2.0 |

Published documentation and interface definitions, read from the publisher's own repository because the web pages could not be opened:

| Repository | Commit, date | Licence |
|---|---|---|
| vespa-engine/documentation (`vespa-documentation`) | 1a792a6, 2026-12-23 | no licence file; the published documentation only |
| qdrant/landing_page | cd32423, 2026-12-23 | no licence file; the published documentation only |
| gleanwork/open-api (`glean-open-api`) | 935c080, 2026-12-24 | no licence file; the published interface definition only |
| Azure/azure-rest-api-specs (partial) | ffb6f3e5, 2026-12-24 | MIT |
| MicrosoftDocs/m365copilot-docs (partial) | 05bb80f, 2026-12-17 | CC BY 4.0 for the text |
| microsoftgraph/microsoft-graph-docs-contrib (partial) | a1634c2b, 2026-12-24 | CC BY 4.0 |
| googleapis/googleapis (partial) | 172e646, 2026-12-22 | Apache-2.0 |

The Vespa documentation, Qdrant documentation and Glean clones carry no licence file and were deleted from the machine after the study, as the repository's rule asks. Two paper repositories without a licence, `castorini/birch` and `crystina-z/MaxP-Reproduction`, were deleted too, and nothing here rests on them.

Papers known only through a search summary: [Dai and Callan, SIGIR 2019](https://arxiv.org/pdf/1905.09217), [Lin, Nogueira and Yates, the text-ranking survey](https://arxiv.org/pdf/2010.06467), [Zhang, Yates and Lin, ECIR 2021](https://cs.uwaterloo.ca/~jimmylin/publications/ZhangXinyu_etal_ECIR2021.pdf), [PARADE](https://arxiv.org/pdf/2008.09093), [Birch, EMNLP 2019](https://aclanthology.org/D19-1352/), [DAPFAM](https://arxiv.org/pdf/2506.22141), [OP-RAG](https://export.arxiv.org/pdf/2409.01666), [Stronger Baselines for RAG](https://arxiv.org/pdf/2506.03989v2) and [a study of document order](https://export.arxiv.org/pdf/2505.21870).

## 3. The comparison

Each cell is READ; the evidence with line numbers is in sections 4 to 6. "None" means that no such control was found in the files read.

| System | Passages for one document | Total bound | Order of documents | Order inside a document | Joins touching passages | Caller sets |
|---|---|---|---|---|---|---|
| Elasticsearch, OpenSearch `inner_hits` | 3, at most 100 | documents × size | best hit | score | no | size, sort |
| Elasticsearch highlighter | 5 fragments; 1 for semantic text | documents × fragments | not its concern | position, or score on request | no | count, length, order |
| Lucene grouping | 1 | groups × limit | best hit | score, or any sort | no | both limits, both sorts |
| Lucene unified highlighter | a required count | documents × count | not its concern | position | yes, contiguous ones | count, sort, scorer |
| Vespa grouping | 10 | 10,000 groups and hits, else refused | best hit | rank score | no | `max` at each level |
| Vespa chunk selection | 3 in every example | documents × chosen chunks | any expression | not studied | no | any expression |
| Qdrant groups | 3 | groups × size | best hit | score | no | `limit`, `group_size` |
| Weaviate `groupBy` | caller's number | groups × objects | best hit | score | no | both numbers |
| Milvus grouping | 1, at most 10 | groups × size; optional ceiling on entries | best, sum or mean | score | no | size, strictness, scorer |
| Zoekt | **none** | matches and files, both optional | best chunk, or BM25 over the file | score, then position | yes | both totals, context lines |
| Sourcegraph search | **none** | total matches | from zoekt | from zoekt | from zoekt | total |
| Sourcegraph Cody context | 1 | 12 code and 3 text files | from zoekt | one only | does not apply | both counts |
| LangChain parent retriever | the whole parent | top-k over chunks | first hit | does not apply | replaced by the parent | k |
| LlamaIndex auto-merging | **none** | top-k over chunks, 2 by default | mean score after a merge | score | replaced by the parent past half | k, ratio |
| Continue codebase tool | **none** | 25 chunks, or half the context window | file path | not set by score | no | count |
| Gemini CLI grep | optional | 100 matches | arrival | line number | no | both |
| opencode grep | **none** | 100 matches and 50 KiB | arrival | arrival | no | total |
| deepagents grep | **none** | 1,000 matches and 80,000 characters | path | line number | yes | total |
| Google Discovery Engine | 5 answers; a count of segments | documents × count | not studied | not studied | adds up to 3 neighbours | counts, neighbours |
| Azure AI Search knowledge base | none in the interface | documents, and tokens of output | not stated | not stated | not stated | both |
| Microsoft 365 Copilot Retrieval | contradictory, see 6.3 | 25 documents | unordered | unordered | not stated | documents only |
| Glean search | a list, no count control | characters a snippet, as a hint | not stated | position field given | not stated | snippet size |

## 4. Search engines and vector stores

### 4.1 Elasticsearch and OpenSearch

READ. `collapse` keeps the top document for each key, and `inner_hits` expands each key into several (`elasticsearch/docs/reference/elasticsearch/rest-apis/collapse-search-results.md:11`). The documentation gives the default: "By default the top three matching hits are returned", sorted by score (`retrieve-inner-hits.md:61-65`). The constant is 3 in both projects (`elasticsearch/server/src/main/java/org/elasticsearch/index/query/InnerHitBuilder.java:52`, `OpenSearch/server/src/main/java/org/opensearch/index/query/InnerHitBuilder.java:159`).

READ. The hard limit is 100, and the source gives the reason: it "is defensive for the reason that the number of inner hit responses and number of top hits buckets returned is unbounded" (`elasticsearch/server/src/main/java/org/elasticsearch/index/IndexSettings.java:162-173`; the same words at `OpenSearch/.../index/IndexSettings.java:296-307`). A larger request is refused, not trimmed (`InnerHitContextBuilder.java:41-53`).

READ. The passages of a collapsed group are fetched by one more query for each group and each `inner_hits` definition (`ExpandSearchPhase.java:89-115`), and the documentation warns that this "can significantly slow your search" (`collapse-search-results.md:146`). INFERRED: part of the cap there pays for a fetch design that costs one query a group. A system that already holds the ranked chunks in memory does not carry that cost.

READ. A nested query lets the caller choose how passages score the parent: the mean by default, or the best, the sum or the lowest. A nested vector query accepts only the best (`docs/reference/query-languages/query-dsl/query-dsl-nested-query.md:74-90`).

READ. The highlighter returns 5 fragments of 100 characters by default (`HighlightBuilder.java:64-66`), in the order they appear in the field unless `order` is `score` (`highlighting-settings.md:109-112`). The highlighter for semantic text returns chunks. It takes the best by score, cuts to the count, and then sorts the kept ones by position unless score order was asked for (`x-pack/plugin/inference/.../highlight/SemanticTextHighlighter.java:79-99`). The newer `TOP_SNIPPETS` function takes a count of snippets and of words, and defaults to score order (`docs/reference/query-languages/esql/_snippets/generated/x-pack-esql/functions/functionNamedParams/top_snippets.md`).

### 4.2 Lucene and tantivy

READ. The grouping module gives one document a group by default, and both the order of groups and the order inside a group are relevance (`lucene/lucene/grouping/src/java/org/apache/lucene/search/grouping/GroupingSearch.java:51-55`). The block join scores a parent by the mean, best, sum or lowest of its children (`join/src/java/org/apache/lucene/search/join/ScoreMode.java`).

READ. The unified highlighter holds a priority queue of `maxPassages` best passages and evicts the lowest (`highlighter/.../uhighlight/FieldHighlighter.java:141-152`, `:212-219`). It then sorts the survivors by start offset (`FieldHighlighter.java:196-198`, `UnifiedHighlighter.java:119`). The formatter puts an ellipsis between two passages only when they are not contiguous (`DefaultPassageFormatter.java:66-69`).

READ. Tantivy's snippet generator returns one best fragment of at most 150 characters (`tantivy/src/snippet/mod.rs:70`, `:250-254`). EXECUTED: a search of `tantivy/src` for "collapse" and "group_by" found aggregation and facet code only, and no collector that groups hits.

### 4.3 Vespa

READ. Vespa keeps all chunks of a text in one document, so it ranks documents and then chooses chunks. Its documentation names the problem directly. Returning every chunk of a long document "decreases quality, or may make the context window infeasibly large", and the traffic raises latency for other queries (`vespa-documentation/en/rag/working-with-chunks.html:224-232`). The cure is "layered ranking": a rank expression names the chunks to return. Every example read uses the best three (`working-with-chunks.html:283`, `en/learn/tutorials/rag-blueprint.md:202`, `:243`, `:274`).

READ. The two examples score the document differently. One ranks it by the sum of its chunk scores (`working-with-chunks.html:287`). The tutorial's learned model takes both the best chunk's score and the mean of the top three as inputs (`rag-blueprint.md:1023`, `:1305`). The same guide says that closeness and text features rank "mostly based on the text having the single best match", and that a measure of the whole text is "sometimes" also useful (`working-with-chunks.html:213-219`).

READ. The grouping language has the most explicit total bound found. Ten groups and ten hits a group are the defaults (`en/reference/api/query.html:1784-1812`). `grouping.globalMaxGroups`, 10,000 by default, limits "the total number of groups and document summaries a query may produce", and a query that could exceed it is refused before it runs (`query.html:1816-1830`). A query with no `max` and no default is refused as an "unbounded result", with denial of service named as the risk (`en/querying/grouping.html:795-800`). A caller may write `max(inf)` for one level (`grouping.html:625`).

### 4.4 Qdrant, Weaviate, Milvus and LanceDB

READ. Qdrant defaults to 10 groups of 3 (`qdrant/lib/collection/src/operations/universal_query/collection_query.rs:57-59`). A best group that is not full is topped up by further queries, at most five to find groups and five to fill them (`lib/shard/src/grouping/driver.rs:7-8`). Groups are sorted by their best hit and the hits inside are sorted too (`lib/shard/src/grouping/aggregator.rs:193-217`; stated for callers at `landing_page/qdrant-landing/content/documentation/search/search.md:468`). The documentation gives a document split into chunks as the use (`search.md:364`). A very large `group_size` is accepted, and only the memory reserved in advance is limited (`aggregator.rs:14-17`, `:38-41`).

READ. Weaviate walks the ranked objects once, adds each to its group until `ObjectsPerGroup`, and opens no new group past the number asked for (`weaviate/usecases/traverser/hybrid_group_by.go:51-75`). The order of groups is therefore the order of first appearance, which is the order of the best hit. The merge over shards sorts groups by their smallest distance (`adapters/repos/db/group_merger.go:52-76`).

READ. Milvus returns one entity a group unless `group_size` is set, and by default allows at most 10 (`milvus-docs/site/en/userGuide/search-query-get/grouping-search.md:33`, `milvus/pkg/util/paramtable/quota_param.go:1559-1566`). `limit` counts groups, so 20 groups of 3 can return 60 entities (`grouping-search.md:870`). A separate ceiling on result entries, queries × limit × group size, refuses a search that exceeds it; it ships disabled (`component_param.go:3570-3578`). In hybrid search a caller chooses best, sum or mean as the group's score, and best is the default (`internal/util/function/chain/operator_group_by.go:34-44`, `rerank_builder.go:327-330`). The sum is taken after the group is cut to `group_size` (`operator_group_by.go:370-391`).

READ. Milvus also stores chunks as elements inside one entity. A search over elements returns each matching chunk as its own hit, and the same entity can appear many times (`basic-vector-search-with-structarray.md:750-759`). The bound is then `limit` over chunks.

EXECUTED. A search of the LanceDB Python, Rust and TypeScript sources for a group-by or group size on search found none; the matches belong to materialized views, table statistics and data loading. INFERRED: a LanceDB caller gets rows of chunks and groups them itself.

## 5. Code search and the tools agents call

### 5.1 Zoekt, the closest precedent for the requested shape

READ. A zoekt result is a list of files. Each file carries every chunk that matched, with no limit for each file (`zoekt/api.go:67-70`, `index/eval.go:339-369`). Two options bound the answer after sorting: `MaxDocDisplayCount` on files and `MaxMatchDisplayCount` on matches over all files (`api.go:1088-1093`). Neither has a default (`api.go:1130-1139`). A larger limit on work stops a search after 100,000 matches in a shard and ten times that in all, so that "overly broad searches don't crash the machine" (`api.go:1131-1138`).

READ. The total is spent from the top. The truncator walks the files in rank order and gives each file everything it has until the limit is used up. The file that crosses it is cut, and the files after it are dropped (`index/limit.go:69-85`, `:89-150`).

EXECUTED. A small program called zoekt's exported `SortAndTruncateFiles` on three files with 60, 5 and 5 chunks, in that order of score. It shows what a total alone does when one file is dense:

```
MaxMatchDisplayCount=0: a.go=60 b.go=5 c.go=5
MaxMatchDisplayCount=10: a.go=10
MaxMatchDisplayCount=50: a.go=50
MaxMatchDisplayCount=65: a.go=60 b.go=5
```

READ. Chunks inside a file are sorted by score, with ties broken by position (`index/contentprovider.go:1003-1012`). Matches whose lines would overlap or touch once context is added become one chunk (`contentprovider.go:501-553`). The merged chunk keeps every match range, and takes the score and the line number of its best line (`index/score.go:40-100`).

READ. The file's score has two forms. The default takes the best chunk and adds signals of the file (`score.go:360-380`). The BM25 form "ignores the individual LineMatch and ChunkMatch scores, instead calculating a score over all matches in the file" (`score.go:403-405`). INFERRED: the second form is document BM25 computed from the whole file's term counts. It is not a sum of chunk scores, and it normalizes by file length.

### 5.2 Sourcegraph

READ. Sourcegraph limits a result set by total matches, walks the files in order, and marks the file it cut with `LimitHit` (`sgp/internal/search/result/file.go:187-211`). It asks zoekt for a number of files and leaves the display limit on matches unset (`internal/search/types.go:187-209`).

READ. Its context service for the Cody assistant made the opposite choice. "To provide some context variety, we just use the top-ranked chunk (the first chunk) from each file match" (`cmd/frontend/internal/codycontext/context.go:421-424`), from 12 code files and 3 text files (`internal/search/codycontext/job.go:21-22`). This is the one place found where a team with uncapped file results narrowed them on purpose for a language model. The reason given is variety, and no measurement is cited.

### 5.3 Grep tools given to agents

READ. ripgrep has a limit for each file and none for the total (`ripgrep/crates/core/flags/defs.rs:4261`). The tools built on it reverse that.

READ. Gemini CLI's tool stops at 100 matches in all by default (`gemini-cli/packages/core/src/tools/constants.ts:6`, `ripGrep.ts:530-535`). `max_matches_per_file` is optional and unset. Its description tells the model to use it "to prevent being overwhelmed by repetitive matches in large files" (`definitions/__snapshots__/coreToolsModelSnapshots.test.ts.snap:273-290`). Matches are grouped by file and sorted by line, and the header says when the results were limited (`grep-utils.ts:26-43`, `:198-206`).

READ. opencode stops at 100 matches and also at 50 KiB of output (`opencode/packages/core/src/filesystem.ts:68`, `tool-output.ts:15`). It shows only whole matches, and ends with a note that says how many are shown and suggests a narrower path or pattern (`tool/plugin/grep.ts:54-75`).

READ. deepagents stops at 1,000 matches in all and lets the model change that for each call (`deepagents/libs/deepagents/deepagents/middleware/filesystem.py:2019`, `:2040-2047`). The text is cut again at about 20,000 tokens, counted as 80,000 characters (`backends/utils.py:243`, `:864-878`). When context is asked for, lines that overlap or touch are printed as one block (`backends/utils.py:1273-1296`). When the search stops early the reply says the matches are "valid but incomplete" and how to see the rest (`filesystem.py:1159-1163`).

## 6. Retrieval frameworks and hosted search

### 6.1 Frameworks

READ. The frameworks take the top k chunks over the whole corpus first, and only then look at which document each came from. The bound is k over chunks, and one document may hold all k. LangChain's parent retriever keeps the order of the first hit of each parent and returns the parent's whole text once (`langchain/libs/langchain/langchain_classic/retrievers/multi_vector.py:105-113`). The number of matching chunks changes nothing in the output.

READ. LlamaIndex replaces chunks by their parent when more than half of the parent's children were retrieved, and gives the parent the mean of their scores (`llama_index/llama-index-core/llama_index/core/retrievers/auto_merging_retriever.py:39`, `:87-116`). It also fills a gap of one chunk between two retrieved neighbours (`:139-163`). Haystack's version has the same half threshold (`haystack/haystack/components/retrievers/auto_merging_retriever.py:74`, `:182-184`). LlamaIndex retrieves 2 chunks by default (`constants.py:12`).

READ. Haystack's sentence window adds three neighbours on each side of a hit, and joins their text without repeating the overlap (`sentence_window_retriever.py:88`, `:121-149`). Its grouping ranker puts the chunks of one document together and can sort them by position, because "proper organization of documents helps improve the efficiency and performance of subsequent processing by an LLM" (`rankers/meta_field_grouping_ranker.py:15-26`). It returns every document it was given.

READ. Continue's codebase tool returns the smaller of 25 chunks and half the model's context at 512 tokens a chunk. It sorts them by file path and does not join neighbours (`continue/core/context/retrieval/retrieval.ts:9`, `:34-39`, `:105-128`). It removes only chunks with the same path and lines (`util.ts:4-12`).

### 6.2 Azure AI Search and Google

READ. Azure's semantic answers are a list for the whole answer, one by default, with a count, a confidence threshold of 0.7 and a maximum length in characters that the caller can set. Captions are attached to each result document, with a length the caller can set and no count (`azure-rest-api-specs/specification/search/data-plane/Search/models-index.tsp:359`, `:370`, `:1540-1542`). The interface for agents, knowledge base retrieval, has no control for each document. It bounds the output by documents and by tokens: `maxOutputDocuments` and `maxOutputSizeInTokens` (`models-knowledgebase.tsp:137-143`).

READ. Google's Discovery Engine returns at most five extractive answers a document, and a number of longer extractive segments that the caller sets. Each segment can bring neighbours before and after it (`googleapis/google/cloud/discoveryengine/v1/search_service.proto:604-653`). READ (search summary): the segment limit is 10 and the neighbour limit is 3. A second mode returns chunks as the results, each with up to three neighbours on either side (`search_service.proto:656-685`).

### 6.3 Microsoft Graph, Microsoft 365 Copilot and Glean

READ. Microsoft Graph search collapses results by a property with a limit the caller must state, from 1 to 32,767, and the ranking is kept (`microsoft-graph-docs-contrib/concepts/search-concept-collapse.md:26-28`, `:74`). A hit has one `summary` string (`api-reference/v1.0/resources/searchhit.md:27`).

READ. The Copilot Retrieval interface returns documents, at most 25, each with a list of extracts that carry their own scores (`m365copilot-docs/docs/api/ai-services/retrieval/copilotroot-retrieval.md:77`, `:150-190`). The documentation disagrees with itself on the count. The reference says "Currently, only one text snippet is extracted" (`resources/retrievalhit.md:27`), and the examples show two in each document. The results and extracts are unordered, and callers are told to send all of them to the model and not to lower the limit unless tokens require it (`overview.md:80-81`).

READ. A Glean result has a list of snippets, each with a field for its place in the document's text. `maxSnippetSize` is a hint in characters, and a flag asks for longer content for a language model (`glean-open-api/source_specs/client_rest.yaml:5029-5033`, `:5457-5459`, `:3811-3813`, `:9534-9537`). No control for the number of snippets was found.

## 7. What was measured about the score of a document

READ. The three classic rules are the first passage's score (FirstP), the best passage's (MaxP) and the sum over all passages (SumP). The authors' own script holds the last two (`SIGIR19-BERT-IR/tools/bert_passage_result_to_trec.py:50-60`). A later library adds the mean and takes the best as its default (`capreolus/capreolus/reranker/TFBERTMaxP.py:76-85`, `:123`).

| Rule, Robust04, nDCG@20 | Title queries | Description queries |
|---|---|---|
| FirstP | 0.444 | 0.491 |
| MaxP | 0.469 | 0.529 |
| SumP | 0.467 | 0.524 |

- READ (search summary): the table is from Dai and Callan, as repeated in the text-ranking survey. The best passage wins, and the sum is close behind.
- READ (search summary): Zhang, Yates and Lin repeated the comparison, found a larger gap between the best passage and the sum than first reported, and found the best passage ahead of the first, the sum and the mean on both Robust04 and GOV2.
- READ (search summary): a study of learned sparse retrieval on long documents calls the sum "inherently biased" toward longer documents. DAPFAM says the same of the sum over patent families.
- READ (search summary): DAPFAM, a patent collection, reports that the mean of the top three steadies dense retrieval when a document has several good passages. It reports that the best passage is safer against many neutral passages, and names BM25 as such a case. Its numbers were not seen.
- READ (search summary): Birch adds a weighted sum of a document's few best sentences to the first-stage score, and argues that a small number of top sentences is enough. READ: the library version learns the weights of the top three (`capreolus/capreolus/reranker/birch.py:42-47`, `:135`).
- READ: PARADE combines passage representations inside the model and reports nDCG@20 of 0.5399 against 0.4931 for BERT-MaxP (`PARADE/README.md:119-136`). The run names show an ELECTRA model against a BERT model, so the gap is not due to the combining alone. It is a trained reranker, and it does not apply to adding up BM25 scores.

READ. Pyserini publishes the lexical case, BM25 over whole documents against BM25 over segments with the best segment kept. It is the nearest published measurement to a chunk index ranked by its best chunk. All rows are MS MARCO documents. The best segment is ahead in seven of the nine rows, and behind by at most 0.0011 in the other two.

| Collection and measure | BM25, whole document | BM25, best segment | Source in `pyserini/pyserini/2cr/` |
|---|---|---|---|
| v1, development queries, RR@100, tuned | 0.2767 | 0.2756 | `msmarco-v1-doc.yaml:14`, `:86` |
| v1, development queries, RR@100, default | 0.2299 | 0.2684 | `msmarco-v1-doc.yaml:50`, `:122` |
| v1, TREC 2019, nDCG@10, tuned | 0.5233 | 0.5389 | `msmarco-v1-doc.yaml:25`, `:97` |
| v1, TREC 2019, nDCG@10, default | 0.5176 | 0.5302 | `msmarco-v1-doc.yaml:61`, `:133` |
| v1, TREC 2020, nDCG@10, tuned | 0.5061 | 0.5213 | `msmarco-v1-doc.yaml:36`, `:108` |
| v1, TREC 2020, nDCG@10, default | 0.5286 | 0.5281 | `msmarco-v1-doc.yaml:72`, `:144` |
| v2, TREC 2021, nDCG@10, default | 0.5116 | 0.5776 | `msmarco-v2-doc.yaml:34`, `:90` |
| v2, TREC 2022, nDCG@10, default | 0.2993 | 0.3618 | `msmarco-v2-doc.yaml:45`, `:101` |
| v2, TREC 2023, nDCG@10, default | 0.2946 | 0.3405 | `msmarco-v2-doc.yaml:56`, `:112` |

READ. Those runs fetch 10,000 segments to report 1,000 documents (`msmarco-v1-doc.yaml:77`), ten segments for each document wanted, and keep the first hit of each document (`output_writer.py:61-75`). No published run was found that sums BM25 over the best few segments.

READ (search summary). On the order in which passages reach a language model, two papers found that putting the chosen passages back in document order matched or beat relevance order: OP-RAG, and "Stronger Baselines for RAG". A third reported that the order "does not matter a lot". OP-RAG also reports that answer quality rises and then falls as more chunks are added.

## 8. What this says for vfs

These are findings about which shapes the evidence supports. All of section 8 is INFERRED from sections 4 to 7 and from the figures in the work's brief: at most 2,048 characters a chunk, and a lexical depth of 1,000 chunks.

**The total bound when no file has a cap.** The requested shape has direct precedent in zoekt, Sourcegraph and the agents' grep tools, and each of them holds a total. Three forms of total were found.

| Form | Who uses it | What it does to a dense file |
|---|---|---|
| Top k chunks over the corpus, then group | LangChain, LlamaIndex, Continue, Google's chunk mode | the file keeps what it won; a file whose best chunk is past k disappears |
| Spend a total from the first file down | zoekt, Sourcegraph | the first file can take it all, as the run in 5.1 shows |
| A limit on the size of the text | opencode, deepagents, Azure knowledge base | the same as the form it cuts; it protects the reader's context |

The number of files asked for is not a bound on text once the cap goes. Three chunks a file at ten files is at most 30 chunks, or about 61,000 characters. A thousand chunks is about two million characters, and about 500,000 tokens at four characters a token. The totals that agent tools ship are far lower: 100 matches, 50 KiB, or 80,000 characters. Fifty KiB is 25 full chunks.

A total cut from the bottom of one global ranking of chunks removes the weakest chunks first, wherever they are. A total spent from the first file down removes whole files. No system studied reserves the best chunk of each file and spends the rest by global rank. That combination would keep the number of files a caller asked for, but it has no precedent here. Every agent tool that cuts also says so in its reply, and most say what to do next.

**The order of chunks inside a file.** Both orders are well supported, for different readers. Best first is the order of the grouped search engines and of zoekt, and it lets a reader stop early. Document order is the order of highlighters and grep tools, and has some support for text read by a model. In the systems that print in document order, the choice is by score and the sort comes after the cut. With line bounds and a score on each region, either order can be rebuilt from the other. With line bounds alone, only document order can.

**Joining adjacent chunks.** Joining is normal where text is shown, and it matters more without a cap, since five chunks of one file are more often neighbours than three are. The evidence supports three details from zoekt and Haystack: join only spans that overlap or touch, do not repeat overlapping text, and give the joined span the best score of its parts. A joined span is no longer one chunk, so a size limit counted in chunks stops describing it. Zoekt meets this by counting matches and not chunks. The vector stores return chunks as stored, so leaving them unjoined is also a normal choice.

**The file's score.** The evidence does not support a change. The best passage is the default for ordering groups in all six grouped search systems read. It beat the sum in the published comparisons, and the sum favours long files. Carrying more chunks and scoring by more chunks are separate decisions: Qdrant, Weaviate and zoekt's default all carry many and score by one. The case for a mean of the top three is one dense patent study, whose authors prefer the best passage for BM25. A change would need its own measurement on vfs's own judged collections.

**What a caller sets.** Most systems with groups expose two numbers, the groups and the passages in each. Systems without a cap for each group expose the total. Gemini CLI exposes both, with the total on by default and the limit for each file off. That is the closest match to "no cap by default" that still gives a caller a way to ask for variety. The choice of best, sum or mean is exposed by Milvus and by nested queries, and is not exposed by any agent tool read. The cap for each file is also the one tool used for variety: Sourcegraph's context service takes one chunk from each file of an uncapped result for that reason.

## 9. Not checked

- arxiv.org and learn.microsoft.com could not be reached from this machine (host outside the allowed network). No paper was opened. Every paper finding rests on a search summary, and the numbers in the Robust04 table should be checked against the paper before they are cited elsewhere.
- The tables of Zhang, Yates and Lin, of Birch and of DAPFAM were not seen. Only the direction of their findings was.
- FiRA, a set of passage judgments for the TREC 2019 documents, was found and its counts of relevant passages in a document were not. How often a relevant document holds more than three relevant passages is therefore not known from this study.
- The older passage-retrieval work (Callan 1994, Hearst and Plaunt 1993, Kaszkiel and Zobel 2001) is not cited for any result, because only later descriptions of it were found.
- The order in which Vespa returns the chosen chunks of an array was not read in its source.
- Elastic's and OpenSearch's behaviour was read in source and documentation, and no server was run. The same holds for Qdrant, Milvus, Weaviate and Vespa. The only run is the zoekt one.
- Sourcegraph is read at its last public snapshot of August 2024. The present product may differ.
- The public MCP tools of Glean, Microsoft and Google were not read; only their search interfaces were.
- Closed agent tools (Cursor, GitHub Copilot, Claude Code) were not studied, because no source was read for them.

## 10. One line

Uncapped passages for each file is an established shape, and the systems that ship it keep a total bound over the answer, order files by their best passage, and say when the answer was cut.
