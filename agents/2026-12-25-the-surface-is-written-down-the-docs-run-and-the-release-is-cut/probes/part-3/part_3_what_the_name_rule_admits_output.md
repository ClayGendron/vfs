# Output of `part_3_what_the_name_rule_admits.py`, run on 2026-12-25 at `0b0dbfda`

## The cases

- 'ada.lovelace': admitted
- 'ada': admitted
- 'ada@example.com': admitted
- 'Ada': admitted
- 'Zo\xeb': admitted
- 'Zoe\u0308': is not one segment a path keeps as written
- '\u5c71\u7530\u592a\u90ce': admitted
- "O'Brien": admitted
- 'auth0|5f7c': admitted
- 'ada(u-1)': admitted
- '.vfs': admitted
- 'Ada Lovelace': holds a space
- ' ada': holds a space
- 'ada/ops': is not one segment a path keeps as written
- 'CORP\\ada': admitted
- '.': is not one segment a path keeps as written
- '..': is not one segment a path keeps as written
- '': is empty
- '   ': holds a space
- 'a\tb': is not one segment a path keeps as written
- 'a\xa0b': is not one segment a path keeps as written
- 'a\u200db': is not one segment a path keeps as written
- 'a\u202eb': is not one segment a path keeps as written
- 'x' x 255: admitted
- 'x' x 256: is longer than 255 bytes in UTF-8
- '\u5c71' x 85: admitted
- '\u5c71' x 86: is longer than 255 bytes in UTF-8
- 'system': is reserved
- 'System': is reserved
- 'anon': is reserved
- '*': is reserved
- 'group:eng': is reserved
- 'Group:eng': is reserved
- 'audience:1': is reserved
- 'systems': admitted
- 'a*': admitted
- None: is not a str
- 7: is not a str
- ['ada']: is not a str

## One character inside a name, over every code point

- white space by `str.isspace`: 29; of them kept by `lawful_name`: ["' '"]
- a path segment keeps it and `lawful_name` refuses it: 4176
- `lawful_name` keeps it and a path segment does not: 1135, of which not in NFC: 1134, others: ["'/'"]
