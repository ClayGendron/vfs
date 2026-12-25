# Output of `what_a_relabel_step_costs_its_neighbours_and_itself.py`

Run on 2026-12-25 against `0b0dbfda`, on Postgres 16.16. The step and the locks are prototypes that wrap the product's functions. In the last column, 2 is the level the posture change sets, `read`, and 5 is the level the rows had before it. "Steps begun" is counted by the prototype alone.

## Calls on files the batch does not name

### Today

| Call beside the held delete | While held | In the end |
|---|---|---|
| the posture change at /bulk | returned | ok |
| an edit of /bulk/0/1.txt | returned | ok |
| an append to /bulk/0/2.txt | returned | ok |
| a chmod of /bulk/0/3.txt | returned | ok |
| an overwrite of /bulk/0/4.txt | returned | ok |
| an accept_body of /bulk/0/5.txt | returned | ok |
| a grant at /other | returned | ok |

- the held delete: ok, attempts 1

### The step takes its rows first; an edit, an append, a chmod and an accept keep FOR UPDATE

| Call beside the held delete | While held | In the end |
|---|---|---|
| the posture change at /bulk | waits | ok |
| an edit of /bulk/0/1.txt | waits | ok |
| an append to /bulk/0/2.txt | waits | ok |
| a chmod of /bulk/0/3.txt | waits | ok |
| an overwrite of /bulk/0/4.txt | returned | ok |
| an accept_body of /bulk/0/5.txt | waits | ok |
| a grant at /other | returned | ok |

- the held delete: ok, attempts 1

### The same, with those four FOR NO KEY UPDATE and the step at READ COMMITTED

| Call beside the held delete | While held | In the end |
|---|---|---|
| the posture change at /bulk | waits | ok |
| an edit of /bulk/0/1.txt | returned | ok |
| an append to /bulk/0/2.txt | returned | ok |
| a chmod of /bulk/0/3.txt | returned | ok |
| an overwrite of /bulk/0/4.txt | returned | ok |
| an accept_body of /bulk/0/5.txt | returned | ok |
| a grant at /other | returned | ok |

- the held delete: ok, attempts 1

## Batches that follow one another without a gap

| | Batches the posture change waited for | Its answer | Steps begun | Marks left | Labels |
|---|---|---|---|---|---|
| Today's step and today's claims, no mount lock | 0 of 5 | ok | not counted | 0 | {2: 27} |
| The step takes its rows first, at REPEATABLE READ | 4 of 5 | vfs.conflict: Conflict: set_posture kept losing to concurrent changes: a retryable engine conflict outlived 4 attempts | 4 | 1 | {5: 27} |
| The same, at READ COMMITTED | 5 of 5 | ok | 2 | 0 | {2: 27} |
