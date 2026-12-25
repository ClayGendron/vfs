Captured 2026-12-25 on `0b0dbfda` by `uv run python -W error::ResourceWarning probes/part-3/what_the_library_leaves_open.py, and again with the folder of the unzipped 0.10.0 wheel`.

## model2vec 0.9.0, as installed

- version loaded: model2vec/persistence/persistence.py
- unraisable while loading from a folder, before any collection: ["ResourceWarning: unclosed file <_io.TextIOWrapper name='/"]
- vector digest, two words: 445f7358b2cd25f3
- vector digest, 2,000 words: 1f3dcd9357b40b61
- a cached name, options {}: raised: the probe reaches no Hub; Hub asked 1 times
- a cached name, options {'force_download': False}: loaded; Hub asked 0 times

## model2vec 0.10.0

- version loaded: w/model2vec-0.10.0-py3-none-any/model2vec/persistence/persistence.py
- unraisable while loading from a folder, before any collection: []
- vector digest, two words: 445f7358b2cd25f3
- vector digest, 2,000 words: 1f3dcd9357b40b61
- a cached name, options {}: raised: the probe reaches no Hub; Hub asked 1 times
- a cached name, options {'force_download': False}: loaded; Hub asked 0 times

