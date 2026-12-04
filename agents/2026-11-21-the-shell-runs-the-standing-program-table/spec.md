# The shell runs the standing program table, and `ls -l`: landing 1

A draft written on 2026-11-21 from a staff review of the shell, reviewed on 2026-12-04 (`reviews/2026-12-04-spec-review.md`) and amended the same day. This file is landing 1: the programs that are functions of the line, and `ls -l`. The rest of the table is `agents/2026-12-04-the-shell-runs-the-rest-of-the-program-table/spec.md`.

Ruled on 2026-11-22: this lands before `0.1.0b1`, when the public surface is frozen, not in the `0.1.0` gate after it.

## The outcome wanted

Every program of the table in `context/specifications/archive/167-the-shell-pipeline-core/spec.md`, which `agents/2026-11-21-the-shell-speaks-bash/spec.md` says still stands, runs in the shell, so the measured sample's in-scope lines run. Landing 1 serves `basename`, `dirname`, `seq`, `nl`, `printenv`, `env`, `which`, and `ls -l` in every combination with the options `ls` already serves.

## Builds on

- The library programs of `crates/vfs-shell/src/programs/` (landed) and the library's table, `programs::NAMES`, which the vfs host reads through `library_programs()` (landed). A name added to the table is mounted on every host.
- The `List` reply's `Entry`, which carries `name` and `kind` and nothing else (landed). `ls -l` prints from it.

## The problem

- `ls -l` and `ls -la` are refused as invalid options (`ls: invalid option -- 'l'`, status 2), and they are among the lines an agent types most.
- `basename`, `dirname`, `seq`, `nl`, `env`, `printenv` and `which` each answer 127 at `bd9bc4d1`, as do `sleep`, `timeout`, `date`, `whoami`, `hostname`, `uname`, `stat`, `file`, `tree`, `rg` and `xargs`, which the draft for the rest serves.

## Decisions

### 1. The pure programs join the library, in a module of their own, `programs/pure.rs`.

Each is a function of its operands, its input and the line's own state, so one implementation serves every host, as the library's other text programs do.

### 2. Options are read as getopt reads them, and two kinds of misuse answer differently.

Short flags cluster, a short option's value may be attached or the next word, a long option takes `=VALUE` or the next word and may be shortened to any unique prefix (an ambiguous prefix prints GNU's `option '--X' is ambiguous; possibilities: ...`, a flag given `=VALUE` prints `option '--X' doesn't allow an argument`), and `--` ends options. An option GNU's program does not know prints GNU's `NAME: invalid option -- 'X'` (or `unrecognized option '--X'`, or `option requires an argument -- 'X'`) and `Try 'NAME --help' for more information.`, status 1, which is what `ls` already does for an unknown option (status 2 there, as GNU's `ls`). A form GNU's program knows and this library does not serve prints `NAME: option '-X' is not supported`, so an agent is never told a valid option is invalid. Both misuses exit with GNU's usage status for that program: 1, but 2 for `printenv` and `which` and 125 for `env`. Messages GNU builds with its locale quoting (`extra operand ‘c’`, `invalid Zero increment value: ‘0’`) use the same curly quotes, as the pinned image prints under `LC_ALL=C.UTF-8`.

### 3. The forms served.

- `basename NAME [SUFFIX]`, `basename -a NAME...`, `-s SUFFIX` (implies `-a`), `-z`; long `--multiple`, `--suffix`, `--zero`. Trailing slashes are dropped, a name of slashes is `/`, a suffix is removed only when something is left. No operand: `missing operand`; a third operand without `-a`: `extra operand ‘X’`; both status 1. `--help` and `--version` are not served.
- `dirname NAME...`, `-z`. A bare name is `.`, a name of slashes is `/`, and the slashes between the last two components are dropped. No operand: `missing operand`, status 1.
- `seq LAST`, `seq FIRST LAST`, `seq FIRST INCREMENT LAST`, decimal integers that fit 64 bits, after any leading blanks; `-s SEP`, `-w`. A negative number is an operand, not an option. Output is the numbers joined by the separator and one newline; none when the range is empty. A zero increment: `invalid Zero increment value: ‘0’`, status 1. A word that is no number: `invalid floating point argument: ‘X’`, status 1. Any other word GNU reads as a number (a decimal, an exponent, a hexadecimal form, an integer past 64 bits, an infinity, which GNU counts from without end): `seq: only a decimal integer that fits 64 bits is supported`, status 1. Output is written 4,096 bytes at a time, returning to the line's slice at each write. `-f` is not served.
- `nl [FILE...]` (`-` and no operand read standard input): `-b`, `-h`, `-f` with `a`, `t` or `n` (`p` with a pattern is not served); `-n ln|rn|rz`, `-w N`, `-s SEP`, `-v N`, `-i N`, `-p`, and their long names. A number is the field of width `-w`, then the separator, then the line; a line not numbered is `width + length of the separator` spaces, then the line. A line that is exactly `\:\:\:`, `\:\:` or `\:` starts a header, body or footer section, prints as an empty line and resets the number unless `-p`. Each file's last line without a newline gains one, so it never runs into the next file. `-w` takes 1 to 2,147,483,647 (GNU's `INT_MAX`); past it, `invalid line number field width: ‘N’: Value too large for defined data type`, status 1. Padding of any width is written through the line's output 4,096 bytes at a time, returning to the slice at each write, so a wide field ends on the output budget, never holds the field whole. A number past `i64::MAX` stops `nl` with `nl: line number overflow`, status 1, before the line it would number. A file that cannot be read prints `nl: FILE: reason`, the others are numbered, status 1. `-d` and `-l` are not served.
- `printenv [--] [NAME...]`: with no name, every exported variable that holds a scalar as `NAME=value`, by name; with names, each one's value, status 1 when one is not exported. An unknown option prints GNU's `invalid option` and `Try` line, `-0` is not served; status 2.
- `env` with no argument prints what `printenv` prints. With any argument, `env: an argument is not supported; env prints the exported variables`, status 125, GNU's status for env's own failure. Running a command under `env` waits for the draft for the rest.
- `which NAME...`: `/usr/bin/NAME` for each name in the line's program table, as `command -v` names a program; nothing for any other name, status 1 when one is not found. `-a` and `-s` are not served; status 2.

### 4. `ls -l` prints the kind the rows carry, in a column of width 9, then the name.

`ls -l` and every combination with `-a`, `-A`, `-d`, `-R`, `-r`, `-F`, `-p`, `-1` print one line per entry: `file` or `directory`, left-aligned in nine characters, a space, and the name as `ls` prints it. Example: `file      a.txt` and `directory docs`. There is no `total` line, since no block count is carried. It asks exactly what `ls` asks: one `Stat` of each operand and one `List` of each directory listed, and nothing per row. The size, time, owner and version columns, and GNU's mode column, are not printed: the `List` reply does not carry them, and carrying them is a wire change across the machine, the WebAssembly wire, the native binding and the vfs host, which the draft for the rest decides with the executable-bit draft.

## Tests

- `crates/vfs-shell/tests/standing_programs.rs`, over the reference host: `basename_strips_trailing_slashes_and_a_suffix`, `basename_takes_many_names_with_a_or_s`, `basename_refuses_a_missing_or_extra_operand`, `dirname_of_a_bare_name_and_of_the_root`, `an_unserved_or_unknown_option_is_answered_as_the_convention_says`, `seq_with_one_two_and_three_operands`, `seq_separates_and_pads`, `seq_refuses_a_zero_step_and_a_bad_number`, `seq_stops_where_its_reader_stops_and_at_the_output_budget`, `nl_numbers_lines_that_are_not_empty`, `nl_forms`, `nl_refuses_a_missing_file_and_numbers_the_rest`, `printenv_prints_exported_variables_only`, `which_names_the_programs_of_the_table`, `ls_long_prints_the_kind_the_rows_carry`, `ls_long_asks_what_plain_ls_asks_and_nothing_per_row` (counts the requests: `ls -la` asks the same two as `ls -a`, one `Stat` and one `List`), and `ls_still_refuses_an_option_it_does_not_know`.
- Added after the code review: `seq_reads_leading_blanks_as_gnu_does`, `double_dash_ends_options_and_a_cluster_is_read_whole`, `printenv_and_which_answer_an_option_with_status_two`, `long_options_take_a_unique_prefix_and_refuse_misuse`, `nl_sections_take_their_own_styles_and_p_keeps_counting`, `nl_ends_each_files_last_line`, `nl_stops_at_a_line_number_overflow` and `nl_pads_any_width_through_the_budgeted_output` in the same file; the law `a_program_writing_into_a_pipe_hands_control_back_within_its_slice` in `crates/vfs-shell/tests/laws.rs`, which counts steps and bytes a step writes.
- `crates/vfs-shell/src/programs/pure.rs`, unit tests `names_at_their_edges` and `numbers_at_their_edges`.
- Recorded corpus cases in the program tier, each recorded in the pinned image and passing: `programs/basename/{strips-directories-and-a-suffix, multiple-names-with-a-and-s, missing-and-extra-operand}`, `programs/dirname/{bare-name-root-and-nested, missing-operand}`, `programs/seq/{one-two-and-three-operands, separator-and-equal-width, zero-increment-is-an-error, stops-when-its-reader-stops}`, `programs/nl/{numbers-non-empty-lines, body-styles-width-separator-start, section-delimiters, files-and-a-missing-file}`, `programs/printenv/named-variables`, `programs/which/names-programs`; and after the code review `programs/nl/{a-file-without-a-final-newline-ends-its-line, header-and-footer-take-their-own-styles, p-keeps-numbering-across-sections, missing-argument-and-overflow, abbreviated-long-options, ambiguous-and-valued-flag-options, a-width-past-the-format-limit-prints, a-width-past-int-max-is-refused}`, `programs/basename/{double-dash-and-clustered-flags, long-option-misuse}`, `programs/dirname/zero-terminates-with-z`, `programs/seq/{clustered-flag-with-attached-value, unrecognized-long-option}` and `programs/printenv/double-dash-and-an-unknown-option`. `ls -l` and bare `env` have no recorded case, since the corpus forbids them: GNU's `ls -l` prints times and bash's environment holds its private variables.
- `cargo test --release -p vfs-shell -p vfs-shell-wasm` green, the existing corpus and `known_failures.txt` unchanged.

## Choices taken in the build

- `ls -l` prints the kind column alone, not GNU's column positions with `?` in the fields not carried (GNU's form for an entry it cannot stat, which an agent reads as an error), and not a wire change in this landing (it touches four layers and waits on the executable-bit draft's column decision).
- The kind column uses the words `file` and `directory`, the roadmap's `kind`, not GNU's `-` and `d` mode letter, since no mode is printed.
- An unserved GNU form answers `option 'X' is not supported`, status 1, not GNU's `invalid option` (which tells an agent a valid option is wrong) and not spec 167's status 2 (GNU's programs here exit 1 on a misuse).
- `seq` serves decimal integers only, not decimals, and names that limit for any other number GNU reads, not `invalid`: a decimal's output depends on GNU's precision rules, and the sample's lines use integers.
- `printenv` and `env` print the exported variables sorted by name, not bash's environment order, which is a hash order no record may depend on.
- `which` names `/usr/bin/NAME` for a program of the table and nothing for a builtin, not bash's builtins: Debian's `which` searches `PATH` only, and the line's `command -v` already names programs so.

## Scope

The crate's library (`programs/pure.rs`, `programs/files.rs`, `programs/mod.rs`) and one accessor on the machine's `Shell` (`exported`). No wire, binding or vfs host change.

## Not checked

Which of the table's forms an agent uses most.

## One line

`basename`, `dirname`, `seq`, `nl`, `printenv`, `env` and `which` run, and `ls -l` prints each entry's kind at the cost of a plain `ls`.
