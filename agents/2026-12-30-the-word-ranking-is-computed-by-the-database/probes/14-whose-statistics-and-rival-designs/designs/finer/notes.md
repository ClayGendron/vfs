# finer: a short log

Times are server 18, c10m, three common words unless said, back to back with `ranges`, on a shared machine.

## Where the baseline's time goes
- For several common words it visits every range, because all range bounds are nearly equal. Each visit adds dense vectors of 16,000 floats.

## Finer block bounds (failed, on paper and in numpy)
- Bounds over blocks of chunk numbers do not prune when words are spread evenly. For k 1000 blocks of 16 still leave 17% of blocks, in every range; blocks of 64 leave 92%.
- One bound a chunk leaves 1,172 chunks of 10,000,000. So the filter has to be one level a chunk, and cheap.

## Levels as bit strings (kept)
- Each posting's bound is cut to one of seven levels, kept as three strings of 16,000 bits a word and range. ANDs and ORs of them find the chunks that can still rank. 16,000 bits take about 1 us an operation; one dense vector add takes several.
- More than ten needs a word, or a finer test, cost more operations than the chunks they save.

## Taking the set bits out
- Text ways (`varbit::text`, `string_to_array`) cost 14 to 35 us a range. `binary_quantize` of a dense vector 17 us.
- Trimming zero bytes off a bytea in a recursive query: 1.9 us for one bit, 8.5 us for twenty. Kept.

## Lengths and counts beside the bits
- Lengths in `lens`, 2 bytes a chunk, 1,000 a row; counts of each word one byte a posting, found by its rank among the set bits. A range with many candidates reads its lengths once.
- Wide rows stay in one page with a toast target of 8,160. Thin words are kept in a table of their own, compressed in line; in the wide table they were not compressed at all.

## A first k-th score before any range is visited (kept)
- Word level shares are combined as if words were independent; the count passing a value gives the guess. The answer is only returned once the k-th found score is proven to be no lower than the guess; otherwise the guess is lowered through the same model.
- Lowering it by a fixed 0.8 was very dear. For one word a guess on level edges was too high and ran twice; now interpolated, and taken from the kept best postings of `heads` where they reach far enough.
- After a day's changes the guess was first made from bounds, not scores, and was too high once; now it follows the average length.

## One common word
- `heads` keeps up to eight best postings a range. The whole tree at k 1000 fell from 150 ms to 5 ms.

## Scattered callers
- Intervals are cut out of the strings with `substring`, and `bit_count` counts them, in place of dense vectors.
- About 46 ms of 10,000 grants is 10,000 index seeks, which the baseline pays too. Merging and cutting is 12 ms. No cheaper way found in plain SQL.

## Statistics of scattered callers
- One dynamic statement reads the rows of every word of a range at once and cuts the intervals out of them. Before, each word and range was a lateral of its own. Least time on c10m, 1,000 folders and seven words: 40 ms to 16 ms.
- The words of the dead are found from running sums beside their bits, in place of dense vectors: 35 ms to 31 ms of 220 on c10m_day. Under 10%, kept because it is whole numbers only.

## Many words, and small stores (found late)
- On real files (92,000 chunks, ten ranges) twelve words at k 1000 took 322 ms against 78 for the baseline, and sixty words 1,275 against 382. The bit test lets a quarter of all chunks through there, for real words come together far more often than the model says.
- Now a cost estimate picks for each search between the bit test and the baseline's own way, stored numbers added as vectors, done in one statement. It is always vectors above twelve words. Twelve words at k 1000: 50 ms; sixty: 177. At k 10 many words stay up to 50% slower than the baseline there (12 words 32 against 21 ms).
- This needs `heavy.held`. Without it `heavy` could be dropped and the index would shrink.

## Two operators, one precedence
- `&` and `|` bind equally in Postgres. The first generated test was wrong until every AND had parentheses.

## Bounding the fallback
- After four failed guesses the search runs without one. It first took a step per 200,000 postings, so a number of statements that grew with the corpus. Now the first step gives a need and the rest is one step.

## Last figures
- Final code: `contest.py check` 60 of 60, both counts, both real corpora, seeds 2, 9 and 42. Earlier versions passed 1, 3, 5, 7 and 11. `fuzz.py` (nested, touching, repeated and unsorted path ranges, up to 30 words, guesses forced to zero and too high, both ways of filtering forced) found no wrong answer.
- `cost_c10m.jsonl` and `cost_c10m_day.jsonl` hold the timings beside `ranges`; `tab.py` prints them; `scale.py` compares 1M with 10M.
- Never run: Postgres 15, 16, 17 and 19, and `c100m`.
- Building real text is slow: 58 s for 92,000 chunks, because `build.sql` takes the rows apart as text. A shipped version would write the strings where the postings are encoded.
