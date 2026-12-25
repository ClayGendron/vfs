# Grep reads a pattern as its matcher does and refuses one it cannot

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was reviewed twice on 2026-12-25; every finding of [the review](reviews/part-8-spec-review.md) is answered in the text. Nothing is built. It is part 8 of [the plan](plan.md), and belongs to the first half of spec 9 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It serves the finding verbs of [the roadmap](../../context/standards/roadmap.md); no numbered story asks for it by name. Its sources are [grep reads a pattern as its matcher does](../2026-11-21-grep-reads-a-pattern-as-its-matcher-does/spec.md), [a pattern grep cannot read is refused](../2026-12-22-a-pattern-grep-cannot-read-is-refused-as-invalid-input/spec.md), [the gate reads a pattern with the matcher's parser](../2026-12-03-the-grep-gate-reads-a-pattern-with-the-matchers-parser/spec.md), [a long pattern does not hold the event loop](../2026-12-03-a-long-grep-pattern-does-not-hold-the-event-loop/spec.md) and [a glob with a dot-dot segment is refused](../2026-12-04-a-glob-pattern-that-holds-a-dot-dot-segment-is-refused-as-invalid/spec.md). It waits on no part. Parts 9 and 10 wait on it.

EXECUTED marks a fact run by a probe of this part at `0b0dbfda`, on Python 3.13.18. READ marks a fact read at the place named. INFERRED marks a conclusion from the two. The probes are:

- [every_pattern_only_the_gate_refuses](probes/part-8/every_pattern_only_the_gate_refuses.py) and its [output](probes/part-8/every_pattern_only_the_gate_refuses_output.md): "the differential probe".
- [what_the_verbs_answer_today](probes/part-8/what_the_verbs_answer_today.py) and its [output](probes/part-8/what_the_verbs_answer_today_output.md): "the verb probe".
- [what_a_piece_compiles_to](probes/part-8/what_a_piece_compiles_to.py) and its [output](probes/part-8/what_a_piece_compiles_to_output.md): "the size probe".
- [what_the_shell_does_with_a_dot_dot_name](probes/part-8/what_the_shell_does_with_a_dot_dot_name.py) and its [output](probes/part-8/what_the_shell_does_with_a_dot_dot_name_output.md): "the shell probe".
- [what_the_first_review_named](probes/part-8/what_the_first_review_named.py) and its [output](probes/part-8/what_the_first_review_named_output.md): "the review's probe".
- [what_a_brief_pattern_costs](probes/part-8/what_a_brief_pattern_costs.py) and its [output](probes/part-8/what_a_brief_pattern_costs_output.md): "the cost probe". It prints ratios of processor time, in wide bands.
- [what_a_zero_count_and_a_long_tail_do](probes/part-8/what_a_zero_count_and_a_long_tail_do.py) and its [output](probes/part-8/what_a_zero_count_and_a_long_tail_do_output.md): "the zero probe".

## The outcome wanted

Every pattern given to `grep` ends in one of two ways. It is searched for, or it is refused as `invalid` with words that say what is wrong with it.

```python
answer = await fs.grep("(" * 500 + "abc" + ")" * 500, authority=ada)
answer.errors[0].kind       # ErrorKind.invalid; today the call raises RecursionError
answer.errors[0].message    # Invalid: grep pattern '((((((('... (1003 characters): groups nest too deeply

answer = await fs.grep(r"\p{L}+", authority=ada)
answer.errors[0].message    # ...: the Unicode property class \p is not supported

answer = await fs.glob("/kb/../kb/*.md", authority=ada)
answer.errors[0].message    # Invalid: glob pattern '/kb/../kb/*.md': must not contain '..' segments
```

- **One parser reads the pattern.** It is the parser of the matcher that runs the search.
- **No pattern raises**, with one mount or with several, and in a shell line.
- **A pattern that is costly to compile does not stop other callers.** It compiles on a worker thread.
- **What is searched today is still searched**, with the same lines, but for the short list in decision 4 and the very long patterns named in decision 8.

## Builds on

- **The gram plan is read off the matcher's own parse**, by the second landing of [grep reads a pattern as its matcher does](../2026-11-21-grep-reads-a-pattern-as-its-matcher-does/spec.md) (`crates/vfs-core/src/gram_plan.rs`). This part does the same for the gate.
- **One pool and one hop**: `offload_pool` and `call_offloaded` in `src/vfs/offload.py`.
- **One admission walk for a glob**, `_admit` in `src/vfs/pattern_matching/glob.py`, which every glob channel passes.

## Terms

- **The matcher**: `Matcher` in `crates/vfs-core/src/verify.rs`, which compiles a pattern with the `regex` crate and finds the lines.
- **The crate's parser**: `regex-syntax` 0.8.11, the parser the `regex` crate uses. It makes two forms of a pattern. **The tree** (its `Ast`) keeps the pattern as it was spelled, with the place of each piece. **The meaning** (its `Hir`) is simplified, and spelling is lost.
- **The gate**: what decides whether a pattern is in the language of `grep`. Today it is `_gate` in `src/vfs/pattern_matching/grep.py`, over Python's parser.
- **The gram plan**: the three-byte pieces a file must hold for the pattern to match in it. The index is asked for them. A pattern with no plan is scanned, or refused as `unindexable_pattern`.
- **A piece**: one item of a pattern that matches a character, such as `a`, `.` or `\w`.
- **The loop**: the asyncio event loop, which serves every caller of the process.

## What the code does today

`compile_verifier` escapes a fixed string, wraps a word search in `\b(?:...)\b`, runs `_gate`, and hands the text to the matcher (READ, `src/vfs/pattern_matching/grep.py:162-180`). `_gate` parses with Python's `sre` parser, and walks the result for what vfs refuses (READ, `:267-380`). It catches `re.error` and nothing else. The storage calls `compile_verifier` on the loop (READ, `src/vfs/storage/backends/database/grep.py:279`), and so does the search of mounted tool servers (READ, `src/vfs/mcp_servers/fanout.py:606`). The matcher's constructor holds the interpreter's lock throughout (READ, `crates/vfs-core/src/python.rs:241-245`).

**Four patterns raise out of the verb** (EXECUTED, the verb probe):

| Pattern | What `grep` does |
|---|---|
| 500 nested groups | raises `RecursionError`; with two mounts, an `ExceptionGroup` of two |
| `a{99999999999}` | raises `OverflowError` |
| `a{` and 5,000 digits | raises `ValueError` |
| `(?u)(?a)a` | raises `ValueError` |

The last is new to this part. The source of 2026-12-22 says that no flag raises.

**A shell line is lost with it.** `echo before; grep -rE '<300 groups>' /kb; echo after` raises `RecursionError`, and `before` is never printed. It is raised by the shell's own reader, `verb_regex` in `src/vfs/shell/patterns.py`, for basic and extended patterns alike. With that error caught, the line prints `before`, then `grep: Regular expression too big`, then `after` (EXECUTED, the verb probe). A repeat count of 5,000 digits does the same by another error: the reader calls `int` on the digits, and Python raises `ValueError` past 4,300 of them (EXECUTED, the review's probe, in both forms).

**The two parsers part in both directions** (EXECUTED, the differential probe). It tried 615,006 patterns: every one and every pair of 122 pieces, and seeded draws of three to six. Both readers admit 25,795. The gate alone refuses 58,653, and the matcher alone 27,148. The gate raises on 33, all of the shape of `(?u)(?a)a`.

**A `..` in a glob matches nothing, in silence.** In all four channels the call succeeds: an including channel returns no row, and an excluding one excludes nothing (EXECUTED, the verb probe).

## The problem

Two parsers read each pattern, and they do not agree. Python's decides first and by its own limits, so a call raises where it should answer. Its words describe Python's language, which `grep` does not serve. Keeping the two alike means finding each difference, one at a time, on every Python version. And a pattern of a few characters can hold the loop while it compiles, so one caller delays all.

## Decisions

### 1. The matcher's constructor is the whole gate, and Python's parser leaves `src/`

Decided 2026-12-25: `Matcher::new` does five things in order.

1. It parses the pattern to the tree, with the crate's default nest limit of 250.
2. It walks the tree for the constructs of decision 2 and for the newline rules of decision 3, and refuses at the first one found.
3. It translates the tree to the meaning, with the options in force today.
4. It strips the newline from classes, wraps the meaning for a word search (decision 6), and strips leading and trailing `.*`, by the functions there today.
5. It compiles, and reads the gram plan.

The walk is a new module, `crates/vfs-core/src/pattern_language.rs`. It implements the crate's `Visitor` and runs under `ast::visit`, which keeps its stack on the heap, so no depth of pattern can overflow it (READ, `regex-syntax-0.8.11/src/ast/visitor.rs`). The module holds the list and every word of refusal.

`_gate`, `_walk_newline_capable`, `_class_admits_newline`, their constants and the imports of `re`, `re._parser` and `re._constants` leave `src/vfs/pattern_matching/grep.py`. The whole of it moves to `tests/support/oracles/matcher.py`, whose reference matcher runs on `re` and needs it. There it is a test oracle.

Reason: two parsers can only be kept alike one construct at a time, and Python's changes with each version of Python. It also ends the warnings: Python's parser gives a `FutureWarning` on a class such as `[[a]`, and the crate's gives none. Precedent: the gram plan had a second parser, and losing it ended the same kind of defect.

### 2. A construct that today's gate refuses stays refused, by name

Decided 2026-12-25: the tree is checked for this list. Each entry is refused with the words given.

| Construct | Seen in the tree as | Words |
|---|---|---|
| `\p{L}`, `\PL`, inside or outside a class | a Unicode class | `the Unicode property class \p is not supported` (`\P` for the negated letter) |
| `\x{41}`, `\u{41}`, `\U{41}` | a literal of kind `HexBrace` | `a character code in braces is not supported; use \xHH, \uHHHH or \UHHHHHHHH` |
| `\A` | assertion `StartText` | `the text anchor \A is not supported; use ^` |
| `\z` | assertion `EndText` | `the text anchor \z is not supported; use $` |
| `a++`, `a*+`, `a?+`, `a{2}+` | a `+` whose operand is a greedy repetition | `possessive quantifiers are not supported` |
| `a**`, `a{2}{3}`, `a*?*` | any other repetition whose operand is a repetition | `a quantifier cannot follow another quantifier; put the first in a group` |
| `^*`, `\b+`, `${2}`, `\<?` | a repetition whose operand is an assertion | `a quantifier cannot follow an anchor or a word boundary` |
| `(?<name>...)` | a named group without its `P` | `this spelling of a named group is not supported; use (?P<name>...)` |
| `(?P<a.b>...)`, `(?P<a[0]>...)` | a group name holding `.`, `[` or `]` | `a group name holds letters, digits and _ alone` |
| `(?U)`, `(?R)`, on or off, alone or on a group | flag `SwapGreed` or `CRLF` | `the flag U is not supported` (or `R`) |
| `(?-u)`, `(?-u:...)` | flag `Unicode` after the minus | `turning the flag u off is not supported` |
| `(?-i)`, `(?i-s)` | a flag set with no group that holds a minus | `a flag can be turned off only for a group; use (?-i:...)` |
| `a(?i)b`, `(a(?i)b)`, `a\|(?i)b` | a flag set with no group, past the start | `a flag for the whole pattern must stand at its start; use (?i:...)` |
| `[\w--\d]`, `[a-z--aeiou]` | a class operation of kind `Difference` | `the class difference -- is not supported; use && with a negated class` |

A flag set stands at the start when it belongs to an unbroken run of flag sets that opens the pattern. In a pattern with top-level alternatives, that run opens the first of them. So `(?i)a|b` and `(?i)(?s)a` stay served, as both readers admit them.

A repetition whose operand is a group is always served: `(?:^)*`, `(?:a+)+`.

Reason: the plan rules that the language does not widen here, since a pattern once admitted cannot be taken back after the freeze. The list is the plan's, completed by the differential probe. The probe added five: a quantifier on an anchor, a punctuated group name, a flag turned off with no group, `\U{...}`, and a newline that the parse drops (decision 3).

### 3. A newline can still never be matched, and the rule is read off the tree

Decided 2026-12-25: these are refused with today's words, `pattern matches a line terminator`:

- a literal newline outside a class, in any spelling: the character itself, `\n`, `\x0A`, `\u000A`, `\U0000000A`;
- a class, not negated, whose members are all the newline: `[\n]`, `[\n-\n]`.

They are refused wherever they stand, in `\n{0}` and in `[\n]|a` too. The tree is asked and not the meaning, because the meaning loses both: it drops the first and joins the second into one class (EXECUTED: the matcher admits both today, and only the gate refuses them).

A class that holds a newline among others, such as `[\na]`, `\s` or `[^x]`, is served with the newline removed, as today. A class that is left empty once the newline is removed, such as `[\n&&\s]` alone, is refused with the same words. White space that the flag `x` ignores is not a literal, so `(?x)a` followed by a newline and `b` stays served.

A class that was empty before the newline was removed, such as `[^\s\S]` or `[a&&b]`, is refused with `a class in the pattern matches no character`. It is refused today with the newline's words, which are not true of it (EXECUTED).

These two rules on an empty class are judged on the meaning, where the newline is removed, and not on the tree. The meaning has by then joined or dropped some of these classes, so `[\n&&\s]|a` and `[a&&b]{0}c` stay served as today (EXECUTED, the review's probe).

### 4. Three things served today are refused, and one group is read otherwise

Decided 2026-12-25: a list that is checked over the tree refuses a construct wherever it stands. So it refuses a few spellings that Python's parser took for something else. These are the only constructs that lose service:

- **`--` after the first member of a class, wherever Python took the hyphens for a range or for plain characters.** `[a-f--c]` is served today, and so is `[+--]`, which Python reads as the range from `+` to `-` and the matcher as `+` alone. `[ --]`, `[!--/]`, `[*--a]` and `[[:alpha:]--b]` are of the same kind. `[a--b]` is refused as a bad range. A class that opens with hyphens, such as `[--a]` or `[^--a]`, holds no difference and stays served (EXECUTED for what each does today, the review's probe). Python reads the two hyphens as a range or not by the order of the characters beside them. A rule that rests on that order cannot be stated to a caller. A caller who wants the range from `+` to `-` writes `[+,\-]`.
- **A quantifier on an anchor, where Python did not know the quantifier or the anchor.** `^{2, 3}` is plain text after an anchor to Python and a repetition to the matcher. `\<*` and `\b{start}*` are of the same kind: Python reads `\<` as an escaped `<`.
- **A quantifier on a quantifier, spelled with a space**: `a{2, 3}{2}`.

The differential probe drew patterns from a small set of pieces, so its counts show that each of the three occurs, not how often callers write them.

One narrow group moves the other way. Python and the crate can close a class at different places when it holds an unescaped `[`, as in `[]-[-a]]`. Three of the 615,006 patterns are refused by the gate and served by the matcher for that reason alone. They become served, as the matcher reads them. No name covers them, since the matcher sees no construct in them but a nested class, which both serve.

### 5. The words of a refusal are vfs's own for what it names, and short for the rest

Decided 2026-12-25: a refusal is one line. It never holds the crate's drawing of the pattern with a caret under it, which repeats the whole pattern (EXECUTED, `a{,2}` today).

| What failed | Words |
|---|---|
| nesting past the crate's limit, in the first parse or in the compile's own | `groups nest too deeply` |
| a count that does not fit in 32 bits | `a number in the pattern is too large` |
| the compiled program past the crate's 10,485,760 bytes | `the pattern is too large once its repetitions are written out` |
| any other failure of the compile | `the pattern cannot be compiled` |
| look-around | `look-around assertions are not supported` |
| `\1` to `\9`, `\0`, `(?P=name)` | `backreferences are not supported` |
| `(?>...)` | `atomic groups are not supported` |
| `(?(...)...)` | `conditional groups are not supported` |
| `(?a)`, `(?a:...)` | `the ASCII flag (?a) is not supported` |
| `\Z` | `the text anchor \Z is not supported; use $` |
| anything else | the crate's own words for the kind of error, then the piece of the pattern it points at, cut at 40 characters: `unclosed character class: '[bad'` |

The crate gives each error a kind and a place, which is enough to tell the rows apart. It calls `(?>`, `(?(`, `(?a` and `(?P=` one kind, "unrecognized flag", and the characters at the place separate them.

The compile parses a second time: `Matcher::new` prints the simplified meaning and the `regex` crate parses that text. A failure there is never about what the caller wrote. The only syntax error found is nesting: 248 groups pass and 249 do not, though the first parse allows 250 (EXECUTED, the verb probe), and [the review](reviews/part-8-spec-review.md) drew 250,000 patterns and found no other. The crate also gives its syntax error for a build that fails for a reason that is neither size nor syntax (READ, `regex-1.13.1/src/error.rs`, `from_meta_build_error`). So a syntax error of the second parse whose last line holds `nested parentheses/brackets` is `groups nest too deeply`, and any other failure of the compile, but for size, is `the pattern cannot be compiled`.

A pattern with half of a surrogate pair cannot cross to Rust. `compile_verifier` refuses it with the words a glob gives, `lone surrogate: U+D800`, in place of the text of Python's codec.

### 6. A word search is built from the parsed pattern and not from its text

Decided 2026-12-25: `ContentMatcher` and `Matcher::new` gain `word`. When it is set, the meaning is wrapped in two word boundaries, `Hir::concat` of the boundary, the pattern and the boundary. `compile_verifier` no longer writes `\b(?:...)\b`.

Two answers change, and both become right (EXECUTED, the verb probe, for what they are today):

- `foo)|(bar` with `word_regexp` is served today, because the brackets close the wrapper's own. It is refused, as it is without `word_regexp`.
- `(?i)FOO` with `word_regexp` is refused today, "at position 5" of a text the caller did not write. It is served, as it is without.

Reason: the gate must read what the caller wrote. With the text wrapped, a flag set at the start is never at the start, and a place in an error is never the caller's. For every pattern that both forms admit, the two wrappers give the same meaning, and a Rust test asserts it.

### 7. A pattern compiles on the loop only when it is brief, and on a worker otherwise

Decided 2026-12-25: `src/vfs/pattern_matching/grep.py` gains a predicate, `compiles_briefly(pattern, *, fixed_strings)`, and its two constants. A pattern is brief when either holds:

- it is a fixed string of at most 1,000 characters;
- it is a regular expression of at most 100 characters that holds no `{` and no backslash before an ASCII letter, and that either holds no `[`, or is all ASCII and holds exactly one.

Every other pattern compiles on the offload pool. No length is refused.

`src/vfs/offload.py` gains `compile_offloaded(executor, pattern, compile, *, fixed_strings)`. It calls `compile()` in place for a brief pattern and through `call_offloaded` for any other. Both callers hand it their own module's `compile_verifier`: the storage's `grep_rows`, with the executor it is given, and `_answer_grep` in `src/vfs/mcp_servers/fanout.py`, with `offload_pool()`. Both make their `Deadline` before that call. A `PatternError` raised on the worker comes back through the await and is caught where it is today.

Reason for the two characters: length alone does not say what a pattern costs. One `\w` compiles to at least 50,412 bytes and one `a` to 40 (EXECUTED, the size probe). So the seven characters `\w{200}` cost more than any thousand letters, and a counted repetition of anything is as large as its count. Every piece that a brief pattern can hold compiles to about 1,036 bytes at most of those measured, so a brief pattern stays within a few hundredths of the crate's limit.

Reason for the rule on `[`: size is not the whole cost. When case is folded, the parser visits every code point of every range of a class (READ, `regex-syntax-0.8.11/src/hir/mod.rs:1290-1305`), so a wide or a nested class is costly and compiles small. The default `smart` case folds a pattern with no capital. A class from the space to U+10FFFF, written twenty times in 100 characters, visits about 22 million code points, and an ASCII class nested in itself walks the wide class again at each level. Each costs at least half of what `\w{200}` costs (EXECUTED, the cost probe). One class of ASCII cannot nest. It is folded before it is negated (READ, `regex-syntax-0.8.11/src/hir/translate.rs:1154-1173`), so each fold visits at most 128 code points. A character outside a class folds one. 4,000 seeded patterns that the rule calls brief, and eleven made to be costly, each cost under a fiftieth of `\w{200}`; a fixed string of 1,000 characters costs under a tenth (EXECUTED, the cost probe).

The plan says "past a declared length", and this is that rule with the cheap signs of cost added. `foo\.bar` and `foo[0-9]` stay on the loop; `\bfoo\b` and `[a-z]_[0-9]` take one hop.

The constructor releases the interpreter's lock for all its work, through `py.detach`, as every other kernel here does. Without that a worker would hold the loop as surely as the loop itself.

A worker's compile is bounded by the crate's size limit, so it is never cut short. The wait for a worker is not bounded, since the pool is as wide as the cores and is shared with every verify batch. So the wall is read before the hop: `grep_rows` and `_answer_grep` make their `Deadline` before `compile_offloaded`, and time spent queued and compiling shortens what is left for the search and never extends the wall. That is the law of `src/vfs/offload.py:17-22`. A pattern that is refused is refused whatever the clock says. A call whose wall passed during the compile answers as one whose wall passed at its first batch: no body is verified, and the wall's truncation record is given. In `_answer_grep` the wall now also covers the reading of the caller's rights, which it began after; with no file to read it still gives no record.

### 8. The gram plan stops at a declared amount of work, and keeps what it has

Decided 2026-12-25: the walk that makes the plan takes three limits, constants of `crates/vfs-core/src/gram_plan.rs`.

- **1,048,576 units of work to build the variants.** A variant is one spelling the pattern can start from, at most 64. Work is what `Walk` counts today. Past the limit, the rest of a sequence is taken as "anything may stand here", and so is an alternation. The limit is read between the parts of a sequence and between the arms of an alternation, and never inside `cross`, so no stop drops a variant; an alternation that is stopped is one broken variant and never the arms it had read.
- **1,048,576 units to read them**, shared evenly among the variants. A variant is read from its left and stops at its share.
- **16,384 grams kept**, shared evenly too, so 256 for each of 64 variants.

Each stop drops something a file must hold, and never adds one. So the plan stays sound: it rules out no file that the matcher would match. A variant left with no gram at all gives no plan, as today, and the call is then scanned or refused as `unindexable_pattern` by the rules in force. The plan's words are "gives up"; keeping the part already read is better, because a call with no plan is refused unless the caller allowed a scan.

So a pattern of many thousands of characters can lose its whole plan, and one that is served from the index today is then scanned, or refused as `unindexable_pattern`. It happens in three ways:

- **The first long run of text stands past a limit.** `[0-7][0-7]`, then `a.` 7,000 times, then `needle` has a plan of 64 branches today (EXECUTED, the review's probe).
- **A variant has more pieces than its share, wherever that run stands.** The walk passes a join for each piece on its way down to the first, and each counts. `[0-7][0-7](needle`, then `a.` 10,000 times, then `)` has a plan of 64 branches today (EXECUTED, the zero probe). Its 20,000 joins are more than the share of 16,384 (INFERRED).
- **An alternation is stopped before its last arm, and no text outside it must be held.** `alpha[0-7]([0-7][0-7]`, then `x+y+` 9,000 times, then `)|gamma` has a plan of 9 branches today (EXECUTED, the zero probe). Its first arm makes 64 joins for each of 18,000 pieces, which is past the limit to build (INFERRED).

It is the one loss of service that decision 4 does not hold, and it is a matter of length and not of language.

Reason: today the plan is at most 64 times the pattern. `[0-7][0-7]` and 40,000 random characters give 940,417 grams, of which 26,902 differ (EXECUTED, the size probe). Under the limit the same pattern gives at most 16,384. Every branch that is kept asks for up to 256 grams at once, and that rules out nearly every file that lacks the text (INFERRED).

The two constants that exist, 64 variants and 8 members of a class, do not change.

### 9. Every refusal of a pattern quotes at most its first 200 characters

Decided 2026-12-25: `quoted_pattern(pattern)` in `src/vfs/pattern_matching/grep.py` gives the `repr` of the pattern. For one longer than 200 characters it gives the `repr` of the first 200, then `...` and the length in brackets. The three places that refuse a pattern use it: the invalid pattern and the pattern with no indexable text in the storage, and the invalid pattern in `fanout.py`. That last one leaves the pattern out today, so the two sides differ for one call. After this part both read `grep pattern '(': unclosed group: '('`.

Reason: a refusal of a long pattern repeats all of it today, and with several mounts repeats it once for each (EXECUTED).

### 10. The shell's reader hands a pattern that nests past Python's stack, or counts past its ceiling, to GNU's form

Decided 2026-12-25: `verb_regex` catches `RecursionError` beside `_NotServedError`, and returns `None`. That is its answer for every pattern it does not serve. The line then goes to the shell's own `grep`, which answers `grep: Regular expression too big`, status 2, and the line goes on (EXECUTED with the catch placed from outside).

`_interval` strips the leading zeros of each count, and refuses one with more digits left than `REPEAT_CEILING` has, three, with `_NotServedError` before it calls `int` on the digits left. A count that was given and is all zeros is 0: whether a count is absent is judged on what was written, before the zeros are stripped, so `a{0,0}` and `a{,0}` stay `a{0,0}` and `a{1,0}` stays unserved. Stripped to nothing and then read as absent, they would become `a{0,}` and `a{1,}`, and the line would answer with wrong lines and no word (EXECUTED with both readings placed from outside, the zero probe). So `verb_regex` returns `None` for a count of any length past the ceiling, as it does for `a{256}` today, and the shell's own `grep` answers `grep: Invalid content of \{\}`, and the line goes on (EXECUTED with the refusal placed from outside, the review's probe). The digits are counted and not compared with Python's own limit, because a host can lower that limit. A count that is small once its zeros are stripped is served however many it has, as `a{0002}` is today. Precedent: `_LIBRARY_DIGITS` in `src/vfs/shell/served.py:97`.

No depth is declared. The reader is recursive, and what is left of the stack depends on who called it. A pattern that fits the stack and passes the matcher's limit is refused by the verb with the words of decision 5.

### 11. A glob with a `..` segment is refused in all four channels

Decided 2026-12-25: `_component_defect` in `src/vfs/pattern_matching/glob.py` refuses a component that is exactly `..`, with `must not contain '..' segments`. Those are the words of `src/vfs/paths.py:717` after their subject. The four channels are the `pattern` of `glob`, the `globs` of `grep`, the `globs` of `search`, and the `globs_not` of all three verbs. All pass this function. The refusal is `invalid`, names its channel, and is given before any mount is asked.

- It is judged for each arm of a brace group, so `/kb/{..,x}/a.md` is refused, with the arm named.
- A glob of `..` alone is refused.
- `...`, `a..b` and `..a` are names, and stay served. So does `[.][.]`, which is a class and can match nothing.
- The storage's own callers pass the same function and get the same refusal.

Reason: no stored path holds a `..` segment, so such a glob can match nothing. An empty success reads as "there is no such file", and an exclusion that excludes nothing reads as if it had.

A path given as `paths=` is not a glob. An absolute path with `..` is resolved there, as today.

### 12. `find -name '..'` still finds nothing, and says nothing

Decided 2026-12-25: `glob_safe` in `src/vfs/shell/patterns.py` answers `False` for `..`. The shell's `find` asks the verb with a name pattern that is safe, and with `*` otherwise, and then judges the names itself (READ, `src/vfs/shell/served.py:561`). Without this rule decision 11 would turn `find /kb -name '..'` from an empty answer with status 0, which is GNU's, into an error (EXECUTED for today, the shell probe).

`grep --include='..'` and `--exclude='..'` then answer `option '--include=..' is not supported`, status 2, as every other name pattern the verb does not take. The `glob` program with `..` in its operand prints the verb's refusal and ends with status 2. Pathname expansion, such as `ls ../kb/*.md`, is the shell's own and does not change.

## Cost

The multiplier is one verb call, about 150,000 a day, and `grep` is a share of them.

- **Statements: none added.** No query, table or index changes.
- **Parses: one fewer for each call.** Two parses of the caller's text become one. The walk over the tree visits each node once.
- **Hops: at most one more for each `grep` on each mount**, and none for a brief pattern. A `grep` already takes one hop for each batch of bodies it verifies. The call holds its session while it waits, as it does at each of those hops, and the wait counts against its wall.
- **Work: linear in the pattern**, and the plan is bounded by decision 8. Memory for a compile is bounded by the crate's limit, 10 MiB.
- **Nothing is added per write, per batch or per index visit.** No lock is taken.

A worker of the pool is held for the length of one bounded compile. The pool is shared with the verify stage, so many costly patterns at once delay other searches, and never the loop.

## Left as it is

- What a served pattern matches: smart case, judged on the caller's pattern; the line rules; `\r` as an ordinary character.
- `&&`, `~~`, nested classes and `[[:alpha:]]` in a class; the flags `i`, `m`, `s`, `x` and `u`.
- Patterns the gate admits and the matcher refuses: `a{,2}`, `(?#...)`, `[\b]`, `\N{BULLET}`, a lone `{`. They are refused today and stay so, with decision 5's words. Part 10 takes `a{,2}`.
- Each mount compiles its own copy of the pattern.
- `verb_regex` writes no construct of decision 2, so nothing it serves changes (READ, `src/vfs/shell/patterns.py:53-62` and its reader).

## Tests

Each is written first and seen failing, but where it says that it pins what is true today.

**The Rust engine**, run by `cargo test -p vfs-core`:

- `pattern_language.rs::every_construct_of_the_list_is_refused_in_its_words`: one row for each construct of decision 2 in each place it can stand: alone, in a group, in an alternative, in a class where it applies.
- `pattern_language.rs::a_flag_set_that_opens_the_pattern_is_served`: `(?i)a`, `(?i)(?s)a`, `(?i)a|b`; and `a|(?i)b` refused.
- `pattern_language.rs::a_newline_is_refused_in_every_spelling`: decision 3's lists, with `\n{0}`, `a|\n` and `[\n]|a`, and the served neighbours, `[\n&&\s]|a` and `[a&&b]{0}c` among them.
- `pattern_language.rs::an_error_of_the_parser_is_one_line_and_never_the_whole_pattern`: decision 5's table.
- `verify.rs::a_word_search_means_what_the_wrapped_text_meant`: the two meanings are equal for a list of patterns.
- `verify.rs::deep_nesting_is_refused_in_one_wording`: capture groups, groups, classes and `(?:ab|cd)*`, each at the depth where the first parse refuses and at the depth where only the second does.
- `gram_plan.rs::a_plan_past_its_work_keeps_what_it_read`: small limits passed in; the kept plan is, branch for branch, a subset of the unlimited one. `walked` takes its limits as an argument, so `the_walks_work_is_linear_in_the_patterns_length` still measures an unlimited walk.
- `gram_plan.rs::a_stopped_alternation_is_one_broken_variant`: with the limit reached after the first arm of `xyz(?:abc|def)`, the plan asks for `xyz` and for neither arm.
- `gram_plan.rs::a_plan_holds_no_more_grams_than_declared`: `[0-7][0-7]` and 40,000 varied characters.

**The Python unit tier**:

- `tests/pattern_matching/test_grep.py::TestCompileVerifier::test_no_pattern_raises_but_as_a_pattern_error`: 500 groups, 500 `(?:`, 500 open brackets, 100,000 groups, `a{99999999999}`, `a{` and 5,000 digits, `(?u)(?a)a`, a lone surrogate, with and without `word_regexp`. It runs with warnings as errors.
- `...::test_a_word_search_reads_the_pattern_as_it_is_read_alone`: `(?i)FOO` and `foo)|(bar`.
- `...::test_a_brief_pattern_is_told_from_a_costly_one`: each side of both lengths, `\w`, `{`, `foo\.bar`; with `[^a-z]x` and `foo[0-9]` brief, and `[a][b]`, `[[^a]b]` and a class with a member past ASCII not.
- `...::test_a_long_pattern_is_quoted_by_its_head`.
- `tests/pattern_matching/test_matcher_parity.py::TestLanguageGate::test_the_language_is_todays_less_what_is_named`: 5,000 seeded draws from the differential probe's pieces. Every pattern the matcher admits, the old gate in the oracle admits too, unless a class in it holds an unescaped `[`. Every pattern that the old gate admits and the matcher refuses is refused in words of decision 3 or 5 and never in those of decision 2, unless it holds one of decision 4's three. It counts, and asserts that each side of the comparison was reached.
- `tests/pattern_matching/test_glob.py::TestGlobDefect::test_a_dot_dot_component_is_a_defect`: alone, first, inside, last, in a brace arm; and `...`, `a..b`, `[.][.]` served.
- `tests/shell/test_patterns.py::test_a_pattern_past_the_stack_is_left_to_gnus_form`: 5,000 groups in each dialect answer `None`. `test_a_count_of_thousands_of_digits_is_left_to_gnus_form`: 5,000 digits as the low and as the high count, in each dialect, answer `None`, and 5,000 zeros before a 2 answer `a{2}`; 5,000 zeros alone answer `a{0}`; and `a{0,0}`, `a{,0}` and `a{1,0}` answer as they do today, `a{0,0}` twice and `None`. The row `("..", True, False)` joins the table of name patterns.
- `tests/lint/test_code_shape.py::test_the_grep_language_has_one_parser`: `pattern_matching/grep.py` imports nothing from `re`, by the shape of `test_the_gram_plan_has_one_parser`.

**The storage and the verbs**:

- `tests/storage/database/test_grep.py::TestRefusalGate::test_a_pattern_that_cannot_be_read_classifies_invalid`: the raising patterns, one error each, of kind `invalid`.
- `tests/base/test_grep_namespace.py::test_an_unreadable_pattern_is_an_answer_on_every_mount`: 500 groups over two mounts answer two `invalid` errors, and no exception group.
- `tests/base/test_grep_namespace.py::test_a_dot_dot_glob_refuses_before_any_dispatch` for `grep` and `search`, both channels, and its twin in `tests/base/test_glob_namespace.py` for `glob`. A counting storage is asked nothing.
- `tests/mcp_servers/test_filters.py::test_a_refused_pattern_reads_alike_from_files_and_servers`: the message is the same text from both.
- `tests/shell/test_lines.py::test_a_line_goes_on_past_a_pattern_too_deep`: `echo before; grep -rE '<300 groups>' /kb; echo after`, with its output and its standard error; and the same line with `a{<5,000 digits>}`, in the extended and the basic form.
- `tests/shell/test_programs.py`: `find . -name '..'` joins the lines compared with GNU's. It pins what is true today.

**The pool**, in `tests/test_offload.py`:

- `test_a_costly_pattern_compiles_on_a_worker_and_a_brief_one_on_the_loop`: the thread of each compile is recorded, for the storage and for the servers.
- `test_a_call_is_answered_while_a_pattern_compiles`: the first call's compile waits at a gate on its worker, and a second `grep` returns before the gate opens. The order of events is asserted, and no time.
- `test_the_wait_for_a_compile_counts_against_the_wall`: the clock of `vfs.deadline` is replaced, and the test moves it past the wall while the compile waits for its worker. The call answers the wall's truncation record and verifies no body, for the storage and for the servers.
- `test_the_matchers_constructor_releases_the_lock` is not written: only a clock could show it. The review reads `py.detach` in the diff.

**Tests that change**:

- `test_matcher_parity.py`: `REFUSALS` splits where the words differ. `[bad` is "unterminated" to the oracle and "unclosed character class" to the matcher. The tests of `ContentMatcher` through the seam pass `word`.
- `tests/support/grep_patterns.py`: the piece `[a-f--c]` becomes `[a-f&&[^c]]`, which means the same, so the draws and the count of kinds hold. The filter of `FutureWarning` in `tests/pattern_matching/test_gram_plan.py` moves to where the oracle parses.
- `tests/test_native.py`: the protocol number, and `ContentMatcher("abc", False)` at `:570`.
- `tests/test_offload.py` replaces `grep_module.compile_verifier` in several tests. They hold, because the storage still names it in its own module.

## Scope

**In**:

- `crates/vfs-core/src/pattern_language.rs` (new), `verify.rs`, `gram_plan.rs`, `lib.rs`.
- `crates/vfs-core/src/python.rs`: `ContentMatcher::new(pattern, case_insensitive, *, word=false)`, which releases the lock. `PROTOCOL_VERSION` takes the next free number, with `src/vfs/native.py`, `src/vfs/_native.pyi` and `tests/test_native.py`. It is 28 at `0b0dbfda`; whichever part lands first takes 29.
- `src/vfs/pattern_matching/grep.py`: the gate leaves; `compiles_briefly` and `quoted_pattern` arrive.
- `src/vfs/pattern_matching/glob.py`: `_component_defect` and the docstring of `glob_defect`.
- `src/vfs/offload.py`: `compile_offloaded`, one line in the module's list of stages, and one in its law on the deadline: a compile is never cut, and its caller's deadline is made before the hop.
- `src/vfs/storage/backends/database/grep.py` and `src/vfs/mcp_servers/fanout.py`: the call, the words of the refusal and the `Deadline` made before the call, and nothing else of either.
- `src/vfs/shell/patterns.py`: `verb_regex` and `glob_safe`.
- `src/vfs/base.py`: the docstrings of `glob`, `grep` and `search`.
- `tests/support/oracles/matcher.py`, `tests/support/grep_patterns.py` and the tests above.

**Out**:

- `hit_lines` and how a damaged body is served: part 9.
- `a{,2}` read as `a{0,2}`, and pages of `grep`: part 10.
- A `.` segment in a glob, such as `/kb/./*.md`, which also matches nothing in silence (EXECUTED). The plan rules on `..` alone, so it is a spec of its own if it is wanted.
- Serving any construct of decision 2. Taking a name off the list is a later change that breaks nothing.
- One compile shared by several mounts.
- The shell reader rewritten without recursion.

It lands as one pull request. The tree is green at its end. It changes nothing that depends on the engine, so no leg of Postgres needs a new test.

## What the docs must say

- **The docstring of `grep`**: a `pattern` that cannot be read is refused with `invalid`. The language is that of the Rust `regex` crate, less look-around and backreferences, which that crate has not, and less the constructs of decision 2, which are named in one sentence.
- **The docstrings of `glob`, `grep` and `search`**: a pattern that holds a `..` segment is refused with `invalid`.
- **The module docstring of `pattern_matching/grep.py`**, which describes the walk over Python's parse today.
- `documentation/reference/shell.md`: a name pattern of `..` is one that `--include` and `--exclude` do not take.

## Earlier decisions this reverses

- **The gate of `grep` walks Python's parse** (the module docstring of `src/vfs/pattern_matching/grep.py`). Decision 1.
- **`[a-f--c]` is served**, and is one of the kinds the gram plan's tests draw. Decision 4.
- **The 2026-12-22 source keeps Python's parser and catches what it raises.** The parser leaves, so there is nothing to catch.

## Not checked

- Python versions other than 3.13.18. The old gate can differ on another, and the new one cannot. The differential test meets it first in CI.
- That the compile can fail for nothing but nesting and size. No other failure was found in 250,000 drawn patterns; one would be refused as `the pattern cannot be compiled`.
- The cost of one hop against that of a compile. The two lengths of decision 7 come from compiled sizes. The cost probe compares processor times on one loaded machine, and only as wide ratios.
- The new walk and the limits of the plan. No Rust was compiled, so where a limit of decision 8 stops a given pattern is INFERRED.
- That 256 grams a branch keep every search as narrow as today, on a corpus of ten million files.
- The compiled size of every piece. The size probe measured thirteen. POSIX classes and long case-insensitive classes were not among them.
- The text of `grep: Regular expression too big` for a basic and an extended pattern past 300 groups.

## Choices to confirm

1. **`\p{L}` and the other constructs that only the matcher reads stay refused.** The other side serves them now. Side taken: refused, since admitting one later breaks nobody. It is choice 10 of the plan.
2. **A class with `--` after its first member loses service, `[a-z--aeiou]` and `[+--]` among them.** The other side serves `--` in full, as the matcher reads it. Side taken: refused, because `[a--b]` is refused today and one rule must cover both.
3. **`(?i)foo` with `word_regexp` becomes served.** The other side keeps refusing it. Side taken: served, because the same pattern is served without the option. It is the one combination that this part admits on purpose.
4. **A quantifier on an anchor is refused, `\<*` and `^{2, 3}` among them.** The other side serves those few, which mean nothing useful. Side taken: refused, one rule for all.
5. **`grep --include='..'` in a shell line answers "not supported".** The other side answers "no match" in silence, as GNU's does. Side taken: the loud one, which is how every other unserved name pattern answers.

## One line

`grep` asks one parser, the matcher's own: it searches for what that parser reads, less a named list, refuses the rest in one line, compiles a costly pattern off the loop and inside the wall, and no longer lets a glob with `..` match nothing in silence.
