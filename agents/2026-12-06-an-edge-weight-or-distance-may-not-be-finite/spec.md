# An edge weight or distance may not be finite, and what vfs answers, stores and sends for one is not the same value

A draft, written on 2026-12-06 from [the stored-answer spec](../2026-11-25-a-keyed-call-stores-its-answer-with-its-change-and-a-resend-gets-it-back/spec.md), whose second review found the case and whose decision 8 now keeps such a value without judging it. It is not reviewed, and nothing is built. Checked against the branch `a-keyed-call-stores-its-answer-with-its-change-and-a-resend-gets-it-back` at `5af40103`, whose `src/vfs/models/edge.py` and edge storage equal `dev`'s.

## The outcome wanted

A decision on whether `Edge.weight` and `Edge.distance` take `inf`, `-inf` and `nan`, made for keyed and keyless calls alike, so that what a caller sends, what vfs stores, what it answers in process and what it sends over JSON are one value.

## The problem

- `Edge` declares `weight: float | None` and `distance: float | None` with no check that a value is finite (`src/vfs/models/edge.py:40-41`), and its validator checks only the endpoints and the edge type (`:43-56`) (READ).
- EXECUTED, [probes/non_finite_edges.py](probes/non_finite_edges.py), output in [probes/non_finite_edges.txt](probes/non_finite_edges.txt), keyless, on `SQLiteStorage`:

  ```
  inf    mkedge success=True answered=[(inf, -inf)] after_json=[(None, None)]
  nan    mkedge success=True answered=[(nan, None)] after_json=[(None, None)]
  finite mkedge success=True answered=[(0.5, 2.0)] after_json=[(0.5, 2.0)]
  inf    stored=[(inf, -inf)]
  nan    stored=[(None, None)]
  finite stored=[(0.5, 2.0)]
  inf    rmedge success=True echoed=[(inf, -inf)] records=[]
  nan    rmedge success=True echoed=[(nan, None)] records=[]
  finite rmedge success=True echoed=[(0.5, 2.0)] records=[]
  Edge(weight=inf).weight = inf
  a finiteness check in vfs/models/edge.py: False
  ```

- Three different values for one weight follow. An `inf` is stored as `inf` on SQLite, answered as `inf`, and sent over JSON as `null`. A `nan` is stored as `NULL` on SQLite, since SQLite keeps no NaN, while the answer reports `nan`, so the answer names a weight the store does not hold. Every JSON face, MCP among them, turns both into `null`, which reads as "no weight".
- `rmedge` with `nan` succeeded against a row whose stored weight is `NULL`, so edge identity does not include the weight; this was not read further.
- The stored-answer spec keeps these values as they are answered, by place, so a keyed and a keyless call agree (its decision 8). That spec takes no position on whether they should be accepted.

## Choices this leaves

- **Refuse at `Edge`.** A validator refuses a weight or distance that is not finite, with `invalid`, for keyed and keyless calls alike. Every value the store holds, answers and sends is then one value. This changes keyless behaviour: a caller that sends `inf` as "unreachable" today is refused.
- **Accept and store faithfully.** Keep the values, store `nan` on SQLite in a form it keeps, and give the JSON faces a spelling for non-finite numbers. This needs a change on every face and a column encoding on SQLite.
- **Accept and normalize.** Turn `nan` into `None` at `Edge`, so the answer matches the store, and keep `inf`. JSON still sends `inf` as `null`.

## Not checked

Postgres was not run: its `double precision` keeps `inf`, `-inf` and `NaN`, read from its documentation and not tried here. The edge identity `rmedge` matches on was not read. The reads that answer an edge's weight, `ls` and traversal among them, were not probed.

## One line

An edge takes a weight or distance that is not finite today, and vfs stores, answers and sends three different values for it, so whether `Edge` should refuse one is a decision of its own, separate from keeping answers.
