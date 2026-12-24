# The vector leg of search, postgres, many_grants_vec_100k

| caller | N | ms (median) | statements | distance statements | binds | SQL bytes | rows | slowest statement ms |
|---|---|---|---|---|---|---|---|---|
| ben | 0 | 24.9 | 13 | 1 | 261 | 8353 | 10 | 11.19 |
  legs: {'lexical': {'hits': 50, 'terms': ['needle']}, 'vector': {'tier': 'native_ann', 'model': 'hash/blake2b-tokens-bigrams@64', 'depth': 100, 'hits': 50}, 'fusion': "Convex({'vector': 0.5, 'lexical': 0.5})", 'fused': 'client', 'signals': {}}
| system | 0 | 15.1 | 9 | 1 | 187 | 6022 | 10 | 3.45 |
  legs: {'lexical': {'hits': 141, 'terms': ['needle']}, 'vector': {'tier': 'native_ann', 'model': 'hash/blake2b-tokens-bigrams@64', 'depth': 100, 'hits': 100}, 'fusion': "Convex({'vector': 0.5, 'lexical': 0.5})", 'fused': 'client', 'signals': {}}
| ben | 100 | 437.1 | 14 | 2 | 1075 | 38405 | 10 | 411.9 |
  legs: {'lexical': {'hits': 50, 'terms': ['needle']}, 'vector': {'tier': 'native_ann', 'model': 'hash/blake2b-tokens-bigrams@64', 'depth': 100, 'hits': 100}, 'fusion': "Convex({'vector': 0.5, 'lexical': 0.5})", 'fused': 'client', 'signals': {}}
| ben | 1000 | 5935.8 | 23 | 11 | 8401 | 313659 | 10 | 5568.94 |
  legs: {'lexical': {'hits': 50, 'terms': ['needle']}, 'vector': {'tier': 'native_ann', 'model': 'hash/blake2b-tokens-bigrams@64', 'depth': 100, 'hits': 100}, 'fusion': "Convex({'vector': 0.5, 'lexical': 0.5})", 'fused': 'client', 'signals': {}}
| ben | 5000 | 55259.0 | 12 | 0 | 241 | 7025 | 10 | 52820.67 |
  legs: {'lexical': {'hits': 51, 'terms': ['needle']}, 'vector': {'tier': 'native_ann', 'model': 'hash/blake2b-tokens-bigrams@64', 'depth': 100, 'hits': 0}, 'fusion': "Convex({'vector': 0.5, 'lexical': 0.5})", 'fused': 'client', 'signals': {}}
  errors: ["kind=<ErrorKind.truncated: 'vfs.budget_exhausted.truncated'> message='Truncated: at the wall-time budget; narrow the que"]
| ben | 10000 | 52115.1 | 12 | 0 | 244 | 7064 | 10 | 51243.08 |
  legs: {'lexical': {'hits': 54, 'terms': ['needle']}, 'vector': {'tier': 'native_ann', 'model': 'hash/blake2b-tokens-bigrams@64', 'depth': 100, 'hits': 0}, 'fusion': "Convex({'vector': 0.5, 'lexical': 0.5})", 'fused': 'client', 'signals': {}}
  errors: ["kind=<ErrorKind.truncated: 'vfs.budget_exhausted.truncated'> message='Truncated: at the wall-time budget; narrow the que"]
