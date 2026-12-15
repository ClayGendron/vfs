# The words of a call are bound to the tool's schema by one table

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It is not reviewed and not built. It is part 6 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from decisions 6, 7 and 8 of [the host-tool spec](../2026-11-25-a-registered-host-tool-has-a-manual-in-vfs-bin-and-runs-by-name-through-run/spec.md), read through rulings 5 and 7 of [the umbrella](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md), under which the binding is done behind the verb and not in the shell. Every claim about the tree below is read on `dev` at `c279eb26`. Every result quoted from a run is from [the probe](probes/part_6_the_option_a_property_gets_and_what_a_word_becomes.py), whose [output](probes/part_6_output.md) is beside it; its first three sections are a prototype of the rules below and of Pydantic, and its last is `dev`.

## The outcome wanted

A tool is called with words, from Python and from a line alike, and the words mean one object.

```python
fs.exec("/.vfs/bin/publish", ["--target", "staging", "--dry-run", "report.md"], authority=ann)
# the same call as
fs.exec("/.vfs/bin/publish", arguments={"target": "staging", "dry_run": True, "file": "report.md"}, authority=ann)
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
- **A command inside a loop that reads is handed the loop's input.** Run on `dev`: in `printf 'a\nb\nc\n' | while read f; do echo got $f; cat; done` the `cat` took the lines `read` had left, as it does in bash. So a tool run in such a loop has input connected that nobody meant for it.
- **The obligation a server of `exec` holds today is to refuse that input.** "A thing that takes no input answers connected input with `invalid` and exit status 2 and runs nothing" (`src/vfs/storage/protocol.py:584-586`).
- **A read's byte budget admits the first body whatever its size.** `ReadBudget.charge` always admits the first non-empty body (`src/vfs/deadline.py:72-78`), so a budget cannot refuse one oversized file before it is fetched.

## The problem

An agent in a line types `publish --target staging report.md`, and an application in Python sends an object. The rulings make these one call, so something must turn the words into the object, and it must do so in one place: a binder in the shell and another for a connected server would drift, and the policy would see two shapes. The binder also has to be safe to guess at. An agent writes options from a manual it read once, so a wrong option must be refused by name, with the usage, and never bound to the nearest thing or dropped. And it must not surprise: a comma in a value stays a comma, a word that starts with `@` in an object stays text, and a tool that takes no input does not fail because a loop around it was reading a file.

## Decisions

### The binder

1. **One pure function binds words for every tool that has a schema.** It takes the schema's top-level `properties` and `required`, the words, and whether input is connected, and returns the object or one refusal. It reads no file and calls no verb; decision 12 does the reads it asks for. A registered function's call uses it here, and a connected server's tool uses the same function in part 12. It lives in `src/vfs/binding.py`. Reason: ruling 51; one grammar for both kinds of tool.
2. **The binder runs after the rung is proven and before the object is checked.** The order of a call is: the mask, the rung at `contribute`, the binding, the reads of decision 12, the bound of `TOOL_INPUT_BYTES`, part 5's strict check, the policies, the body. A caller below `contribute` is shown no refusal of the binder. Reason: part 5's decision 3; a usage error tells of the schema.
3. **An object given as `arguments` or as `--json` is never bound.** A string there that begins with `@` is text. `--json` takes one more spelling: `--json -` reads the object from connected input, which must then be UTF-8 JSON. `--json` with any other option or operand is refused. Reason: an object is data; and a line cannot always quote a large object as one word.
4. **`--help` as the first word prints the manual, and the words after it are not read.** This widens part 5's decision 4 from the only word to the first. `--help` and `--json` are reserved: a property named `help` or `json` has no option and is reached by an object. Reason: an agent types `publish --help` and sometimes leaves words after it; reading `--help` at the first word needs no schema, so it holds at `read`.

### The options

5. **An option is `--name value`, `--name=value` or, for a boolean, `--name` and `--no-name`. `--` ends the options.** A word after a value-taking option is its value even when it begins with a hyphen, and an option with no word after it is refused. There are no one-letter options and no bundling. A word that begins with a hyphen where an operand is expected is refused as an unknown option, unless it is `-` alone or comes after `--`. Reason: the source's decision 7; an agent that writes `-n 5` from habit is told the option's name and is never bound by guess.
6. **A property answers to its exact name, and to one alias where no other property claims it.** The alias is the name in lower case with hyphens: an underscore becomes a hyphen, and a hyphen is put where a lower-case letter or a digit meets an upper-case one and where a run of capitals meets a word. A spelling that two properties would share, as an exact name, an alias or a negation, belongs to the exact name where there is one and otherwise to none. A name outside `[A-Za-z0-9][A-Za-z0-9_-]*` has no option. Reason: run on the prototype; an agent writes `--max-count` for `max_count`, and a shared alias must not pick a winner.
7. **A word becomes a value by the type of its property.** A local `$ref` into `$defs` or `definitions` is followed once, and a sole `null` alternative is set aside, before the row is chosen.

    | The property | The words and the value |
    |---|---|
    | a string | the word as it is, the empty word of `--x=` included |
    | a base64 string | the word, which must be base64; or `@path`, by decision 12 |
    | an integer | a decimal integer by JSON's grammar; kept exact at any size |
    | a number | a number by JSON's grammar; a whole spelling stays an integer; NaN, an infinity and an overflow are refused |
    | a boolean | `--x` is true, `--no-x` is false, `--x=true` and `--x=false`; the word after it is an operand |
    | an enum or a const | the member the word spells, by that member's type; a string member wins a spelling that two members share |
    | an array of scalars | each repeat of the option adds one item by the item's row, in order; a comma is data |
    | any other array | each repeat of the option adds one item, written as one JSON value |
    | an object, a model, a union of several types, or no type | one JSON value; a union that has a string arm takes the word itself where it is no JSON |

    Reason: the source's decision 6, kept row for row. A nested value is JSON and there is no second `key=value` grammar, as the source's rulings state.
8. **Operands fill what the options left, in the order of `required`.** Each operand fills the next required property that is a scalar and is not yet set. A last required array takes every operand that is left, each by its item's row; an option and operands for that one array are not mixed. No operand left leaves the array unset. An operand with nowhere to go is refused. An operand is never read as `@path`. Reason: the source's decision 7; `required` is declaration order for a registered function (part 4).
9. **A property the words did not set is left out of the object.** Reason: part 5's decision 10; the default is the function's.

### The refusals

10. **The binder refuses what it cannot bind exactly, as `vfs.invalid`, exit status 2.** The cases are: an unknown option; an option with no value; a scalar given twice; `--x` with `--no-x`; an operand with nowhere to go; a word that is not its property's type; an option and operands for one array; and `--json` with other words. Standard error holds one line that names the option or the operand's place and says what was wrong, then the manual's `Usage:` line, then `<name> --help` for the rest. The refused word is never printed. A missing required argument and a value outside a bound are part 5's check, whose lines name the option's spelling beside the argument. Reason: the source's decision 7; a value may be a secret.

### Connected input and files

11. **Connected input is bound to one property, or is left unread.** A host names the property with `@tool(stdin="body")`; a name that is no parameter is `ValueError` when the tool is decorated, and a type that takes no input is `TypeError` when it is installed. With no name given, the input property is the one required property the words left unset, where exactly one is left and its type takes input. The types that take input are a string, a base64 string, an array and an object. Text is read as strict UTF-8 with its line ends kept, a base64 string is made from the raw bytes, and an array or an object is read as UTF-8 JSON of that shape; input that is not what its property takes is `vfs.invalid`, status 2. Input connected and empty is bound as the empty value. Where the words already set the input property, or no property is waiting for input, the input is left unread and the call goes on; a required argument that is then missing is refused by part 5's check, by name. Reason: run, a command inside a loop that reads is handed the loop's input, and a tool that failed there with status 2 would break `while read f; do publish --target "$f"; done`. A program that takes no input does not fail for having some. This reverses the lean of the source and of the protocol's obligation, and it is choice 1.
12. **`@path` as the value of a string or a base64-string option reads the caller's file, as the caller.** `@@text` is the text `@text`. The path is resolved from the call's `cwd`. Each file is read by the public `read`, with the caller's authority, in the order of the words: it is a verb call of its own, with its own step for the policies and its own row of the log, whose parent is this call's row. A string takes the file as strict UTF-8, and a base64 string takes its raw bytes. A read that is refused ends the call with the read's own error, exit status 1, and the function is not entered. Before each read the file's `size` is asked by one `stat`, and a file past what is left of `TOOL_INPUT_BYTES` is `vfs.budget_exhausted`, status 137, with no read. Reason: the source's decision 8. The `stat` is there because a read's own budget admits one body of any size; a file that grows between the two calls is held once and then refused, and the docstring says so.
13. **`TOOL_INPUT_BYTES` counts everything a call brings.** The words, the connected input that is bound, each file read by `@path`, and the growth of base64, as bytes, are one total. Reason: part 5's decision 8, with the two new sources of bytes.

### What a policy and a manual show

14. **The policy is shown the bound object.** The step of part 5's decision 11 holds the object after the binding: the value an option gave, the text a file gave and the input a property was bound to. Its `args` is empty and its `stdin` is the input as given. Reason: a policy judges what the function will be handed, and a second shape for words would be a second thing to parse.
15. **The manual gains a `Usage:` line and each row its option.** After the docstring and before `Arguments:` the manual holds one line: the name, each required scalar as an operand in order, a last required array as `<name>...`, and `[options]`. Each argument's row begins with its spellings, `--max-count`, in place of the bare name, and a property with no option is marked `(by --json only)`. The input property's row says that it takes connected input. Reason: the manual is what an agent reads before it types; part 4 left the line to this part.

## Cost

The binder is linear in the number of words and their bytes, and in the number of properties for the table of spellings, which is built once when the tool is installed. It issues no statement. Each `@path` is two verb calls, a `stat` and a `read`, at their own cost, and a call with no `@path` adds none. Nothing here rides on the corpus, the catalogue's size or a lock. At 150,000 verb calls a day the binding adds no read of rights and no row beyond part 5's.

## Left as it is

- **Part 5's check, its policies, its deadline and its answer.**
- **The signature of `exec`.**
- **`read`**, which is called as it is.
- **How a line decides that input is connected, and how it hands the bytes over**: part 9. The seam is fixed here: a line asks the binder whether a call's words leave a property waiting for input, and feeds the call only when they do.

## Tests

Each is written first and seen failing.

`tests/test_tool_binding.py`, on the binder alone, with no file system:

- One accepted and one refused case for each row of decision 7's table, with the exact JSON type of the value: the cases the probe prints for integers and numbers, an empty string by `--x=`, a comma kept inside one item of an array, repeats in order, a JSON item for an array of models, and the string arm of a union.
- The spellings: each name the probe prints and its alias; two names that share an alias keep their exact names alone; a boolean and a property named `no_<it>`; `help` and `json` have no option; a name outside the grammar has none.
- Operands: required scalars in order, a last array that takes the rest, no operand for it leaves it unset, a surplus operand, a hyphen-first operand with and without `--`, and `-` alone.
- One case for each refusal of decision 10, with status 2, the option named, the `Usage:` line present and a marker value absent.
- A property the words did not set is absent from the object, and `--x=false` is present as `false`.

`tests/base/test_tools.py`:

- Words and the object they mean give equal answers, and a policy is shown equal steps.
- Below `contribute`, a call with a wrong option answers as part 5's table does and shows no usage.
- `--help` first with words after it prints the manual at `read` and runs nothing.
- Connected input: bound to a named property; bound to the one required property left; left unread where none is waiting, with the function entered once; left unread where the words set the property; empty input bound as the empty string while `None` binds nothing; bad UTF-8 and bad JSON refused; `--json -` with and without input.
- `@path`: read as the caller from `cwd`; `@@` is text; a file the caller may not read ends the call with the read's kind and status 1, the function is not entered, and the policies were shown one `read` step; a file past the budget is 137 with one `stat` and no `read`; `@` in an object and in an operand is text.
- The manual of the outcome's tool holds the `Usage:` line and the option spellings, byte for byte.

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
- The docstring of `SupportsExec` (`src/vfs/storage/protocol.py:584-586`): obligation (b) is reworded if choice 1 stands, from "answers connected input with `invalid`" to "leaves unread the input it does not take".

## Earlier decisions this reverses

- **The host-tool spec's decision 8, in two places**: an ambiguous or surplus input is refused there and is left unread here (decision 11); and a tool's usage is refused there when the descriptor changed between a line's parse and the call, which has no subject now that the binding is done inside the call.
- **The same spec's placing of the binder in the shell**, by the umbrella's rulings 4 and 5.
- **Obligation (b) of `SupportsExec`**, for a tool, by decision 11, if choice 1 stands.
- **Part 5's decision 4**, widened from the only word to the first (decision 4).
- **Part 4's manual**, which gains a line and changes each row's first column (decision 15).

## Not checked

- Nothing was built and no test was run. The alias and the two number patterns were prototyped in the probe; the binder was not.
- Whether a value the binder makes always passes part 5's strict check for its own row, for every type Pydantic publishes, was reasoned from the schema shapes the probe prints and not run end to end.
- The enum row's "a string member wins" was not prototyped.
- What `read` answers for a file that is no UTF-8 when a string is asked, and which column of `stat` gives the size the read will return, were not run.
- That the line can ask the binder before it feeds a call is part 9's to prove.
- No spec review was run on this part.

## Choices to confirm

1. **What connected input does for a tool that has no property waiting for it.** The side taken: it is left unread and the call goes on (decision 11). The other side, which the source and the protocol's docstring lean to, refuses the call with status 2; it catches `cat file | tool` typed by mistake and breaks a tool inside a loop that reads.
2. **Whether `--help` after other words prints the manual.** The side taken: only as the first word (decision 4). The other side reads it at any option's place, which needs the schema before the rung is known to be enough.
3. **One-letter options.** The side taken: none (decision 5).
4. **What a refused `@path` read exits with.** The side taken: status 1, carrying the read's own error (decision 12). The other side is the status of the read's kind, where a missing file would be 127 and read as a missing command.

## One line

One pure function turns a call's words into the object they mean, by the type of each property and with no guess, after the caller's rung is proven and before the object is checked; piped input goes to the one property that waits for it or is left unread, `@path` reads a file as the caller, and a word the grammar refuses is exit status 2 with the option's name.
