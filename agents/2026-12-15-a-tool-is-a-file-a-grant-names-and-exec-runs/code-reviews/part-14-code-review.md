# Code review of part 14, round 2: a line's `skills` lists every skill its caller may read, found by the `SKILL.md` its directory holds

The review was made from the diff and the spec alone; the build and fix reports were not read. Spec: `agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-14-a-lines-skills-lists-every-skill-its-caller-may-read-found-by-the-skill-md-its-directory-holds.md`. Range `018683f8..0694d9f0`, HEAD `0694d9f0`, tree clean. Round 1 reviewed `018683f8..0203aded`; one commit answers it: `0694d9f0` "Answer each path a skills check is given, even one its directory also names" (4 files, +116 / -42: `src/vfs/shell/programs.py`, `src/vfs/skills.py`, `tests/shell/test_skills_program.py`, `tests/test_skills.py`). The storage's half (`094e02e6`) is still committed first and alone. EXECUTED means run here; READ means read; INFERRED means reasoning.

Re-run (EXECUTED): `tests/shell/test_skills_program.py tests/test_skills.py tests/shell/test_programs.py tests/shell/test_refusal_words.py tests/documentation/test_skill_format_page.py`: 630 passed; `tests/lint`: 57 passed; `ruff check`: All checks passed; `ruff format --check`: 582 files already formatted; `ty check`: All checks passed. Coverage `--cov=vfs` over the two skills test files: `src/vfs/skills.py` 100%; every line of the skills section of `programs.py` covered (the missing lines are other programs and pre-existing refusal branches of `_roots`, covered by `test_programs.py`). The Postgres leg was not re-run: the fix commit touches no storage, SQL or schema, and round 1 ran it at `0203aded`. `scripts/ci.sh` and `scripts/docs.sh check` not run (run after the merge).

## Round 1's finding and nits

1. Medium, `skills --check DIR DIR/SKILL.md` reported the manifest missing: fixed. `_Check.run` now maps each manifest to a list of given paths, judges each manifest once, and gives the same lines to every path that stands for it; `_check_skills` walks `roots.given` (every admitted path in the order given). EXECUTED (a probe script): `--check /s/pdf /s/pdf/SKILL.md` prints `ok` twice, status 0, empty stderr; `--check /s/pdf/SKILL.md /team /s/pdf` prints in the order given; a faulted manifest named both ways prints its fault twice, status 1; a path given four times prints four lines; `--files-from=-` with both spellings, and `DIR/` with `DIR//SKILL.md`, behave the same. New test `test_a_check_answers_a_directory_and_its_manifest_each_in_the_order_given` pins it; with `programs.py` put back to `0203aded` in a scratch copy, it fails (EXECUTED).
2. Nit 1, a root named twice listed once: fixed; `_Roots.given` keeps every admitted path, `skills /team /team/` lists twice (assert added in `test_skills_looks_beneath_the_roots_it_is_given`, which fails on the old code, EXECUTED). `glob`, `find` and the rest still use the de-duplicated map (READ).
3. Nit 2, the fence rule restated: fixed; `frontmatter_unclosed` in `vfs.skills` reuses `_frontmatter`, and `_unclosed_head` only adds the size test. Behaviour equivalent for every head the listing reads (READ; `test_frontmatter_unclosed_reads_the_fences_alone`).
4. Nit 3, path arithmetic: fixed; `Path(path).parent_dir` and `Path(path) / SKILL_MANIFEST`. EXECUTED: `/SKILL.md` gives `/` with name `""` (still skipped), `/team/SKILL.md` gives `team`.
5. Nit 4, loader on the event loop: fixed; a thread spy on `manifest_head`. A mutant that also calls `_listed` on the loop fails the test (EXECUTED).
6. Nit 5, `near line N` past the frontmatter: fixed; the line is counted in line feeds up to `mark.index`. EXECUTED: under both `CSafeLoader` and `SafeLoader`, `mark.index` is a character index (multi-byte and astral text give the same answer as the line count), and the message is now the same under both loaders, where before the C loader's `mark.line` was one higher than the pure loader's on the same input.
7. Nit 6, bidirectional overrides in a description: not changed; not required by the part. Stays a nit.

## Lenses (whole change, fresh)

- Contract: every decision and named test as round 1 lists them; decision 7's "a root named twice is listed again" is now built. Decision 17 "for each path, in the order given" now holds for directories, manifests and repeats. One gap, below as nit A.
- Scale: unchanged by the fix; the check still makes two `stat` and one `read` a hundred, each manifest read once however many given paths stand for it. `given` grows with the operands, as the map did.
- Tests: the new test covers both orders, a third path between, a faulted pair, and a trailing slash; mutants of the fix fail it.
- Ownership: the fence grammar now has one home; `_Roots.given` is a defaulted field only `skills` reads.
- Adversarial: callers unchanged by the fix; a hidden skill named both as directory and manifest answers as an absent one, with no byte of it (EXECUTED).
- Security: no change from round 1. Clean.

## Problems

None.

## Nits (do not hold the change)

A. `src/vfs/shell/programs.py:576-590` (`_Check._stat`) via the shared `report_facts`: a missing path is reported under the storage's nearest missing ancestor, and two paths under one missing ancestor share one line. EXECUTED: `skills --check /nope/a /nope/b` prints only `skills: /nope: No such file or directory` (status 2); `cat`, `stat` and `ls` with the same operands name each path given. Status is right and nothing leaks; decision 20's `skills: PATH: reason` reads as the path given. Using the fact's `vfs.target` to pick the given spelling would answer each. The listing (`skills /nope/a /nope/b`) and other host programs that use `report_facts` share the behaviour, so it is house-wide rather than this part's.
B. `src/vfs/shell/programs.py:769,777`: `_roots` binds `given` first to the `--files-from` option values (`list[str]`) and later to the admitted pairs (`list[tuple[str, str]]`); a second name would read better.
C. Round 1 nit 6 stands (bidi overrides in a printed description).

## Disposition

Merged on 2026-12-17 with nits A, B and C standing.

Verdict: Lands. Round 1's Medium is fixed and pinned by a test that fails without the fix, its nits 1 to 5 are fixed, and a fresh pass over the whole change finds no problem; two small nits remain.
