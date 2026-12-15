# What the part 2 probe printed

Run on 2026-12-12 at `e1a5c77f`, on SQLite, with Python 3.13.18 (Unicode 15.1.0), by `part_2_what_an_odd_name_does_today.py`. The output is `repr`-escaped where the probe printed a `repr`.

```text
1. the gates
   a NUL: constructor admits, token door refuses, grant gate admits
   an unpaired surrogate: constructor admits, token door refuses, grant gate admits
   a newline and a tab: constructor admits, token door admits, grant gate admits
   a zero-width space alone: constructor admits, token door admits, grant gate admits
   a zero-width space inside: constructor admits, token door admits, grant gate admits
   a trailing space: constructor admits, token door admits, grant gate admits
   a no-break space: constructor admits, token door admits, grant gate admits
   a right-to-left override: constructor admits, token door admits, grant gate admits
   a pipe: constructor admits, token door admits, grant gate admits
   300 characters: constructor admits, token door refuses, grant gate refuses
2. a grant to each name, by the system actor
   a NUL: success=True errors=[]
   an unpaired surrogate: raised UnicodeEncodeError
   a newline and a tab: success=True errors=[]
   a zero-width space alone: success=True errors=[]
   a zero-width space inside: success=True errors=[]
   a trailing space: success=True errors=[]
   a no-break space: success=True errors=[]
   a right-to-left override: success=True errors=[]
   a pipe: success=True errors=[]
   300 characters: success=False errors=[<ErrorKind.invalid: 'vfs.invalid'>]
   stored principal_id values: ['*', 'a\x00b', 'alice', 'alice ', 'ali\xa0ce', 'ali\u200bce', 'a|b', 'a\u202eb', 'eve\n/w\tmallory', '\u200b']
   the shell's grants printed 11 lines for 9 grants on /w:
      '/\t*\tread_write'
      '/w\ta\x00b\tread_write'
      '/w\talice\tread_write'
      '/w\talice \tread_write'
      '/w\tali\xa0ce\tread_write'
      '/w\tali\u200bce\tread_write'
      '/w\ta|b\tread_write'
      '/w\ta\u202eb\tread_write'
      '/w\teve'
      '/w\tmallory\tread_write'
      '/w\t\u200b\tread_write'
   the rendered listing, str(answer):
      '| path_prefix | principal_id   | level      | granted_by | granted_at                 |'
      '| ----------- | -------------- | ---------- | ---------- | -------------------------- |'
      '| /           | *              | read_write | system     | <time>                     |'
      '| /w          | a\x00b            | read_write | system     | <time>                     |'
      '| /w          | alice          | read_write | system     | <time>                     |'
      '| /w          | alice          | read_write | system     | <time>                     |'
      '| /w          | ali\xa0ce         | read_write | system     | <time>                     |'
      '| /w          | ali\u200bce         | read_write | system     | <time>                     |'
      '| /w          | a\\|b           | read_write | system     | <time>                     |'
      '| /w          | a\u202eb            | read_write | system     | <time>                     |'
      '| /w          | eve /w\tmallory | read_write | system     | <time>                     |'
      '| /w          | \u200b              | read_write | system     | <time>                     |'
3. a write by an authority built in process
   a NUL: success=True errors=[]
   an unpaired surrogate: raised UnicodeEncodeError
   a newline and a tab: success=True errors=[]
   a zero-width space alone: success=True errors=[]
   a zero-width space inside: success=True errors=[]
   a trailing space: success=True errors=[]
   a no-break space: success=True errors=[]
   a right-to-left override: success=True errors=[]
   a pipe: success=True errors=[]
   300 characters: success=True errors=[]
4. what else an authority built in process may hold
   a kind outside the four: admitted, kind='robot'
   a source identity with a NUL and 300 characters: admitted
```
