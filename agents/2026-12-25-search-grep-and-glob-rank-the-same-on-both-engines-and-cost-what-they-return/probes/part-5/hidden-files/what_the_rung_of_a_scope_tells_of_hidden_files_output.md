# What the rung of a scope tells of hidden files

Output of [what_the_rung_of_a_scope_tells_of_hidden_files.py](what_the_rung_of_a_scope_tells_of_hidden_files.py) at `0b0dbfda`, run on 2026-12-25, over two temporary SQLite stores. `reads` lists the window of each read.

## The rung chooses the tier and the window, a limit of 50

- 14 hidden: {'narrow': True, 'reads': [500], 'tier': 'native_exact', 'cut': False}, vector hits 20, rows 20
- 40 hidden: {'narrow': False, 'reads': [5], 'tier': 'native_ann', 'cut': True}, vector hits 5, rows 20
- hits, tier and cut equal: False; rows and order equal: False

## The rung chooses only how the rows are found, a limit of 50

- 14 hidden: {'narrow': True, 'reads': [5], 'tier': 'native_ann', 'cut': True}, vector hits 5, rows 20
- 40 hidden: {'narrow': False, 'reads': [5], 'tier': 'native_ann', 'cut': True}, vector hits 5, rows 20
- hits, tier and cut equal: True; rows and order equal: True

## The same, where the first window is already the widest

- 14 hidden: {'narrow': True, 'reads': [5], 'tier': 'native_ann', 'cut': True}, vector hits 0, rows 5
- 40 hidden: {'narrow': False, 'reads': [5], 'tier': 'native_ann', 'cut': True}, vector hits 0, rows 5
- hits, tier and cut equal: True; rows and order equal: True

## The product's own exact leg, the same search

- 14 hidden: the product, no notes, vector hits 0, rows 5
- 40 hidden: the product, no notes, vector hits 10, rows 5
- hits, tier and cut equal: False; rows and order equal: False

## An exact read with both probes on either rung, the same search

- 14 hidden: {'narrow': True, 'reads': [5, 20], 'tier': 'native_exact', 'cut': False}, vector hits 10, rows 5
- 40 hidden: {'narrow': False, 'reads': [5, 20], 'tier': 'native_exact', 'cut': False}, vector hits 10, rows 5
- hits, tier and cut equal: True; rows and order equal: True
