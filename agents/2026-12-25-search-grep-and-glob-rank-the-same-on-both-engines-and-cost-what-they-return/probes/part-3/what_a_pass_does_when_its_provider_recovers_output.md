Captured 2026-12-25 on `0b0dbfda` by `uv run python -u probes/part-3/what_a_pass_does_when_its_provider_recovers.py`.


## A healthy provider with a cap of 256
- no timeout, 1,036 chunks in pages of 259: 1036 of 1036 embedded, ended by nothing; 8 requests, 0 lost, 0 canaries, 0 raises, ceiling at the end 256; sizes {256: 4, 3: 4}
- one timeout, on the last batch of 3 of the first page: 1036 of 1036 embedded, ended by nothing; 459 requests, 1 lost, 1 canaries, 3 raises, ceiling at the end 8; sizes {256: 1, 4: 64, 3: 2, 2: 129, 1: 263}
- the same over 102,400 chunks in pages of 4,099: 102400 of 102400 embedded, ended by nothing; 8478 requests, 1 lost, 1 canaries, 8 raises, ceiling at the end 256; sizes {256: 255, 184: 1, 128: 64, 64: 64, 32: 128, 16: 256, 8: 512, 4: 1024, 3: 22, 2: 2049, 1: 4103}
- no timeout, 102,400 chunks in pages of 4,096: 102400 of 102400 embedded, ended by nothing; 400 requests, 0 lost, 0 canaries, 0 raises, ceiling at the end 256; sizes {256: 400}
- eight timeouts in 102,400 chunks: 102400 of 102400 embedded, ended by nothing; 5788 requests, 8 lost, 8 canaries, 8 raises, ceiling at the end 256; sizes {256: 220, 128: 114, 64: 114, 32: 178, 16: 306, 8: 562, 4: 1074, 2: 2098, 1: 1122}
- one request in 400 times out, whatever its size, 409,600 chunks: 409600 of 409600 embedded, ended by nothing; 1748 requests, 4 lost, 4 canaries, 4 raises, ceiling at the end 256; sizes {256: 1460, 128: 288}
- one request in 200 times out, whatever its size, 409,600 chunks: 409600 of 409600 embedded, ended by nothing; 1970 requests, 9 lost, 9 canaries, 9 raises, ceiling at the end 256; sizes {256: 1248, 128: 722}
- one request in 100 times out, whatever its size, 409,600 chunks: 409600 of 409600 embedded, ended by nothing; 2782 requests, 27 lost, 27 canaries, 27 raises, ceiling at the end 256; sizes {256: 472, 128: 2310}
- one request in 50 times out, whatever its size, 409,600 chunks: 25551 of 409600 embedded, ended by TimeoutError; 452 requests, 9 lost, 8 canaries, 0 raises, ceiling at the end 1; sizes {256: 52, 128: 50, 64: 50, 32: 50, 16: 50, 8: 50, 4: 50, 2: 50, 1: 50}

## A provider held at 32 for good, cap 256
- 102,400 chunks in pages of 4,096: 102400 of 102400 embedded, ended by nothing; 3228 requests, 28 lost, 7 canaries, 4 raises, ceiling at the end 32; sizes {256: 4, 128: 4, 64: 20, 32: 3200}
  rungs lowered with nothing answered at them: {0: 1, 1: 1, 2: 5}
- 409,600 chunks in pages of 4,096: 409600 of 409600 embedded, ended by nothing; 12836 requests, 36 lost, 9 canaries, 6 raises, ceiling at the end 32; sizes {256: 4, 128: 4, 64: 28, 32: 12800}
  rungs lowered with nothing answered at them: {0: 1, 1: 1, 2: 7}

## The cases of the first prototype, again
- answers 32, one at a time, 1,024 chunks in pages of 512: 1024 of 1024 embedded, ended by nothing; 35 requests, 3 lost, 3 canaries, 0 raises, ceiling at the end 32; sizes {256: 1, 128: 1, 64: 1, 32: 32}
- answers 50, four at once, 1,024 chunks in pages of 512: 1024 of 1024 embedded, ended by nothing; 42 requests, 10 lost, 3 canaries, 0 raises, ceiling at the end 32; sizes {256: 2, 128: 4, 64: 4, 32: 32}
- answers one text, cap 8: 40 of 40 embedded, ended by nothing; 43 requests, 3 lost, 3 canaries, 0 raises, ceiling at the end 1; sizes {8: 1, 4: 1, 2: 1, 1: 40}
- answers nothing, 4,096 chunks: 0 of 4096 embedded, ended by TimeoutError; 4 requests, 4 lost, 1 canaries, 0 raises, ceiling at the end 128; sizes {256: 4}
- a cap of 1 that times out: 0 of 40 embedded, ended by TimeoutError; 1 requests, 1 lost, 0 canaries, 0 raises, ceiling at the end 1; sizes {1: 1}

## The two tests, with a wait of 4 requests
- one timeout on a short batch: 3108 of 3108 embedded, ended by nothing; 533 requests, 1 lost, 1 canaries, 8 raises, ceiling at the end 256; sizes {256: 3, 128: 4, 64: 4, 32: 8, 16: 16, 8: 32, 4: 64, 3: 10, 2: 129, 1: 263}
  sizes sent, the last six: [128, 3, 256, 3, 256, 3]
- answers 2 of a cap of 4: 200 of 200 embedded, ended by nothing; 104 requests, 4 lost, 4 canaries, 3 raises, ceiling at the end 2; sizes {4: 4, 2: 100}
  requests answered between the requests of 4: [10, 20, 35]

## A batch told to wait while another lowers the ceiling, and a malformed piece
- two batches of 256, the first told to wait: 512 of 512 embedded, ended by nothing; 6 requests, 0 lost, 1 canaries, 0 raises, ceiling at the end 128; sizes {256: 2, 128: 4}
  sizes in order: [256, 256, 128, 128, 128, 128]
- one batch of 256 is halved and the first half answers one vector: 128 of 256 embedded, ended by ValueError; 3 requests, 1 lost, 1 canaries, 0 raises, ceiling at the end 128; sizes {256: 1, 128: 2}

## A LangChain object that computes on the loop's own pool of 8 threads, 4,096 chunks, 4 at once
- a batch of 1000: 96 of 4096 embedded, ended by TimeoutError; 9 requests, 8 lost, 2 canaries, 0 raises, ceiling at the end 250; sizes {1000: 4, 500: 4, 96: 1}
- a batch of 32: 4096 of 4096 embedded, ended by nothing; 128 requests, 0 lost, 0 canaries, 0 raises, ceiling at the end 32; sizes {32: 128}
