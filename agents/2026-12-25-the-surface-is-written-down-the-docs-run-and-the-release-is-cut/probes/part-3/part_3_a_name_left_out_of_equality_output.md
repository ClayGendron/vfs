# Output of `part_3_a_name_left_out_of_equality.py`, run on 2026-12-25 at `0b0dbfda`

## Equality

- equal with and without a name: True; one hash: True
- `frozenset([named, bare])` keeps: ['ada']
- `frozenset([bare, named])` keeps: [None]
- repr: `Named(sub='u-1', kind='user', scopes=frozenset(), name='ada')`

## The live keys of a caller

- the owner key moves with a scope: False
- the id of a kept answer moves with a scope: True

## A pickle made before the field

- reading its name raises AttributeError: 'Named' object has no attribute 'name'

## What the function prints

- a name, alone: `ada`
- a name, beside another name: `ada`
- no name: `u-3`
- two of one name, the first: `ada (u-1)`
- two of one name, the second: `Ada (u-9)`
- a name that is another's id: `ada (u-1)`
- the id that is another's name: `ada`
- a name equal to its own id: `ada`
- an id whose principal is among them: `ada`
- an id nobody carries: `u-7`
- a bare principal whose named twin is among them: `ada`
- an id with two names among them: `u-1`
- nobody among them: `ada`
- the system: `system`
