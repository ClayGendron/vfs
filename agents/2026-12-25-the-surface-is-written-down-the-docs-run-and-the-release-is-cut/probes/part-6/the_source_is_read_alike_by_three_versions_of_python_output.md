# The source is read alike by three versions of Python

Run on 2026-12-25 against `0b0dbfda`. Griffe is pure Python, so the one the checkout installs was put on the path of the system's interpreters. The export holds every signature, annotation and default under `vfs.__all__`.

```bash
for v in 3.11 3.12 3.13; do
  PYTHONPATH=<a folder that holds griffe> python$v scripts/docs_export.py --out api$v.json
done
sha256sum api3*.json
```

```text
docs export: 179 names, 1164 members -> <tmp>/api3.11.json
docs export: 179 names, 1164 members -> <tmp>/api3.12.json
docs export: 179 names, 1164 members -> <tmp>/api3.13.json
2aa11626faac5414
2aa11626faac5414
2aa11626faac5414
```
