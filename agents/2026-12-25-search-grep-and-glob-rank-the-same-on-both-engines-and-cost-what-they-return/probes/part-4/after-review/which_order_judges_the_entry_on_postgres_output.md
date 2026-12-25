# Output of `which_order_judges_the_entry_on_postgres.py`

Run on 2026-12-25 over `src/` as at `0b0dbfda` with `PYTHONPATH=.:agents/2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/probes/part-4:agents/2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/probes/part-4/after-review uv run python agents/2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/probes/part-4/after-review/which_order_judges_the_entry_on_postgres.py`.

```text
one chunk a file: 4000 files, 4000 chunks, half readable
  before ANALYZE, today: n_docs 2000, buffers 627, doc rows met 4000, joins above the docs 1, seeks of the entry by its id 0
  before ANALYZE, drafted: n_docs 2000, buffers 11772, doc rows met 4000, joins above the docs 2, seeks of the entry by its id 2000
  before ANALYZE, fenced: n_docs 2000, buffers 849, doc rows met 4000, joins above the docs 1, seeks of the entry by its id 0
  after ANALYZE, today: n_docs 2000, buffers 8465, doc rows met 4000, joins above the docs 1, seeks of the entry by its id 0
  after ANALYZE, drafted: n_docs 2000, buffers 19610, doc rows met 4000, joins above the docs 2, seeks of the entry by its id 2000
  after ANALYZE, fenced: n_docs 2000, buffers 9316, doc rows met 4000, joins above the docs 1, seeks of the entry by its id 0
many chunks a file: 600 files, 6000 chunks, half readable
  before ANALYZE, today: n_docs 3000, buffers 159, doc rows met 6000, joins above the docs 1, seeks of the entry by its id 0
  before ANALYZE, drafted: n_docs 3000, buffers 2171, doc rows met 6000, joins above the docs 2, seeks of the entry by its id 300
  before ANALYZE, fenced: n_docs 3000, buffers 202, doc rows met 6000, joins above the docs 1, seeks of the entry by its id 0
  after ANALYZE, today: n_docs 3000, buffers 137, doc rows met 6000, joins above the docs 1, seeks of the entry by its id 0
  after ANALYZE, drafted: n_docs 3000, buffers 1107, doc rows met 3000, joins above the docs 1, seeks of the entry by its id 0
  after ANALYZE, fenced: n_docs 3000, buffers 262, doc rows met 6000, joins above the docs 1, seeks of the entry by its id 0
forty grants: 2000 files, 2000 chunks, half readable
  before ANALYZE, today: n_docs 1000, buffers 692, doc rows met 2000, joins above the docs 1, seeks of the entry by its id 0
  before ANALYZE, drafted: n_docs 1000, buffers 8159, doc rows met 2000, joins above the docs 2, seeks of the entry by its id 1000
  before ANALYZE, fenced: n_docs 1000, buffers 814, doc rows met 2000, joins above the docs 1, seeks of the entry by its id 0
  after ANALYZE, today: n_docs 1000, buffers 2722, doc rows met 2000, joins above the docs 1, seeks of the entry by its id 0
  after ANALYZE, drafted: n_docs 1000, buffers 8356, doc rows met 2000, joins above the docs 2, seeks of the entry by its id 1000
  after ANALYZE, fenced: n_docs 1000, buffers 3146, doc rows met 2000, joins above the docs 1, seeks of the entry by its id 0
```
