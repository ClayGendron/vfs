## Adversarial Review: `caf0352d`

### Verdict
**Changes requested (2 Medium, 2 Low; 0 High).**
`diff.rs` (CA-4/Q-24) is mathematically sound and verified clean in both Rust debug tests and Python DP-oracle probes. Two medium issues remain in the new `cut_body` footer guard (CC-2) and `escape_table_cell` (CA-2), alongside two low-severity polish/accuracy items.

---

### High Findings
None.

---

### Medium Findings

1. **CC-2 — Unattributed Block 0 `[slice: ...]` footer leaked on 0-line multi-row truncation (`src/vfs/results/cut.py:127`)**
   - `cut_body` attaches `cut_footer = block.footer` whenever `block.footer and (head is not None or not kept)`.
   - On a multi-row read (`len(body.blocks) > 1`) under a budget tight enough that Block 0 cannot even fit its path header (`==> /a.txt <==` in verbatim mode or `/a.txt` in block mode), `head` is `None` and `kept` is empty, so Block 0's slice marker is emitted with **no path header** below `[output truncated: ... N rows remaining; set range]` while all other rows' slice bounds are hidden.
   - **Recommendation:** Change `or not kept` to `or len(body.blocks) == 1` so single-row tight budgets still preserve the sole row's uncut footer, while multi-row reads only emit a row's footer after at least its header line fits (`head is not None`).

2. **CA-2 — `escape_table_cell` leaves Unicode/non-CR/LF line separators unescaped (`src/vfs/results/render.py:726`, `src/vfs/results/versions.py:309`)**
   - `escape_table_cell` strips `\r\n`, `\r`, and `\n`, but leaves `\u2028` (LS), `\u2029` (PS), `\u0085` (NEL), `\x0b`, `\x0c`, and `\x1c`–`\x1e` untouched.
   - `Principal.sub` (`src/vfs/authority.py:92`), `mime_type`, and `content` all accept these characters, so `.splitlines()` splits one table row into multiple lines including a line starting with `more:`.
   - `value.replace("|", r"\|")` without escaping backslashes before pipes can also leave `a\|b` as `a\\|b`.

---

### Low Findings

3. **CC-2 — `characters_removed` docstring and redundant allocation (`src/vfs/results/cut.py:64-65, 132-136`)**
   - `Cut.characters_removed` docstring does not mention `cut_footer`.
   - `sum(len(_with_footer(block.text, block.footer)) for block in body.blocks)` allocates a temporary string per block instead of summing lengths directly.

4. **CB-3 & CC-3 — Minor docstring precision gaps**
   - `trash.py` and `base.py` (`delete` and `destroy`) should note both trigram and lexical index tables stay until a full index build replaces the base epoch.
