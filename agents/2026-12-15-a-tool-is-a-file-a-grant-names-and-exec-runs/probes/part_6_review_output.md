# Output of the part 6 review probe

Run on 2026-12-15 on the work branch over `dev` at `c279eb26`, Python 3.13, by [the probe](part_6_review_what_a_loop_hands_a_command_and_what_read_gives_for_a_bytes_body.py).

```
a command that reads no input, in a line:
  "printf 'x\\ny\\n' | while read f; do glob '*.md'; done" -> status 0, out '/a.md\n/t.md\n/a.md\n/t.md\n', err ''
  "printf 'x\\n' | glob '*.md'" -> status 2, out '', err 'glob: standard input was not read; add'
  "glob '*.md' < /a.md" -> status 2, out '', err 'glob: standard input was not read; add'

read and stat of a text body and a bytes body:
  stat /t.md: size_bytes=13
  read /t.md {}: success=True errors=[] ('héllo world\n', None)
  read /t.md {'columns': ['content', 'data']}: success=True errors=[] ('héllo world\n', None)
  read /t.md {'columns': ['data']}: success=True errors=[] (None, None)
  read /t.md {'range': (0, 4), 'columns': ['content']}: success=True errors=[] ('hél', None)
  read /t.md {'range': (0, 4), 'columns': ['content', 'data']}: success=False errors=['vfs.invalid'] None
  read /t.md {'range': (0, 4), 'columns': ['data']}: success=True errors=[] (None, None)
  stat /b.bin: size_bytes=9
  read /b.bin {}: success=True errors=['vfs.unavailable'] (None, None)
  read /b.bin {'columns': ['content', 'data']}: success=True errors=[] (None, b'\xff\xfe\x00abcdef')
  read /b.bin {'columns': ['data']}: success=True errors=[] (None, b'\xff\xfe\x00abcdef')
  read /b.bin {'range': (0, 4), 'columns': ['content']}: success=True errors=[] (None, None)
  read /b.bin {'range': (0, 4), 'columns': ['content', 'data']}: success=False errors=['vfs.invalid'] None
  read /b.bin {'range': (0, 4), 'columns': ['data']}: success=True errors=[] (None, b'\xff\xfe\x00a')
```
