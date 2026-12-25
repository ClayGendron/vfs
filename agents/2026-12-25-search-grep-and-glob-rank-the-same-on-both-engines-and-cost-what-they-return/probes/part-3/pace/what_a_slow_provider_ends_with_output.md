Captured 2026-12-25 on `0b0dbfda` by `uv run python -u probes/part-3/pace/what_a_slow_provider_ends_with.py`.

## A slow provider
- today, answers at most 32 of a cap of 256, 1024 chunks in pages of 512, 1 at once: embedded 0, left 1024, records ['vfs.unavailable']; requests by size {256: 2}, canaries 0
- today, answers at most 50 of a cap of 256, 1024 chunks in pages of 512, 4 at once: embedded 0, left 1024, records ['vfs.unavailable']; requests by size {256: 2}, canaries 0
- today, answers at most 100 of a cap of 2048, 4096 chunks in pages of 4096, 4 at once: embedded 0, left 4096, records ['vfs.unavailable']; requests by size {2048: 2}, canaries 0
- today, answers at most 1 of a cap of 8, 40 chunks in pages of 20, 1 at once: embedded 0, left 40, records ['vfs.unavailable']; requests by size {8: 2, 4: 1}, canaries 0
- today, answers at most 0 of a cap of 1, 40 chunks in pages of 20, 1 at once: embedded 0, left 40, records ['vfs.unavailable']; requests by size {1: 20}, canaries 0
- decided, answers at most 32 of a cap of 256, 1024 chunks in pages of 512, 1 at once: embedded 1024, left 0, records []; requests by size {256: 1, 128: 1, 64: 1, 32: 32}, canaries 3
- decided, answers at most 50 of a cap of 256, 1024 chunks in pages of 512, 4 at once: embedded 1024, left 0, records []; requests by size {256: 2, 128: 4, 64: 4, 32: 32}, canaries 3
- decided, answers at most 100 of a cap of 2048, 4096 chunks in pages of 4096, 4 at once: embedded 4096, left 0, records []; requests by size {2048: 2, 1024: 4, 512: 4, 256: 4, 128: 4, 64: 64}, canaries 5
- decided, answers at most 1 of a cap of 8, 40 chunks in pages of 20, 1 at once: embedded 40, left 0, records []; requests by size {8: 1, 4: 1, 2: 1, 1: 40}, canaries 3
- decided, answers at most 0 of a cap of 1, 40 chunks in pages of 20, 1 at once: embedded 0, left 40, records ['vfs.unavailable']; requests by size {1: 1}, canaries 0

## A provider that answers nothing, the canary included
- today, answers at most 0 of a cap of 256, 4096 chunks in pages of 4096, 1 at once: embedded 0, left 4096, records ['vfs.unavailable']; requests by size {256: 16}, canaries 0
- today, answers at most 0 of a cap of 256, 4096 chunks in pages of 4096, 4 at once: embedded 0, left 4096, records ['vfs.unavailable']; requests by size {256: 16}, canaries 0
- decided, answers at most 0 of a cap of 256, 4096 chunks in pages of 4096, 1 at once: embedded 0, left 4096, records ['vfs.unavailable']; requests by size {256: 1}, canaries 1
- decided, answers at most 0 of a cap of 256, 4096 chunks in pages of 4096, 4 at once: embedded 0, left 4096, records ['vfs.unavailable']; requests by size {256: 4}, canaries 1

## What a worker goes on computing once its request has timed out, 256 texts, cut after a few
- texts a hop all: hops begun before the wall 1, after it 0; texts the worker went through 256 of 256
- texts a hop 32: hops begun before the wall 1, after it 0; texts the worker went through 32 of 256

## Vectors held in memory to be lent, at each page of 100 chunks, 400 chunks
- held as each page begins: [0, 100, 200, 300]
