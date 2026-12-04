# The first tutorial shows what a notebook prints

A draft, written on 2026-12-04 by the documentation work of [the docs say how a listing pages](../2026-11-21-the-docs-say-how-a-listing-pages/spec.md), against `dev` at `bd9bc4d1`. It is not reviewed, and nothing is built. It serves no roadmap story.

## The outcome wanted

A reader who runs [Build Your First File System](../../documentation/tutorials/build-your-first-file-system.md) in a Jupyter notebook sees, under each cell, what the page says that cell prints.

## Builds on

`Result` in `src/vfs/results/envelope.py`, built on `dev`.

## What the code does today

- The tutorial says each block after a cell "shows what that cell prints". Steps 2, 3 and 4 end their cells in a bare expression, `fs.write(...)`, `fs.ls("/")` and `fs.read(...)`, and show the text form, such as `/hello_world.py`.
- A notebook shows a cell's last value through `_repr_pretty_`, `_repr_html_` or `__repr__`. `Result` defines `__str__` (`src/vfs/results/envelope.py:851-853`) and none of the others, so it shows the pydantic `__repr__`. EXECUTED on `bd9bc4d1`: `repr(fs.ls("/"))` begins `Result(ops=('ls',), observations=[Observation(path='/hello_world.py', kind='file', content=None, ...`, and `Result` has no `_repr_pretty_`, `_repr_html_` or `_repr_markdown_`.
- Step 5, added on 2026-12-04, calls `print(...)`, so its blocks are what a notebook shows.
- No test runs a fence under `documentation/`: the root `conftest.py` runs the fences of `README.md` and `docs/` alone.

## The problem

The first page a new reader runs shows output that the reader does not get. A first tutorial that disagrees with the screen costs trust at the first step.

## Decisions

1. **The page is made true, and the code is not changed by this spec.** Each of Steps 2, 3 and 4 wraps its call in `print(...)`, as Step 5 does. A display hook on `Result`, such as `_repr_pretty_` that returns the text form, would change what every notebook shows and is a separate decision for the result's owners; it is named under Scope as out.
2. **The tutorial's fences are run by a test.** The fences under `documentation/tutorials/` join the pages `conftest.py` runs, so a page that stops matching the code goes red. The output blocks are compared by hand at the change, because Sybil runs a fence and does not compare its printed text.

## Tests

`uv run pytest docs README.md documentation/tutorials/build-your-first-file-system.md -p no:cov -n 0` passes, with the page's patterns added to `DOC_PATTERNS` in `conftest.py`.

## Scope

In: `documentation/tutorials/build-your-first-file-system.md` and `conftest.py`. Out: a notebook display hook on `Result`, which belongs to the result's owners; the other tutorials, which were not read for this.

## Not checked

The other pages under `documentation/` were not checked for the same fault. Whether every fence of the tutorials runs under the page fixture of `conftest.py`, which builds its own `fs`, was not run.

## One line

The first tutorial prints what it shows, and a test runs its fences.
