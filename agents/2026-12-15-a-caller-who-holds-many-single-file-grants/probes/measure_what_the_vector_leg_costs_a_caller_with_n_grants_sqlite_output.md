# The vector leg of search, sqlite, many_grants_vec_100k

| caller | N | ms (median) | statements | distance statements | binds | SQL bytes | rows | slowest statement ms |
|---|---|---|---|---|---|---|---|---|
| ben | 0 | 113.4 | 13 | 1 | 268 | 5702 | 10 | 55.8 |
  legs: {'lexical': {'hits': 50, 'terms': ['needle']}, 'vector': {'tier': 'native_exact', 'model': 'hash/blake2b-tokens-bigrams@64', 'depth': 100, 'hits': 50}, 'fusion': "Convex({'vector': 0.5, 'lexical': 0.5})", 'fused': 'client', 'signals': {}}
| system | 0 | 77.6 | 9 | 1 | 187 | 3513 | 10 | 69.56 |
  legs: {'lexical': {'hits': 141, 'terms': ['needle']}, 'vector': {'tier': 'native_exact', 'model': 'hash/blake2b-tokens-bigrams@64', 'depth': 100, 'hits': 100}, 'fusion': "Convex({'vector': 0.5, 'lexical': 0.5})", 'fused': 'client', 'signals': {}}
| ben | 100 | 582.1 | 14 | 2 | 1083 | 26211 | 10 | 439.4 |
  legs: {'lexical': {'hits': 50, 'terms': ['needle']}, 'vector': {'tier': 'native_exact', 'model': 'hash/blake2b-tokens-bigrams@64', 'depth': 100, 'hits': 100}, 'fusion': "Convex({'vector': 0.5, 'lexical': 0.5})", 'fused': 'client', 'signals': {}}
| ben | 1000 | 3333.8 | 23 | 11 | 8418 | 210792 | 10 | 597.43 |
  legs: {'lexical': {'hits': 50, 'terms': ['needle']}, 'vector': {'tier': 'native_exact', 'model': 'hash/blake2b-tokens-bigrams@64', 'depth': 100, 'hits': 100}, 'fusion': "Convex({'vector': 0.5, 'lexical': 0.5})", 'fused': 'client', 'signals': {}}
| ben | 5000 | 16002.3 | 64 | 52 | 41028 | 1031978 | 10 | 1269.02 |
  legs: {'lexical': {'hits': 51, 'terms': ['needle']}, 'vector': {'tier': 'native_exact', 'model': 'hash/blake2b-tokens-bigrams@64', 'depth': 100, 'hits': 100}, 'fusion': "Convex({'vector': 0.5, 'lexical': 0.5})", 'fused': 'client', 'signals': {}}
  errors: ["kind=<ErrorKind.truncated: 'vfs.budget_exhausted.truncated'> message='Truncated: at the wall-time budget; narrow the que"]
| ben | 10000 | 33020.5 | 116 | 104 | 81799 | 2059083 | 10 | 1571.86 |
  legs: {'lexical': {'hits': 54, 'terms': ['needle']}, 'vector': {'tier': 'native_exact', 'model': 'hash/blake2b-tokens-bigrams@64', 'depth': 100, 'hits': 100}, 'fusion': "Convex({'vector': 0.5, 'lexical': 0.5})", 'fused': 'client', 'signals': {}}
  errors: ["kind=<ErrorKind.truncated: 'vfs.budget_exhausted.truncated'> message='Truncated: at the wall-time budget; narrow the que"]
