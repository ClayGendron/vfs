# A change to a page runs the tests that read pages

A short spec, written on 2026-12-06 and not reviewed. It records how a page that fails a test reached `dev` with every check green, and it is not built.

## The outcome wanted

A pull request that changes only pages under `documentation/` runs every test that reads those pages, so a page that fails one cannot be merged green.

## What was seen

Pull request 110 changed files under `documentation/` and `agents/` and nothing else. One check ran on it, `check`, the job of the `Docs site` workflow, and it passed. The pull request added a code line of 69 characters to `documentation/reference/planned-api/sessions-and-turns.md`. `tests/scripts/test_docs_site.py::test_no_line_of_code_in_a_page_is_wider_than_64_characters` fails on that line. The failure showed first on pull request 111, a code change, on all four Python legs, and pull request 113 wraps the line.

## Why no check caught it

1. The width rule is a Python test, in `tests/scripts/test_docs_site.py`. The suite it belongs to is run by the `Tests` workflow, `.github/workflows/test.yml`, whose paths are `src/**`, `tests/**`, `crates/**`, `Cargo.toml`, `Cargo.lock`, `pyproject.toml` and `.github/workflows/**`. A change under `documentation/` alone does not start it.
2. The `Docs site` workflow does start on `documentation/**`. It runs `scripts/docs.sh check`, which exports the API, builds the site, type-checks the app and runs the app's tests. It runs no Python test, so the width rule is not in it.
3. The `Lint` workflow, `.github/workflows/lint.yml`, runs `tests/lint` when `context/**`, `tests/lint/**`, `AGENTS.md`, `scripts/unwrap_context.py` or itself changes. It does not start on `documentation/**` or on `agents/**`.

So a pull request that changes only `documentation/` runs the site's build and no Python test, and one that changes only `agents/` runs nothing: pull request 116, specs alone, shows one check only because it carries the page fix.

## What a fix would have to show

- A pull request that changes one file under `documentation/` and nothing else runs the width test and every other test of `tests/scripts/test_docs_site.py` that reads a page, and goes red on a code line of 65 characters.
- A pull request that changes one file under `agents/` and nothing else runs whatever under `tests/lint` reads `agents/`, if anything does; if nothing does, the spec that moves the document shapes from `context/` to `agents/` owns that, and this spec says so.
- The whole suite is not started by a page change: it takes about twenty minutes over four Python versions and six Postgres legs, and a page cannot change what it tests.
- A test pins the workflow's paths, as `tests/scripts/test_docs_site.py` already pins the `Docs site` workflow's, so the paths cannot drift from the tests they exist to run.

## Choices it leaves

1. Where the page tests run. Either `scripts/docs.sh check` runs the Python tests that read pages, so the one command a page change already owes also runs them locally; or the `Lint` workflow gains `documentation/**` and runs those tests beside `tests/lint`. The first keeps one gate for a page change, locally and in CI.
2. Whether the width rule stays a Python test or moves into the docs app's own tests, which the `Docs site` workflow already runs. Moving it puts the rule beside the renderer that needs it; keeping it leaves one language for the repository's document rules.

## One line

A page change runs the site's build and no Python test, so a rule about pages that lives in the Python suite is not checked on the pull requests most likely to break it.
