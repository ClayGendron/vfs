# The signature's format

Study 09, of the second round. Checked against the tree at `ca00b3a6`, on SQLite 3.55 and Postgres 19. Scripts and raw JSON are in `spikes/09-signature-format/`. Two other studies shared the four cores, so counts and bytes are firm and milliseconds are indicative.

READ means read in the tree or in a reference clone. EXECUTED means a script ran and the claim reports its output. INFERRED means reasoned from those.

## 1. The answer

1. **The format: a Bloom filter with 6 bits a distinct trigram and 3 hashes, sized to each file.** The size is rounded up to 64 bits, never under 512 bits and never over 131,072. A median file takes about 850 bytes, and the mean file 1,150.
2. **4,096 or 8,192? Neither. Size it to the file.** 8,192 is better than 4,096, and both lose to a scaled size. Files differ too much: a small file wastes a fixed size and a large file fills it, and the large file is the costly one to read by mistake.
3. **In bytes, one `grep` over 2,500 pending files reads 3.2 MB** under the recommended form, signatures and wrongly read bodies together. Fixed 8,192 reads 6.8 MB and fixed 4,096 reads 9.3 MB. Reading every body is 39.5 MB.
4. **For an identifier, the commonest search, the gap is wider.** On Postgres at 2,500 files: 9 ms recommended, 19 ms at 8,192, 32 ms at 4,096, 95 ms with no signature.
5. **The first round's form was good and is improved.** One hash and 2.5 bits rounded up to a power of two let through six times as many wrong bodies as the new form. The new form costs about 65% more signature bytes.
6. **The storage setting matters more than the format.** Under Postgres's default column storage 17% of signatures are moved out of the row, and one `grep` over 10,000 files touches 29,295 pages in place of 2,720. The column must be `STORAGE MAIN`.
7. **No match is ever lost.** Over 2.2 billion checks of a format, a pattern and a file, no file the real matcher found was refused.

In one line: 6 bits a trigram, 3 hashes, sized to the file, kept inside the row.

## 2. Terms

- **Trigram**: three consecutive bytes of a file's folded text. *Folded* means newlines normalised and letters of one case orbit made equal. Its **key** is the three bytes as one 24-bit number.
- **Signature**: a small array of bits stored for a pending file. A **pending file** is one that no index segment holds yet; the **tier** is all of them.
- **Bloom filter**: an array of bits in which each member sets a few chosen bits. A trigram whose bits are not all set is surely absent.
- **k**: how many bits each trigram sets. **Bits a trigram**: the size divided by the file's distinct trigrams.
- **Plan**: what `grep` needs of a file, as groups. A file is a candidate when it holds every trigram of at least one group. A **group** comes from one arm of an alternation or one spelling of a small character class.
- **Candidate**: a file whose body will be read. The **exact floor** is the candidates left when the trigram sets are known exactly.
- **False candidate**: a file the signature admits and the exact sets would not. It is the format's own fault, and it costs one body read. It never causes a wrong answer.
- **WAL**, or **log**: the bytes an engine writes to make a commit durable.
- **TOAST**: how Postgres moves a wide value out of its row into a side table.

## 3. The specification

Everything needed to build the format is in this section. A readable Python form is `oracle` in `signature.py`, and a compiled one is `kernel.rs`. EXECUTED (`signature.py`): the two gave equal bytes for 113 bodies under seven parameter sets, and the compiled test, the Python test and a test in SQLite's SQL agreed in all 2,400 trials. The Postgres SQL test and the compiled test chose the same files in every cell of `run_where.py`.

### 3.1 Building the bits

1. Take the body's folded bytes as the gram index does (READ `src/vfs/models/code_grams.py:133`, `folded_bytes`).
2. Take the set of its trigram keys, `g = b0 << 16 | b1 << 8 | b2` (READ `code_grams.py:96`, `pack_gram`). Let `n` be how many there are.
3. Size in bits: `m = min(131072, max(512, 64 * ceil(6 * n / 64)))`. That is six bits a trigram, rounded up to a multiple of 64, then held between the floor and the cap.
4. Allocate `m / 8` zero bytes. For each key set the three bits of section 3.2.

| Distinct trigrams | Bits | Bytes |
|---|---|---|
| 0 | 512 | 64 |
| 86 | 576 | 72 |
| 1,112, the median file | 6,720 | 840 |
| 5,000 | 30,016 | 3,752 |
| 20,000, the index gate's limit | 120,000 | 15,000 |
| 21,845 and more | 131,072 | 16,384 |

A body with no trigram stores 64 zero bytes. The row says "indexed, holds nothing", which is right, since every plan needs at least one trigram.

### 3.2 The hash and the positions

All arithmetic is unsigned. `g` is the key, `m` the size in bits, `len` the size in bytes.

```text
x    = (g * 0x9E3779B97F4A7C15) mod 2^64
high = x >> 32
step = (x mod 2^32) | 1
h_i  = (high + i * step) mod 2^32          for i = 0, 1, 2
p_i  = (h_i * m) >> 32  =  (h_i * len) >> 29
```

Bit `p` is bit `p mod 8` of byte `p >> 3`, counted from the lowest bit: `bits[p >> 3] & (1 << (p & 7))`. This is the order of Postgres's `get_bit` on `bytea` (READ `/home/user/postgres/src/backend/utils/adt/bytea.c:686-691`, commit `0035d011`).

Two properties are used below. The hashes do not depend on the file, so a reader computes them once a call. The size is read from the value's own length, so no size column is stored.

### 3.3 Worked examples

EXECUTED (`signature.py`, `results/signature.json`). A test can assert these.

| Trigram | Bytes | Key | x | h0, h1, h2 | Positions at 512 bits | At 4,096 bits | At 8,192 bits |
|---|---|---|---|---|---|---|---|
| `abc` | 61 62 63 | 6,382,179 | `8b5650afc143061f` | 2337689775, 1285117646, 232545517 | 278, 153, 27 | 2229, 1225, 221 | 4458, 2451, 443 |
| `ret` | 72 65 74 | 7,497,076 | `c8c40671520e8284` | 3368289905, 450005238, 1826687867 | 401, 53, 217 | 3212, 429, 1742 | 6424, 858, 3484 |
| `日` | e6 97 a5 | 15,112,101 | `0f363b8f75105c89` | 255212431, 2219218968, 4183225505 | 30, 264, 498 | 243, 2116, 3989 | 486, 4232, 7978 |

At 8,192 bits `abc` sets byte 557 mask 4, byte 306 mask 8 and byte 55 mask 8. The body `abc` alone stores 64 bytes, all zero but byte 3 = `08`, byte 19 = `02` and byte 34 = `40`.

### 3.4 Testing a plan

- A **trigram** passes when its three bits are set. A **group** passes when all its tested trigrams pass. A **plan** passes when any group passes.
- **Test at most 16 trigrams a group.** For a group of `n > 16` sorted keys take those at `floor(i * n / 16)` for `i` in 0 to 15. Leaving trigrams out only admits more, so it is always safe.
- **Test every first hash before any second.** A file that lacks a trigram is refused soonest by asking about another trigram.
- **No document frequency is looked up.** Section 9 has the measurement.

On Postgres each bit test is this term, with the hash written as a literal integer:

```sql
get_bit(s.bits, ((2337689775::bigint * octet_length(s.bits)) >> 29)::int) = 1
```

### 3.5 The row and the tag

| Column | Postgres | SQLite | Holds |
|---|---|---|---|
| `entry_id` | `BIGINT` primary key | `INTEGER PRIMARY KEY` | the entry's row id |
| `stamp` | `BIGINT` | `INTEGER` | the entry's stamp when the row was written |
| `sig_tag` | `BIGINT` | `INTEGER` | what the bits were made by |
| `bits` | `BYTEA`, `STORAGE MAIN` | `BLOB`, before the words | the signature |
| chunk lengths, `words` | default storage | `BLOB`, last | the word ranking's part |

**The tag** is the first 15 hexadecimal digits, as a number, of the SHA-256 of a text that names every choice that moves a bit: the format's number, the trigram size, the fold table's digest, 6 bits, 3 hashes, the floor, the cap and the step. The spike's text is in `signature.py`, `tag`. A change to any of them gives another tag with no hand-kept version number.

**A reader joins on it.** The left join asks for the entry's stamp and the running code's tag. A row with another tag, another stamp, or no row at all gives nothing to test, and the body is read.

## 4. What was run

**Files.** EXECUTED (`data.py`, `spread.py`). 25,000 distinct real text files from 19 checkouts beside this one, vfs among them, in a fixed random order. 5,008 are prose: Markdown, text, SGML, HTML. No checkout gives more than 3,000 code files. A smaller tier is a prefix. 5,000 more files are held out and lend patterns only. 27 files the index gate refuses are kept apart.

| | p25 | p50 | p75 | p90 | p99 | max | mean |
|---|---|---|---|---|---|---|---|
| Body bytes | 1,359 | 4,317 | 12,469 | 31,761 | 173,246 | 1,727,104 | 14,914 |
| Distinct trigrams, all | 549 | 1,112 | 2,029 | 3,394 | 6,641 | 19,055 | 1,524 |
| Distinct trigrams, prose | 682 | 1,553 | 3,001 | 4,463 | 6,839 | 16,670 | 2,013 |
| Distinct trigrams, code | 528 | 1,043 | 1,836 | 2,988 | 6,524 | 19,055 | 1,401 |

| Body size | Prose, p50 trigrams | Code, p50 | Bits a trigram that 4,096 bits leave, code |
|---|---|---|---|
| under 1 KB | 248 | 177 | 23 |
| 1 to 3 KB | 765 | 715 | 5.7 |
| 3 to 5 KB | 1,269 | 1,099 | 3.7 |
| 5 to 10 KB | 1,853 | 1,487 | 2.8 |
| 10 to 32 KB | 3,040 | 2,249 | 1.8 |
| 32 to 128 KB | 4,807 | 3,878 | 1.1 |
| over 128 KB | 6,827 | 6,463 | 0.6 |

The last column is the case against one fixed size.

**Patterns.** EXECUTED (`data.py`, `results/patterns.json`): 376 patterns, each literal drawn from a real file, planned by `grep`'s own `_plan_groups` and matched by its own matcher. The truth is that matcher over every body.

| Class | Patterns | Share of the mix | Matching files of 25,000 | Exact floor |
|---|---|---|---|---|
| identifier, 8 to 25 characters | 60 | 35% | 58 | 317 |
| regex: alternations, classes, gaps | 60 | 17% | 551 | 1,546 |
| word, 4 to 10 letters, from prose | 40 | 10% | 2,560 | 5,379 |
| ignoring case | 40 | 10% | 2,766 | 3,368 |
| phrase, 2 to 5 words | 40 | 8% | 114 | 305 |
| absent: a name built of real halves | 40 | 8% | 0 | 82 |
| 4 characters | 40 | 5% | 5,543 | 7,487 |
| common, such as `return` | 16 | 5% | 7,986 | 9,765 |
| 3 characters | 40 | 2% | 5,895 | 7,257 |

**The shares are an assumption.** No measurement of what agents grep for was found. Every result is therefore also given for its worst class, which needs no shares.

## 5. The formats compared

EXECUTED (`formats.rs`, `show.py`): 148 formats over 376 patterns and 25,000 files. The first number is stored bytes a file, uncompressed and without the row's own overhead. "One trigram" is the chance that a trigram the file lacks passes, over the mix's own trigrams; theory is the published formula at each file's own count. "Total" is all signatures plus the bodies of false candidates, for one `grep` at 25,000 files. Reading every body is 372.8 MB.

| Format | Bytes a file | One trigram, measured / theory | False candidates, identifier | 3 characters | Mix | Total MB, mix | Total MB, worst class |
|---|---|---|---|---|---|---|---|
| Fixed 2,048, k = 1 | 256 | 0.382 / 0.387 | 2,577 | 6,740 | 2,846 | 135.8 | 158.0 |
| **Fixed 4,096, k = 1** | 512 | 0.230 / 0.237 | 1,022 | 3,765 | 1,240 | **83.2** | 109.4 |
| Fixed 4,096, k = 2 | 512 | 0.207 / 0.208 | 1,458 | 3,634 | 1,542 | 111.0 | 131.4 |
| **Fixed 8,192, k = 1** | 1,024 | 0.132 / 0.134 | 444 | 2,085 | 538 | **60.8** | 87.1 |
| Fixed 8,192, k = 2 | 1,024 | 0.086 / 0.087 | 395 | 1,590 | 475 | 67.5 | 89.8 |
| Fixed 16,384, k = 2 | 2,048 | 0.030 / 0.030 | 103 | 518 | 148 | 65.9 | 76.3 |
| First round: 2.5 bits, power of two, k = 1 | 689 | 0.234 / 0.241 | 268 | 4,395 | 600 | 33.1 | 73.2 |
| Power of two of 3 bits, k = 3 | 827 | 0.135 / 0.133 | 89 | 2,602 | 284 | 27.1 | 46.0 |
| 4 bits, k = 1 | 766 | 0.211 / 0.217 | 203 | 3,804 | 501 | 30.9 | 63.2 |
| 4 bits, k = 2 | 766 | 0.149 / 0.150 | 99 | 2,670 | 301 | 26.7 | 47.3 |
| 4 bits, k = 3 | 766 | 0.142 / 0.141 | 93 | 2,551 | 281 | **25.9** | 46.3 |
| 6 bits, k = 1 | 1,147 | 0.146 / 0.151 | 109 | 2,613 | 304 | 35.8 | 60.1 |
| 6 bits, k = 2 | 1,147 | 0.075 / 0.078 | 41 | 1,682 | 134 | 31.8 | 45.7 |
| **6 bits, k = 3** | **1,147** | **0.056 / 0.059** | **33** | **1,056** | **103** | **31.2** | **38.9** |
| 6 bits, k = 4 | 1,147 | 0.055 / 0.054 | 31 | 1,011 | 96 | 31.2 | 40.6 |
| 8 bits, k = 3 | 1,528 | 0.028 / 0.030 | 15 | 533 | 49 | 39.4 | 43.0 |
| 10 bits, k = 4 | 1,909 | 0.011 / 0.012 | 6 | 192 | 20 | 48.2 | 49.3 |
| 12 bits, k = 4 | 2,290 | 0.006 / 0.006 | 3 | 129 | 11 | 57.5 | 58.9 |
| 16 bits, k = 4 | 3,051 | 0.002 / 0.002 | 1 | 51 | 4 | 76.4 | 76.9 |
| Blocked, 512-bit blocks, 6 bits, k = 3 | 1,175 | 0.052 / 0.052 | 40 | 766 | 98 | 32.5 | 39.8 |
| Blocked, 64-bit blocks, 6 bits, k = 3 | 1,147 | 0.068 / 0.059 | 58 | 1,226 | 126 | 31.9 | 43.1 |
| Xor filter, 4 bits | 957 | 0.062 / 0.063 | 38 | 1,122 | 118 | 27.0 | 36.4 |
| Xor filter, 8 bits | 1,911 | 0.004 / 0.004 | 2 | 68 | 7 | 47.9 | 48.5 |
| Binary fuse, 4 bits | 1,068 | 0.062 / 0.063 | 38 | 1,089 | 116 | 29.6 | 38.6 |
| Binary fuse, 8 bits | 2,132 | 0.004 / 0.004 | 2 | 66 | 7 | 53.5 | 54.0 |
| Sorted fingerprints, Golomb-coded, 4 bits | 1,040 | 0.059 / 0.063 | 26 | 1,091 | 105 | 28.6 | 40.4 |
| Sorted fingerprints, Golomb-coded, 6 bits | 1,437 | 0.016 / 0.016 | 5 | 308 | 26 | 36.6 | 39.2 |
| The trigrams themselves, delta-coded | 2,102 | 0 / 0 | 0 | 0 | 0 | 52.6 | 52.6 |

**The tier's size does not change the order.** Both costs grow with the number of files. EXECUTED, mix total in MB:

| Pending files | Every body | Fixed 4,096, k = 1 | Fixed 8,192, k = 1 | First round | 4 bits, k = 3 | **6 bits, k = 3** | 8 bits, k = 3 |
|---|---|---|---|---|---|---|---|
| 100 | 2.24 | 0.52 | 0.31 | 0.17 | 0.13 | **0.14** | 0.17 |
| 1,000 | 15.1 | 3.49 | 2.56 | 1.33 | 1.07 | **1.24** | 1.58 |
| 2,500 | 39.5 | 9.30 | 6.83 | 3.50 | 2.72 | **3.19** | 3.99 |
| 10,000 | 153 | 35.3 | 25.5 | 13.8 | 10.7 | **12.7** | 16.0 |
| 25,000 | 373 | 83.2 | 60.8 | 33.1 | 25.9 | **31.2** | 39.4 |

### Why a fixed size loses

- A fixed size gives large files too few bits, and large files are the dear ones to read. At 4,096 bits a false candidate for an identifier averages 79 KB. Under the scaled form it averages 57 KB, and there are 30 times fewer.
- More hashes make a fixed size worse, not better. They fill the large files' bits sooner: at 4,096 bits, two hashes read 111 MB against 83 for one.
- 16,384 fixed bits read no less in all than 8,192. They cost the small files 2 KB each.

### Why 6 bits and 3 hashes

- The curve is flat between 4 and 6 bits. 4 bits read 17% fewer bytes in the mix. 6 bits let through 2.7 times fewer false candidates.
- **6 bits have the lowest worst class of the plain Bloom forms in the table**, 38.9 MB against 46.3 at 4 bits and 43.0 at 8.
- The two kinds of byte are not equal. On Postgres signature bytes are read inside the server. A false body crosses the wire and is matched.
- Three hashes beat two at the same bytes by a quarter in false candidates. A fourth gains 6% and adds a third more bit tests.
- A size that is not a power of two gives each file exactly its share. A power of two gives between one and two times it, for no gain once the position is `(h * len) >> 29`.

### Why the other filters are not chosen

- **The xor filter** is the best filter by bytes. At 4 bits it does what 5.5 to 6 bits of Bloom do in 17% fewer bytes than the chosen form. It is rejected for its seed. Its builder retries under new seeds until one works, so each row carries its own seed, and the reader must hash every trigram again for every row. That rules out a test in SQL with fixed numbers. It also took five to thirteen times the CPU to build: 50 µs a file against 4 to 9 (EXECUTED `formats.rs cpu`), and a test cannot stop early at a first zero bit.
- **The binary fuse filter** is made for millions of members. At a thousand it is larger than the xor filter.
- **Sorted fingerprints** match the xor filter's size. A test must decode the row from its start, so it needs a kernel, and took three times as long as Bloom even with the decoding left out.
- **Blocked Bloom** saves cache misses in filters of many megabytes. Here the filter is one kilobyte, and the blocks cost accuracy or gain nothing clear.
- **The exact set** reads 52.6 MB. It is dominated, as the first round found.

### Theory against measurement

EXECUTED (`formats.rs`), false candidates at 25,000 files, 6 bits and 3 hashes.

| Class | If every trigram were absent and independent | Given how many each file really lacks | Measured |
|---|---|---|---|
| identifier | 0.0 | 37 | 33 |
| phrase | 0.0 | 17 | 26 |
| regex | 1.4 | 143 | 117 |
| word | 12 | 197 | 173 |
| 4 characters | 59 | 292 | 289 |
| 3 characters | 1,045 | 1,045 | 1,056 |

**The formula for one trigram is right. The formula for a pattern is wrong by any factor.** A file that wrongly passes `getTermsEnum` holds most of its trigrams already and lacks one or two. So the chance of one trigram passing matters nearly in proportion, however long the pattern is. That is why more bits still help long patterns.

## 6. The hash

EXECUTED (`formats.rs hashes`, `results/hashes.jsonl`): 20,000 draws of trigrams, each as often as files hold it, against 5,000 files, 45 million absent pairs a row. The ideal is twelve independent random hashes; their spread shows what luck alone does.

| Setting | Theory | Twelve ideal hashes, lowest to highest | One 32-bit multiply | **One 64-bit multiply** | Full 64-bit mixer |
|---|---|---|---|---|---|
| 2.5 bits, k = 1 | 0.3101 | 0.3083 to 0.3124 | 0.3070 | 0.3119 | 0.3069 |
| 6 bits, k = 1 | 0.1501 | 0.1486 to 0.1522 | 0.1502 | 0.1491 | 0.1484 |
| 6 bits, k = 2 | 0.0777 | 0.0766 to 0.0789 | 0.0777 | 0.0776 | 0.0763 |
| **6 bits, k = 3** | 0.0584 | 0.0579 to 0.0588 | 0.0582 | **0.0573** | 0.0582 |
| 8 bits, k = 3 | 0.0297 | 0.0294 to 0.0301 | 0.0297 | 0.0287 | 0.0295 |

- **One multiplication is good enough.** Real trigrams crowd into few byte values, and the multiply still spreads them. Bits set stand at 1.004 to 1.009 of the ideal count.
- The 64-bit multiply gives both halves of the double hash at once, so it is chosen over two 32-bit multiplies. No measured difference separates them.
- The same few lines give the same bits in Rust and in Python. SQL never hashes: it is handed the finished hashes and only scales them to a row's size.

## 7. The size rule

EXECUTED (`formats.rs sizes`, `results/sizes.json`), 6 bits, 3 hashes, 25,000 files.

**Floor.** From 64 to 1,024 bits the total stays between 31.16 and 31.28 MB, and false candidates between 102.5 and 100.9. The floor is nearly free either way. 512 bits is chosen: 64 bytes is about what a row's own overhead is.

**Step.** Rounding to 8, 64 or 256 bits gives 31.1, 31.2 and 31.4 MB. 64 is chosen.

**Cap**, over the indexable files and over the refused ones:

| Cap, bits | Bytes at most | Indexable files, total MB | Refused files, signatures MB | Refused files, body MB read |
|---|---|---|---|---|
| 16,384 | 2 KB | 41.9 | 0.05 | not measured |
| 32,768 | 4 KB | 32.5 | 0.09 | 10.9 |
| 65,536 | 8 KB | 31.3 | 0.17 | 9.4 |
| **131,072** | **16 KB** | **31.2** | **0.32** | **8.5** |
| 262,144 | 32 KB | 31.2 | 0.47 | 8.4 |
| none | 80 KB here | 31.2 | 0.54 | 8.4 |

- **The cap is right, and it should not touch an indexable file.** 131,072 bits hold 21,845 trigrams at full strength, just past the index gate's 20,000 (READ `src/vfs/storage/backends/database/indexing.py:124`).
- **It serves the refused files too.** EXECUTED (`run_small.py`): 27 refused files hold 62.2 MB of bodies, which every unscoped call reads today. With the signature a call of the mix reads 8.5 MB. 3.2 MB of that is bodies that truly match. No match was lost.
- Refused files are of two kinds. Some are over 2 MiB with few trigrams, such as a 22 MB file with 3,689. Their signature is under 3 KB and costs nothing beside the body. Others are small and random, such as a 34 KB file with 22,525.
- Choosing k by row where the cap bites was tried. It read 0.44 MB of false refused bodies against 0.47 at the chosen cap, and is not worth a rule.

**When a signature does not pay.** A body of `B` bytes has at most `B - 2` trigrams, so its signature is at most `0.75 * B` bytes, or 64. In the mix about one file in ten is read anyway. So by bytes the signature pays for every body over about 70 bytes (INFERRED). For a median file it is a fifth of the body.

## 8. The whole read, on each engine

EXECUTED (`run_tiers.py`): nominate, fetch the entries, fetch the bodies, match them. Four patterns a class, weighted by the mix, each way taking its turn in every round. The best of five runs, or of three from 10,000 files, since neighbours can only add time. The rows also carry a words value of 3 KB on average.

| Pending files | Every body | Fixed 4,096, k = 1 | Fixed 8,192, k = 1 | First round | 4 bits, k = 3 | **6 bits, k = 3** | 8 bits, k = 3 |
|---|---|---|---|---|---|---|---|
| Postgres 100, ms | 9.8 | 3.1 | 2.3 | 2.0 | 2.0 | **1.9** | 2.1 |
| 1,000 | 52 | 23 | 19 | 15 | 15 | **14** | 14 |
| 2,500 | 103 | 47 | 38 | 31 | 30 | **28** | 28 |
| 10,000 | 546 | 179 | 140 | 118 | 116 | **112** | 114 |
| 25,000 | 1,323 | 457 | 352 | 311 | 299 | **283** | 285 |
| SQLite 100, ms | 0.9 | 0.4 | 0.3 | 0.3 | 0.3 | **0.3** | 0.3 |
| 1,000 | 9.2 | 4.0 | 3.5 | 3.3 | 3.2 | **3.1** | 3.2 |
| 2,500 | 30 | 14 | 12 | 11 | 11 | **11** | 11 |
| 10,000 | 176 | 55 | 52 | 46 | 47 | **49** | 48 |
| 25,000 | 408 | 144 | 132 | 118 | 119 | **125** | 140 |

By class, Postgres at 2,500 files, ms:

| | identifier | absent | phrase | regex | ignoring case | word | 4 characters | 3 characters | common |
|---|---|---|---|---|---|---|---|---|---|
| Every body | 95 | 127 | 107 | 111 | 92 | 99 | 113 | 100 | 107 |
| Fixed 4,096, k = 1 | 32 | 39 | 26 | 54 | 49 | 60 | 76 | 86 | 91 |
| Fixed 8,192, k = 1 | 19 | 23 | 17 | 45 | 46 | 56 | 75 | 82 | 87 |
| First round | 10 | 10 | 12 | 40 | 39 | 53 | 75 | 80 | 84 |
| **6 bits, k = 3** | **9** | **9** | **12** | **33** | **34** | **51** | **71** | **73** | **80** |

- **For common text all formats converge.** Most of the read is bodies that hold the text. No filter helps there.
- **On SQLite the milliseconds do not separate the scaled forms.** A body is cheap to read in process, and from 10,000 files the extra signature bytes cost about what they save. The first round's form is as fast there. The choice of 6 bits rests on Postgres and on the counts.
- EXECUTED, exactness: 10,890 reads over the two engines, each with hits equal to the truth. A further 72 reads ran over a tier with one row in fifty missing, one in fifty stale and one in fifty under another tag with broken bits. Every such file was read, and every answer was the same.

## 9. Which trigrams to test

EXECUTED (`formats.rs widths`, `results/widths.json`), 25,000 files, the mix. The first round tested the rarest few by the base index's counts.

| Trigrams a group | False candidates, sorted by key | Rarest first | Trigrams tested a row, sorted by key | Rarest first |
|---|---|---|---|---|
| 1 | 6,456 | 1,685 | 1.15 | 1.19 |
| 4 | 847 | 117 | 1.84 | 1.47 |
| 8 | 188 | 53 | 2.02 | 1.54 |
| **16** | **52** | 49 | **2.07** | 1.56 |
| all | 49 | 49 | 2.07 | 1.57 |

- **Testing 16 a group is as good as testing all, and needs no counts.** The test stops at the first zero bit, so a row costs two trigrams on average whatever the width.
- Knowing the rarest saves half a trigram a row. It costs a statement to the posting table, and a new mount has no such table. It is not needed.
- The figures are for 8 bits and 3 hashes. The chosen rule spreads its 16 evenly along the sorted keys; it was not run in this table, but every engine run used it.

## 10. Where the test runs

EXECUTED (`run_where.py`): nomination alone, ms, middle of five, every way returning the same files. "Terms" are the bit tests in the statement.

| Postgres | Terms | 2,500 files: SQL | Bits fetched, compiled test | 25,000: SQL | Fetched, compiled |
|---|---|---|---|---|---|
| identifier | 30 | **4.1** | 12 | **41** | 136 |
| phrase | 48 | **4.6** | 11 | **31** | 122 |
| 5 arms | 222 | **7.7** | 14 | **55** | 113 |
| 12 arms | 192 | **8.2** | 11 | **65** | 131 |
| 64 arms, the widest plan | 2,022 | 60 | **16** | 243 | **115** |

| SQLite | 2,500 files: pure SQL | Registered Python function | Registered function calling the kernel | Bits fetched, compiled test | 25,000: pure SQL | Function calling the kernel | Fetched, compiled |
|---|---|---|---|---|---|---|---|
| identifier | 2.3 | 2.7 | 3.3 | 5.0 | 31 | 41 | 75 |
| 5 arms | 8.0 | 6.4 | 3.3 | 5.0 | 91 | 42 | 78 |
| 12 arms | 19 | 14 | 4.4 | 5.2 | 186 | 51 | 81 |
| 64 arms | 99 | 56 | 7.5 | 7.4 | 1,047 | 79 | 102 |

**Recommended: two code paths, not four.**

1. **On Postgres, in SQL, up to 512 terms.** Only passing rows cross the wire. The limit is INFERRED: 222 terms were faster in SQL and 2,022 were not, and nothing between was run.
2. **Everywhere else, fetch `(entry_id, bits)` of the pending rows and test them in the engine.** That is SQLite always, an unknown dialect, and a wide plan on Postgres. The passing entries' columns are then fetched by id, in chunks.

- **A registered function on SQLite is possible and not needed.** The driver's adapter has the call (READ `src/vfs/storage/backends/database/drivers.py:338`, which names its pattern), and vfs registers none today. At 2,500 files it saves under 2 ms, for a second way to call the engine.
- **SQLite can also do it in plain SQL**, by looking a byte up in a 128-byte constant with `instr`. It is slow for wide plans, and hard to read.
- **Binding the hashes as arrays**, so that the statement's text never changes, took 18 ms for the identifier at 2,500 files and 690 ms for 64 arms. It is rejected.
- **Cutting the trigrams a group for wide plans** is rejected too. 64 arms at 384 terms admitted 2,250 of 2,500 files, against 702.
- **The SQL must be written as one text fragment of integers, not as SQLAlchemy expressions.** EXECUTED (`run_small.py`): building and compiling 30 terms took 6.7 ms as expressions and 0.2 ms as a fragment. 504 terms took 104 ms against 1.4. That is without SQLAlchemy's statement cache, which helps only when the count of terms repeats. The values are integers the engine computed, never caller text.
- **The budget follows the test.** Today's scan statement carries `LIMIT` (READ `src/vfs/storage/backends/database/scope.py:374`). In SQL the limit counts files that pass. On the fetched path the limit must be applied after the test.

## 11. Storage on each engine

EXECUTED (`run_storage.py`): 10,000 files, 11.6 MB of bits and 26.3 MB of words. "Pages" is what one nomination touches.

| Postgres | Signatures moved out of the row | Pages touched | Nomination, ms | Read all words, ms |
|---|---|---|---|---|
| Both columns at their defaults | **1,730** | **29,295** | 30 | 56 |
| `bits` EXTERNAL | 1,730 | 29,294 | 27 | 49 |
| **`bits` MAIN, words default** | **7** | **2,720** | **7** | 65 |
| `bits` MAIN, words EXTERNAL | 7 | 2,657 | 10 | 61 |
| `bits` MAIN, words forced out at 256 bytes | 7 | 2,696 | 12 | 81 |
| Two tables | 7 | 2,165 | 7 | 60 |

- **The default is a trap.** Postgres moves the widest value out first, and in 17% of files that is the signature. Each `get_bit` then fetches it again from the side table.
- **`MAIN` fixes it.** The words leave the row first. The documentation says `MAIN` is moved out only as a last resort (READ `/home/user/postgres/doc/src/sgml/storage.sgml:492`). The 7 rows are signatures near a page's size, and they still read correctly.
- **`PLAIN` must not be used.** A signature of 9,000 bytes was refused: "row is too big: size 9056, maximum size 8160". The write would fail.
- **Compression is not a worry.** No signature was stored compressed under any setting. `MAIN` lets Postgres try once on a wide row. Its default method on this server is lz4.
- **The words need no setting.** Their default compresses them from 26.3 to 22.1 MB.
- **One row, not two tables.** A table of its own saves 20% of the pages and no measurable time, and adds a statement and an index row to each write.

| SQLite, 16 KB pages | Pages in the table | Pages a nomination reads | ms | Log bytes a new row |
|---|---|---|---|---|
| **`bits` before the words** | 2,778 | 2,498 | 13 | 25,925 |
| Words before `bits` | 2,778 | 2,778 | 10 | 25,925 |
| Two tables | 2,661 | 773 | 8 | 41,102 |

- SQLite keeps a row in its leaf page until it passes about 16 KB, so a scan of the bits reads the words' pages too. Two tables read a third of the pages and log 59% more a write.
- One row is kept. The pages are in the page cache or mapped (READ `src/vfs/storage/backends/database/dialects.py:485`), and the whole difference is about 5 ms at 10,000 files, inside the noise of this run.
- **Order matters a little and is free.** With the bits first a wide row's overflow pages are never followed.

## 12. What a write pays

| | Median file | Any file |
|---|---|---|
| Fold, µs | 4 | 35 |
| Trigrams and bits, compiled, µs | 26 | 65 |
| Signature stored, bytes | 853 | 1,153 |
| Postgres log a row, words and no bits | 1,591 | 3,279 |
| with the first round's form | 2,046 | 3,954 |
| with fixed 4,096 | 2,061 | 3,776 |
| with fixed 8,192 | 2,618 | 4,311 |
| **with 6 bits, k = 3** | **2,424** | **4,414** |
| with 8 bits, k = 3 | 2,727 | 4,791 |

EXECUTED (`run_wal.py`, `run_small.py`). The log counts only writes with no full page image. **A stored byte costs one logged byte**, and no format adds a statement or a row. On SQLite the log takes whole pages: 20.7 KB for the first round's form and 24.0 KB for the chosen one, median file, in a transaction of this row alone (EXECUTED `run_tiers.py`). The hashing itself is 4 µs for one hash and 9 µs for three (EXECUTED `formats.rs cpu`).

## 13. How the format may change

- **Any change gives a new tag, and nothing is migrated.** New code reads old rows as absent and reads those bodies. Refresh folds the old rows away. Old and new processes can run beside each other: each reads the other's rows as absent.
- **The tie to the fold table is the same idea `grep` uses today.** Its preamble compares each live generation's format number and gram half with the running code's, and refuses the call when they differ (READ `src/vfs/storage/backends/database/grep.py:205` and `:306`; `indexing.py:162`, `gram_options_digest`). A signature needs no refusal, since its fallback is always at hand.
- **The tag is a digest of its own.** The gram half also names the two caps of the index gate, which move no bit of a signature.
- **The size and k need no columns.** The size is the value's length. k is in the tag. A form in which k varies by row would need a column, and section 7 found no use for one.
- **Refused files are the exception.** No refresh folds their rows, so a change of tag leaves them absent for good. A rebuild should rewrite a refused file's row when its tag is not the running one (INFERRED).

## 14. Edges

EXECUTED (`signature.py`) unless marked.

- **Empty files and files of one or two bytes** have no trigram and store 64 zero bytes. Nothing with a plan matches them.
- **NUL bytes, control characters, Japanese, emoji and a lone surrogate** all build. Trigrams are over folded UTF-8 bytes, so one Japanese letter is one trigram.
- **Letters that fold across alphabets are safe.** The Kelvin sign and the Turkish letters go through the matcher's own fold. In all, 18,387 literals cut from 313 bodies, as written and in either case, were found by the matcher and admitted by the signature.
- **A pattern with no trigram** names no plan and never reaches the test. Neither does an inverted match: both take the scan tier over everything (READ `grep.py:280`), so the body is read as today.

## 15. At the reference deployment

INFERRED, by multiplication of the figures above. `grep` is taken as a quarter of 150,000 calls a day, 37,500.

| | First round | Fixed 4,096 | Fixed 8,192 | **6 bits, k = 3** | 8 bits, k = 3 |
|---|---|---|---|---|---|
| Per file write: stored and logged on Postgres, 100,000 a day | 69 MB | 51 MB | 102 MB | **115 MB** | 153 MB |
| Per call: read a day at 1,000 pending files | 50 GB | 131 GB | 96 GB | **46 GB** | 59 GB |
| of which bodies read for nothing | 24 GB | 112 GB | 57 GB | **3 GB** | 2 GB |
| Per call: read a day at 2,500 pending files | 131 GB | 349 GB | 256 GB | **120 GB** | 150 GB |

- 1,000 pending files is about a refresh every 5 minutes at 100,000 writes a day (READ the synthesis, section 6.7). Reading every body there is 566 GB a day.
- Halve the write row for 50,000 writes a day. Against the first round's form the choice adds 23 to 46 MB of log a day.
- **No lock is added**, and nothing here is paid per index visit or per corpus. A refresh cannot use the bits and reads bodies as before.

## 16. The recommendation

- Adopt the format of section 3: Bloom, 6 bits a distinct trigram, 3 hashes from one 64-bit multiply, rounded to 64 bits, floor 512, cap 131,072.
- Store it in the merged row, before the words, with `STORAGE MAIN` on Postgres. State the setting in the table's definition, and pin it with a test that reads the setting.
- Test 16 trigrams a group with no frequency lookup. Use SQL text on Postgres up to 512 terms and the compiled test elsewhere.
- Tag each row with the digest of its options, and treat every other tag as no row.
- Keep a row for each file the index gate refuses.

## 17. The strongest argument against

**The format is nearly a matter of taste once it scales.** At 2,500 pending files the first round's form, 4 bits and 8 bits all stand within 3 ms of the chosen one on Postgres, and within 1 ms on SQLite. Most of a `grep`'s time is spent on bodies that do hold the text. The first round's form stores 40% less. On total bytes the 4-bit form is lower, and so is the xor filter. The 6-bit choice buys its margin on Postgres with 460 more bytes in every row of a tier that every call scans, and on SQLite at 25,000 files it is no faster.

The reply is in three parts. The chosen form has the best worst case of the forms SQL can test, and the shares of the mix are assumed, so the worst case is the safer guide. Its advantage is bodies that do not cross the wire, and these runs had no network, which hides most of it. And it is simpler than the first round's in one way that lasts: no size column, no power of two, no frequency lookup. If a later measurement favours 4 bits, the change is one constant and a new tag.

**What is not a matter of taste** is a fixed size against a scaled one, and `MAIN` against the default.

## 18. Rejected

| Rejected | Why |
|---|---|
| Fixed 4,096 bits | 2.7 times the bytes read; fills on files over 10 KB |
| Fixed 8,192 bits | 2.0 times the bytes read |
| One hash, 2.5 bits, power of two | six times the false candidates; a size column |
| 4 bits, 3 hashes | 2.7 times the false candidates; a worse worst class. The nearest rival |
| 8 bits and more | 26% more bytes for 50 false candidates fewer in 25,000 |
| Xor and binary fuse filters | a seed a row, so no fixed numbers in SQL; at least five times the build CPU |
| Sorted fingerprints | must be decoded from the start |
| Blocked Bloom | solves a cost a 1 KB filter does not have |
| Bits in a table of their own | more log and a second statement, for no measured time |
| Column storage left at its default, or `PLAIN` | ten times the pages; or a refused write |

## 19. Not checked

- What agents really grep for. The classes are drawn from real text and their shares are assumed.
- A network between vfs and Postgres, and Postgres on a disk. Its data was in memory.
- Postgres 15 to 18. The default compression method may differ there, which touches the words and not the bits.
- The real `grep`, with its rights, globs and scopes, and the real write path. That is study 10's.
- The compiled test through pyo3. It was called through ctypes, which joins the rows into one buffer first.
- The point between 222 and 2,022 terms where SQL stops winning on Postgres.
- SQLAlchemy's cost with its statement cache warm, and Postgres's own cost of preparing a new text under a driver that caches statements.
- Postgres's `bit` type with a mask, for a fixed size.
- Leaving out trigrams that nearly every file holds. It would save bytes and need a list both sides share.
- A real estate of rendered PDFs and office files. The prose here is Markdown, text, SGML and HTML, a fifth of the files.
- The compression of signatures across rows.
- The papers on xor and binary fuse filters were not opened during the study. Both filters were written from their well-known published construction, and the measured rates agree with the published ones.
