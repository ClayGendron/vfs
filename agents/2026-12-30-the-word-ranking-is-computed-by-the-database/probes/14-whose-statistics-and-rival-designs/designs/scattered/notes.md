# scattered: log of what was tried (c10m unless said; ms on a shared four-core machine)

Baseline split, 10,000 folders, three common words, k 10, count over what is readable: 384 ms and 121,773 pages. Reach 108 ms and 90,727 pages; count about 110 ms; ranking about 165 ms. 1,000 folders: 188 ms, of which reach 11, count about 55, ranking about 120.

Kept
- Reach by one equality seek a grant into `folders` (every folder at every depth, per segment): 108 to 38 ms, 90,700 to about 30,000 pages. 13 of the 38 ms is the client sending 20,000 strings.
- Three bit planes a word and range holding a level 0 to 7 of the stored bound. The readable pieces are cut out and laid end to end, so the or of the planes is the count and the planes are also the first ranking pass. Count over what is readable then costs 0 to 3 ms more than the ready corpus statistics.
- Weights added in binary over the planes, then only chunks that can reach the k-th score are scored exactly.
- Range by range path for a caller of everything or of most of the ranges they stand in, with an or-of-ands written for the k-th score. Whole, three common, k 10: 148 to about 110 ms.
- Words of 1,000 postings or fewer in all scored outright and first: whole, rare and two common, k 10: 31 to 4 ms.
- Switch between the two paths by the readable share of the ranges touched: half the index in one place 128 to 103 ms, all named as one range 309 to 204.
- `enable_hashagg = off` and 16 MB of work_mem on the function: about 100 pages of temporary files a search went to none, up to 100,000 grants.

Dropped
- A map of 64 files a row with width_bucket: about 5 us a grant, no faster than two seeks.
- One scan over the folder's rows with min and max: 53 ms against 64, not enough. Hash join over all folders: slower.
- A list chunk to words: too many pages and too large, by arithmetic only.
- Byte strings in place of bit planes for the cut: 4 against 7 ms a word, lost again in masks and conversions.
- Bits of sparse words made from text of 0 and 1: 58 ms; from hexadecimal text: 19.
- One function holding all planes for a caller of everything: 4.5 s with seven words. Replaced by the range by range path.
- An or-of-ands evaluated a step at a time in PL/pgSQL on 1M-bit strings: 36 ms, and one statement an op; now one expression a range.

On the side: counting over the base alone (base_only.py, c10m_day, fastest of six, exact then base): folder 3.6 and 3.6; 1,000 folders 25.8 and 23.6; 10,000 folders 102.0 and 98.2; half in one place 107.6 and 94.8; all named as one range 217.2 and 194.3.

Ten times the ranges (wide.py, rows copied to 6,250 ranges, 10,000 pieces): planes of three words 36.8 to 106.3 ms, rows found 1.9 to 18.7 ms.

Checks: contest.py check 60 of 60, both counts, both real corpora, seeds 1, 2, 4, 5, 6, 7, 8. Seeds 1, 2 and 4 ran before the path switch and the memory settings, 5 and 6 before the memory settings, 7 and 8 on the final functions. forced.py sends every caller down the range by range path, in small batches, and with no word scored outright first: all right, seeds 3, 9 and 11.
