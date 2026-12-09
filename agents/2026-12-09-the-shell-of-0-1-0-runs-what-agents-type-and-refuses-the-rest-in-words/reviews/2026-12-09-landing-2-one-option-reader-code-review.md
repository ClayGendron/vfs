# Code review: landing 2, the shell has one option reader

Reviewed on 2026-12-09: `git diff 0f5a92e2..HEAD` on `wt/reader` (eight commits, `e3534b61` to `f8cd5f44`), against `agents/2026-12-04-the-shell-has-one-option-reader/spec.md` and the scope spec of this directory. Oracle: `debian:pinned` (bash 5.3.15, coreutils 9.12). The shell under review was driven through `crates/vfs-shell/tests/support::run_case` by a throwaway example, with the same script run in the oracle and the two outputs diffed.

## Verdict

Does not land yet: three long options that the old readers refused now take a value the program never reads, and two of them change what a caller sees: `cp --update=none` and `mv --update=none` overwrite a file GNU keeps, and `ls --classify=never` prints the indicators GNU leaves out. Each fix is a few lines in the program that owns the option; the reader itself is sound.

## Time box

35 minutes, from 08:25 to 09:00 America/New_York. Reached: the contract lens, the adversarial probes (about 300 lines in five batches against the oracle), the comparison of every ported program's served options with the base, and the change's own tests listed under What ran. Not reached: the ambiguity lists of every table against GNU's (sampled for `grep`, `sort`, `uniq`, `cut`, `head`), a mutation of each recorded case, the ownership lens beyond the reader's placement, and the security lens beyond the note below.

## Findings

### F1 (High). `cp --update=none` and `mv --update=none` overwrite the destination; GNU keeps it. EXECUTED.

What a caller sees: `printf 'new\n' > s1; printf 'old\n' > s2; cp --update=none s1 s2; cat s2` prints `new` here and `old` under GNU. `cp --update=none-fail s1 s2; echo $?` prints `0` and overwrites here; GNU prints `cp: not replacing 's2'` and `1`. `mv --update=none s1 s2` overwrites `s2` and removes `s1` here; GNU leaves both. `cp --update=bogus f g` succeeds here; GNU answers `invalid argument ‘bogus’ for ‘--update’` with status 1. At the base `--update=none` fell through `split_args` to the letter loop and was refused (`invalid option -- 'e'`), so the port turned a refusal into a silent overwrite: the one outcome the contract forbids, on a form whose whole purpose is not to overwrite.

Where: `crates/vfs-shell/src/programs/files.rs`, `CP` and `MV` declare `optional("update", 'u')`, and `copy_or_move` matches `_ => {}` for `u` without reading its value.

Smallest fix: read the value of `u` in `copy_or_move`: empty, `all` and `older` as today; `none` sets `no_clobber`; `none-fail` sets `no_clobber` and answers GNU's `not replacing` line with status 1; any other value answers GNU's `invalid argument` lines with status 1. A recorded case under `cp-mv-rm-mkdir-touch` with `--update=none` and `--update=none-fail` pins it.

### F2 (Medium). `ls --classify=never` and `ls --classify=auto` print `/` after a directory; GNU prints none. EXECUTED.

What a caller sees: in a directory holding `a.py`, `b.txt` and `sub/`, `ls --classify=never d` prints `sub/` here and `sub` under GNU; `--classify=auto` does the same, since a captured stdout is not a terminal. At the base `--classify=never` was refused (the letter loop met `c`); the port maps every value to `-F`.

Where: `files.rs`, `LS` declares `optional("classify", 'F')`, and the `'F'` arm sets `classify` whatever the value.

Smallest fix: in `ls`, read `F`'s value: empty, `always`, `yes`, `force` turn indicators on; `never`, `no`, `none`, `auto`, `tty`, `if-tty` leave them off; anything else is GNU's `invalid argument` answer, status 2.

### F3 (Medium). `uniq --all-repeated=separate` and `=prepend` print `-D`'s output without GNU's blank lines, and `=bogus` is taken. EXECUTED.

What a caller sees: on `a a b c c`, GNU's `uniq --all-repeated=separate` prints `a a`, a blank line, `c c`; here the blank line is missing. `--all-repeated=prepend` loses the leading blank line too, and `--all-repeated=bogus` prints output with status 0 where GNU answers `invalid argument` with status 1. The base refused all three. The table's own doc comment says `its METHOD is not served and is not read`, which is the silent ignore the change's contract rules out.

Where: `crates/vfs-shell/src/programs/text.rs`, `UNIQ`, `optional("all-repeated", 'D')`.

Smallest fix: serve an empty value and `none` as today and refuse `separate`, `prepend` and any other value in words (`option '--all-repeated=separate' is not supported`), or serve the two methods, which is a blank line per group.

### F4 (Low). Other optional values and newly taken values are not checked. EXECUTED.

`ls --color=bogus`, `grep --color=bogus`, `tail --follow=bogus`, `sort --check=bogus` and `tee --output-error=bogus` each succeed with status 0; GNU answers `invalid argument ‘bogus’ for ‘--X’` with its list and status 1 or 2 (`grep` prints its whole help). `mkdir -m abc m9` creates `m9` with status 0; GNU answers `invalid mode ‘abc’`, status 1, and creates nothing (at the base `-m` took no value, so `abc` was made as a directory: the port is better, not right). `sort -S abc` sorts; GNU answers `invalid -S argument ‘abc’`, status 2. `sort --check=quiet` is newly taken and prints the `disorder:` line GNU leaves out (stderr only; the status matches; `sort -C` has the same fault and is already listed in `known_failures.txt` as `programs/sort/quiet-check-with-capital-c`). The smallest fix is a value check in each owning program, or one helper beside `getopt` that takes a program's list of accepted words for an optional long and answers GNU's `invalid argument` lines.

### F5 (Low, at the base too). `cp -i` and `mv -i` overwrite without asking. EXECUTED.

`printf 'new\n' > s1; printf 'old\n' > s2; cp -i s1 s2 < /dev/null; cat s2` prints `new` here; GNU prints `cp: overwrite 's2'? ` and keeps `old`. `mv -i` the same. `rm -i` asks, so the machinery exists. The base ignored `-i` too, so this is no regression; it is the one entry of the `accepted and ignored` lists that changes files a caller reads afterwards. `cp -u` and `mv -u` are ignored as at the base; whether that is observable depends on the host keeping times, which `touch`'s table says it does not (`a file here keeps one time`), so `-u` there is defensible.

## Notes, not defects

- Every common form named for this review matched the oracle on stdout and status: `ls -la`, `ls -A1`, `ls d -1`, `ls --all`, `ls --almost`, `grep -rn`, `grep -rnI`, `grep -c`, `grep -- -x`, `grep -e a -e b`, `grep -e -x`, `grep -A1 -B1`, `grep -A 1`, `grep -1`, `grep -2 c f`, `grep c -2 f`, `grep -n2`, `grep -C1`, `grep foo f -n`, `grep -m1`, `grep -q`, `grep --ignore`, `grep --l` (ambiguity), `sort -rnk2`, `sort -u -t: -k2,2n`, `sort n.txt -r`, `sort -o`, `sort -S 1M`, `sort -T /tmp`, `sort --rev`, `sort -t - -k2`, `sort -k 2n,2`, `head -n 5`, `head -5`, `head -n -2`, `head -c -3`, `head -2c`, `head -1q f g`, `head -n 1 f -2`, `head --li=2`, `head -n 1 -`, `tail -n +3`, `tail -n+3`, `tail -5`, `tail -n -0`, `tail +8`, `tail +5 f`, `tail -1c`, `tail -3 f g`, `tail -n 1 -2 f`, `tail -c +18`, `cut -d, -f1`, `cut -d , -f 1`, `cut -f2 -d,`, `cut -d - -f1`, `cut --complement`, `cut --output-delimiter=:`, `sed -n 2p`, `sed -E`, `sed -r`, `sed -i.bak`, `sed -i`, `sed -ni`, `sed --in-place=.orig`, `sed -s`, `sed -z`, `sed 's/a/A/' f -n`, `wc -l`, `wc -lw`, `wc f -c`, `wc --lines`, `mkdir -p`, `mkdir --parents`, `mkdir -m700`, `rm -rf`, `rm -fr`, `rm -r -f`, `rm --interactive=never`, `rm -i`, `rm -I`, `cp -r`, `cp -a`, `cp -n`, `cp -t d`, `mv -n`, `mv -t d`, `touch -a`, `touch -m`, `touch -c`, `touch -- -dashfile`, `uniq -c`, `uniq -ci`, `uniq -f1`, `uniq -s1`, `uniq -w1`, `uniq -D`, `uniq --count`, `tr -d`, `tr -s`, `tr -dc`, `tr -ds`, `tr -t`, `tr -- -a XY`, `tee -a`, `tee --append`, `tee -- -dash`, `tee -i`, `tee -p`, `cat -n`, `cat -A`, `cat -sn`, `cat f -n`, `cat -- -`, `seq -1 3`, `seq 3 -1 1`, `seq -1 -1 -3`, `seq -s, 3`, `seq -w`, `seq -- -1 1`, `seq 1 -s, 3`, `nl -ba`, `basename -s`, `basename -a`, `basename --suffix=.txt`, `type -a cd`, `type -ap`, `type -pa cd`, `type cd -a`, `type -t cd -a`, `chmod +x`, `chmod -x`, `chmod u+x,g-w`.
- No option served at the base was lost. The long names quoted in the base's `files.rs`, `text.rs`, `grep.rs`, `sed.rs`, `pure.rs` and `modes.rs` that are not served at HEAD are `changes`, `reference`, `preserve-root` and `no-preserve-root`, all four in `chmod`'s unserved list at the base as well. The short letters `mv` dropped (`-r -R -a -p -P -L -d`) are decision 7's.
- `tail -f`, `tail -F` and `--follow` print the file once and end with status 0, where GNU follows it until killed. The table says why (`a file here does not grow while it is read`); for a caller that cannot interrupt, ending is the better answer.
- `touch -d DATE`, `-t STAMP` and `-r FILE` are now refused (`invalid option -- 'd'`) and create nothing, where the base ignored them and created the file. This is decision 7 and is refused in words, but it is a form agents type; a later change could serve them as a plain touch, since a file here keeps one time.
- Decision 5 keeps GNU's `invalid option -- 'X'` for a short letter GNU has and the program does not serve (`ls -t`, `ls -S`, `ls -X`, `grep -P`, `grep -z`, `cut -z`). The words read as if GNU lacked the letter; `option '-t' is not supported`, as the `pure.rs` programs say, would tell an agent the truth. `grep --include`, `--exclude` and `--exclude-dir` are refused with `option '--include=*.py' is not supported`, status 2, as at the base in other words, and `programs/grep/include-glob-with-recursive` stays in `known_failures.txt`.
- Differences seen in passing that this change did not make: `grep -b` prints no byte offset; `ls -l` prints no `total` line; `cp -rv` and `mkdir -pv` print only the top-level line; `wc - < file` pads to width 7 where GNU does not for a regular file on stdin; `rm -d` on a non-empty directory says `Is a directory` where GNU says `Directory not empty`; `uniq -f abc` reads as 0 where GNU refuses it.
- The reader in `programs/mod.rs` is linear in its arguments, allocates per option and operand only, and holds no loop that can fail to end. `resolve` checks an exact name before prefixes, as glibc does. `ls --=x` lists all 44 possibilities in GNU's order and matches the oracle byte for byte, which shows the `ls` table holds GNU's full list in order.
- Security: the reader parses argument vectors into owned strings and dispatches nothing; F1 is the one finding with a data effect, and it overwrites only what the caller could overwrite by other means.

## What ran

- Five probe batches, about 300 lines, run in the oracle and through `support::run_case`, outputs diffed.
- `cargo test --release -p vfs-shell --test corpus --test chmod --test standing_programs`: 2, 17 and 26 passed, none failed; the corpus test holds every case to `known_failures.txt`, so the 23 new recorded cases pass and `head/long-option-lines` and `tail/long-option-lines` are off the list.
- Not run: the whole Python suite, `scripts/ci.sh`, `scripts/docs.sh`, `cargo test` for the other test files of the crate, and the recorded cases under mutants of their rules.

## Disposition

- F1: fixed. `copy_or_move` reads `--update`'s value through `argument`: empty, `all` and `older` copy as before, `none` keeps an existing destination, `none-fail` keeps it with `not replacing 'DEST'` and status 1, any other value prints GNU's `invalid argument` lines with status 1. Pinned by the recorded case `programs/cp-mv-rm-mkdir-touch/update-takes-a-when`, which failed against the code before the fix.
- F2: fixed. `ls` reads `--classify`'s value: `always`, `yes` and `force` mark entries; `never`, `no`, `none`, `auto`, `tty` and `if-tty` do not, since a captured listing is no terminal; any other value prints GNU's `invalid argument` lines with status 1, the status the pinned image gives. Pinned by `programs/ls/classify-and-color-take-a-when`, which failed before the fix.
- F3: fixed by serving both methods, in four lines: `prepend` puts a blank line before each group and `separate` between groups; `none` is `-D`; any other value prints GNU's `invalid argument` lines with status 1. Pinned by `programs/uniq/all-repeated-takes-a-method`, which failed before the fix.
- F4: fixed in part. `ls --color`, `tail --follow`, `sort --check` and `tee --output-error` check their value with the shared `argument` helper in `programs/mod.rs`; pinned by `programs/ls/classify-and-color-take-a-when`, `programs/tail/follow-takes-a-mode`, `programs/sort/check-takes-a-word` and `programs/tee/output-error-takes-a-mode`, each failing before the fix. `mkdir -m MODE` checks MODE with `chmod`'s parser and answers `invalid mode ‘MODE’`, status 1, creating nothing; pinned by `programs/cp-mv-rm-mkdir-touch/mkdir-mode-is-checked`, which failed before the fix; applying the mode stays unbuilt, as the spec says. `grep --color=bogus` is left: GNU's `grep` prints its help on standard output and exits 0, and the recorded case `programs/grep/color-takes-a-when` holds the status and the empty standard error, which the shell already matches. `sort --check=quiet` printing the `disorder:` line is not a one-line change and is left with `sort -C` in `known_failures.txt`. `sort -S abc` is left and recorded in the spec.
- F5: not changed. The spec's Not built line records that `cp -i` and `mv -i` overwrite without asking, since a line has no terminal to prompt on.
- Notes: `touch -d`, `-t` and `-r` stay refused; `tail -f` stays; decision 5's wording stays, and what a declared-unserved letter prints belongs to the manuals landing.

