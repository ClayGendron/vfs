# A principal's name is admitted only when every engine can store it and it prints as one visible line

A draft, written on 2026-12-12 and accepted as written the same day, with its four choices ruled on the side taken. It is not reviewed by a second reader, and nothing is built. It was checked against `dev` at `e1a5c77f`. It is part 2 of [the plan for spec 2](plan.md), and it serves no roadmap story of its own: every table of parts 3 to 8 stores a name, so the rule for a name is settled first. It is converted from [how a principal id is printed](../2026-12-04-a-principal-id-is-printed-as-signed-control-characters-included/spec.md), from decision 15 and choice 13 of [the rights history](../2026-12-05-a-rights-change-leaves-a-history-row-in-its-own-transaction/spec.md), and from decision 13 of [the action log](../2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-a-year/spec.md). It rests on one probe, run on SQLite with Python 3.13.18: [the probe](probes/part_2_what_an_odd_name_does_today.py) and [what it printed](probes/part_2_output.md).

## The outcome wanted

One rule says which names vfs admits, and one function holds it. Every place a name enters vfs asks that function. Three things are then true of every name in every row.

- Postgres and SQLite can both store it. No name fails a call on one engine and passes on the other.
- It prints on one line. No name can add a line to a grant listing.
- Every character of it shows. No name prints as an empty cell, and no name hides a character that makes it differ from the name it looks like.

A host sees this as a refusal at the gate, before anything is written. An operator sees it as a guarantee: a name read from any table of vfs is safe to print and safe to copy into another table.

## Builds on

- **The authority, built on `dev`.** A `Principal` is a name, a kind and scopes, and an `Authority` holds an actor, up to 64 subjects, a provenance and an optional source identity (`src/vfs/authority.py:117-139`, `:168-220`). A name is at most `MAX_PRINCIPAL_ID_LENGTH`, 255 characters (`:83`).
- **The token door, built on `dev`.** `principal_id` is the door's check of a name, and the attestation door, the command line and the MCP server's client mapping call it too (`src/vfs/authority.py:524-532`, `:339`, `:395`, `:569`; `src/vfs/command_line.py:142`, `:148`; `src/vfs/mcp/serve.py:640`, `:650`).
- **The grant gate, built on `dev`.** `_lawful_principal` checks the name a `grant` or a `revoke` is given, and a group's id and a member's name (`src/vfs/storage/backends/database/rights.py:979`, `:1498-1500`, `:1505-1509`).
- **The plan.** Parts 3, 4 and 5 store an authority's values as given and cite this spec for why they can.

## Terms

- **A name.** Any of five strings: a principal's `sub`, the principal a `grant` or `revoke` names, a group's id, a member of a group, and an authority's source identity.
- **A gate.** A place where a name enters vfs and can be refused.
- **A refused character.** A character of the list in decision 2.

## What the code does today

Each fact was run by the probe at `e1a5c77f` on SQLite unless marked READ or INFERRED.

- **Four gates check a name, and no two apply the same rule.**

| Name holding | `Principal(...)` | Token door | Grant gate |
|---|---|---|---|
| a NUL | admits | refuses | admits |
| an unpaired surrogate | admits | refuses | admits |
| a newline and a tab | admits | admits | admits |
| only a zero-width space | admits | admits | admits |
| a zero-width space inside | admits | admits | admits |
| a trailing space | admits | admits | admits |
| a right-to-left override | admits | admits | admits |
| 300 characters | admits | refuses | refuses |

- **The fourth gate is a write's declared owner.** `owner_refusal` refuses a blank or reserved `owner_id` and nothing else (READ, `src/vfs/authority.py:464-478`, `src/vfs/base.py:3386`).
- **A newline in a name forges a line.** After one grant to `eve\n/w\tmallory`, the shell's `grants /w` printed 11 lines for 10 grants. One of them, `/w<TAB>mallory<TAB>read_write`, is the exact line a real grant to `mallory` prints (`src/vfs/shell/programs.py:249`).
- **A trailing space and a zero-width space make two names print as one.** The rendered listing printed the grant to `alice ` and the grant to `alice` as two identical rows. The grant to `ali<zero-width space>ce` prints as `alice` to the eye. The name that is only a zero-width space prints as an empty cell.
- **A pipe is safe.** The renderer escapes it in a cell.
- **An unpaired surrogate raises out of a verb.** A grant to such a name, and a write by an authority built under one, each raised `UnicodeEncodeError` on SQLite.
- **A NUL is stored on SQLite and refused on Postgres.** SQLite stored `a\x00b` in `vfs_grants.principal_id`. Postgres text cannot hold a NUL, and the failure would answer `vfs.unavailable`, retryable, which no retry clears (INFERRED, from the rights history's decision 15; not run).
- **A name over 255 characters written in process is stored on SQLite.** A write by `Authority.of(Principal("x" * 300))` succeeded. Every column that holds a name is `String(255)`, which Postgres enforces and SQLite does not (READ, `src/vfs/models/rows.py:469`, `:567`, `:569`, `:865`, `:868`, `:882-884`, `:906`).
- **A kind outside the four is admitted.** `Principal("carol", kind="robot")` built. Only a type checker refuses it.
- **A source identity is not checked.** `Authority.of(..., source_identity=...)` took a value with a NUL and 300 characters.

## The problem

A name is the answer to "who", and it is written into every record this work adds. Today the same string is refused by one gate and admitted by another, so whether a call works depends on which door its caller came through and which engine the mount runs on. A host that builds its authority in process can hand vfs a name that Postgres cannot store, and the call fails as "unavailable, retry", which is false. A granter can write a name that prints as a second, forged grant, or as another person's name, in the one listing that exists to say who holds what.

At the reference deployment a rights listing is read by eye a few times a day, and one forged line in it is a wrong answer about access. The three tables of parts 3, 4 and 5 would each copy these names into more rows: about 150,000 call rows a day carry an actor and its subjects. A rule fixed before those tables exist costs nothing to apply. A rule fixed after them needs every stored name checked.

## Decisions

### 1. One function, `lawful_name`, holds the rule, and it is the only place the rule is written

`lawful_name(value: object) -> bool` lives in `src/vfs/authority.py`. It returns true when the value is a `str` of 1 to 255 characters, holds no refused character, and neither begins nor ends with a space (U+0020).

Reason: four gates wrote four rules because each wrote its own. One function is the only way they stay equal. The length is read before any scan, as `principal_id` does today, so a hostile megabyte is refused in constant time.

### 2. The refused characters are a fixed list of ranges, written in the code

A name may not hold any of these.

| Class | Code points | Why |
|---|---|---|
| Controls | U+0000 to U+001F, U+007F to U+009F | A NUL cannot be stored on Postgres. A newline, a tab or an escape breaks a line or moves a cursor. |
| Surrogates | U+D800 to U+DFFF | Neither driver can encode one, and a well-formed string holds none. |
| Line and paragraph separators | U+2028, U+2029 | They end a line in many readers. |
| Spaces other than the plain space | U+00A0, U+1680, U+2000 to U+200A, U+202F, U+205F, U+3000 | Each prints as a gap that reads as a plain space or as nothing. |
| Characters that print as nothing | U+00AD, U+034F, U+061C, U+115F to U+1160, U+17B4 to U+17B5, U+180B to U+180F, U+200B to U+200F, U+202A to U+202E, U+2060 to U+206F, U+3164, U+FE00 to U+FE0F, U+FEFF, U+FFA0, U+FFF0 to U+FFFB, U+1BCA0 to U+1BCA3, U+1D173 to U+1D17A, U+E0000 to U+E0FFF | Each is invisible. Inside a name it makes two names print alike. Alone it prints an empty cell. The right-to-left overrides are in this class. |

The list is one compiled pattern, `_REFUSED`, beside the function. It is not read from the interpreter's Unicode tables.

Reason for a fixed list: vfs runs on four Python versions, and each carries a different Unicode version. A rule read from `unicodedata` would let one process admit a name that another process, on the same database, refuses. The same reasoning moved the tokenizer's tables into the Rust crate. The first four classes are closed sets that Unicode has promised not to change. The fifth is Unicode's `Default_Ignorable_Code_Point` property as of Unicode 16, with the three interlinear annotation characters, U+FFF9 to U+FFFB, added.

Reason for refusing an invisible character anywhere, not only a name made of nothing else: the earlier spec refused only an all-invisible name. The probe shows the stronger case. `alice` and `ali<zero-width space>ce` are two principals that print the same, so a grant to the second reads as a grant to the first. That is the forged line again in another form.

Precedent: OpenID Connect holds a `sub` to 255 ASCII characters, which is where the 255 comes from. This rule is wider than that standard, since it admits any visible character of any script.

### 3. Every gate calls it, and each gate keeps the answer it gives today

| Gate | Where | What it answers for an unlawful name |
|---|---|---|
| A principal is built | `Principal.__post_init__` | raises `ValueError` |
| A token's or an attested member's name | `principal_id`, which the two doors, the command line and the MCP client mapping call | the caller's existing refusal: `vfs.invalid` with `invalid token identity` or `invalid attested members`; exit 78 from the command line |
| A grant's or a revoke's principal, a group's id, a member | `_lawful_principal` | the existing `vfs.invalid`, before any row is written |
| A write's declared owner | `owner_refusal` | the existing `vfs.invalid` |
| An authority's source identity | `Authority.__post_init__` | raises `ValueError` |

Reason: the constructor already raises `ValueError` for a blank or reserved name, and a verb already answers `vfs.invalid` for a name it will not take. No caller learns a new kind of answer. The check in the constructor is the one that matters most: an authority, however it was built, then holds only lawful names, so every table that copies an authority's values can store them.

A message that names the refused value prints it with `repr`, as the grant gate's does today, so the refusal itself cannot carry a raw newline.

### 4. The reserved names stay where they are

`lawful_name` judges characters and length only. Which names are reserved is still each gate's own rule: `Principal` refuses `*` and a `group:` name, and the grant gate admits a `group:` name because a grant may name a group.

Reason: those rules differ on purpose. Folding them into one function would need an argument that says which gate is asking.

### 5. A principal's kind is one of the four when it is built

`Principal.__post_init__` raises `ValueError` for a kind that is not `user`, `service`, `system` or `anonymous`.

Reason: parts 3, 4 and 5 store the kind in a column of 16 characters. A kind is a name's sibling, and it should not be the one value of an authority that can still fail a row.

### 6. A name is stored and printed exactly as given

Nothing is normalized, folded, trimmed or escaped. Every printer stays as it is.

Reason: a token's `sub` is an opaque key, and the row that holds it must equal the token that carried it. With the refused characters gone, the existing printers are safe as written. The other design, escaping at each printer, has six sites today and one more for every listing added later, and a reader of the database would still see the raw value.

### 7. Parts 3 to 8 store an authority's values as given

This answers the rights history's choice 13 with its option B: the doors refuse what no column can hold, so the history, the trash history and the call log each write the actor, the subjects, the kind, the provenance and the source identity without a check or a substitution of their own.

The action log's `storable` function, which replaces a NUL and an unpaired surrogate with U+FFFD, is not needed for a name. It is still needed for text that is not a name: a shell line, an argument, what a line printed. That is part 7's.

### 8. No stored row is rewritten

Nothing is released, so no migration is written. A database made by an earlier build may hold a name this rule refuses. The reference page gives the one query that finds such rows, and they are removed with SQL. `revoke` refuses such a name as `grant` does.

### 9. Where the code lives

- **`src/vfs/authority.py`**: `lawful_name` and `_REFUSED`; the two checks in `Principal.__post_init__`; the source identity check in `Authority.__post_init__`; `principal_id` and `owner_refusal` call `lawful_name`, and `_UNSTORABLE` is removed.
- **`src/vfs/storage/backends/database/rights.py`**: `_lawful_principal` calls `lawful_name` in place of its own length and blank checks.
- **`documentation/reference/python-api/authority.md`**: the rule, in words and as the table of decision 2.

## Cost

- **Per verb call: no statement, no lock, no wait.** The cost is one pattern search over a name of at most 255 characters, when a `Principal` is built. An authority holds at most 65 names and a source identity, so the worst case is about 17,000 characters searched for one authority. A served call builds its authority once from its token. A host that builds an authority in process builds it once and reuses it.
- **Per file write: one search for each declared owner.** A 10,000-entry batch by the system actor that declares an owner on every entry runs 10,000 searches in memory, beside the 10,000 path resolutions the same loop already runs.
- **Per rights change: one search of the name the change is given.**
- **Index keys are unchanged.** A name of 255 four-byte characters is 1,020 bytes. With a path of 1,024 bytes it is 2,044, under Postgres's 2,704 and SQLite's 4,096 (`src/vfs/storage/backends/database/dialects.py:469`, `:532`). The rule admits no name longer than the door admits today.

## Left as it is

- **Look-alikes.** `ѕystem` with a Cyrillic first letter is a lawful name of kind `user`. No role comes from a name, since the two reserved roles come from the kind. A table of confusable letters is a separate decision.
- **Normalization and case.** Two names that differ only by Unicode normalization or by case are two names.
- **Prose inside a name.** A name may read as an instruction to an agent. No character rule can refuse that.
- **Scopes, paths and session ids.** Each has a rule of its own.
- **Every printer.** Decision 6.

## Tests

Each is written before the code and seen failing.

- `tests/test_authority.py::test_lawful_name_refuses_each_class_at_its_edges`: the first and last code point of every range of decision 2, at the start, the middle and the end of a name, is refused; the code point on each side of every range is admitted, unless it is in a neighbouring range.
- `tests/test_authority.py::test_lawful_name_refuses_every_control_surrogate_and_separator`: every code point the running interpreter classes as `Cc`, `Cs`, `Zl` or `Zp` is refused. These four are closed, so the test holds on every interpreter.
- `tests/test_authority.py::test_lawful_name_bounds_length_and_edge_spaces`: empty, 255 and 256 characters; a leading and a trailing space refused; an inner space admitted; a megabyte refused with no scan, held by a count of calls to the pattern.
- `tests/test_authority.py::test_every_gate_gives_one_verdict_on_a_name`: for one table of names, `Principal`, `principal_id`, `owner_refusal` and `_lawful_principal` agree on every name that no reserved-name rule touches.
- `tests/test_authority.py::test_a_principal_takes_only_the_four_kinds` and `::test_an_authority_refuses_an_unlawful_source_identity`.
- `tests/test_authority.py::test_invalid_principal_claims_return_one_classified_refusal`, which exists, gains a newline, a tab, a zero-width space, a trailing space and a right-to-left override in each position of a token.
- `tests/support/grants_contract.py::test_an_unlawful_name_is_not_grantable`: `grant`, `revoke`, `add_member` and `remove_member` each answer `vfs.invalid` and the count of rows in `vfs_grants` and `vfs_memberships` is unchanged. It runs on SQLite and on the Postgres leg.
- `tests/support/grants_contract.py::test_the_widest_lawful_name_is_stored_and_read_back`: a name of 255 four-byte characters is granted on a path of 1,024 bytes, added to a group of the same width, and read back equal, on SQLite and on the Postgres leg. This is the half of the outcome that says a lawful name can always be stored.
- `tests/shell/test_programs.py::test_grants_prints_one_line_for_each_grant`: for a set of lawful names that hold spaces, pipes and letters of several scripts, the line count equals the grant count.

No leak test is named: no right is widened, and every change is a refusal added.

## Scope

In: `src/vfs/authority.py`, `src/vfs/storage/backends/database/rights.py`, the tests above, and `documentation/reference/python-api/authority.md`.

Out:

- **Text that is not a name.** Part 7.
- **A table of confusable letters, and a display name for a principal.** No spec.
- **A check of names already stored.** Decision 8.

## What the docs must say

`documentation/reference/python-api/authority.md` states the rule in one paragraph and the table of decision 2, says that a name is stored and printed as given, and gives the query that finds a stored name the rule refuses. The docstrings of `Principal` and `principal_id` say the same in a sentence each.

## Earlier decisions this reverses

- **The verified-token spec, decision 2.** It admitted any nonblank Unicode name of at most 255 characters with no NUL and no unpaired surrogate. This spec also refuses the classes of decision 2 and a space at either end.
- **The rights history, decision 15.** It left what a rights change does with an unstorable name undecided. Decision 7 here decides it.
- **The action log, decision 13,** for names only.

## Not checked

- Postgres was not run. That a NUL is refused there, and that the widest lawful name fits its index keys, is inferred from the column types and the declared budgets. The second is pinned by a test on the Postgres leg.
- The Unicode version of Python 3.11, 3.12 and 3.14 was not read from those interpreters. The probe ran on 3.13.18, which carries Unicode 15.1.0.
- The fifth class was checked against one table of Unicode 16's `Default_Ignorable_Code_Point` and not against the Unicode Character Database itself.
- The sentence on OpenID Connect was written from the standard as remembered, Core 1.0, section 2, and was not read on the day.
- No real identity provider's tokens were sampled for a `sub` this rule would refuse.
- No terminal was driven with an escape sequence in a name.
- The docs site and `docs-app/` were not searched for a name printed in a page.

## Rulings

No choice is open. All four were ruled on 2026-12-12, each on the side the spec took.

1. **How strict the rule is. Ruled on 2026-12-12: the five classes of decision 2.** Taken: the five classes of decision 2, refused anywhere in a name. The narrower side is the earlier spec's: refuse controls and separators anywhere, and a name made only of invisible characters, which leaves `alice` and `ali<zero-width space>ce` as two names that print alike. The stricter side is printable ASCII only, U+0021 to U+007E with inner spaces, which is what OpenID Connect allows a `sub`; it also ends look-alike letters, and it refuses a group named in any script but Latin. A refused name can be admitted later without touching a stored row, and an admitted one cannot be refused later without checking every row, so the stricter side is always the cheaper to reverse. The side taken is the strictest that still admits every script.
2. **A space at either end. Ruled on 2026-12-12: refused.** Taken: refused, because `alice ` and `alice` print as one row. The other side trims it, which makes the stored name differ from the token's.
3. **`Principal` raises for an unlawful name, or the first verb answers `vfs.invalid`. Ruled on 2026-12-12: the constructor raises.** Taken: the constructor raises, as it does today for a blank name. A host that builds principals from its own user table meets the error when it builds the principal and not on a later call. The other side keeps construction free and checks at each verb, which is the four-gates problem again.
4. **`revoke` refuses an unlawful name, or admits it. Ruled on 2026-12-12: it refuses.** Taken: refuses, so the two verbs share one gate. The other side lets a row made by an earlier build be revoked through the verb, at the price of a gate that differs by verb.

## One line

One function decides what a name is, every gate asks it, and it refuses what Postgres cannot store, what breaks a line and what cannot be seen, so every later table can store who called exactly as given.
