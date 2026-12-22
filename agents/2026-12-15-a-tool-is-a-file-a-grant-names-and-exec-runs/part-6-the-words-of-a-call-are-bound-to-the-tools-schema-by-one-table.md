# The words of a call are bound to the tool's schema by one table

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It was reviewed that day, "Not yet" ([the review](plan-reviews/part-6-plan-review.md)); this text answers every finding of that review, and the section "Answers to the review of 2026-12-15" names where. It has not been reviewed again as a spec; built on 2026-12-16 in `18789bfd` and review-fix commit `8febc0e9` (argument binding, stdin and `@path` reads in `src/vfs/binding.py`, `src/vfs/tool_input.py`, `src/vfs/catalogue.py` and `src/vfs/tools.py`, pinned by `tests/test_tool_binding.py`, `tests/base/test_tools.py` and `tests/test_tools.py`). Later changed by part 2 of [the rebuild plan](../2026-12-17-a-tools-manual-is-an-entry-of-the-root-storage-and-read-runs-it/plan.md) (`13fbe93f`), where `read` runs every tool: the binder of decision 2 runs after a proof of `read`, and no longer of `contribute`. It is part 6 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from decisions 6, 7 and 8 of [the host-tool spec](../2026-11-25-a-registered-host-tool-has-a-manual-in-vfs-bin-and-runs-by-name-through-run/spec.md), read through ruling 5 and decision 7 of [the umbrella](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md), under which the binding is done behind the verb and not in the shell. Every claim about the tree below is read on `dev` at `c279eb26`. `dev` moved to `29591618` that day, which builds the session spec, and was merged into the work branch as `e33b6af1`; this text was read again against the merged tree and its two probes were run again on it and printed what they printed before. Every line cited is of `c279eb26`; at `29591618` each stands at another line with the same text, and no decision changed. One sentence was added to decision 12, on a call through a session. Every result quoted from a run is from [the probe](probes/part_6_the_option_a_property_gets_and_what_a_word_becomes.py), whose [output](probes/part_6_output.md) is beside it, or from [the probe written for the review](probes/part_6_review_what_a_loop_hands_a_command_and_what_read_gives_for_a_bytes_body.py) and [its output](probes/part_6_review_output.md). The first probe's first three sections are a prototype of the rules below and of Pydantic, and its last is `dev`.

## The outcome wanted

A tool is called with words, from Python and from a line alike, and the words mean one object.

```python
fs.exec("/bin/publish", ["--target", "staging", "--dry-run", "report.md"], authority=ann)
# the same call as
fs.exec("/bin/publish", arguments={"target": "staging", "dry_run": True, "file": "report.md"}, authority=ann)
```

`cat notes.txt | word_count` hands the piped text to the one argument that is waiting for it. `--body @draft.md` reads the caller's file, as the caller. A word the grammar refuses answers exit status 2 and names the option, and the function is not entered.

## Builds on

- **[Part 5](part-5-exec-runs-a-registered-function-for-a-caller-who-holds-contribute-given-an-object.md)**: the proof of the rung, the strict check of the object, the one step a policy is shown, and `TOOL_INPUT_BYTES`. This part puts words in front of that check and changes nothing after it.
- **[Part 4](part-4-a-registered-function-is-a-name-and-a-manual-in-vfs-bin-shown-by-the-callers-rung.md)**: the schema of a tool, published in declaration order, and the manual.
- **The verb `exec`**, on `dev`: `args`, `stdin`, where `None` is input not connected and `b""` is input connected and empty, and `cwd` (`src/vfs/base.py:2440-2496`).
- **The verb `read`**, on `dev`, called as the caller.
- **Ruling 51** of 2026-12-06: a tool's schema is its option grammar.

## Terms

- **Word.** One string of `args`. A word is never split again.
- **Option.** A word that begins with `--` and names a property. **Operand.** A word that is no option and no option's value.
- **Property.** One key of the schema's top-level `properties`, which for a registered function is one parameter.
- **Spelling.** A string an option may be written as: the property's exact name, or its alias.
- **Input property.** The property connected input is bound to, where there is one.
- **Binder.** The function that turns a schema, the words and the input into one object, or one refusal.

## What the code does today

- **`exec` takes words and hands them on.** The words are gated for type and for a NUL and are passed to whatever serves the path (`base.py:2483-2496`). Nothing in `src/` binds a word to a schema; under part 5 any word but `--json` and `--help` is `vfs.invalid`.
- **A name's alias is computable by two boundaries.** Run on the prototype: `max_count` and `maxCount` both give `--max-count`, `HTTPStatus` gives `--http-status`, `getURLFor` gives `--get-url-for`, and `a1B2` gives `--a1-b2`. Where two properties would share an alias, the prototype keeps each exact name and drops the alias: `{max_count, maxCount}` answer to `--max_count` and `--maxCount` alone.
- **JSON's number grammar is two patterns.** Run: `7`, `-7` and `9007199254740993` are integers, the last kept exact; `007`, `+7`, `.5`, `5.`, `0x10`, `NaN`, `Infinity` and the empty word are refused; `7.0` and `1e2` are numbers and no integers; `1e309` is refused as not finite.
- **Pydantic's schema says which row of the table a property takes.** Run: a string, an integer, a number and a boolean each have a `type`; a `Literal` is an `enum` with its `type`; a list of strings is an array whose `items` has a `type`; a list of models is an array whose `items` is a `$ref`; an optional model is an `anyOf` of a `$ref` and `null`; `int | str` is an `anyOf` of two types; a mapping is an object with `additionalProperties`; and a field given `contentEncoding: base64` carries it.
- **A command is told whether input is directly connected to it.** The machine marks a command's input `piped` only when "it is a pipeline's stage after the first, or redirects its own input" (`src/vfs/shell/invocation.py:256-258`). Run on `dev`, by the review and again for this text: `printf 'x\ny\n' | while read f; do glob '*.md'; done` answers status 0 with `glob` run twice, and `printf 'x\n' | glob '*.md'` and `glob '*.md' < /a.md` each answer status 2, "standard input was not read". A program of the library that reads, such as `cat`, takes what a loop's `read` left, as in bash; a program that does not read is handed nothing inside a loop and refuses a pipe typed straight at it. The first draft of this part read the `cat` run as showing that a tool in a loop has input nobody meant for it; it does not.
- **The obligation a server of `exec` holds today is to refuse that input.** "A thing that takes no input answers connected input with `invalid` and exit status 2 and runs nothing" (`src/vfs/storage/protocol.py:584-586`).
- **A read's byte budget admits the first body whatever its size.** `ReadBudget.charge` always admits the first non-empty body (`src/vfs/deadline.py:72-78`), so a budget cannot refuse one oversized file before it is fetched.
- **What `read` and `stat` give for the two kinds of body.** Run: `read` with `columns={"content", "data"}` answers a file written as text with `content` and no `data`, and a file written with `data=` with `data` and no `content`, ASCII bytes included; a plain `read` of a bytes file answers neither. `stat` gives `size_bytes`, 13 for a text of 13 UTF-8 bytes and 9 for 9 bytes, and `source`, `text` or `bytes`. A `read` with `range=(0, 4)` answers the first 4 bytes of a text body where `columns` is `content` alone and the first 4 bytes of a bytes body where it is `data` alone; with both columns a range is `vfs.invalid`. So one ranged read bounds a body of either kind once its source is known.
- **Pydantic's shapes for an optional enum.** Run by the review: `Color | None`, for an `Enum` class, is `{"anyOf": [{"$ref": "#/$defs/Color"}, {"type": "null"}]}`; a list of them has `items` as a bare `$ref`; `Literal[True]` is `{"const": true, "type": "boolean"}`; and `Literal["a", 1]` is an `enum` with no `type`.

## The problem

An agent in a line types `publish --target staging report.md`, and an application in Python sends an object. The rulings make these one call, so something must turn the words into the object, and it must do so in one place: a binder in the shell and another for a connected server would drift, and the policy would see two shapes. The binder also has to be safe to guess at. An agent writes options from a manual it read once, so a wrong option must be refused by name, with the usage, and never bound to the nearest thing or dropped. And it must not surprise: a comma in a value stays a comma, a word that starts with `@` in an object stays text, and a tool that takes no input does not fail because a loop around it was reading a file, which the machine's own mark of directly connected input already gives.

## Decisions

### The binder

1. **One pure function binds words for every tool that has a schema.** It takes the schema's top-level `properties` and `required`, the words, and whether input is connected, and returns the object or one refusal. It reads no file and calls no verb; decision 12 does the reads it asks for. A registered function's call uses it here, and a connected server's tool uses the same function in part 12. It lives in `src/vfs/binding.py`. A schema with no top-level `properties` has no option and no operand: its tool is called by an object, and any other word is refused by decision 10. Reason: ruling 51; one grammar for both kinds of tool.
2. **The binder runs after the rung is proven and before the object is checked.** The order of a call is: the mask, the rung at `contribute`, the binding, the reads of decision 12, the bound of `TOOL_INPUT_BYTES`, part 5's strict check, the policies, the body. A caller below `contribute` is shown no refusal of the binder. Reason: part 5's decision 3; a usage error tells of the schema.
3. **An object given as `arguments` or as `--json` is never bound.** A string there that begins with `@` is text. `--json` takes one more spelling: `--json -` reads the object from connected input, which must then be UTF-8 JSON. `--json` with any other option or operand is refused. Connected input is bound only for a call made with words; with `arguments` or `--json <object>` it is treated as input no property is waiting for, and is refused by decision 11. Reason: an object is data; and a line cannot always quote a large object as one word.
4. **`--help` as the first word prints the manual, and the words after it are not read.** This widens part 5's decision 4 from the only word to the first. `--help` and `--json` are reserved: a property named `help` or `json` has no option and is reached by an object. The step's `args` is `("--help",)` alone; the words after it are not read, not shown and not logged by the catalogue. Reason: an agent types `publish --help` and sometimes leaves words after it; reading `--help` at the first word needs no schema, so it holds at `read`.

### The options

5. **An option is `--name value`, `--name=value` or, for a boolean, `--name` and `--no-name`. `--` ends the options.** A word after a value-taking option is its value even when it begins with a hyphen, and an option with no word after it is refused. A word is split at its first `=`. Options and operands may come in any order before `--`. `--no-name` takes no `=`, and `--json` takes its object as the next word only; each other form, `--help=` among them, is an unknown option. There are no one-letter options and no bundling. A word that begins with a hyphen where an operand is expected is refused as an unknown option, unless it is `-` alone or comes after `--`. Reason: the source's decision 7; an agent that writes `-n 5` from habit is told the option's name and is never bound by guess.
6. **A property answers to its exact name, and to one alias where no other property claims it.** The alias is the name with a hyphen put at each match of `(?<=[a-z0-9])(?=[A-Z])` and of `(?<=[A-Z])(?=[A-Z][a-z])`, each underscore made a hyphen, in lower case. An alias that is `help` or `json` is dropped, so a property `JSON` or `Help` is reached by its exact name. A boolean's negations are `--no-` before each of its spellings, and a negation is dropped where any other spelling claims it. An alias that begins `no-` is kept unless it is shared. A spelling that two properties would share, as an exact name, an alias or a negation, belongs to the exact name where there is one and otherwise to none. The probe's prototype drops every alias that begins `no-`; this rule is the decision and the prototype is not. A name outside `[A-Za-z0-9][A-Za-z0-9_-]*` has no option. Reason: run on the prototype; an agent writes `--max-count` for `max_count`, and a shared alias must not pick a winner.
7. **A word becomes a value by the type of its property.** Before the row is chosen, for the property and again for an array's `items`: a sole `null` alternative of `anyOf`, `oneOf` or a list in `type` is set aside, and then one local `$ref` into `$defs` or `definitions` is followed. The rows are tried in this order: an enum or a const, a base64 string, and then the table's order. So an optional `Enum` takes `--maybe red`, and `Literal[True]` is a const that takes a word.

    | The property | The words and the value |
    |---|---|
    | a string | the word as it is, the empty word of `--x=` included; or `@path`, by decision 12 |
    | a base64 string | the word, which must be base64; or `@path`, by decision 12 |
    | an integer | a decimal integer by JSON's grammar; kept exact at any size |
    | a number | a number by JSON's grammar; a whole spelling stays an integer; NaN, an infinity and an overflow are refused |
    | a boolean | `--x` is true, `--no-x` is false, `--x=true` and `--x=false`; the word after it is an operand, and the word `true` or `false` there is refused, naming `--x=false` and `--no-x` |
    | an enum or a const | the member the word spells, by that member's type; a string member wins a spelling that two members share |
    | an array of scalars | each repeat of the option adds one item by the item's row, in order; a comma is data |
    | any other array | each repeat of the option adds one item, written as one JSON value |
    | an object, a model, a union of several types, or no type | one JSON value; a union takes the JSON value only where its JSON type is one of the union's arms, and otherwise, where there is a string arm, the word itself |

    After `--` the word `true` or `false` is an operand like any other. Reason: the source's decision 6, kept row for row but for the boolean's refusal: `--force false a.md` would otherwise set `force` true and bind `false` as a file, and the tool would run. A nested value is JSON and there is no second `key=value` grammar, as the source's rulings state. Built, and changed on 2026-12-21: in a union with a string arm, as a `Decimal` is published, a number that a float would change is kept as the word, so `--price 100000000000000000.01` arrives with every digit; a number a float holds is a number still.
8. **Operands fill what the options left, in the order of `required`.** Each operand fills the next required property that is not yet set and whose row is a string, a base64 string, an integer, a number or an enum; a boolean and a property of the table's last row are set by their options alone. An array takes the operands left only where it is the last name of `required`, each by its item's row; any other required array is set by its option alone. An option and operands for that one array are not mixed. No operand left leaves the array unset. An operand with nowhere to go is refused. An operand is never read as `@path`. Reason: the source's decision 7; `required` is declaration order for a registered function (part 4).
9. **A property the words did not set is left out of the object.** Reason: part 5's decision 10; the default is the function's.

### The refusals

10. **The binder refuses what it cannot bind exactly, as `vfs.invalid`, exit status 2.** The cases are: an unknown option; an option with no value; an option of any property but an array, given twice; `--x` with `--no-x`; the word `true` or `false` after a boolean option; an operand with nowhere to go; a word that is not its property's type; an option and operands for one array; and `--json` with other words. Standard error holds one line that names the option or the operand's place and says what was wrong, then the manual's `Usage:` line, then `<name> --help` for the rest. The refused word is never printed. An unknown option is named by its text before the first `=` where that text is in the grammar of decision 6, and otherwise by its place among the words; what follows `=` is never printed. A missing required argument and a value outside a bound are part 5's check, whose lines gain the option's spelling beside the argument's path where the call was made with words. Reason: the source's decision 7; a value may be a secret. Built, and changed on 2026-12-21: an unknown option longer than 200 characters is named by its place as well, so a refusal never echoes a word of any length.

### Connected input and files

11. **Connected input is bound to one property, or the call is refused.** A host names the property with `@tool(stdin="body")`; a name that is no parameter is `ValueError` when the tool is decorated, and a type that takes no input is `TypeError` when it is installed. With no name given, the input property is the one required property the words left unset, where exactly one is left and its type takes input. The types that take input are a string, a base64 string, an array and an object. Text is read as strict UTF-8 with its line ends kept, a base64 string is made from the raw bytes, and an array or an object is read as UTF-8 JSON of that shape; input that is not what its property takes is `vfs.invalid`, status 2. Input connected and empty is bound as the empty value. Where the words already set the input property, or no property is waiting for input, connected input is `vfs.invalid`, status 2, saying that the input was not read, and nothing runs. A line connects a tool's input only where the machine marks the command's input directly connected, so a tool inside a loop that reads is handed `None` and runs; run on `dev`, `glob` refuses a direct pipe with status 2 and runs inside such a loop. Reason: the source's decision 8 and obligation (b) of `SupportsExec`, which stand; `cat report.md | publish --target prod` must not answer 0 with the report unread. After a release, accepting what was once refused is additive and refusing what was once accepted breaks callers, so the refusal is the side to take first. Built, and changed on 2026-12-21: where the host named the property and an operand filled it, the refusal says so, as `argument 1 was bound to --text, which takes it`, since the manual shows `--text` as the one that takes connected input; what is bound and what is refused did not change. The first draft took the other side on a misreading of `dev`; it is choice 1.
12. **`@path` as the value of a string or a base64-string option reads the caller's file, as the caller.** `@@text` is the text `@text`. `@path` and `@@` are read only where the property's own row is the string row or the base64 row; an item of an array, a member of an enum and the string arm of a union take the word as it is. The binder cannot tell a word that was typed from one that a variable gave, so `--message "$line"` reads a file when the line begins with `@`; a word built from data is sent as an object or with its leading `@` doubled, and that is choice 5. The path is resolved from the call's `cwd`. Each file is read by the public `read`, with the caller's authority, in the order of the words: it is a verb call of its own, with its own step for the policies and its own row of the log, whose parent is this call's row. Through a session the read is made on the file system inside the session's scope, as a tool's own calls are by part 7's decision 6: its row names the session, and it passes no guard, so the file is not remembered as shown to the session. Before each read one `stat` asks the file's `size_bytes` and `source`. The `stat` is the public verb, as the caller, with its own step and row, and a `stat` that is refused ends the call as a refused read does. A file past what is left of `TOOL_INPUT_BYTES` is `vfs.budget_exhausted`, status 137, with no read. The read is then ranged, `range=(0, left + 1)` for `left` bytes of budget, with `columns={"content"}` for a text source and `columns={"data"}` for a bytes one, and a body that comes back longer than `left` is refused the same way. A text body gives a string its text and a base64 string its UTF-8 bytes; a bytes body gives a base64 string its bytes and a string their strict UTF-8 decoding, and a body that is no UTF-8, for a string property, is `vfs.invalid`, status 2, naming the option. A read that is refused ends the call with the read's own error, exit status 1, and the function is not entered. Reason: the source's decision 8. The `stat` is there because a read's own budget admits one body of any size, and because a range is asked of one column, which the source names. The range is there so that a file replaced by a larger one between the two calls is fetched to one byte past the budget and no further, which is the source's test, "no oversized body fetched".
13. **`TOOL_INPUT_BYTES` counts everything a call brings.** The words, the connected input that is bound, each file read by `@path`, and the growth of base64, as bytes, are one total. The total of what a call brings is checked as each part arrives, and the object's text is then checked by part 5's decision 8, since JSON's escaping can make the text longer than what was brought; either refusal is `vfs.budget_exhausted`, status 137. Reason: part 5's decision 8, with the two new sources of bytes.

### What a policy and a manual show

14. **The policy is shown the bound object.** The step of part 5's decision 11 holds the object after the binding: the value an option gave, the text a file gave and the input a property was bound to. Its `args` is empty and its `stdin` is `None`: input that was bound is in the object. Reason: a policy judges what the function will be handed, and a second shape for words would be a second thing to parse.
15. **The manual gains a `Usage:` line and each row its option.** After the docstring and before `Arguments:` the manual holds one line: the name, each required property an operand fills in order, an array that is the last name of `required` as `<name>...`, and `[options]`. Each argument's row begins with its spellings, `--max-count`, in place of the bare name; a boolean's row shows its `--no-` spelling; and a row is marked `(by --json only)` only where no option and no operand reaches it. The input property a host named says in its row that it takes connected input. Where the host named none, the manual holds one line after `Usage:`: `Input: bound to the one required argument the words leave unset, where it is text, base64, an array or an object.` Reason: the manual is what an agent reads before it types; part 4 left the line to this part. Built, and changed on 2026-12-21: the `Input:` line is printed only where some required argument can take input, since a tool with no such argument refuses all input.

## Cost

The binder is linear in the number of words and their bytes, and in the number of properties for the table of spellings, which is built once when the tool is installed. It issues no statement. Each `@path` is two verb calls, a `stat` and a ranged `read` of at most the budget left and one byte, at their own cost, and a call with no `@path` adds none. Nothing here rides on the corpus, the catalogue's size or a lock. At 150,000 verb calls a day the binding adds no row beyond part 5's. It adds one read of rights in one case: a line that runs a tool with input directly connected asks the catalogue whether to feed it, and the catalogue proves the caller's rung for that answer, which is one `rungs_at` of one path beside the one the call itself makes. A tool call with no input connected, and every direct call of `exec`, adds none.

## Left as it is

- **Part 5's check, its policies, its deadline and its answer.**
- **The signature of `exec`.**
- **`read`**, which is called as it is.
- **How a line decides that input is connected, and how it hands the bytes over**: part 9. The seam is fixed here: a line asks the catalogue whether a call's words take the input, which is so where a property is waiting for it and for `--json -`, and feeds the call only when they do. A program the host resolves decides at its start whether to be fed (`src/vfs/shell/host_components.py:215-238`), which is before `exec` is called; so the catalogue proves the caller's rung at `contribute` first and answers that nothing is waiting for a caller below it, registered name or not. Part 5's leak test is owed again for a line, in part 9.

## Tests

Each is written first and seen failing.

`tests/test_tool_binding.py`, on the binder alone, with no file system. Each bullet is one node, named after it.

- `test_every_row_binds_or_refuses`: one accepted and one refused case for each row of decision 7's table, with the exact JSON type of the value: the cases the probe prints for integers and numbers, an empty string by `--x=`, a comma kept inside one item of an array, repeats in order, a JSON item for an array of models, and the string arm of a union, which takes `true`, `null`, `1.5` and `[1]` as words for `int | str`. An optional `Enum` takes its member's word, and a list of them takes repeats. `Literal[True]` takes the word `true`.
- `test_a_property_answers_to_its_name_and_one_alias`: each name the probe prints and its alias; `JSON` and `Help` have no alias; `no_json` keeps `--no-json` where no boolean `json` claims it; a boolean's negation is printed for each of its spellings; two names that share an alias keep their exact names alone; a boolean and a property named `no_<it>`; `help` and `json` have no option; a name outside the grammar has none.
- `test_operands_fill_required_in_order`: required scalars in order, a required boolean and a required object skipped, an array that is the last name of `required` taking the rest, an array that is not the last name taking none, no operand for it leaves it unset, a surplus operand, a hyphen-first operand with and without `--`, and `-` alone.
- `test_each_refusal_names_the_option_and_never_the_value`: one case for each refusal of decision 10, with status 2, the option named, the `Usage:` line present and a marker value absent; `--pasword=hunter2` is named `--pasword`, and a hyphen-first word outside the grammar is named by its place. `--force false` is refused and `--force -- false` binds `false` as an operand.
- `test_the_forms_of_an_option`: `--name=value`, a value that holds `=`, a hyphen-first value after a value-taking option, an option after an operand, and `--json=<object>`, `--no-x=<value>` and `--help=<value>` as unknown options.
- `test_a_schema_with_no_properties_takes_no_word`.
- `test_an_unset_property_is_left_out`: a property the words did not set is absent from the object, and `--x=false` is present as `false`.

`tests/base/test_tools.py`:

- `test_words_and_their_object_are_one_call`: words and the object they mean give equal answers, and a policy is shown equal steps, with `args` empty and `stdin` `None` where input was bound.
- `test_a_caller_below_contribute_sees_no_usage`: a call with a wrong option answers as part 5's table does and shows no usage.
- `test_help_first_prints_the_manual`: `--help` first with words after it prints the manual at `read`, runs nothing, and the step's `args` is `("--help",)`.
- `test_connected_input_is_bound_or_refused`: bound to a named property; bound to the one required property left; bound to a base64 string from bytes that are no UTF-8; bound to an array and to an object; refused with status 2 and zero entries of the function where none is waiting, where two required properties are left unset, where the words set the property, and where the call brought an object; empty input bound as the empty string while `None` binds nothing; bad UTF-8 and bad JSON refused; `--json -` with and without input.
- `test_stdin_names_a_parameter_that_takes_input`: `stdin=` naming no parameter raises `ValueError` at decoration, and one naming an integer raises `TypeError` at installation.
- `test_a_path_word_reads_the_callers_file`: read as the caller from `cwd`, for a string and for a base64 string, from a text file and from a bytes file; a bytes file that is no UTF-8, for a string, is `vfs.invalid`, 2; `@@` is text; a file the caller may not read ends the call with the read's kind and status 1, the function is not entered, and the policies were shown one `stat` step and one `read` step; a refused `stat` ends it the same way; a file past the budget is 137 with one `stat` and no `read`; a file replaced by a larger one between the `stat` and the `read` is 137, and the read asked for no more than the budget left and one byte; `@` in an object, in an operand, in an item of an array and in a union's string arm is text; a wrong option beside an `@path` makes no read; and the rows of the `stat` and the `read` have this call's row as their parent.
- `test_a_word_from_data_that_begins_with_at_is_read`: through a line, a variable whose value begins with `@` reads the file, and the same value sent in an object is text. It pins choice 5.
- `test_the_input_budget_counts_everything_brought`: words, input and a file that pass `TOOL_INPUT_BYTES` only together are 137.
- `test_the_check_names_the_option`: a missing required argument, in a call made with words, is named by its option's spelling.
- `test_the_manual_shows_usage_and_spellings`: the manual of the outcome's tool holds the `Usage:` line and the option spellings, byte for byte; a boolean's row shows `--no-`; a property named `json` is marked `(by --json only)`; a named input property's row says so, and with none named the `Input:` line stands.

The gate is `scripts/ci.sh`, and `scripts/docs.sh check` for the `stdin=` keyword's docstring.

## Scope

In: a new `src/vfs/binding.py`; `src/vfs/tools.py` (the `stdin=` keyword, the spellings table, the manual's `Usage:` line and rows); `src/vfs/catalogue.py` (the call's order, the reads of `@path`); the tests named; and part 4's test of the manual's bytes, which changes with decision 15.

Out, and where each goes:

- A line that feeds a call its input and learns from the binder whether to: part 9.
- A server's tool bound by the same function: part 12.
- One-letter options, `key=value` for a map, and a flag for each key of a nested object: not built; the source's choice 2 keeps one JSON grammar.
- Completion of an option's name for an agent: not built.

## What the docs must say

- The how-to page "Give an agent a tool" gains a section on calling a tool with words: the options, operands, `--json`, piped input and `@path`, and the sentence that a property the manual marks `(by --json only)` takes an object.
- `documentation/reference/shell.md` gains a short section, "A Tool's Options", with decision 7's table.
- The docstring of `exec` on the four faces: a tool's words are bound by its schema, and `stdin` is bound to one argument or the call is refused.
- The how-to page says that a word built from data is sent as an object or with its leading `@` doubled, since a string option reads `@path`.
- The docstring of `SupportsExec` is not changed: obligation (b) stands.

## Earlier decisions this reverses

- **The host-tool spec's decision 8, in one place**: a tool's usage is refused there when the descriptor changed between a line's parse and the call, which has no subject now that the binding is done inside the call.
- **The host-tool spec's boolean row**, in one case: the word `true` or `false` after a boolean option is refused (decision 7).
- **Part 5's decision 7**, whose lines gain the option's spelling beside the argument's path (decision 10).
- **The same spec's placing of the binder in the shell**, by the umbrella's rulings 4 and 5.
- **Part 5's decision 4**, widened from the only word to the first (decision 4).
- **Part 4's manual**, which gains a line and changes each row's first column (decision 15).

## Answers to the review of 2026-12-15

[The review](plan-reviews/part-6-plan-review.md) ended "Not yet", with two findings ranked High, five Medium and nine Low. Each is answered in the text above, and none is left open.

- **H1, the reason for leaving connected input unread is contradicted by `dev`.** The fact is corrected, decision 11 refuses, and choice 1 takes the side that can be loosened later. The two runs were made again and match the review's.
- **H2, eight inputs with two readings.** (a) decision 3; (b) decisions 8 and 10; (c) decision 8; (d) decision 7's order of steps and of rows; (e) decision 12 and the string row; (f) decision 5; (g) decision 10; (h) decision 6, where the rule and not the probe's prototype is the decision.
- **M1, the seam asks before the rung is proven.** "Left as it is" has the catalogue prove the rung first, and Cost names the one more `rungs_at`.
- **M2, what is asked of `read` and `stat`.** Decision 12: the columns, the public `stat`, a refused `stat`, and a body that is no UTF-8. The read is ranged by the source `stat` names, which was run for both kinds of body, so the source's test, "no oversized body fetched", is kept and not reversed.
- **M3, a value from data that begins with `@`.** Decision 12 names it, the docs carry the sentence, a test pins it, and it is choice 5.
- **M4, `--force false`.** Decision 7 refuses it; choice 6.
- **M5, fourteen promises with no test.** Tests holds each.
- **L1 to L9.** A union's string arm (decision 7); the step's `stdin` (decision 14); `--json -` in the seam; the step of `--help` (decision 4); the two totals (decision 13); the two unlisted changes and the citation of the umbrella; the `Input:` line and the marks of a manual (decision 15); a schema with no properties (decision 1); and a node for each test.

## Not checked

- Nothing was built and no test was run. The alias and the two number patterns were prototyped in the probe; the binder was not.
- Whether a value the binder makes always passes part 5's strict check for its own row, for every type Pydantic publishes, was reasoned from the schema shapes the probe prints and not run end to end.
- The enum row's "a string member wins" was not prototyped.
- That a caller below `contribute` learns nothing of a schema through the seam was reasoned by the review and not run; the seam is built in part 9.
- The order of decision 7's steps was reasoned from the shapes Pydantic publishes and not prototyped.
- That the line can ask the catalogue before it feeds a call is part 9's to prove.
- The text as revised has not been reviewed again.

## Choices to confirm

1. **What connected input does for a tool that has no property waiting for it.** The side taken: the call is refused with status 2, as the source and obligation (b) of `SupportsExec` have it (decision 11); it catches `cat file | tool` typed by mistake, and a tool inside a loop that reads is not touched, since the machine hands it no input there. The other side leaves the input unread and runs the tool; it can be taken later without breaking a caller, and the reverse cannot.
2. **Whether `--help` after other words prints the manual.** The side taken: only as the first word (decision 4). The other side reads it at any option's place, which needs the schema before the rung is known to be enough.
3. **One-letter options.** The side taken: none (decision 5).
4. **What a refused `@path` read exits with.** The side taken: status 1, carrying the read's own error (decision 12). The other side is the status of the read's kind, where a missing file would be 127 and read as a missing command.
5. **Which options read `@path`.** The side taken: every option whose row is a string or a base64 string, as the source's decision 8 has it (decision 12). A value that came from data and begins with `@` is then read as the caller's file and handed to host code, which may send it elsewhere; the docs say to send such a value as an object or to double the `@`. The other side reads `@path` only for an option the host marks, which closes that hazard and costs every host a mark on each argument that takes a file.
6. **Whether `--force false` is refused.** The side taken: it is (decision 7). The other side keeps the source's row, where `false` is the next operand and the flag is true.

## One line

One pure function turns a call's words into the object they mean, by the type of each property and with no guess, after the caller's rung is proven and before the object is checked; piped input goes to the one property that waits for it or the call is refused, `@path` reads a file as the caller, and a word the grammar refuses is exit status 2 with the option's name.
