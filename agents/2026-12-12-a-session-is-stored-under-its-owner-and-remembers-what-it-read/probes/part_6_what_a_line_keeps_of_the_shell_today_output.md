# Part 6: what a line keeps of the shell today

Run on 2026-12-13 against `dev` at `63e83d8d`, by [the probe beside this page](part_6_what_a_line_keeps_of_the_shell_today.py), through a handle of a session on a file system in memory. Each line is one `session.cli` call, in the order printed, and a line break in an output is shown as ` ; `. Nothing is stored between two lines today: each line starts at `/` with the host's four variables and `PWD`.

- **the line `pwd`:** stdout `/` stderr `` status 0
- **the line `cd /notes && pwd`:** stdout `/notes` stderr `` status 0
- **the line `pwd`:** stdout `/` stderr `` status 0
- **the line `export X=1; Y=2; f() { echo in f; }; echo "[$X] [$Y]"; f`:** stdout `[1] [2] ; in f` stderr `` status 0
- **the line `echo "[$X] [$Y]"; f`:** stdout `[] []` stderr `bash: line 1: f: command not found` status 127
- **the line `export -p`:** stdout `declare -x HOME="/" ; declare -x LC_ALL="C.UTF-8" ; declare -x PATH="/usr/bin:/bin" ; declare -x PWD="/" ; declare -x TZ="UTC"` stderr `` status 0
- **the line `cd /notes; declare -p PWD OLDPWD`:** stdout `declare -x PWD="/notes" ; declare -- OLDPWD="/"` stderr `` status 0
- **the line `cd /notes; cd /; cd - `:** stdout `/notes` stderr `` status 0
- **the line `cd -`:** stdout `` stderr `bash: line 1: cd: OLDPWD not set` status 1
- **the line `history`:** stdout `` stderr `bash: line 1: history: not supported in this shell` status 1
- **the line `(cd /notes; pwd); pwd`:** stdout `/notes ; /` stderr `` status 0
- **the line `cd /notes; exit 3`:** stdout `` stderr `` status 3
- **the line `cd /nowhere; pwd`:** stdout `/` stderr `bash: line 1: cd: /nowhere: No such file or directory` status 0
- **the same line `pwd` with `cwd='/notes'` given:** stdout `/notes` stderr `` status 0
- **the line `pwd` with `cwd='/nowhere'` given, a directory that is not there:** stdout `/nowhere` stderr `` status 0
- **the line `ls` with `cwd='/nowhere'` given:** stdout `` stderr `ls: cannot access '.': No such file or directory` status 2
- **the line `cd /notes && pwd` with `cwd='/nowhere'` given:** stdout `/notes` stderr `` status 0
- **the public members of the machine a line runs in:** cancel, fuel_used, memory_used, step, terminal_span
- **the names of the shell's budgets:** depth, fuel, fuel_slice, function_depth, loop_iterations, memory_bytes, module_memory_bytes, nesting, output_bytes, pipeline_stages, slice, source_bytes, tokens, verb_calls
- **the bytes of memory and of output a line may use by default:** 67,108,864 and 16,777,216
