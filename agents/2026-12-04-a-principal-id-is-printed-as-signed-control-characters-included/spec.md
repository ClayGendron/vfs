# A principal id is printed as signed, control characters included

A draft, written on 2026-12-04 on the branch `a-verified-token-becomes-an-authority-at-the-edge-and-nowhere-else` at `20328e81`. It is not reviewed, and nothing is built. It follows the attack of [the verified-token code review](../../context/reviews/2026-12-04-a-verified-token-becomes-an-authority-at-the-edge-and-nowhere-else-code-review.md), which recorded the admitted shapes as informational and not as a finding, since [the verified-token spec](../2026-11-25-a-verified-token-becomes-an-authority-at-the-edge-and-nowhere-else/spec.md)'s decision 2 keeps the signed subject exactly and no role is derived from a name. The facts below were gathered with [probe-01-how-an-odd-subject-is-printed.py](probe-01-how-an-odd-subject-is-printed.py). It leaves one choice open for a ruling.

## The outcome wanted

Wherever vfs prints a principal id, in a grant listing, a shell line or an error message, it prints one id on one line, visibly there. No id can forge a second line of a listing, and no id prints as an empty cell.

## Builds on

- [The verified-token spec](../2026-11-25-a-verified-token-becomes-an-authority-at-the-edge-and-nowhere-else/spec.md), built on its branch under pull request 80 and not merged to `dev`: decision 2 admits any nonblank Unicode id of at most `MAX_PRINCIPAL_ID_LENGTH` characters with neither a NUL nor an unpaired surrogate, and keeps the signed string exactly. This spec waits for that branch to land.
- The grant and membership gates of `src/vfs/storage/backends/database/rights.py`, built on `dev`: `_lawful_principal` (`:1461-1465`) admits any id that is not reserved, not blank by `str.strip`, and within the column.

## What the code does today

Each fact is marked EXECUTED (run by the probe at `20328e81` on SQLite) or READ.

- The token door admits as ordinary `user` principals a subject holding a newline and a tab (`"eve\n/w\tmallory"`), a subject that is one zero-width space (`"​"`), `"a\rb"`, `"a\x1b[2Jb"` (a terminal escape), `SYSTEM`, Cyrillic `ѕystem`, `GROUP:x` and ` group:x` (EXECUTED). The door refuses only NUL and unpaired surrogates (READ, `src/vfs/authority.py:87`, `:416-420`). A zero-width space passes `str.strip`, so it is not blank (EXECUTED).
- Such a subject writes and overwrites a file; the row's `owner_id` and the version's `actor` store the id exactly, newline, tab and zero-width space included (EXECUTED, read back with `sqlite3`). No verb result carries either column: `Observation` has no owner or actor field (READ, `src/vfs/models/entry.py:421-487`), and the version attribution is written, never returned (READ, `src/vfs/storage/backends/database/versions.py:183-185`). These ids are seen only by a direct read of the database.
- The grant listing, rendered as a Markdown table, replaces a newline with a space and keeps a tab, so `eve\n/w\tmallory` prints as `eve /w<TAB>mallory` in one row (EXECUTED; READ, `src/vfs/results/render.py:279-281`). A zero-width-space id prints as an empty-looking cell, both as `principal_id` and as `granted_by` when that subject granted (EXECUTED).
- The shell's `grants PATH` prints `PATH<TAB>PRINCIPAL<TAB>LEVEL` a line with the id unescaped (READ, `src/vfs/shell/programs.py:731`). With a read-write grant to `eve\n/w\tmallory`, it printed five lines for four grants, and one of them, `/w<TAB>mallory<TAB>read_write`, is identical to the line of a real read-write grant to `mallory`, a forged line (EXECUTED). The zero-width-space grantee printed as `/w<TAB><TAB>read_write` to the eye (EXECUTED).
- A revoke of an ungranted id carries the id unescaped in the error `message`, `"Not found: no grant held by a\nb"`, which an agent reads as data; the text renderer joins the lines of an error with a space (EXECUTED; READ, `rights.py:1067`, `render.py:125`). The membership details at `rights.py:1173`, `:1176` and `:1216` also format ids unescaped (READ); `add_member` is reserved to the system actor (READ, `rights.py:1453`). The other id refusals use `!r` and print the escaped form, `'*'` (EXECUTED, `rights.py:980`; READ, `:1457`, `src/vfs/authority.py:386-388`).
- No log record of `vfs` names either id across the probe (EXECUTED, 0 records); the one `debug` call near identity logs the actor's kind only (READ, `src/vfs/authority.py:351`).
- A grantee is named by the granter's argument, not by a token, so the same ids reach the grant table through `grant` whatever the door does (READ, `rights.py:979-980`, `:1461-1465`).

## The problem

An id is printed raw in two places that are read as lines: the shell's tab-separated grant listing and the `message` of a revoke warning. A newline in an id splits one grant into two lines, and the second can be written to look like a grant that does not exist; a terminal escape reaches a terminal as an escape (INFERRED from the same raw print). An id made only of invisible characters prints as an empty name, so a listing appears to hold a grant to no one. The Markdown renderer already keeps a cell on one line, so the agent-facing table is safe from the newline and not from the tab or the invisible id. At the reference deployment's 1,000 people, a grant listing is a few calls a day and each is read by eye; one forged line in a rights listing is a wrong answer to the question the listing exists to answer. Look-alikes of reserved names (`SYSTEM`, `ѕystem`, `GROUP:x`) confer no role, since both reserved roles come from `kind`, and they are a display concern only.

## Decisions

1. Not decided; a ruling chooses one option. The recommendation is option A.
   - **Option A, refuse at the gates.** The token door and `_lawful_principal` both refuse an id holding a character of Unicode category `Cc` (controls, newline, tab, escape), `Zl` or `Zp` (the line and paragraph separators), and an id whose every character is whitespace or of category `Cf` (format characters such as the zero-width space). The door returns its one `vfs.invalid` with detail `invalid token identity`; the grant and membership gates return their existing `vfs.invalid` refusals. Cost: one scan of at most 255 characters per id, already done for NUL; a lawful issuer subject holding such a character can no longer be served, a departure from decision 2's admission that must be named there; nothing is stored yet, since the design is pre-release, so no row needs migrating. Every printer stays as it is and is safe by construction.
   - **Option B, escape where printed.** Keep admission as decision 2 has it, and print every id through one escaping function (the form `repr` gives, without quotes, or `\n`, `\t` and `​` spelled out) at the shell grant line, the Markdown cell and the four unescaped error details. Cost: six print sites today and every later one, held by a test per site; a reader of raw `data` or the database still sees the raw id; the escaped form must be documented so that an id can be copied back into `grant` or `revoke`.
   - **Option C, leave as is.** Document under decision 2 that a principal id is printed as signed and may hold control or invisible characters. Cost: the forged shell line and the empty-looking grantee stay possible for any issuer or granter that writes such an id.
   - Recommended: option A, because it closes every print site at the two gates where an id enters, costs one bounded scan, and is the cheaper side to reverse: a refused id can be admitted later without changing a stored row, while escaping every printer must be held at each new site. Look-alikes of reserved names are left as they are under every option, since no role is derived from a name and a confusables table is a separate decision.

## Tests

- Option A: `tests/test_authority.py::test_invalid_principal_claims_return_one_classified_refusal` gains a newline, a tab, an escape, U+2028 and a zero-width-space-only id in each position, each the one `vfs.invalid`; `tests/storage/database/test_rights.py::test_a_control_or_invisible_principal_is_not_grantable` counts zero rows written by `grant` and `add_member` for the same ids, on SQLite and on the Postgres leg.
- Option B: `tests/shell/test_programs.py::test_grants_prints_one_line_per_grant` counts exactly one line per grant for a newline id; `tests/results/test_render.py::test_a_principal_id_cell_is_escaped` and one test per error detail assert the escaped form.
- Every option: the probe's look-alike ids stay ordinary principals of kind `user`.

## Scope

In, for option A: `src/vfs/authority.py` (the door's id check), `src/vfs/storage/backends/database/rights.py` (`_lawful_principal`), the tests above, and decision 2 of the verified-token spec with `docs/reference/authority.md`. For option B: `src/vfs/shell/programs.py`, `src/vfs/results/render.py`, `src/vfs/storage/backends/database/rights.py` and their tests. Out: confusable look-alikes of reserved names; a display name for a principal; the MCP wire adapter's rendering, which is not built.

## Not checked

The Postgres leg was not run; the probe ran on SQLite only. No terminal was driven with the escape id, so its effect on a terminal is inferred. The docs site and `docs-app/` were not searched for a principal id printed in a page. The MCP adapter's rendering of a grant listing does not exist yet and was not checked. Ids held in `vfs_jobs` rows were not probed.

## One line

A principal id with a newline or only invisible characters is admitted and printed raw, which forges a line of the shell's grant listing and shows an empty grantee; refusing such ids at the door and the grant gates is the recommended fix, left for a ruling.
