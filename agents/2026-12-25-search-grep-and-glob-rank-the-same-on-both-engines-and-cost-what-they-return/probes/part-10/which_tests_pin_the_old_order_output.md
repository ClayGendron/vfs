# Which tests pin the old order


## `SERVED_GREP`: 5 of 46 lines move

- `grep -rn 'def ' src`: the same lines in another order
- `grep -rc -i TODO .`: the same lines in another order
- `grep -rn x tree`: the same lines in another order
- `grep -rc x tree`: the same lines in another order
- `grep -rL alpha docs/a.md src`: the same lines in another order

## `SERVED_FIND`: 5 of 34 lines move

- `find .`: the same lines in another order
- `find . -type f`: the same lines in another order
- `find . -mindepth 2 -type f`: the same lines in another order
- `find tree`: the same lines in another order
- `find . -true`: the same lines in another order

## `SERVED_LINES`: 48 of 59 lines move

- `grep -rn -C1 m ctx`: the same lines in another order
- `grep -r -A1 m ctx`: the same lines in another order
- `grep -rn -B2 m ctx`: the same lines in another order
- `grep -rnA2 m ctx`: the same lines in another order
- `grep -r -C0 m ctx`: the same lines in another order
- `grep -r -A0 m ctx`: the same lines in another order
- `grep -rh -C1 m ctx`: the same lines in another order
- `grep -rc -C1 m ctx`: the same lines in another order
- `grep -rl -C2 m ctx`: the same lines in another order
- `grep -rn3 m ctx`: the same lines in another order
- `grep -rn -2 m ctx`: the same lines in another order
- `grep -r -1 -2 m ctx`: the same lines in another order
- `grep -r -1n2 m ctx`: the same lines in another order
- `grep -r -1 --color=never -2 m ctx`: the same lines in another order
- `grep -r -A1 -C2 m ctx`: the same lines in another order
- `grep -r -C2 -A1 m ctx`: the same lines in another order
- `grep -r --context=1 m ctx`: the same lines in another order
- `grep -r --context 1 m ctx`: the same lines in another order
- `grep -r --after-context=1 --before-context 2 m ctx`: the same lines in another order
- `grep -r -C 1 m ctx`: the same lines in another order
- `grep -rv m ctx`: the same lines in another order
- `grep -rvn -C1 m ctx`: the same lines in another order
- `grep -rvc m ctx`: the same lines in another order
- `grep -rvl m ctx`: the same lines in another order
- `grep -r --invert-match x ctx`: the same lines in another order
- `grep -rm1 m ctx`: the same lines in another order
- `grep -rm 2 -n m ctx`: the same lines in another order
- `grep -r --max-count=1 m ctx`: the same lines in another order
- `grep -r --max-count 2 m ctx`: the same lines in another order
- `grep -rm1 -c m ctx`: the same lines in another order
- `grep -rm2 -c m ctx`: the same lines in another order
- `grep -rvm1 m ctx`: the same lines in another order
- `grep -rvm2 -c m ctx`: the same lines in another order
- `grep -rm1 -A3 m ctx`: the same lines in another order
- `grep -rnm2 -B1 -A2 m ctx`: the same lines in another order
- `grep -rm1 -l m ctx`: the same lines in another order
- `grep -rx m ctx`: the same lines in another order
- `grep -rxv m ctx`: the same lines in another order
- `grep -rxc m ctx`: the same lines in another order
- `grep -rx -e m -e x ctx`: the same lines in another order
- `grep -rxF m ctx`: the same lines in another order
- `grep -rni -C1 M ctx`: the same lines in another order
- `grep -rw m ctx`: the same lines in another order
- `grep -rm 99999999999 m ctx`: the same lines in another order
- `grep -rB 4294967295 m ctx`: the same lines in another order
- `grep -r99999999999 m ctx`: the same lines in another order
- `grep -r --word-regexp -n m ctx`: the same lines in another order
- `grep -rwF m ctx`: the same lines in another order

## Recorded cases that hold a `find` or a `grep -r`: 43


Every case not named prints the same.
