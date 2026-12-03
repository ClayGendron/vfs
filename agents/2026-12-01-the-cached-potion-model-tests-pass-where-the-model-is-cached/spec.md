# The tests that load the cached potion model pass where the model is cached

A draft, written on 2026-12-01 from a run of `scripts/ci.sh` on a machine that holds `minishlab/potion-base-8M` in its Hugging Face cache. The facts were run on `dev` at `adc314bd` and again on the branch that merged the vid and kernel-store landings. It is not reviewed, and nothing is built. It serves no roadmap story.

## The outcome wanted

`scripts/ci.sh` is green on a machine that has the potion model cached, as it is on one that has not. The four tests that load the model pass there, and no test is skipped or silenced to get that.

## The problem

Each was run.

- **Four tests fail wherever the model is cached.** `tests/ranking/test_embedders.py::test_potion_base_8m_is_pinned_when_cached`, `tests/embedding/test_adapters.py::TestModel2Vec::test_the_real_potion_model_reproduces_the_harness_pin_when_cached`, and `tests/ranking/test_harness.py::TestHybridArms::test_vector_only_and_fused_are_recorded` under both `hash` and `potion`. Run alone, the three files give 4 failed and 38 passed, on `dev` at `adc314bd` and on the merged branch alike.
- **The cause is a file the library opens and does not close.** `model2vec` 0.9.0 reads the model's configuration with `json.load(open(selected_layout.config))` (`model2vec/persistence/persistence.py:130`). The handle is collected unclosed, and `pyproject.toml` turns `ResourceWarning` and `PytestUnraisableExceptionWarning` into errors (`pyproject.toml:159-163`).
- **Continuous integration does not see it.** The tests skip when the model is absent (`tests/ranking/embedders.py:34-43`), and no runner has the cache. The pull request that merged the landings passed all twelve checks.
- **The local gate is then red for a reason no change caused.** `scripts/ci.sh` stops at its test step, so the docs examples, the wheel budget and the shell crate do not run after it. AGENTS.md says of the gate that green here means green there, and on such a machine that no longer holds.

## Decisions to make

1. **Where the handle is closed or the warning is answered.** The helper `potion_embed` and the provider `Model2VecEmbeddingProvider` (`src/vfs/embedding/model2vec.py:53`) both call `StaticModel.from_pretrained`. The handle is the library's, so neither can close it. The choices are: collect inside the load and catch that one warning there, by message and by the file it names; a `filterwarnings` entry in `pyproject.toml` scoped to the library; or a floor on the `model2vec` version, if a release closes the file. A filter by module may not catch a warning raised at collection, which pytest reports from its own unraisable hook, and that was not tried.
2. **Whether a host sees the same warning.** A process that runs with warnings as errors and loads the provider leaks the same handle. Whether the provider answers it for the host, or the docstring names it, is a choice.
3. **Why the `hash` arm of the harness test fails.** It loads no model of its own. The reading is that the handle left by another test in the same process is collected while it runs. That is not shown, and the fix must hold whichever test the collection lands in.

## Tests

The four tests are their own pin: on a machine with the model cached they pass, counted 42 passed across the three files. A test that needs no cache holds the fix where the runners can see it: a stand-in loader that leaves a handle unclosed, loaded the way the helper loads the model, raises nothing.

## Scope

In: `tests/ranking/embedders.py`, and `src/vfs/embedding/model2vec.py` or `pyproject.toml` as decision 1 falls. Out: the pins themselves and the harness.

## Not checked

- Whether a `model2vec` release after 0.9.0 closes the file.
- Why the failure appeared when it did. The lock has held 0.9.0 since 2026-08-27, so either the cache is new on this machine or the tests passed by the order of collection.
- Any interpreter but 3.13.

## One line

A file the embedding library leaves open fails four tests on any machine that has the model cached, and the local gate with them, while the runners skip all four.
