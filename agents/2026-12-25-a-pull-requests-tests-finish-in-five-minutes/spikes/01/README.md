# Where a pull request's time goes: the scripts and their figures

Throwaway measurement for [study 01](../../studies/01-the-suite-is-an-hour-of-processor-work-run-by-two-workers-on-one-machine.md). Nothing here is part of the package. The raw recordings and logs are not kept; the tables under `results/` are.

`$S` is this directory. The plugins load with `PYTHONPATH=$S`. The programs were downloaded first with `wasiverse download --all`, and `VFS_TEST_PROGRAMS_REQUIRED=1` was set.

| Figure | Command | Result |
|---|---|---|
| Job and step times, queue waits | `python run_history.py 2026-12-10 data`, then `python job_steps.py data` | `results/job-steps.txt` |
| Push to last job, overtaken runs, jobs at once | `python pushes.py data` | `results/pushes.txt` |
| What only one leg saw | `python legs.py data` | `results/legs.txt` |
| Build, start-up and progress inside a job | `python progress.py <log>...` | `results/progress.txt` |
| Where the suite's time goes | `PHASE_RECORDER_DIR=full uv run --no-sync pytest -p phase_recorder -q`, then `python durations.py full results` | `results/durations.txt`, `files.tsv`, `top-tests.tsv`, `fixtures.tsv` |
| The packing into N jobs | `python pack.py full` | `results/pack.txt` |
| Minutes a shard, by plan | `python scenarios.py full` | `results/scenarios.txt` |
| A shard run for real | `pytest -n 2 -q $(python pack.py full 1 12 0)`, and shards 5 and 11 | in the study |
| Coverage, DDL replay and their base | `EVERY_NTH=10 pytest -p every_nth -p phase_recorder -q`, with `--cov`, `COVERAGE_CORE=ctrace --cov` or `-p replayed_ddl` | `results/slices.txt` |
| Why a test is slow | `pytest -p profile_tests -n 0 <test>`, or `PROFILE_EVERY=61` for a sample of the suite | in the study |
| Three ways to seed a world | `uv run python copied_world.py` | in the study |
| The extension's builds | `uv sync --all-extras --group dev --reinstall-package vfs-py` after touching one file, with `CARGO_PROFILE_RELEASE_LTO=off` and `CARGO_PROFILE_RELEASE_CODEGEN_UNITS` set to 16 or 1 | `results/extension-builds.txt` |

In `extension-builds.txt` the line with `rc=101` is a test that overflowed its stack, not a failed build. In `slices.txt` `base` and `base2` are the same setting run first and last, and their difference is the noise.

`extension-builds.txt` also gives cargo's target folder as `t-ci`, a scratch directory.

The history from 2026-12-10 to 2026-12-24 holds 847 runs. A later reading holds more.
