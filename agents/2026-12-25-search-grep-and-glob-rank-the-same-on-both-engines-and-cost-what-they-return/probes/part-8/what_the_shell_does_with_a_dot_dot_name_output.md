# What a shell line answers today for a dot-dot name

Output of [what_the_shell_does_with_a_dot_dot_name.py](what_the_shell_does_with_a_dot_dot_name.py) at `0b0dbfda`, run on 2026-12-25. Each line is the command, its status, its standard output and its standard error.

- "grep -r --include='a**b' abc /kb" 2 '' "grep: option '--include=a**b' is not supported\n"
- "grep -r --exclude='a**b' abc /kb" 2 '' "grep: option '--exclude=a**b' is not supported\n"
- "find /kb -name '..'" 0 '' ''
- "find /kb -path '/kb/../*'" 0 '' ''
- "grep -r --include='..' abc /kb" 1 '' ''
- "grep -r --exclude='..' abc /kb" 0 '/kb/a.md:abc\n' ''
- "glob '../*.md' /kb" 1 '' ''
- 'ls /kb/../kb/*.md' 0 '/kb/../kb/a.md\n' ''
- 'cd /kb; ls ../kb/*.md' 0 '../kb/a.md\n' ''
- "find /kb -name 'a**b'" 0 '' ''
- "find /kb -path '/kb//*'" 0 '' ''
