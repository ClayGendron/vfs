# A repetition's empty iteration answers as bash's

A draft written on 2026-12-04 while the regular-expression engine was rebuilt (`agents/2026-12-04-extglob-and-regex-match-in-linear-time/spec.md`). It is not reviewed, and nothing is built; the fix changes answers a line sees.

## The divergence

The shell's regular expressions fail an iteration that takes nothing from the min-th iteration on, including the last required one, so a required iteration may never be empty. bash, through glibc, lets it be: `[[ a =~ a(a|)+ ]] && echo y || echo n` prints `y` in bash 5.2.21 and `n` in the shell, and `echo a | grep -cE 'a(a|)+'` prints `1` in GNU grep. The rebuilt run keeps the shell's rule (a register per repetition, checked from the min-th iteration on), and 35,178 of 248,031 small cases differ between the rule and a run without it, some only in groups.

## Choices this draft leaves

- Check only the iterations past the min-th (`done > min` in `Builder::emit`), which answers `a(a|)+` as bash does; the groups of the cases that change are then compared with bash case by case before the change lands.
- The group bash reports for an empty last iteration (`(a*){0,2}` over `abb`) follows glibc's subexpression rules, which the shell does not follow; pin the cases that matter to a caller rather than adopt the rules whole.

## One line

A required iteration may be empty, as it may in bash.
