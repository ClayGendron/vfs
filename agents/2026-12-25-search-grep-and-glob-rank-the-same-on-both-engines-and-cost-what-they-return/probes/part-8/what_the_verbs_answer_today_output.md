# What the verbs answer today for the patterns and globs of part 8

Output of [what_the_verbs_answer_today.py](what_the_verbs_answer_today.py) at `0b0dbfda`, run on 2026-12-25 on Python 3.13.18. "With the catch" is the shell's reader with `RecursionError` caught from outside the tree.

## grep, one store

- 248 groups: success, 2 rows
- 249 groups: REFUSED, 0 rows; vfs.invalid: Invalid: grep pattern '(((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((((... (1385 characters)
- 500 groups: RAISES RecursionError  maximum recursion depth exceeded
- a{99999999999}: RAISES OverflowError  the repetition number is too large
- a{4000000000}: REFUSED, 0 rows; vfs.invalid: Invalid: grep pattern 'a{4000000000}': Compiled regex exceeds size limit of 10485760 bytes. (91 characters)
- \w{400}: REFUSED, 0 rows; vfs.invalid: Invalid: grep pattern '\\w{400}': Compiled regex exceeds size limit of 10485760 bytes. (86 characters)
- a{ and 5,000 digits: RAISES ValueError  Exceeds the limit (4300 digits) for integer string conversion: value has 5000 digits; use
- (?u)(?a)a: RAISES ValueError  ASCII and UNICODE flags are incompatible
- a lone surrogate: REFUSED, 0 rows; vfs.invalid: Invalid: grep pattern '\ud800': 'utf-8' codec can't encode character '\ud800' in position 0: surrogates not allowed (115 characters)
- a{,2}: REFUSED, 0 rows; vfs.invalid: Invalid: grep pattern 'a{,2}': regex parse error:
    a{,2}
      ^
error: repetition quantifier expects a valid decimal (120 characters)
- (?#c)abc: REFUSED, 0 rows; vfs.invalid: Invalid: grep pattern '(?#c)abc': regex parse error:
    (?#c)abc
      ^
error: unrecognized flag (98 characters)
- [^\s\S]: REFUSED, 0 rows; vfs.invalid: Invalid: grep pattern '[^\\s\\S]': pattern matches a line terminator (68 characters)
- (: REFUSED, 0 rows; vfs.invalid: Invalid: grep pattern '(': missing ), unterminated subpattern at position 0 (75 characters)
- (?i)FOO: success, 2 rows
- (?i)FOO, word_regexp: REFUSED, 0 rows; vfs.invalid: Invalid: grep pattern '(?i)FOO': global flags not at the start of the expression at position 5 (94 characters)
- foo)(bar: REFUSED, 0 rows; vfs.invalid: Invalid: grep pattern 'foo)(bar': unbalanced parenthesis at position 3 (70 characters)
- foo)|(bar, word_regexp: success, 2 rows
- [a-z--aeiou]: success, 114 rows
- \p{L}: REFUSED, 0 rows; vfs.invalid: Invalid: grep pattern '\\p{L}': bad escape \p at position 0 (59 characters)

## the four glob channels, and a dot segment

- glob('/kb/../kb/*.md'): success, 0 rows
- glob('../kb/*.md'): success, 0 rows
- glob('..'): success, 0 rows
- glob('/kb/{..,x}/a.md'): success, 0 rows
- glob('/kb/./*.md'): success, 0 rows
- glob('./kb/*.md'): success, 0 rows
- glob globs_not: success, 2 rows
- grep globs: success, 0 rows
- grep globs_not: success, 2 rows
- search globs: success, 0 rows
- search globs_not: success, 2 rows

## two mounts

- 500 groups: RAISES ExceptionGroup ['RecursionError', 'RecursionError'] impl errors during dispatch (2 sub-exceptions)
- (: REFUSED, 0 rows; vfs.invalid: Invalid: grep pattern '(': missing ), unterminated subpattern at position 0 (75 characters); vfs.invalid: Invalid: grep pattern '(': missing ), unterminated subpattern at position 0 (75 characters)
- \p{L}: REFUSED, 0 rows; vfs.invalid: Invalid: grep pattern '\\p{L}': bad escape \p at position 0 (59 characters); vfs.invalid: Invalid: grep pattern '\\p{L}': bad escape \p at position 0 (59 characters)

## a shell line

- 90 groups, grep -rE, today: stdout 'before\n/kb/a.md:abc foo bar\nafter\n', stderr ''
- 90 groups, grep -rE, with the catch: stdout 'before\n/kb/a.md:abc foo bar\nafter\n', stderr ''
- 90 groups, grep -r, today: stdout 'before\n/kb/a.md:abc foo bar\nafter\n', stderr ''
- 90 groups, grep -r, with the catch: stdout 'before\n/kb/a.md:abc foo bar\nafter\n', stderr ''
- 120 groups, grep -rE, today: stdout 'before\n/kb/a.md:abc foo bar\nafter\n', stderr ''
- 120 groups, grep -rE, with the catch: stdout 'before\n/kb/a.md:abc foo bar\nafter\n', stderr ''
- 120 groups, grep -r, today: stdout 'before\n/kb/a.md:abc foo bar\nafter\n', stderr ''
- 120 groups, grep -r, with the catch: stdout 'before\n/kb/a.md:abc foo bar\nafter\n', stderr ''
- 300 groups, grep -rE, today: RAISES RecursionError
- 300 groups, grep -rE, with the catch: stdout 'before\nafter\n', stderr 'grep: Regular expression too big\n'
- 300 groups, grep -r, today: RAISES RecursionError
- 300 groups, grep -r, with the catch: stdout 'before\nafter\n', stderr 'grep: Regular expression too big\n'
