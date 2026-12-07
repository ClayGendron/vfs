# Two shell forms of the executable bit are recorded against GNU in the pinned image

A draft, written on 2026-12-06 in the fix pass after the executable-bit code review, on the branch `a-file-carries-its-executable-bit`. Nothing is built: the cases need Docker, which the pass did not start.

## The facts

- The shell's `chmod` reads digits after an operator as an octal mode over every class (`chmod +100 f`, `chmod -0700 f`, `chmod -0 f`), and a who letter beside them (`u+7`) is no mode. The behaviour follows gnulib's `mode_compile` and the GNU-compatible tests of uutils coreutils (`tests/by-util/test_chmod.rs`, `-0700` takes `0700` to `0`). It is pinned by `crates/vfs-shell/src/programs/modes.rs`'s unit tables and `crates/vfs-shell/tests/chmod.rs::an_option_that_opens_with_a_digit_is_an_octal_mode_after_its_operator`, and was never run against GNU's `chmod` in the pinned image.
- The reference host's `cp` onto a file that already stands, of a file or a tree, gives it the source's body and keeps its own bit, as GNU `cp` keeps an existing destination's mode (`crates/vfs-shell/src/host/memory.rs`, `copy_onto`; `chmod.rs::a_copy_onto_a_file_takes_its_body_and_keeps_its_bit`). No corpus case copies onto a file with a different bit. The vfs host refuses a `cp` onto a file that stands with `File exists`, under the occupied-destination policy of [the shell file operations spec](../2026-11-22-shell-file-operations/spec.md).

## The outcome wanted

- Two cases under `tests/shell/cases/programs/chmod/`, recorded with `uv run python scripts/shell_record.py programs/chmod/` in the pinned image:
  - `octal-after-an-operator-is-a-mode`: `echo x > f; chmod 755 f; chmod -0100 f; test -x f || echo cleared; chmod +100 f; test -x f && echo set; chmod -0 f; echo "status=$?"; chmod u+7 f; echo "status=$?"`, with `stderr: exact`.
  - `copy-onto-a-file-keeps-its-bit`: `echo a > s; echo b > t; chmod +x t; cp s t; cat t; test -x t && echo kept`.
- Each passes on the reference host. Where the vfs host's answer differs, as the second will under the occupied-destination policy, the case carries its `.shell.json` and a line in `tests/shell/deltas.txt` with the reason.

## The choices left

- Whether the second case belongs to this directory or to `programs/cp-mv-rm-mkdir-touch/`, beside `cp-overwrites-existing-target`.
- If GNU in the pinned image answers either form differently, the shell follows the record and the spec's decision is amended.
