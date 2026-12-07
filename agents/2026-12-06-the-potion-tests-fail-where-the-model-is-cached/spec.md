# The potion tests fail where the model is cached

A short spec, written on 2026-12-06 and not reviewed. Nothing is built. Checked against `dev` at `e975f5cf`. It records a red tree found while another change ran the whole suite, and is no part of that change.

## The outcome wanted

`uv run pytest` is green on a machine that holds the `potion-base-8M` model in its Hugging Face cache, as it is on one that does not.

## What happens today

EXECUTED on 2026-12-06, on a machine with the model cached, on a branch that touches no embedding code and again on the branch it was cut from: four tests fail, alone and in the whole suite.

- `tests/ranking/test_embedders.py::test_potion_base_8m_is_pinned_when_cached`
- `tests/embedding/test_adapters.py::TestModel2Vec::test_the_real_potion_model_reproduces_the_harness_pin_when_cached`
- `tests/ranking/test_harness.py::TestHybridArms::test_vector_only_and_fused_are_recorded[hash]`
- `tests/ranking/test_harness.py::TestHybridArms::test_vector_only_and_fused_are_recorded[potion]`

Each fails with `ResourceWarning: unclosed file` on the model's `config.json`, raised as `PytestUnraisableExceptionWarning`. READ: `model2vec` 0.9.0, the version `uv.lock` pins, loads the config with `json.load(open(selected_layout.config))` (`model2vec/persistence/persistence.py:130` in the installed package) and never closes the file. `pyproject.toml` turns `ResourceWarning` and `PytestUnraisableExceptionWarning` into errors for every test.

The tests skip themselves when the model is absent ("when cached"), and the pull request checks hold no cached model, so the checks are green and the defect shows only on a machine that has run the model once.

## The problem

The tree is red on the machines where the real model is exercised, which are the only machines where these four tests assert anything. A whole-suite run there reports four failures for every change, so a failure a change did make is read past.

## Choices

1. **Load through a wrapper that closes what the library leaves open.** The adapter in `src/vfs` or the harness in `tests/` opens the model inside a scope that collects the stray file. It keeps the warning filter strict for every other test.
2. **Filter this one warning for these four tests**, by its message and the module that raises it, with a comment naming the library line. It is the smallest change and hides the same leak in a real process.
3. **Pin `model2vec` to a version that closes the file**, if one does. Which version introduced the line was not checked, and neither was whether a later one fixes it.

Whether the leak also reaches a process that uses the local embedder outside the tests was not checked; if it does, choice 1 in `src/vfs` is the one that fixes it for a caller.

## Not checked

- Which `model2vec` versions hold the line.
- Whether the `[hash]` case of `test_vector_only_and_fused_are_recorded` fails for the same file or through a fixture it shares with the `[potion]` case.

## One line

Four tests of the real embedding model fail on any machine that has the model cached, because the library leaves a file open and the suite treats that as an error.
