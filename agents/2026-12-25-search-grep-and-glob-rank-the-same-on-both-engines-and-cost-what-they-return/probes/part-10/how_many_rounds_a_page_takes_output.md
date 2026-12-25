# How many rounds a page takes

## 1. Random stores

- 3,000 stores, 19,165 pages: 0 drains unlike the whole answer, 0 keys that name a hidden file

## 2. Counts

- 25,000 indexed, each matches. First page of 100: 100 files, {'rounds': 1, 'index reads': 1, 'rows sent': 1001, 'ids looked up': 25000}
  Drained by 100 and then 5,000: 25,000 files, 6 pages, {'rounds': 6, 'index reads': 6, 'rows sent': 45804, 'ids looked up': 150000}
- 25,000 indexed, none matches. First page of 100: 0 files, {'rounds': 5, 'index reads': 5, 'rows sent': 25004, 'ids looked up': 125000}
  Drained by 100 and then 5,000: 0 files, 1 pages, {'rounds': 5, 'index reads': 5, 'rows sent': 25004, 'ids looked up': 125000}
- 25,000 indexed, one in 100 matches. First page of 100: 100 files, {'rounds': 4, 'index reads': 4, 'rows sent': 15004, 'ids looked up': 100000}
  Drained by 100 and then 5,000: 250 files, 2 pages, {'rounds': 6, 'index reads': 6, 'rows sent': 30104, 'ids looked up': 150000}
- 20,000 indexed and 5,000 pending, none matches. First page of 100: 0 files, {'rounds': 7, 'index reads': 5, 'rows sent': 25006, 'ids looked up': 100000, 'pending reads': 3}
  Drained by 100 and then 5,000: 0 files, 1 pages, {'rounds': 7, 'index reads': 5, 'rows sent': 25006, 'ids looked up': 100000, 'pending reads': 3}
