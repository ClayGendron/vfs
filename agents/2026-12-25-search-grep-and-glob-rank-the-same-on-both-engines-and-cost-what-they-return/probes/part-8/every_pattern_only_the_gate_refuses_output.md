# What only the gate refuses and what only the matcher refuses

Output of [every_pattern_only_the_gate_refuses.py](every_pattern_only_the_gate_refuses.py) at `0b0dbfda`, run on 2026-12-25 on Python 3.13.18. The gate is `_gate`, Python's parser with vfs's walk over it. The matcher is `ContentMatcher`.

Python 3.13.18

- tried: 615006
- both admit: 25795
- only the matcher refuses: 27148
- both refuse: 503410
- only the gate refuses: 58653
- the gate raises and the matcher refuses: 33

## Only the gate refuses, by construct held

- a flag turned off with no group: 5319 patterns; missing : (5319, `'(?-i)'`)
- u turned off: 2069 patterns; bad inline flags: cannot turn off flags ,  and  (2069, `'(?-u)'`)
- the flag U: 5427 patterns; unknown extension ?U (2730, `'(?U)'`); unknown flag (2697, `'(?-U)'`)
- the flag R: 2741 patterns; unknown extension ?R (2741, `'(?R)'`)
- \A: 1521 patterns; the text anchor \A is not supported; use ^ (1521, `'\\A'`)
- \z: 2935 patterns; bad escape \z (2935, `'\\z'`)
- \p or \P: 11738 patterns; bad escape \p (8854, `'\\p{L}'`); bad escape \P (2884, `'\\PN'`)
- \x{...}, \u{...} or \U{...}: 11641 patterns; incomplete escape \x (5837, `'\\x{41}'`); incomplete escape \U (3009, `'\\U{41}'`); incomplete escape \u (2795, `'\\u{41}'`)
- -- in a class: 8739 patterns; bad character range \w-- (5816, `'[\\w--_]'`); bad character range a-- (2921, `'[a--b]'`); bad character range [-- (2, `'[[--a][--a]\\x41*]'`)
- a flag group past the start: 4646 patterns; global flags not at the start of the expression (4646, `'a(?i)'`)
- a newline that the parse drops: 64 patterns; pattern matches a line terminator (64, `'\\n{0}'`)
- a quantifier on an anchor: 1053 patterns; nothing to repeat (1053, `'^*'`)
- a . or a [ in a group's name: 160 patterns; bad character in group name  (160, `'(?P<n.x>)'`)
- (?<name>...): 75 patterns; unknown extension ?<n (75, `'(?<n>)'`)
- a quantifier on a quantifier: 522 patterns; multiple repeat (451, `'-{2}*'`); possessive quantifiers are not supported (71, `'\\<?+'`)

## Only the gate refuses, and none of the list is held: 3

- missing ), unterminated subpattern: 2, `'[[[:^alpha:]]\\ (]'`
- bad character range ]-[: 1, `'[]-[-a]]'`

## Both admit today, and the pattern holds a construct of the list

- -- in a class: 4709, `'[a-f--c]'`
- a quantifier on an anchor: 753, `'^{2, 3}'`
- a quantifier on a quantifier: 156, `'${2, 3}{2}'`

## Only the matcher refuses

- invalid escape sequence found in character class: 5041, `'[\\b]'`
- backreferences are not supported: 4862, `'\\0'`
- unrecognized escape sequence: 4723, `'\\N{BULLET}'`
- pattern matches a line terminator: 3530, `'[^\\s\\S]'`
- unclosed character class: 2252, `'[](?P<n[0]>'`
- unrecognized flag: 2242, `'(?#c)'`
- repetition quantifier expects a valid decimal: 2158, `'a{,2}'`
- repetition operator missing expression: 1815, `'{'`
- unclosed counted repetition: 493, `'a{'`
- look-around, including look-ahead and look-behind, is not supported: 25, `'(?<!)'`
- found either the beginning of a special word boundary or a bounded repetition on a \b with an opening brace, but no closing brace: 4, `'\\b{'`
- invalid range boundary, must be a literal: 2, `'[][[a]b]\\d-[a&&b]'`
- invalid character class range, the start must be <= the end: 1, `'[[ab][^]a]{0}-,'`
