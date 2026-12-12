# A row holds what its call was asked and what it printed, and never a body

A draft, written on 2026-12-12. It holds no open choice: two were asked and ruled that day, and every other is decided below with its reason. It is not reviewed by a second reader, and nothing is built. It was checked against `dev` at `e1a5c77f`. It is part 7 of [the plan for spec 2](plan.md), and it is built after [part 5](part-5-every-call-leaves-one-row-and-every-change-it-makes-names-it.md) and [part 6](part-6-a-lost-row-is-counted-where-a-reader-of-the-log-can-see-it.md). It is written out from decisions 12 and 13 of [the action log's spec](../2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-a-year/spec.md), read against the tree as it stands now. Its own measurement is [one probe](probes/part_7_what_a_calls_arguments_are_written_as.py) and [what it printed](probes/part_7_output.md).

## The outcome wanted

An operator reads one row of `vfs_calls` and understands the step: what the caller asked for, and what came back. Part 5's row says who, which verb, which paths and how it fared. This part adds the rest of the question and the start of the answer.

- `arguments` holds the call's arguments, as JSON.
- `line` holds a shell line's text.
- `stdout` and `stderr` hold the first of what a line or a program printed.
- `error_message` holds the words of a refusal.
- `version` and `vid` name the version a one-file change left.

One rule runs through all of it: **a file's body is never copied from an argument.** A write's content and an edit's old and new text are written as their size. The mount keeps every version already, and the row names the version instead.

Every text value is bounded, so a row has a ceiling. A host that wants none of the text sets `log_text=False`.

## Builds on

- **Part 5.** It declares every column this part fills, makes the wrapper that builds a row, and puts `call_id` on the version row (part 5, decisions 4 and 12).
- **Part 6.** Its account counts the records that wait; this part reads that count to decide when to shed text (part 6, decision 5).
- **Part 2.** Names are stored as given. Text that is not a name still needs making storable, and that is this part's (part 2, decision 7).
- **The parameter table.** Every parameter of every op has one row with a kind (`src/vfs/steps.py:58-109`, `src/vfs/params.py:156`).
- **Rulings 17, 20, 21, 22 and 33 of the plan.** A row holds its call's arguments, a line's text, the first 8,192 characters of each stream and its error's message; a body is never copied; printed file text is kept and outlives a `destroy`; `log_text=False` leaves all text out.

## Terms

- **Body.** The content of a file as an argument carries it: a write's `content` and `data`, an edit's `old` and `new`, and a program's `stdin`.
- **Kept text.** A string argument that is written as itself, such as a `grep`'s pattern.
- **The bound.** `LOG_TEXT_CHARS = 8_192` characters. Each text column holds at most that.
- **Cut.** Shortened to fit. A row with anything cut has `clipped` true.
- **Shed.** Left out whole because the store is behind.
- **Storable.** Free of the two things an engine refuses in text: a NUL and an unpaired surrogate.

## What the code does today

Each fact was read at `e1a5c77f`, and the parameter table was run.

- **No row holds an argument.** Part 5 writes the paths; nothing writes the rest.
- **Every parameter has a kind.** The 28 ops have 22 parameters of kind `str`, 17 of `str_seq`, 8 of `str_set`, 8 of `vids`, 2 of `bytes`, and one each of `dict`, `str_map`, `edits`, `entries` and `range`, beside the paths, numbers and booleans (run, from `PARAMS`).
- **Three `str` parameters are bodies.** `write.content`, `edit.old` and `edit.new`. The other 19 are patterns, queries, names and options. `write.data` and `exec.stdin` are `bytes`. An edit's `edits` is a list of operations that each hold `old` and `new` (`src/vfs/storage/replace.py:55-64`). A write's `entries` holds an entry model for each file, body included.
- **`exec` takes words, an object and an environment.** `args`, `arguments` and `env` (`src/vfs/base.py:2337-2347`). It answers a `Run`, as `cli` does.
- **A `Run` holds what was printed.** `stdout` and `stderr` are text, and `exit_code` is a number (`src/vfs/results/execution.py:85-90`).
- **A changed row carries its version and vid, and no entry id.** `EntryRow` has `version` and `vid` (`src/vfs/models/entry.py:550-551`).
- **An error has a kind, a message and data.** An engine failure carries `vfs.engine_error` in its data, and its message is built from the driver's own words (`src/vfs/result_errors.py:38`, `:148-155`). A policy's refusal says the policy's reason and its name (`src/vfs/judging.py:137-145`).

## The problem

A row that says "a `grep` on `/work` took nine seconds" does not say what was searched for. A row that says "a line exited 1" does not say what the line was or what it printed. Tracing what an agent did needs both.

And the obvious fix, copying every argument, would copy every file written into a table kept a year.

## Decisions

### 1. One bound: 8,192 characters

Ruled on 2026-12-05. `LOG_TEXT_CHARS = 8_192`, in `src/vfs/call_log.py`. `arguments`, `line`, `stdout`, `stderr` and `error_message` each hold at most that many characters, and a row with any of them cut has `clipped` true.

Reason for the number, from the action log's run: of 119,656 recorded shell lines, 0.49% were longer than 8,192 characters, and every one of those held a here-document, which is file content. Of 86,688 recorded outputs, 8.4% were longer.

The bound counts characters and not bytes. This rules the action log's choice 28 as it was taken. Reason: SQL's `length()` counts characters on both engines, so a reader tells a cut value by `length(stdout) = 8192`; and a bound in bytes would not bound the memory any better.

`stdout` and `stderr` are each cut on their own. This rules the action log's choice 18 as it was taken.

### 2. `arguments` is a JSON object of what the call was given

It holds each argument by name, other than the authority, the request key and the path arguments, which part 5 keeps in columns of their own. An argument that is `None` is left out. Each value is written by the rule for its parameter's kind:

| Kind | Written as | Example |
|---|---|---|
| `bool`, `int`, `vid`, `version_key`, `range` | Itself. | `"limit":50` |
| `str`, kept text | Itself. | `"pattern":"TODO"` |
| `str`, a body | Its size. | `"content":{"chars":107500}` |
| `bytes` | Its size. | `"stdin":{"bytes":512}` |
| `str_seq`, `str_set` | Its length and its first sixteen. | `"ext":{"length":1,"first":["md"]}` |
| `vids` | Its length and its first sixteen pairs. | `"if_vids":{"length":10000,"first":[["/a","v…"],…]}` |
| `edits` | Its length and its first sixteen operations, each `old` and `new` as a size. | `{"old":{"chars":900},"new":{"chars":1200},"replace_all":false}` |
| `str_map`, `exec`'s `env` | Its length and its first sixteen names, each value as a size. | `["API_KEY",{"chars":20}]` |
| `dict`, `exec`'s `arguments` | As given (decision 4). | |
| `entries`, `pairs`, `edges`, `path`, `path_seq` | Not here: part 5's path columns. | |

- **Sixteen is part 5's `LOG_PATHS`.** A collection is read with its length and its first sixteen elements and is never walked whole. Measured: a write with 10,000 `if_vids` was written in 8 microseconds.
- **The value is always valid JSON,** so each engine's JSON functions read it.
- **Every kind has a rule.** A kind added to the parameter table without one fails the type check.

The four methods that are not routed ops are written by a small table of their own in the call log: `cli`'s `stdin` as its size and its `limits` as given; a mount method's `storage` as its type's name, and its options as themselves.

### 3. A body is found by its kind, and kept text is declared

`src/vfs/ops.py` gains two mappings from an op to names of its `str` parameters:

- **`LOGGED_TEXT`**: the kept text. The 19 patterns, queries, names and options.
- **`SIZED_TEXT`**: the bodies. `write.content`, `edit.old` and `edit.new`.

The call log writes a `str` as itself only when it is in `LOGGED_TEXT`. Any other is written as its size. So a text parameter added later is written as a size until it is declared, and forgetting costs a size where text was wanted, never a body copied.

A test reads `PARAMS` and fails on a `str` parameter that is in neither mapping, and on a name in either that is not a `str` parameter of its op. So each new text parameter is decided once.

This rules the action log's choice 31 as it was taken. The mappings sit in `ops.py` and not on the parameter's row, because [the draft on stating a verb's arguments once](../2026-12-12-a-verbs-arguments-are-stated-once/spec.md) may yet change that row's shape; the test holds the two together either way.

Bytes need no declaration: every `bytes` value is a size. An `edits` list and an environment's values are sizes by their kind.

### 4. A tool's arguments are kept as given

Ruled on 2026-12-12, for the action log's choice 23, with its costs accepted for now. `exec`'s `args` are written as any list of words is. `exec`'s `arguments` object is written as given, one level of collection deep:

- A number, a boolean or a null is itself. A string is itself. Bytes are a size.
- A list or an object inside it is its length and its first sixteen elements.
- A collection inside one of those is its type's name and its length.

What follows, and the reference page says it in its first paragraph: a secret or a file's text that a caller passes to a tool is stored for the log's lifetime, outlives a `destroy` of the file, and is read by whoever may read the table. A shell line that runs the same tool is kept as typed already, by the ruling of 2026-12-05.

**An environment's values are never kept.** `env` is written as its names and the size of each value. Reason: an environment is where a credential is most often handed to a program, and a name says which one without holding it.

### 5. When the whole passes the bound, text is cut and not dropped

The JSON of `arguments` is at most the bound, whole. When it is longer:

1. Every kept string in it is cut at half the bound, then half again, down to 64 characters, until the whole fits. A cut string is written as `{"cut": "its first characters", "chars": 20000}`, so its true length is known.
2. If it still does not fit, the longest argument is replaced by `{"omitted_chars": n}`, and the next, until it does.

`clipped` is true in either case.

This departs from the action log's decision 12, which went straight to step 2. Run on the stand-in: under that rule a `grep` with a 20,000-character pattern kept none of its pattern, and an `exec` whose object held one megabyte string kept none of its arguments. With step 1 the `grep` keeps its first 4,096 characters, and the `exec` keeps every name and every short value.

The work is bounded by the number of arguments and sixteen elements a collection, at most eight passes. Measured: 3 to 39 microseconds a call across six calls, the largest a megabyte argument.

### 6. A line's text, and what a line or a program printed

- **`line`.** The text handed to `cli`, as given, cut at the bound. A verb called inside a line has null; its parent's row holds the text.
- **`stdout`, `stderr`.** The first 8,192 characters of each stream of a `Run`.
- **`stdout_chars`, `stderr_chars`.** The whole length of each.

Ruled on 2026-12-12: a program run by `exec` is kept as a line is. Reason: `exec` now answers what the program printed, which it did not when the line was ruled, and running a program directly would otherwise be a hole in the trace.

Ruled on 2026-12-05, and unchanged: what is printed is kept whatever it was. A line that prints a file, as `cat` or `grep` do, leaves up to 8,192 characters of that file in `stdout`. That copy is kept for the log's lifetime, a `destroy` of the file does not remove it, and whoever may read the table may read it. `destroy`'s docstring gains one sentence that says so.

A here-document in a line is content, and it is in `line` up to the bound. So is a secret typed into a line.

### 7. An error's message is kept only where vfs or the host wrote it

`error_message` holds the message of the first fatal error when the error's kind is of the core vocabulary, `vfs.*`, and is not `vfs.internal`, `vfs.unsupported` or of the `vfs.unavailable` family, and its data carries no `vfs.engine_error`. Any other error keeps its kind in `error_kind` and no message. A raise keeps the exception's class name and none of its text.

This rules the action log's choice 32 as it was taken. Reason: a database driver's words can quote a failing row, which may hold part of a body, and a value written to a table kept a year cannot be unwritten. The kinds kept are worded by vfs from the call's own paths and arguments, which the row already holds.

**A policy's refusal keeps its message.** It is the reason the host's policy gave and the policy's name. This answers what part 5 left: the name of the policy that refused is read from `error_message`.

### 8. Every text value is made storable before it is put

`storable(text)` replaces each NUL and each unpaired surrogate with U+FFFD. It is applied to `line`, `stdout`, `stderr`, `error_message` and every string inside `arguments`, after the cut. It lives beside the kind in `src/vfs/kernel_store/calls.py`.

Reason: one value Postgres refuses would fail the whole flush it rides in, and the store would then drop every call row of that flush.

A name needs none of it, by part 2.

### 9. The row names the version, and keeps no entry id

`version` and `vid` hold the version a call left its entry at, when the call changed exactly one entry. They are read from the answer: the one row whose status is `created`, `updated`, `deleted` or `destroyed`. A call that changed many holds null in both.

**`entry_id` is not made.** This rules the action log's choice 30 with neither of its sides. That column was added so that the join from a call to its version row would be exact, and it needed a note passed from the storage to the call log through a context variable. Part 5's `call_id` on the version row is that exact join, from the other side and for a batch as well:

```sql
SELECT entry_id, version_number FROM vfs_versions WHERE call_id = :call;
```

So the column, the note and the three places in the storage that would have written it are not built. Part 5's table is 36 columns.

### 10. `log_text=False` keeps the log and leaves the text out

Ruled on 2026-12-05. The file system's constructor gains `log_text: bool = True`, and the sync face forwards it. When it is false, `arguments`, `line`, `stdout`, `stderr` and `error_message` are null in every row, and `clipped` is false. The lengths, the counts, `version` and `vid` are kept. No text a caller typed and none that was printed is then stored.

### 11. When the store is behind, text is shed first

A record put while 1,024 or more records wait is put without its five text values, with `clipped` true. The count is the records put and neither stored nor dropped, the flush in flight among them, read from part 6's account.

This rules the action log's choices 16 and 29 as they were taken. Reason: the buffer is bounded by rows and not by bytes, so the text is what must give. With the flight counted, at most 1,024 waiting records hold text at any time, and the row with who, what and how long is kept when its text cannot be.

### 12. Where the code lives

- **`src/vfs/ops.py`.** `LOGGED_TEXT` and `SIZED_TEXT`.
- **`src/vfs/call_log.py`.** `LOG_TEXT_CHARS`; the rules of decisions 2 to 7 and 9; the shedding of decision 11.
- **`src/vfs/kernel_store/calls.py`.** `storable`.
- **`src/vfs/base.py` and `src/vfs/sync.py`.** The `log_text` argument and its docstring line; the sentence in `destroy`'s docstring.

## Cost

The figures marked "the action log's run" were measured on 2026-12-05 on that spec's table, which kept subjects in a JSON column, and were not run again.

| What | Per | Figure |
|---|---|---|
| Building `arguments` | verb call | 3 to 39 microseconds on the stand-in (run). At 150,000 calls a day that is seconds of one core. |
| A statement | verb call | None. The text rides the row part 5 already writes behind. |
| Text standing | verb call | About 980 characters a row on average if a third of calls are lines, about 1,450 if half are (the action log's run). That is 147 to 217 MB a day. |
| The row with text | verb call | 1,639 bytes on SQLite and 1,184 on Postgres at a third lines, against about 450 without text (the action log's run). Part 5's subjects table and lookup indexes add about 250 to 300 to each. |
| The year | corpus | 60 to 150 GB with text, by the action log's arithmetic, against about 30 GB without. A host that wants less sets `log_text=False`, or a shorter lifetime in part 8. |
| Memory when the store is behind | process | At most 1,024 waiting records hold text. The action log's run put the worst case at 171 MiB when every row is at every column's full width in ASCII, and more with wide characters. An ordinary row is a few kilobytes. |

## Left as it is

- **What a read returned.** A read's rows are never copied. The log says what was asked and how many rows came back.
- **A redaction hook.** No function of the host's is called on a row's text. The switch is `log_text=False`.
- **A tool that declares which of its arguments are bodies.** Not taken; the ruling keeps a tool's arguments as given.
- **The whole output of a line.** The row keeps its first 8,192 characters and its length.

## Tests

Each is written and seen failing before the code that passes it.

In `tests/test_call_log_text.py`:

- `test_a_writes_content_is_written_as_its_size`, and `test_an_edits_old_and_new_are_sizes_in_every_operation`.
- `test_no_row_holds_a_body_for_any_op`: every op is called with a marked string in every body, and no column of any row holds the mark.
- `test_a_greps_pattern_and_a_searchs_query_are_kept`.
- `test_a_collection_is_its_length_and_its_first_sixteen`, at 10,000 `if_vids`, and `test_a_collection_is_not_walked_past_sixteen`, by a counting iterator.
- `test_a_tools_arguments_are_kept_as_given_one_level_deep`.
- `test_an_environments_values_are_sizes`.
- `test_arguments_over_the_bound_cut_their_text_and_keep_every_name`, and `test_arguments_are_always_valid_json`.
- `test_a_lines_text_and_each_stream_are_cut_at_the_bound_and_counted_whole`.
- `test_an_execs_output_is_kept_as_a_lines_is`.
- `test_an_engine_failures_message_is_not_kept_and_its_kind_is`, and `test_a_raise_keeps_its_class_name_and_no_text`.
- `test_a_policys_refusal_keeps_its_reason_and_its_name`.
- `test_a_nul_and_a_lone_surrogate_are_replaced_and_the_flush_lands`, on Postgres where its URL is set.
- `test_a_one_file_change_names_its_version_and_a_batch_names_none`.
- `test_log_text_false_stores_no_text_and_keeps_the_counts`.
- `test_text_is_shed_while_1024_records_wait_and_kept_below`.

In `tests/test_ops.py`: `test_every_str_parameter_is_declared_kept_or_a_body`, and `test_no_declared_name_is_missing_from_its_op`.

## Scope

- `src/vfs/ops.py`, `src/vfs/call_log.py`, `src/vfs/kernel_store/calls.py`, `src/vfs/base.py`, `src/vfs/sync.py`.
- The tests above.

Not in scope:

- **`log=False` and the removal of old rows.** Part 8.
- **The reference page's final shape.** Part 9.

## What the docs must say

The reference page's first paragraph says, in this order:

- The log keeps what callers typed: a line's text, a pattern, a query, a tool's arguments. A secret typed there is stored.
- The log keeps the first 8,192 characters a line or a program printed, a file's text included. That copy outlives a `destroy` of the file and is read by whoever may read the table.
- A body passed to a write or an edit is never stored; the row gives its size and names the version.
- An environment's values are never stored.
- `log_text=False` stores none of the text.

## Earlier decisions this reverses

- **The action log's decision 12, on fitting the bound:** the longest values replaced whole. Text is cut first (decision 5).
- **The action log's decision 12, on `entry_id` and the note that carries it:** not made (decision 9). Part 5's table is corrected to 36 columns.
- **The action log's decision 12, on `stdout` for `cli` only:** `exec` as well, by the ruling of 2026-12-12.
- **Part 5's path table:** `edit` named `edits` as a batch of paths. It is not one; `edit` takes `path` or `paths`, and `edits` is written here.

## Not checked

- **The stand-in is not the tree's code.** It was written for the probe from the rules above, and it covers the routed ops' kinds, not `cli` or the mount methods.
- **Every figure of text standing and of memory is the action log's,** run on its own table on 2026-12-05 and not run again on part 5's.
- **How many of a day's calls are lines or programs** is not known, and the text standing follows from it.
- **How Postgres compresses the text** was measured by the action log on Postgres 19 only.
- **What a tool is handed in practice.** No tool's real arguments were read.
- **This draft has had no review by a second reader.**

## One line

A row holds its call's arguments, a line's text and the first 8,192 characters printed, each bounded and made storable; a body is written as its size and found through the version the row names; a tool's arguments are kept as given and an environment's values never are.
