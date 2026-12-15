# What a line on `dev` answers for a name, and what one `stat` of many candidates costs

The output of [the probe](part_9_what_a_line_answers_for_a_name_and_what_one_stat_of_many_candidates_costs.py), run on 2026-12-15 on `dev` at `c279eb26`, on a SQLite file system in memory. A statement count includes the `BEGIN`.

```text
a line, run in /work:
  'echo $PATH'
      status 0, out '/usr/bin:/bin\n', err '', []
  './s.sh; echo status=$?'
      status 0, out 'status=127\n', err 'bash: line 1: ./s.sh: No such file or directory\n', []
  '/work/s.sh one; echo status=$?'
      status 0, out 'status=127\n', err 'bash: line 1: /work/s.sh: No such file or directory\n', []
  's.sh; echo status=$?'
      status 0, out 'status=127\n', err 'bash: line 1: s.sh: command not found\n', []
  'PATH=/work:$PATH s.sh; echo status=$?'
      status 0, out 'status=127\n', err 'bash: line 1: s.sh: command not found\n', []
  'type s.sh; echo status=$?'
      status 0, out 'status=1\n', err 'bash: line 1: type: s.sh: not found\n', []
  'type -a grep; type -t grep; type -P grep; echo status=$?'
      status 0, out 'grep is a shell builtin\nbuiltin\nstatus=1\n', err '', []
  'command -v s.sh; echo status=$?'
      status 0, out 'status=1\n', err '', []
  'command -v grep; command -V grep'
      status 0, out 'grep\ngrep is a shell builtin\n', err '', []
  'which grep s.sh; echo status=$?'
      status 0, out 'status=1\n', err '', []
  'hash; echo status=$?'
      status 0, out 'status=0\n', err '', []
  'hash s.sh; echo status=$?'
      status 0, out 'status=0\n', err '', []
  'hash -t grep; echo status=$?'
      status 0, out 'status=0\n', err '', []
  'hash -r; echo status=$?'
      status 0, out 'status=0\n', err '', []
  'bash s.sh; echo status=$?'
      status 0, out 'status=127\n', err 'bash: line 1: bash: command not found\n', []
  'sh s.sh; echo status=$?'
      status 0, out 'status=127\n', err 'bash: line 1: sh: command not found\n', []
  "bash -c 'echo hi'; echo status=$?"
      status 0, out 'status=127\n', err 'bash: line 1: bash: command not found\n', []
  'python3 s.py; echo status=$?'
      status 0, out 'status=127\n', err 'bash: line 1: python3: command not found; vfs runs no interpreter inside a line\n', ['vfs.unrecognized']
  'curl x; echo status=$?'
      status 0, out 'status=126\n', err 'bash: line 1: curl: network access is not available inside vfs; read a file with cat, or find one with grep or', ['vfs.unsupported']
  "export A=1; B=2; A=3 C=4 env | grep -c '^[ABC]='"
      status 0, out '2\n', err '', []
  'cat < /dev/stdin'
      status 0, out 'from the call\n', err '', []
  "printf 'a\\n' | { ./s.sh; cat; }"
      status 0, out 'a\n', err 'bash: line 1: ./s.sh: No such file or directory\n', []

one stat of seven candidates, as a named caller:
  success False; statements 11 (BEGIN SELECT SELECT SELECT SELECT SELECT SELECT SELECT WITH WITH WITH)
  3 candidates, one found: 1 row, statements 5 (BEGIN SELECT SELECT SELECT WITH)
  51 candidates, one found: 1 row, statements 5 (BEGIN SELECT SELECT SELECT WITH)
  501 candidates, one found: 1 row, statements 5 (BEGIN SELECT SELECT SELECT WITH)
  row /work/s.sh: kind=file executable=True can_read=True
  row /work: kind=directory executable=None can_read=True
  row /work/plain.sh: kind=file executable=False can_read=True
  error vfs.not_found at /.vfs
  error vfs.not_found at /usr
  error vfs.not_found at /bin
  error vfs.not_found at /secret
```
