# Where a chunk without a distance sorts

Output of [where_a_missing_distance_sorts.py](where_a_missing_distance_sorts.py) at `0b0dbfda`, run on 2026-12-25. Each window is shown as the rows that came back in order: `d` has a distance and `-` has none.

## SQLite

- ten stored zeros, first window 20: [(20, 'dddddddddddddddddddd')], 20 hits
- ten stored zeros, first window 32: [(32, 'dddddddddddddddddddddddddddddd--')], 30 hits
- ten stored zeros, first window 100: [(100, 'dddddddddddddddddddddddddddddd----------')], 30 hits
- a query of zeros, first window 5: [(5, '-----'), (20, '--------------------')], 0 hits

## Postgres 16

- ten stored zeros, first window 20: [(20, 'dddddddddddddddddddd')], 20 hits
- ten stored zeros, first window 32: [(32, 'dddddddddddddddddddddddddddddd--')], 30 hits
- ten stored zeros, first window 100: [(100, 'dddddddddddddddddddddddddddddd----------')], 30 hits
- a query of zeros, first window 5: [(5, '-----'), (20, '--------------------')], 0 hits
