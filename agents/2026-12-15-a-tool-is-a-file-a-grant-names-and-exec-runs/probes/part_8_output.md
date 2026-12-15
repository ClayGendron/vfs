# What `dev` gives the pieces a stored script is run from

The output of [the probe](part_8_what_a_new_shell_takes_and_what_read_gives_for_a_script.py), run on 2026-12-15 on `dev` at `c279eb26`, on a SQLite file system in memory. The last four blocks were added with the answers to [the review](../plan-reviews/part-8-plan-review.md), which ran them first.

```text
the machine's budgets, by name:
  memory_bytes = 67108864
  loop_iterations = 1000000
  function_depth = 256
  nesting = 1000
  slice = 10000
  output_bytes = 16777216
  verb_calls = 10000
  source_bytes = 1048576
  tokens = 100000
  depth = 200
  pipeline_stages = 64
  fuel_slice = 10000000
  module_memory_bytes = 268435456
  fuel = 20000000000

a machine started on the script's text, under a name, with words and input:
  status 3, success True
  out 'name=/work/s.sh count=2 first=one all=one two words\npwd=/work GREETING=hello HOME=/\nread=from input\n'
  err 'to-stderr\n'

what a line does with a function, a variable, a descriptor and a second shell:
  'f() { echo hi; }; export -f f; env | grep -c BASH_FUNC; declare -F' -> status 0, out '0\ndeclare -f f\n', err '', []
  "export A=1; B=2; env | grep -c '^[AB]='" -> status 0, out '1\n', err '', []
  'return 4; echo after' -> status 0, out 'after\n', err "bash: line 1: return: can only `return' from a function or sourced scr", []
  'echo a >&3' -> status 1, out '', err 'bash: line 1: 3: Bad file descriptor\n', []
  'exec 3>/out.txt; echo a >&3; cat /out.txt' -> status 2, out '', err 'bash: line 1: exec: process replacement has no meaning inside one call', ['vfs.unsupported']
  'source /work/s.sh x y; echo after=$?' -> status 2, out '', err 'bash: line 1: source: dynamic evaluation: a line is parsed whole befor', ['vfs.unsupported']
  "bash -c 'echo hi'" -> status 127, out '', err 'bash: line 1: bash: command not found\n', []

a line as the system actor:
  status 2, [('vfs.invalid', "Invalid: a line never runs as the system actor; name the caller's authority")]

read of the file, in one call:
  read /work/s.sh {'columns': ['content', 'executable', 'size_bytes', 'source']}: [] (True, 'text', 165, '#!/bin/bash\necho "name=$0 count=$# first=$1 all=$*"\necho "pwd=$(pwd) GREETING=${GREETING-unset} HOME=$HOME"\necho to-stderr >&2\nread line && echo "read=$line"\nexit 3\n', None)
  read /work/s.sh {'columns': ['content', 'executable', 'size_bytes', 'source'], 'range': (0, 12)}: [] (True, 'text', 165, '#!/bin/bash\n', None)
  read /work/s.sh {'columns': ['data', 'executable', 'source'], 'range': (0, 8)}: [] (True, 'text', None, None, None)
  read /work/m.wasm {'columns': ['content', 'executable', 'size_bytes', 'source']}: [] (True, 'bytes', 12, None, None)
  read /work/m.wasm {'columns': ['content', 'executable', 'size_bytes', 'source'], 'range': (0, 12)}: [] (True, 'bytes', 12, None, None)
  read /work/m.wasm {'columns': ['data', 'executable', 'source'], 'range': (0, 8)}: [] (True, 'bytes', None, None, b'\x00asm\x01\x00\x00\x00')
  read /work {'columns': ['content', 'executable', 'size_bytes', 'source']}: ['vfs.wrong_kind'] None
  read /work {'columns': ['content', 'executable', 'size_bytes', 'source'], 'range': (0, 12)}: ['vfs.wrong_kind'] None
  read /work {'columns': ['data', 'executable', 'source'], 'range': (0, 8)}: ['vfs.wrong_kind'] None
  read /work/nope.sh {'columns': ['content', 'executable', 'size_bytes', 'source']}: ['vfs.not_found'] None
  read /work/nope.sh {'columns': ['content', 'executable', 'size_bytes', 'source'], 'range': (0, 12)}: ['vfs.not_found'] None
  read /work/nope.sh {'columns': ['data', 'executable', 'source'], 'range': (0, 8)}: ['vfs.not_found'] None
  read /.vfs/trash/work/gone.sh {'columns': ['content', 'executable', 'size_bytes', 'source']}: [] (True, 'text', 10, 'echo gone\n', None)
  read /.vfs/trash/work/gone.sh {'columns': ['content', 'executable', 'size_bytes', 'source'], 'range': (0, 12)}: [] (True, 'text', 10, 'echo gone\n', None)
  read /.vfs/trash/work/gone.sh {'columns': ['data', 'executable', 'source'], 'range': (0, 8)}: [] (True, 'text', None, None, None)

stat of the file:
  stat /work/s.sh: kind=file executable=True size=165 source=text
  stat /work/plain.sh: kind=file executable=False size=11 source=text
  stat /work/m.wasm: kind=file executable=True size=12 source=bytes

the source of a body, by how it was written:
  /work/as_data.sh: source=bytes mime_type=application/octet-stream
  /work/by_line.sh: source=text mime_type=None
  /work/by_line.bin: source=bytes mime_type=application/octet-stream
  read of the data of /work/as_data.sh, ranged past its end: b'echo hi\n'

a text that does not parse, and one past the source budget, as a line:
  a syntax error on line 2: status 2, success False, out '', ['vfs.invalid.syntax']
  1,400,000 bytes: status 2, success False, out '', ['vfs.budget_exhausted']

statements one read of the script issues:
  the system: 2 (BEGIN SELECT)
  a named caller: 4 (BEGIN SELECT SELECT SELECT)

what the file system declares:
  exec in capabilities: False; read: True

exec of the file today:
  exec /work/s.sh: status 126, ['vfs.unsupported']
  exec /work/plain.sh: status 126, ['vfs.unsupported']
  exec /work/m.wasm: status 126, ['vfs.unsupported']
  exec /work: status 126, ['vfs.unsupported']
  exec /work/nope.sh: status 126, ['vfs.unsupported']

the read of decision 8, by what the caller holds:
  a named caller below list, /work/s.sh: ['vfs.not_found']
  a named caller below list, /work/nope.sh: ['vfs.not_found']
  a named caller at list, /work/s.sh: ['vfs.permission_denied']
  a named caller at list, /work/nope.sh: ['vfs.not_found']
  a caller with no name, /work/s.sh: ['vfs.unauthenticated']
  a caller with no name, /work/nope.sh: ['vfs.unauthenticated']

the second read, of a body of bytes and of a body of text:
  /work/b.sh: source=bytes executable=True size=8 data=b'echo hi\n'
  /work/s.sh: source=text executable=True size=8 data=None

statements the read of decision 8 issues for a named caller, after one read to warm the storage:
  the first read: 4 (BEGIN SELECT SELECT SELECT)
  the second read: 4 (BEGIN SELECT SELECT SELECT)

a line on a file system built with hop_budget=1, and a line with no hop left:
  hop_budget=1, ls /work: status 0, out 'f.txt\n'
  no hop left, cat /work/f.txt: status 0, out 'text\n', err '', []
  no hop left, ls /work: status 2, out '', err "ls: cannot access '/work': No such file or directory\n", []
  no hop left, [ -f /work/f.txt ]; echo $?: status 0, out '1\n', err '', []
  no hop left, test -d /work; echo $?: status 0, out '1\n', err '', []
  no hop left, echo x > /work/o.txt: status 1, out '', err 'bash: line 1: /work/o.txt: Invalid argument\n', []
  no hop left, echo /work/*.txt: status 0, out '/work/*.txt\n', err '', ['vfs.budget_exhausted']
```
