# The missing pages exist and every exported name has a docstring

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was reviewed twice on 2026-12-25; every finding of [the review](reviews/part-8-spec-review.md) is answered in the text. Nothing is built. It is part 8 of [the plan](plan.md), which is spec 10 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), and it holds what is left of the stories X3 and X4 of [the roadmap](../../context/standards/roadmap.md). Its sources are [the docstrings spec](../2026-11-21-docstrings-and-words-follow-the-rules/spec.md) and [the binary bodies spec](../2026-11-25-binary-bodies-are-documented-on-the-docs-site/spec.md). It rests on [part 7](part-7-every-page-and-example-runs-or-says-why-not-and-the-older-docs-tree-is-gone.md), whose test runs its pages, and on [part 2 of the search plan](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/part-2-the-index-of-a-mount-is-built-with-one-call-from-either-face.md), whose `fs.rebuild` and `fs.refresh` its pages call.

## The outcome wanted

A person with a folder of PDFs, a notebook or a nightly export finds one page for each on the docs site. The code on it runs.

A person who hovers over any name `vfs` exports, or calls `help()` on it, reads at least one sentence that says what it is. A verb that stands on several faces has one full contract, and each other place says in one line what the verb does and where the contract is. On the site that line is a link.

The glossary holds the fourteen words these pages and docstrings use and nothing defined.

## Builds on

- **Part 7, decision 1**: one test runs every page of `documentation/` that holds a `python` block. A new page is registered nowhere.
- **Part 7, decisions 2 and 3**: what a cell prints is compared with the `text` block that follows it. Words between the two exempt the block.
- **Part 7, decision 4**: a block no test runs has one visible line above it.
- **Part 7, decision 6**: a table in the test, by page name, fills a page's directory with what a host has. This part adds one entry.
- **Part 7, decision 7**: a page wraps an answer in `print(...)`.
- **Part 7, decision 10**: a test that reads a page carries the marker `pages`.
- **Part 7, decision 11**: "Threads and Loops" on the page of `VirtualFileSystem`, which the notebook page links; and the edge guide, which makes the how-to folder thirteen files.
- **Part 5 of this plan** adds two sentences to the docstring of `read`. Decision 11 keeps the one on `data` and replaces the one on `content`.
- **[Part 3 of the search plan](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/part-3-the-embedder-is-named-in-one-string-and-its-vectors-add-no-unrelated-file.md)** adds two guides to the how-to folder, `configure-an-embedder.md` and `read-a-search-answer.md`. Neither part waits on the other. Decision 1 leaves room for both.
- **Part 2 of the search plan, decisions 1 and 2**: `rebuild(path="/", *, authority=None)` and `refresh` on both faces, answering a `Maintenance`; a rival pass answers `vfs.conflict`, retryable; a `refresh` with no index answers `vfs.unavailable`.
- **The plan's ruling for part 8**: "Each restated method carries a one-line docstring of its own that links to the one full contract, so the text is not kept five times."
- **Parts 2, 3, 4 and 5 of this plan** land before this one. They add the glossary entry "Owner of a file", `EntryRow.owner_id`, `Principal.name`, the storage families and the bytes that a plain `read` of a bytes file carries. This part names what they add and changes none of it.

## Terms

- **The surface**: the names in the `__all__` of `vfs`, `vfs.storage`, `vfs.mcp`, `vfs.embedding` and `vfs.rendering`, with the public methods, properties and fields of each class. This is the plan's own line.
- **The contract** of a verb: the docstring of that method on `AsyncVirtualFileSystem`.
- **Restated method**: a method with the name of a kernel verb on another class: `VirtualFileSystem`, `AsyncSession`, `Session`, `AsyncToolContext`, `ToolContext`, `DatabaseStorage`, or a protocol of `vfs.storage`.
- **The export**: `scripts/docs_export.py`, which reads the source without importing it and writes what the site draws.
- **Rendering**: the text vfs makes from a bytes body, such as a PDF.

## What the code does today

### Docstrings

- **250 names of the surface have no docstring**: 234 methods, 11 properties and 5 module names, of 473, 78 and 279 (EXECUTED, [the list by class](probes/part-8/which_public_names_have_no_docstring_output.md)). 209 of them are drawn on the site with nothing under them. The other 41 are in `vfs.storage`, which the site does not draw.
- **163 of the 250 restate a kernel verb** on six classes, 37 verbs in all (EXECUTED, [the roles probe](probes/part-8/what_a_code_role_could_link_to_output.md), whose count of 164 and 38 holds `DatabaseStorage.traits` as well, which is no kernel verb).
- **420 fields are named neither by a docstring of their own nor by the docstring of their class** (EXECUTED, the same list). 238 are on the types of one verb's step or call, such as `GrepStep` and `WriteCall`, where a field is an argument of the verb with the same name. 16 are members of `ErrorKind`. 67 are on 18 classes that a storage, an embedding provider or a renderer fills for vfs to read. The other 99 are on 37 classes whose fields a caller types or reads, such as `Entry` 10, `EntryRow` 9, `HttpTransport` 8 and `ResultError.retryable`.
- **16 of the 31 members of `ErrorKind` are not named in its docstring.** Their meanings are comments at the end of each line (READ, `src/vfs/result_errors.py:124-167`), which neither `help()` nor the site shows. X4 asks that every kind appear on the page.
- **15 docstrings of `vfs` do not end their first line with a full stop**, which is rule 1 of [how we write docstrings](../../documentation/maintainers/how-we-write-docstrings.md) (EXECUTED, counted over the export).
- **A code role is never a link.** The export turns ``:meth:`AsyncVirtualFileSystem.read` `` into inline code (READ, `scripts/docs_export.py:847-860`). Of 287 code roles in public docstrings, 149 name a thing with a place on a page (EXECUTED, the roles probe).

### Words

- **25 public docstrings use a word that [the docstrings source](../2026-11-21-docstrings-and-words-follow-the-rules/spec.md) says is retired**: router, facade, storage backend, bind path, bind point or bind site (EXECUTED, over the export). No page of the tree retires them: `how-we-name.md` names none, and `how-we-document.md` uses "storage backend" in its own example (READ, `documentation/maintainers/how-we-document.md:62`). The published pages outside `maintainers/` use one 42 times, on 12 pages (EXECUTED).
- **The same words are names in the code.** `router` is a parameter, an attribute or a class name in 17 modules (counted with one search), so the source's lint over the whole of `src/vfs` would now fail on code that is not prose.
- **The example in the docstring guide is out of date.** It explains an argument `overwrite` that `write` does not have (READ, `documentation/maintainers/how-we-write-docstrings.md:42-81`). `write` takes `if_absent`.

### Pages

- No page says how to store a PDF and search it, what a rendering is, or what a render status means. No page is for a notebook, and none for a pipeline.
- **What a document guide would print was run on SQLite and on Postgres 16**, and the two agree but for the ranking of a fourth hit and one note (EXECUTED, [the documents probe](probes/part-8/what_the_documents_guide_would_print_output.md)). Four documents written in one batch are all `pending`. A `rebuild` renders the four. `grep "Refund"` then finds text inside the workbook, the slides and the PDF.
- **What a notebook and a pipeline meet was run too** (EXECUTED, [the notebook and pipeline probe](probes/part-8/what_a_notebook_and_a_pipeline_meet_output.md)), and the cells of the pipeline guide run in order as decision 4 gives them (EXECUTED, [the loop probe](probes/part-8/pipeline/what_the_changed_loop_of_the_pipeline_guide_does_output.md), which replaces the pipeline cells of [an earlier one](probes/part-8/do_the_guides_own_cells_run_output.md)).
- **Python's own words for one notebook error change with its version.** `await` on an answer that is no awaitable reads one way on 3.11 to 3.13 and another on 3.14 (EXECUTED, [the versions probe](probes/part-8/what_each_python_says_of_the_notebook_errors_output.md)) and on 3.15 as on 3.14 (EXECUTED in the review). The other errors read the same on each.

### The two stories

- **X3.** The first tutorial exists. The notebook guide and the pipeline guide, its criteria 2 and 3, do not. The guide on asking a person, criterion 4, is spec 3's.
- **X4.** The pages of answers and storages exist, and are drawn from the docstrings. `DatabaseStorage`'s docstring holds `engine_arguments` and the class page draws `engine` and `install_extensions` (READ, `src/vfs/storage/backends/database/backend.py:242`, `:343`, `:1869`), which is criterion 3. No page outside code has a heading with no body, which is criterion 4 (counted with one script on 2026-12-25). What is left is criterion 1: the table of error kinds.

## The problem

The parts a new user meets first are the ones with nothing written. `fs.read` on the plain face, the first call of the first tutorial, has no docstring. Rendering is built and shipped with five extras, and no page tells anyone to install one. A caller who writes a PDF and greps for a word in it gets "no matches" until an index pass has run, and no page says so.

The tree has moved since the sources were written. One counts docstrings of 2026-11-19. The other names `Observation`, which is gone. Both are carried over here as facts of today.

## Decisions

### The pages

### 1. Three guides and one explanation are added, and nothing else

| File | Title | Place in `navigation.json` |
|---|---|---|
| `documentation/how-to/files-and-notebooks/store-and-search-documents.md` | Store and Search Documents | after `/how-to/load-a-folder-of-files` |
| `documentation/how-to/files-and-notebooks/load-from-a-pipeline.md` | Load from a Pipeline | after `/how-to/files-and-notebooks/store-and-search-documents` |
| `documentation/how-to/files-and-notebooks/use-vfs-in-a-notebook.md` | Use VFS in a Notebook | after `/how-to/files-and-notebooks/load-from-a-pipeline` |
| `documentation/explanation/how-a-document-becomes-searchable-text.md` | How a Document Becomes Searchable Text | after `/explanation/why-vfs-stores-files-in-a-database` |

The three guides stand in a new folder, `documentation/how-to/files-and-notebooks/`, and their routes begin `/how-to/files-and-notebooks/`. A folder under `documentation/` holds at most 16 children (READ, `documentation/maintainers/how-we-work.md:93`). The how-to folder holds twelve files today and thirteen after part 7. With this folder it holds fourteen children, and with the two guides of part 3 of the search plan sixteen, whichever lands first. The folder has no `index.md`, and `navigation.json` lists the three pages in the group they would stand in anyway. Where the two guides of the search plan already follow `/how-to/load-a-folder-of-files`, the three go between that page and them.

X3 calls the pipeline page `bulk-load-from-a-pipeline.md`. The shorter name says the same, because every pipeline loads in bulk.

The pages are written by the rules of [how we document](../../documentation/maintainers/how-we-document.md). By [how we work](../../documentation/maintainers/how-we-work.md) a page that is not generated is guided work, so the pages are written last and in a guided session. The decisions below fix what each page says, in what order, and what its code is. The wording is the build's.

### 2. The documents guide goes from a folder of files to an answer, in six steps

**Before You Begin.** `pip install "vfs-py[documents]"`, in a `bash` block. One table: PDF, `pdf`, page; Word, `docx`, none; PowerPoint, `pptx`, slide; Excel, `xlsx`, sheet. Its columns are the kind of file, the extra that reads it, and the unit its text is marked by. The first cell makes `fs = VirtualFileSystem()`.

1. **Write the Files.** One `write` of a list of `Entry(path=..., data=file.read_bytes())` from the folder `reports`, with `parents=True`. It prints `write success: 4 files (4 created)`.
2. **See That They Wait.** `stat` with `columns={"render_status"}` prints each path and `pending`. One sentence says that a `read` now gives the bytes and no text, and that `grep` and `search` cannot find what is inside.
3. **Make the Text.** `done = fs.rebuild()`, then `print(done.rendering.rendered)`, which prints `4`. The page says why it does not print `done` itself: a pass that worked has nothing to say, and its `str()` is empty (EXECUTED).
4. **Read the Text.** `print(fs.read("/reports/handbook.pdf").rows[0].content)`, whose output shows `<!-- page 1 -->`. One sentence links the explanation for the markers.
5. **Search Them.** `grep "Refund"` prints one line for each of the workbook, the slides and the PDF. `search` for a question prints the paths alone. The example's file system has no embedding provider, and the page says that `search` then ranks by words.
6. **Get the File Back.** `read` with `columns={"data"}`, and `== original` prints `True`.

Then four short sections. **Keep the Text Up to Date**: after later writes, `fs.refresh()` renders what changed; a scheduled `refresh` is what production does, with a link to [Take VFS to Production](../../documentation/how-to/take-vfs-to-production.md). **Change a Document**: write the new bytes at the same path; an `edit` is refused with `vfs.wrong_kind`; the old text stops being found at once and the new is found after the next `refresh`. **Write the Same File Again**: the answer is `unchanged` and nothing is rendered twice. **When a File Has No Text**: read `render_status`, with a link to the table of decision 3, and one case worked in full, `unavailable`. Install the extra and run `rebuild`, since a `refresh` does not go back to a file that has not changed (EXECUTED).

The page prints `.rows[0].content` and paths. It never prints an answer that holds the size of a document, because the libraries that made the example files give a size that differs by a byte or two from run to run (EXECUTED).

The test's table of part 7's decision 6 gains an entry for this page. It fills `reports/` with `handbook.pdf`, `plan.docx`, `deck.pptx` and `budget.xlsx` from the builders in `tests/support/documents.py`.

### 3. The explanation answers why a document has two bodies, and holds the one table of statuses

Six sections, in this order.

1. **Two Kinds of Body.** A file is written as text or as bytes, and `source` says which. The bytes are kept as written and are what a caller gets back.
2. **What a Rendering Is.** Markdown text that vfs makes beside the bytes. `read`, `grep` and `search` use it. It is never the file: it can be thrown away and made again.
3. **When It Is Made.** By `rebuild` and `refresh`, and never by the write. The reason is given: a write holds its transaction for as short a time as it can, and a large PDF takes seconds.
4. **Where It Stands.** One table of the ten statuses, each with what it means, whether there is text to read, and what to do. The meanings are those of `RenderStatus`'s own docstring (READ, `src/vfs/models/media.py:34-46`).
5. **Where a Page Begins.** The rules of a unit marker: it is a line of its own; it names the unit and its number, from 1; a sheet's marker carries the sheet's name; a page with no text keeps its marker, so numbers match the document; a Word file has none, because its pages are made when it is printed. A marker is always shown as code, since a page that holds a bare HTML comment is refused by the site.
6. **What Stops a Rendering.** The limits by name (`rendering.RenderLimits`, `RENDER_CHARS`, `RENDER_SECONDS`), linked and with no figure, so that a changed default leaves no false page. A cut rendering is valid as far as it goes.

Reason for the table here and not in the guide: the guide needs three of the ten statuses, and a page of steps with ten outcomes loses its reader.

### 4. The pipeline guide loads from a generator, in batches that are each all or nothing

The code is the six cells that [the loop probe](probes/part-8/pipeline/what_the_changed_loop_of_the_pipeline_guide_does.py) runs, in this order. No line of them is wider than 61 characters, and a page's limit is 64 (READ, `tests/scripts/test_docs_site.py:70`).

1. **Make the File System and Name the Loader.** `loader = Authority.system()`. A keyed call needs a named caller, and a load into a closed mount needs the system actor.
2. **Make the Entries One at a Time.** A generator, so the export is never in memory whole.
3. **Write in Batches.** Two cells. The first defines `asks_again(answer)` and `write_batch(batch, key)`:

   ```python
   def asks_again(answer):
       return not answer.success and any(
           error.retryable or error.kind == ErrorKind.in_doubt
           for error in answer.errors
       )


   def write_batch(batch, key):
       for wait in (1, 5, 25, None):
           answer = fs.write(
               entries=batch,
               parents=True,
               request_key=key,
               authority=loader,
           )
           if wait is None or not asks_again(answer):
               return answer
           time.sleep(wait)
   ```

   It sends the call, and sends it again with the same key after 1, 5 and 25 seconds while the answer failed and an error is `retryable` or its kind is `ErrorKind.in_doubt`: four sends at most. An answer that succeeded with a warning is not sent again.

   The second cell is the load: `itertools.islice` in a `while` loop, because `itertools.batched` is not in Python 3.11. The key is made of the run's date and the batch's number. The loop stops at the first batch whose answer is not a success, with `raise RuntimeError(str(answer))`, because a batch passed over is a hole nobody sees. A run started again with the same keys within `replay_hours`, 24 by default, writes nothing twice. After that a batch is written afresh: a file that has not changed is `unchanged`, one that was changed since the load is overwritten, and one that was deleted since is made again (EXECUTED on both engines, [the expired keys probe](probes/part-8/pipeline/what_a_load_run_again_after_its_keys_expire_writes_output.md)). The page says both. The page's batches are 1,000 and its source 2,500, to keep the page quick. One sentence says that 10,000 files and more in one call is supported.
4. **Send a Batch Twice.** The same batch and key print `['vfs.replayed']` and `True`. The page says what the key is for: when a reply is lost, the pipeline sends the same call again, and while the answer is kept nothing is written twice. Another batch under a used key is refused.
5. **One Bad Entry Stops Its Batch.** A batch with one bad path prints the path and `vfs.wrong_kind`, and `stat` shows that the good entry beside it was not written.

**`vfs.in_doubt` is sent again, though its `retryable` is false.** The commit did not answer, so the change may or may not have landed (READ, `src/vfs/storage/backends/database/core.py:256-258`). A call with no key must read first. A call with a key may be sent again as it is, and that settles it (READ, `backend.py:261`). The page says this in two sentences beside the loop.

Four runs show it (EXECUTED, [output](probes/part-8/pipeline/what_the_changed_loop_of_the_pipeline_guide_does_output.md)). As written, the load stores 2,500 files in three sends. With every send refused, four sends and three waits, then the `RuntimeError` and no file. With the first reply lost after its commit, the second send answers `vfs.replayed` and 2,500 files stand, none written twice. With the second batch refused every time, the load stops there with 1,000 files.

Then **Build the Index**. After the first load, `fs.rebuild` once. The cell is `built = fs.rebuild(authority=loader)` and `print(built.success)`. After later batches, `fs.refresh(authority=loader)`, on a schedule or at the end of the run. **Never after each batch**: a rebuild visits every file of the mount. The page gives the one figure, that a hundred batches with a rebuild after each visit every file a hundred times. The page shows no loop for a pass. One sentence says that an answer of `vfs.conflict` means another pass is running, and that the next scheduled `refresh` picks up what this one left.

### 5. The notebook guide shows the two faces side by side, and the errors as text

1. **Use the Plain Face.** `VirtualFileSystem`, a write and a printed read. The first call shows one `RuntimeWarning`; the page quotes its first sentence and says it is expected in a cell and shown once.
2. **Or Await the Async Face.** The same two calls with `await` in front, in a cell. The page says which to choose: the plain face for looking at files, the async face when the cell also runs other async code, such as an agent.
3. **Keep the Files Between Runs.** `VirtualFileSystem(storage=SQLiteStorage(path="notes.db"))`. A restart of the kernel empties a file system in memory.
4. **Close It.** `fs.close()`, and what a later call answers.

Then **When a Cell Fails**, one table of what is shown, why, and what to do instead. Its rows are the five that were met (EXECUTED):

| Shown | Why |
|---|---|
| `object Rows[EntryRow] can't be used in 'await' expression`, or from Python 3.14 `'Rows[EntryRow]' object can't be awaited` | `await` in front of the plain face |
| `<coroutine object ...>` and no result | The async face with no `await` |
| `asyncio.run() cannot be called from a running event loop` | A cell already has a loop; `await` is enough |
| `... attached to a different loop` | One async file system used under two `asyncio.run` calls, on Postgres |
| `no such table: vfs_entries` | The same, in memory: the second loop finds an empty database |

Rows three and four are the two `RuntimeError`s that X3 names. The advice for the last two is one: make the async file system and use it under one `asyncio.run`, or use the plain face, which keeps one loop of its own.

These errors stand as text and not as cells. By part 7's decision 2 only a cell with an `await` runs on the loop, so `asyncio.run` in a cell without one would succeed in the test and the page would show the opposite of a notebook. `tests/documentation/test_notebook_page.py` makes each error in a running loop instead, and compares its words with the page. The page holds both wordings of the first error, because the package runs on Python 3.11 to 3.15 and the words are Python's.

### The docstrings

### 6. Every name, method and property of the surface has a docstring, and a test asks the source

The test walks the five modules with griffe, as [the list's probe](probes/part-8/which_public_names_have_no_docstring.py) does, and fails with the names that have none. Special methods and pydantic's `model_config` are left out. It reads the source, so a name a later part adds is held on the day it is added.

The 250 of today are written by decisions 7 to 9. The build runs the test for the number that is left after parts 2 to 5, since part 4 regroups the storage protocols.

Reason for the source and not the export: the export holds only what `vfs` exports, and 41 of the 250 are in `vfs.storage`.

### 7. A restated method says what it does in one line and names its contract

The form is one sentence, `<what it does>, as :meth:`AsyncVirtualFileSystem.<verb>` does.` It is the same sentence on every face. What a face changes, such as whose name a session's call carries, is said once in the docstring of its class.

| Verb | What it does |
|---|---|
| `add_mount` | Attach a storage at a path |
| `remove_mount` | Detach the mount at a path and return it |
| `update_mount` | Change the policy of a mount in place |
| `mounts` | Return every mount, in path order |
| `open_mounts` | Return each mount that may let anyone write |
| `locate` | Return where a path lives |
| `locate_edge` | Return where the two ends of an edge live |
| `capabilities` | Return the operations the mounts can answer |
| `read` | Read one file, or many |
| `stat` | Return what is stored about one entry, or many |
| `versions` | List the versions of a file, newest first |
| `ls` | List what is directly inside a directory |
| `tree` | List everything beneath a path |
| `write` | Write one file, or a batch of entries |
| `edit` | Replace text in one file, or in many |
| `delete` | Move one entry, or many, to the trash |
| `restore` | Bring back a deleted entry |
| `destroy` | Remove deleted entries for good |
| `accept_body` | Accept a file's stored body as found |
| `mkdir` | Make a directory |
| `mkedge` | Make typed edges between entries |
| `rmedge` | Remove typed edges |
| `move` | Move one entry, or many, to a new path |
| `copy` | Copy one entry, or many, to a new path |
| `glob` | Find entries whose path matches a pattern |
| `grep` | Search the content of files for a pattern |
| `search` | Rank entries against a query |
| `traverse` | Walk the edges from one or more entries |
| `cli` | Run a line of bash |
| `exec` | Run the thing at a path |
| `chmod` | Set or clear the executable bit |
| `grant` | Give a principal a level at a path |
| `revoke` | Remove a principal's grant at a path |
| `grants` | Return the grants that decide access at a path |
| `set_posture` | Set the level everyone holds at a path |
| `add_member` | Put one member in a group |
| `remove_member` | Take one member out of a group |

A storage's method ends "for" the verb and not "as" it does, because it takes other arguments: `Read one file, or many, for :meth:`AsyncVirtualFileSystem.read`.` This form goes on the methods of `DatabaseStorage` and of the storage families that have no docstring.

A restated method that has a docstring keeps it, such as `AsyncSession.cli`, which says what a session adds, and `DatabaseStorage.grant`. `VirtualFileSystem.exec` and `Session.exec` open with a role and no verb, and take the form above, with their second sentence kept.

Copying the contract's first sentence was weighed. It names arguments, three of the 37 are longer than a line with the reference added, and a changed contract would leave copies behind.

### 8. The other methods and properties say one true thing each

| Where | What the docstring says |
|---|---|
| `Authority` and `Principal`: `is_system`, `is_anonymous` | Whether this is the system, or a caller who gave no name. On `Authority` it is the actor that is asked |
| `MountError.errors` | The errors of the answer that made the mount call fail; empty when there was none |
| `VirtualFileSystem.closed` | Whether `close()` has been called |
| `Versions.merge`, `with_mount`, `without_mount` | The sentence of the same method on `Rows` |
| `CredentialStore.get` | Return the credential of one caller on one server, or `None` when the host holds none |
| `StorageBackend.capabilities` | Return the operations this storage answers. A mount never offers one that is not here |
| The embedding providers: `estimate_tokens`, `embed_query`, `embed_documents`, `embed_batch` | The sentence `EmbeddingProvider` has for the method |
| `ranking.RRF.fuse`, `Convex.fuse`; `weights` | Fuse the scores of the legs into one score for each entry; the weight of each leg, by name |
| `ranking.InDegree`, `Katz`, `PageRank`: `kernel_args` | Return the name and the three numbers the Rust kernel takes for this measure |
| `ranking.Linear`, `Log1p`, `Saturation`, `Sigmoid`: `apply` | Return the shaped value, with the formula in code |
| The four renderers: `render` | Render one body to Markdown inside the limits. A body that cannot be read is answered with its status and never raised |
| `rendering.BundledRenderer.available`, `version` | Whether its library is installed; what changes when its output may, or `None` when it is not installed |
| `rerank.Reranker.rerank`, `BM25Rerank.rerank`; `Statistics.idf` | Rescore and reorder the candidates, and return every one; how rare a word is over the mounts that answered |
| `rendering.RENDER_CHARS`, `RENDER_SECONDS`, `UNSUPPORTED_GENERATION` | The most text one rendering may hold; the most seconds one may take; the generation stored for a type no renderer reads |
| `storage.TRAIT_KEYS`, `TraitKey` | The names of the qualities a storage may declare |
| `DatabaseStorage.traits`, and the methods of the protocols of `vfs.storage` that are no verb (`traits`, `close`, `admits`, `holds`, `rungs_at`, `open_postures`, `lookup_replay`, `rebuild`, `refresh`, `install_extensions`, `record_place`) | One sentence. The contract stays in the docstring of the protocol, which holds it today |

### 9. A field is explained where a caller types it or reads it

**Every class of the surface explains every field**, either by naming it in the class's docstring or by a docstring under the field, but for the two groups below. A test holds the rule and names the two groups, so a class added later is held on the day it is added. 99 fields of 37 classes are written:

- **51 on ten classes**: `Entry`, `Edge`, `EditOperation`, `EntryRow`, `Tool`, `Policy`, `HttpTransport`, `StdioTransport`, `rendering.RenderLimits` and `rendering.Rendering`.
- **32 on seventeen**: `TwoPathOperation`, `ResultError`, `VFSError`, `Decision`, `Step`, `Location`, `EdgeLocation`, `SessionInfo`, `Authority`, `VersionRow`, `Versions`, `MountPayload`, `DatabaseStorage`, `NativeEmbeddingConfig`, `ranking.PageRank`, `ranking.Katz` and `rendering.RenderSource`.
- **16 on ten more**: `SessionRef`, `SessionLabel`, `rendering.Unit`, `Line`, `AudienceChange`, `Narrowing`, `Outcome`, `PermissionsPayload`, `SessionPage` and `TurnPage`.

The two groups that are left:

- **The step of one verb and the call of one verb**: the subclasses of `Step` in `src/vfs/steps.py` and the classes of `src/vfs/storage/calls.py`, 238 fields. The verb explains the argument, and a second explanation would drift from the first. The docstring of `Step` gains what `authority`, `via` and `subtree` are, and one sentence: "A field of a step that has the name of an argument of its verb is that argument."
- **What a storage, a provider or a renderer fills for vfs to read, or is handed by it**, 67 fields on 18 classes, held as one list in the test: `SessionChange`, `ChangeCursor`, `ChangePage`, `Beneath`, `EntryNow`, `PathNow`, `VersionReadTarget` and `Filing`, which are what a storage and vfs pass each other for a rewind; the five embedding providers; and `BundledRenderer` with the four renderers. No verb answers with one of the eight. A provider's fields, and a renderer's `name`, `extra` and `mimes`, are explained on the protocols `EmbeddingProvider` and `Renderer` (READ, `src/vfs/embedding/provider.py:61-70`, `src/vfs/rendering/seam.py:188-209`). A class leaves the list when its fields are explained.

**`ErrorKind` gets a docstring under each of its members**, 31 today. The words are those of the comment at the end of its line, made a sentence, and the comment keeps the errno name alone. A kind that may be tried again says so in one of two fixed sentences, taken from its class in `KIND_CONTRACTS`: `refresh` gives "Read again before you try again.", `transient` gives "Trying again later may help." For a kind of these two classes, advice on trying again is taken out of the words that come from the comment, so that the fixed sentence alone gives it: `conflict` loses "read the entry again, then retry", `changed` loses "read it again", and `unavailable` loses "retry shortly". `busy` keeps "Remove the mount first" and has its fixed sentence after it. A kind of class `never` has no fixed sentence and keeps its own words, such as "do not retry" on `integrity`. The page of results then shows every kind with its meaning, which is the table X4 asks for, and nothing is written twice.

### 10. A code role that names a public thing is a link on the site

`_markdown` in `scripts/docs_export.py` writes a role as a link when its target is an exported name, or a member of one, that a page draws: ``[`AsyncVirtualFileSystem.read`](/reference/python-api/async-virtual-file-system#vfs.AsyncVirtualFileSystem.read)``. A target may be written by the exported name or by the path in the source, as `~vfs.paths.Path` is, less a leading `~` and a leading `vfs.`. Any other target stays inline code, as now, and is no error. A target whose last part is `__init__` stays inline code too, because no page draws one, though `_placed` answers that it is public (READ, `scripts/docs_export.py:506`, `:705`, `:728`).

149 roles become links on the day it lands (EXECUTED). 80 more name a member of the class they stand in, as ``:meth:`embed_batch` `` does. They stay code, because the reader is already on that class.

The app already draws a link that starts with `/`, and its check for dead links and anchors covers these (READ, `docs-app/src/lib/docs/markdown.server.ts:183-190`, `:206-209`). The place of a name comes from `_placed`, which the glossary uses today.

A Markdown link in the docstring was weighed. It prints a long address in `help()` and in an editor, and it ties the source to the site's routes.

### 11. Two rules of the docstring guide are held by a test, and two docstrings gain facts

- **The first line ends in a full stop** on every docstring of the surface. 15 of `vfs` are corrected.
- **No docstring of the surface uses a retired word**, and no page outside `maintainers/` does. No page of the tree retires these words today. This part makes the rule, in `how-we-document.md`, as this table:

| Retired | In its place |
|---|---|
| router | "kernel" |
| storage backend | "storage" |
| facade | "the plain file system", or `VirtualFileSystem` in code |
| bind path | "mount path" |
| bind point, bind site | "mount point" |

Where a sentence sets the plain file system against the object inside it, as in `VirtualFileSystem`, `wrap`, `close` and `Session`, the inner object is `AsyncVirtualFileSystem` in code and never "the kernel". The reason is the glossary's: [Kernel](../../documentation/reference/glossary.md#kernel) covers both faces, so it names neither against the other.

The words are one tuple of patterns in `tests/support/words.py`, in any case and in the plural. The page test and the docstring test both read prose alone: fenced blocks, code spans and roles are taken out first. So a page of names, such as the generated surface page of part 6, passes. The headings "Ranking in a Storage Backend", "Writing a Storage Backend" and "For the Author of a Storage Backend" change with their text; no page links to their anchors (READ). The example in `how-we-document.md` becomes "Attach a storage as a :term:`mount`."

Names in the code are not prose and are not read by the test. Private docstrings and comments are not either.

- **`read`**: part 5's sentence on `content` is replaced by "The ``content`` of a bytes file is its :term:`rendering`. Until an :term:`index pass` has made one, the row has no ``content`` and the answer carries a warning." Part 5's sentence on ``data`` stays.
- **`edit`** gains: "A bytes file is refused with ``wrong_kind``. Write its new bytes in its place."
- **`rendering.unit_marker`** is rewritten as a sentence that opens with a verb, since its docstring opens with the marker itself today.
- **The example of the docstring guide** takes `if_absent` in the place of `overwrite`, with the true sentence: "If ``if_absent`` is true, a write to a path that already holds a file is refused."

### The glossary

### 12. Fourteen terms are added

Each description follows `how-we-document.md`: what it is, its rules, one example, its edges. The summaries below passed the export with the types beside them (EXECUTED, [the terms probe](probes/part-8/do_the_new_terms_export_output.md)). The glossary has 48 terms today and 63 with these and part 2's.

| Term | Summary | Types | What the description must say |
|---|---|---|---|
| Access level | What a caller may do at a path and everything below it, one of six in order from none to read_write. | `GrantLevel`, `Rung` | The six in order, each holding the ones before it. "Rung" is the same thing in code. Links [Access Levels](../../documentation/reference/access-levels.md) |
| Authority | Who a call acts for and who makes it, given to each call and never kept as a login. | `Authority` | Subjects and actor, with an agent acting for a person as the example. Rights are read afresh on each call |
| Capability | One operation that a storage says it can answer, such as read or search. | none | Declared and never guessed from a method. An operation no mount can answer is `vfs.unsupported`. It is not a right |
| Chunk | One piece of the text of a file, cut so that search can score it and return it alone. | none | Made by an index pass. Its lines name where it stands in the file |
| Grant | A stored right that gives one principal one access level at a path and everything below it. | `Grant` | It only adds. The highest that applies counts, with the posture |
| Index pass | One run that brings the index of a mount up to its files, either rebuild or refresh. | none | What each does, when to use which, and that a second pass at once is answered `vfs.conflict` |
| Leg | One of the ways a search looks for its query, by words or by meaning, before the results are fused. | none | Two legs, lexical and vector. With no embedding provider the first answers alone |
| Permission map | The part of a mount that says which paths may be written at all, whoever the caller is. | `PermissionMap` | It is the host's, set in code, and stored nowhere. A refusal is `vfs.read_only` |
| Posture | The access level that everyone holds at a path and everything below it. | `Posture` | A new file system is `read_write`. The deepest one that covers a path decides |
| Principal | One identity that VFS knows by its id: a user, a service, the system or nobody. | `Principal` | The id decides everything. The display name of part 3 is printed and never compared |
| Render status | Where the rendering of a bytes body stands, such as waiting, made in full, cut short, empty or refused. | `RenderStatus` | Ten values, with a link to the table of decision 3 |
| Rendering | The Markdown text VFS makes from a bytes body, which read, grep and search use in place of the bytes. | `rendering.Rendering` | Decision 3's sections 2 and 3 in short |
| Source | What the body of a file was written as, text or bytes, which decides whether it is rendered. | `Source` | `text` or `bytes`. It changes when a write changes the kind of body. This is the `source` of an entry; the `source` of an edge is the path it starts at, and the `source` of an error is the mount it came from |
| Unit marker | A comment line in a rendering that marks where one page, slide or sheet begins, numbered from 1. | none | Decision 3's section 5 in short, each marker as code |

Three of the eight words the docstrings source lists are not added, and one is met by a sentence. **Trash view** is `Trash` and `View`, both terms already. **Mount point** gets one sentence in the description of `Mount`. **Attempt** is a word of the engine room, and `documentation/maintainers/cancellation.md` defines it. **Gate** is used in 13 public docstrings to mean a check that refuses; each says "refused" instead, with what is refused.

A public docstring marks each of the fourteen with `:term:` where it first uses it, which rule 12 of the docstring guide asks. At most about 170 places are marked (EXECUTED in the review, over what `vfs` exports), each by the marker alone with no word of the sentence changed. A word in another sense is not marked, such as the verb "grant" or an edge's source. The build check for that rule is only that a marked term exists. No test holds the marking; the review of the pull request reads it.

## Cost

No path of a verb changes. Nothing is added per verb call, per file write, per index visit or per batch at the reference deployment, and no table, index or lock is added. The figures the pages teach are the ones that matter there. One `rebuild` a day is 10,000,000 file visits. One after each of the hundred nightly batches would be 1,000,000,000, which is why the pipeline guide forbids it in bold. The guide's loop sends a batch four times at most.

The suite gains three page runs and one run of the pipeline page's loop against sends that fail. The largest writes 2,500 small files in memory and sends 1,000 of them twice. The walk over the source with griffe is one load, shared by the tests of its module.

## Left as it is

- **The 16 files the docstrings source would rewrite whole.** 293 of 565 public docstrings still have a dash, a semicolon or a `*starred*` argument (EXECUTED). They say true things in the wrong style. Each is corrected when its text is next changed. A rewrite of 300 docstrings beside 250 new ones is a diff no review can read.
- **`documentation/maintainers/mounts.md`**, which is still bullets for the greater part, and comment blocks longer than two lines. Neither is seen by a user of the release.
- **The test `test_unmount_and_remount_pass_under_a_rule_beneath_the_site`** (`tests/base/test_mount_admin.py:656`) keeps its name. Documents under `context/` cite it, and `context/` takes no new work.
- **The export and an alias of a type variable (`T = U`).** No module under `src/vfs` has one (READ), so there is nothing to follow.
- **`reference/python-api/index.md`** links 142 of the 179 names `vfs` exports (EXECUTED). It is a guide to the reference and not a list, and the generated surface page of part 6 is the list. Its words change under decision 11.

## Tests

Each is written first and seen failing.

**`tests/scripts/test_public_docstrings.py`**, new. It reads the source with griffe and imports nothing of `vfs`.

- `test_every_public_name_method_and_property_has_a_docstring`: fails today with 250 names.
- `test_the_first_line_of_a_public_docstring_ends_in_a_full_stop`.
- `test_a_restated_method_names_its_contract`: for each verb of decision 7's table and each of the five faces with that method, a docstring of one line holds the role of the contract, and the one-line docstrings of one verb are equal. A longer docstring is not judged, and neither is a storage's.
- `test_every_class_explains_every_field_but_those_of_the_two_groups`: walks every class of the surface, less the two groups of decision 9. It fails today with 115 fields: the 99, and the 16 members of `ErrorKind`. It also fails when a class on the list of 18 has no unexplained field left, so that the list only shrinks.
- `test_every_error_kind_says_what_it_means_and_whether_to_try_again`: runs over every member of `ErrorKind` and holds no count. Each has a docstring, which ends in the fixed sentence of its class in `KIND_CONTRACTS` and holds neither sentence where the class is `never`. This one imports `vfs.result_errors`.
- `test_no_public_docstring_uses_a_retired_word`: over the prose alone, with one made-up docstring that has "router" in a code span, which passes, and in prose, which does not.

**`tests/scripts/test_docs_export.py`**

- `test_a_code_role_that_names_a_public_thing_is_a_link`: an exported class, a method of one, and a role with `~` each give the page and the anchor.
- `test_a_code_role_becomes_inline_code` (`:619`) changes. Its four roles all name public things of its small package. They become ones that do not: a private helper, a name of another package, a short name of a member, and `Thing.__init__` of a public class.
- `test_the_real_glossary_exports` (`:875`) changes: the list gains the fourteen terms, and the related terms of `Entry`, `Mount` and `Page` are stated again from the new descriptions.
- `test_the_error_kinds_of_the_real_export_carry_their_meaning`: every member's `doc` is not empty in what the site draws.

**`tests/documentation/`**, each marked `pages`.

- `test_page_fences.py::test_every_python_fence_of_the_page_runs` finds the three guides by itself. Its table of what a host has gains `how-to/files-and-notebooks/store-and-search-documents.md`. The explanation holds no Python.
- `test_documents_page.py::test_the_table_of_statuses_holds_every_render_status_once`, against `vfs.models.RENDER_STATUSES`. `::test_the_table_of_extras_names_the_extras_of_the_package`, against `pyproject.toml`.
- `test_pipeline_page.py`, which runs the page's first cells up to the loop and puts an object that counts sends in the place of `fs`, and one that records waits in the place of `time`. `::test_a_batch_refused_every_time_is_sent_four_times_and_stops_the_load`: four sends, the waits 1, 5 and 25, a `RuntimeError`, and no later key sent. `::test_a_batch_whose_reply_was_lost_is_sent_again_and_written_once`: the first send lands and answers `in_doubt`, the second has the same key, and the answer holds `vfs.replayed`.
- `test_notebook_page.py::test_each_error_of_the_table_is_what_vfs_or_python_says`: makes the first, second, third and fifth in a running loop or under two loops, and finds their words on the page. The page holds both wordings of the first error: the test asks that the message of the running Python is one of the two, and that both are on the page. The fourth needs a server. It is a second test of the same file, which skips nothing by hand and is deselected as the Postgres legs are, when `VFS_TEST_POSTGRES_URL` is unset (`tests/conftest.py:326`).
- `test_words.py::test_no_published_page_uses_a_retired_word`: over the prose of every page outside `maintainers/`, with fenced blocks and code spans taken out.

**By hand, once, on the pull request**: `scripts/docs.sh check`, or its workflow, with the four pages opened and one link from a restated method followed.

## Scope

**In.** The four pages of decision 1 and their four lines of `navigation.json`. `documentation/reference/glossary.md` and `glossary.json`. The words of decision 11 on the 12 pages the count names, less any that part 7 has moved or removed. `documentation/maintainers/how-we-document.md` and `how-we-write-docstrings.md`. `scripts/docs_export.py`, `_markdown` and what it is handed. Docstrings, and comments that become docstrings, in: `src/vfs/base.py`, `sync.py`, `session.py`, `sync_session.py`, `tool_context.py`, `authority.py`, `credentials.py`, `exceptions.py`, `result_errors.py`, `rerank.py`, `steps.py`, `ops.py`, `tools.py`, `turns.py`, `session_records.py`, `call_ids.py`, `decisions.py`, `permissions.py`, `mounts.py`, `paths.py`, `results/`, `models/`, `rendering/`, `embedding/`, `mcp/`, `storage/protocol.py`, `storage/ranking.py`, `storage/grants.py`, `storage/replace.py` and `storage/backends/database/backend.py`. The tests above and `tests/support/words.py`.

**No line of code under `src/vfs` changes.** The commit of the docstrings is checked by comparing the parsed source of each file before and after, with every bare string statement taken out.

**Out.**

| Thing | Where it belongs |
|---|---|
| `fs.rebuild` and `fs.refresh`, and the docstrings they land with | Part 2 of the search plan |
| Saying how many waiting files a `grep` could not read | The search plan. The guide says "render first" and makes no claim about `grep`'s silence |
| Rendering at the write, and images | Their own specs, after 0.1.0 |
| A page on interrupts and approval, criterion 4 of X3 | The second plan of spec 3 |
| The generated list of the surface | Part 6 |
| Reports of what is logged | Part 9 |
| The roadmap's own lines for X3 and X4 | Part 10 |

**Order of the build.** The export's links and their test; the glossary; the docstrings of decisions 6 to 9 and 11; the pages; the words on the older pages. The glossary comes before the docstrings, because the export raises for a marked term it does not define (READ, `scripts/docs_export.py:856-858`). Each is a commit, and the branch is one pull request.

## What the docs must say

The pages are the docs, and decisions 2 to 5 say what is on them. Four older pages gain a link: `load-a-folder-of-files.md` to the documents guide where it says to keep to text files, and to the pipeline guide at its end; the first tutorial to the notebook guide beside its sentence on the warning; `reference/python-api/rendering.md` to the explanation; `take-vfs-to-production.md` to the pipeline guide where it schedules a `refresh`.

## Earlier decisions this reverses

- **The docstrings source, decision 1**, a rewrite of 16 files, is left out, and its decision 2, a lint over all of `src/vfs`, is narrowed to what a user reads.
- **The docstrings source, decision 3**, eight terms: four are added, one is a sentence, and three are not terms.
- **The docstrings source, decisions 4, 5 and 6**, are not done, for the reasons above.
- **The binary bodies source** places the table of statuses on the explanation, and that stands. Its steps use the storage's own `rebuild`, and the file system's takes its place.

## Not checked

- `fs.rebuild` and `fs.refresh` on a face. They are not built. The probes call the storage's own methods, whose answers part 2 of the search plan passes on. So the cell of "Build the Index" was not run.
- The site was not built, so no new link was followed in a browser. That the app takes such a link is read from its source.
- The three guides on Windows, and the notebook guide in JupyterLab. The probe runs its cells inside a running loop, which is what a notebook has.
- Python 3.15, which is not on this machine. What it says of the first notebook error is the review's own run.
- How many of the 99 fields and how many of the 250 names are left after parts 2 to 5.
- Whether each contract on `AsyncVirtualFileSystem` is itself complete. This part adds the facts of decision 11 and reads no other for gaps.
- The 41 docstrings of `vfs.storage` for the retired words and the full stop: the two counts are over what `vfs` exports.

## Choices to confirm

1. **The part waits for part 2 of the search plan.** The other side is to teach `await storage.rebuild()` now. The plain face has no way to call that, so two of the three guides would need async code for one line. Side taken: wait.
2. **Fields are held on every class but the step and call types and 18 classes a storage, a provider or a renderer fills.** One other side is all 420; the other is the ten classes a caller types most. Side taken: the middle, 99 fields and the members of `ErrorKind`, because it is what the rule "where a caller types it or reads it" asks, and a class can leave the list of 18 at any time.
3. **A restated method has its own short sentence, and not a copy of the contract's first.** Side taken: its own, equal on every face.
4. **The rewrite of 293 public docstrings for style is left out.** The other side holds the release for it. Side taken: out, since no sentence in them is known to be false.
5. **"Router" is retired from what a user reads and stays a name in the code.** Side taken: this, because renaming a parameter in 17 modules changes code for no user.
6. **"Source", "Leg" and "Rendering" are everyday words made terms.** Side taken: add them, because each is the name of a field, a value or a class that a caller already sees.
7. **The documents guide renders with `rebuild` first and `refresh` after.** The other side is to show `refresh` alone, which is refused before the first `rebuild`. Side taken: both, in that order.
8. **The three guides stand in a folder of their own, `how-to/files-and-notebooks/`.** The other side keeps them beside the other guides, and the how-to folder then passes 16 when part 3 of the search plan lands. Side taken: the folder now, because a route is cheap to choose before a page is published and breaks links after.
9. **The pipeline guide's load stops at the first batch that fails.** The other side lists the failed batches and goes on. Side taken: stop, because the keys make a second run safe for a day and a batch passed over is a hole nobody sees.

## One line

Four pages teach documents, pipelines and notebooks, 250 bare names get a sentence that says what they do and links the one contract, and fourteen words get a definition.
