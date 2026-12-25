# What a whole call and a large page cost

The output of [what_a_whole_call_and_a_large_page_cost.py](what_a_whole_call_and_a_large_page_cost.py), run on 2026-12-25 at `0b0dbfda`. Postgres is 16.16 and SQLite is 3.55.0. The work on Postgres is entry rows visited, a bitmap's counted once, and then blocks touched. On SQLite it is steps, to the nearest 20. The state `young` is a store analyzed when it held its folders alone, `before` one analyzed before its deletes, and `after` one analyzed last. The word `pieces` means that the ranges are sent as values where the statement would read the grants, and `no-order` that the `LATERAL` select of a range has no order. On SQLite the first two calls of a store count one more statement where they open a connection. A whole call in pages of 10,000 is the read the amendment after round 1 had.

## A whole call and a page, by engine and statistics

| engine | statistics | granted folders | files a part | call | read | rows | statements | work | indexes read |
|---|---|---|---|---|---|---|---|---|---|
| pg | never | 40 | 16000 | system /open | whole, one statement | 16000 | 1 | (16000, 16082) | live_path |
| pg | never | 40 | 16000 | system /open | whole, in pages of 10,000 | 16000 | 2 | (16000, 16085) | |
| pg | never | 40 | 16000 | system /open | a page of 1001 | 1001 | 1 | (1001, 1009) | live_path |
| pg | never | 40 | 16000 | system /open | a page of 10001 | 10001 | 1 | (10001, 10052) | live_path |
| pg | never | 40 | 16000 | system / | whole, one statement | 64044 | 1 | (64044, 63028) | live_path |
| pg | never | 40 | 16000 | system / | whole, in pages of 10,000 | 64044 | 7 | (64044, 63046) | |
| pg | never | 40 | 16000 | system / | a page of 1001 | 1001 | 1 | (1001, 1011) | live_path |
| pg | never | 40 | 16000 | system / | a page of 10001 | 10001 | 1 | (10001, 10049) | live_path |
| pg | never | 40 | 16000 | ann /g | whole, one statement | 16040 | 1 | (16000, 15267) | live_everyone_path live_owner_path live_path |
| pg | never | 40 | 16000 | ann /g | whole, in pages of 10,000 | 16040 | 2 | (22080, 21326) | |
| pg | never | 40 | 16000 | ann /g | a page of 1001 | 1001 | 1 | (16000, 15267) | live_everyone_path live_owner_path live_path |
| pg | never | 40 | 16000 | ann /g | a page of 10001 | 10001 | 1 | (16000, 15267) | live_everyone_path live_owner_path live_path |
| pg | never | 40 | 16000 | ann /open | whole, one statement | 16000 | 1 | (16000, 16208) | live_everyone_path live_owner_path live_path |
| pg | never | 40 | 16000 | ann /open | whole, in pages of 10,000 | 16000 | 2 | (16000, 16337) | |
| pg | never | 40 | 16000 | ann /open | a page of 1001 | 1001 | 1 | (1001, 1134) | live_everyone_path live_owner_path live_path |
| pg | never | 40 | 16000 | ann /open | a page of 10001 | 10001 | 1 | (10001, 10172) | live_everyone_path live_owner_path live_path |
| pg | never | 40 | 16000 | ann /own | whole, one statement | 16000 | 1 | (16000, 16097) | live_everyone_path live_owner_path live_path |
| pg | never | 40 | 16000 | ann /own | whole, in pages of 10,000 | 16000 | 2 | (16000, 16120) | |
| pg | never | 40 | 16000 | ann /own | a page of 1001 | 1001 | 1 | (1001, 1028) | live_everyone_path live_owner_path live_path |
| pg | never | 40 | 16000 | ann /own | a page of 10001 | 10001 | 1 | (10001, 10067) | live_everyone_path live_owner_path live_path |
| pg | never | 40 | 16000 | ann / | whole, one statement | 48041 | 1 | (48001, 47209) | live_everyone_path live_owner_path live_path |
| pg | never | 40 | 16000 | ann / | whole, in pages of 10,000 | 48041 | 5 | (102162, 102126) | |
| pg | never | 40 | 16000 | ann / | a page of 1001 | 1001 | 1 | (18002, 17065) | live_everyone_path live_owner_path live_path |
| pg | never | 40 | 16000 | ann / | a page of 10001 | 10001 | 1 | (36002, 35142) | live_everyone_path live_owner_path live_path |
| pg | young | 40 | 16000 | system /open | whole, one statement | 16000 | 1 | (16000, 16082) | live_path |
| pg | young | 40 | 16000 | system /open | whole, in pages of 10,000 | 16000 | 2 | (16000, 16085) | |
| pg | young | 40 | 16000 | system /open | a page of 1001 | 1001 | 1 | (1001, 1011) | live_path |
| pg | young | 40 | 16000 | system /open | a page of 10001 | 10001 | 1 | (10001, 10055) | live_path |
| pg | young | 40 | 16000 | system / | whole, one statement | 64044 | 1 | (64044, 63046) | live_path |
| pg | young | 40 | 16000 | system / | whole, in pages of 10,000 | 64044 | 7 | (64044, 63064) | |
| pg | young | 40 | 16000 | system / | a page of 1001 | 1001 | 1 | (1001, 1010) | live_path |
| pg | young | 40 | 16000 | system / | a page of 10001 | 10001 | 1 | (10001, 10045) | live_path |
| pg | young | 40 | 16000 | ann /g | whole, one statement | 16040 | 1 | (16000, 15285) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | young | 40 | 16000 | ann /g | whole, in pages of 10,000 | 16040 | 2 | (22080, 21320) | |
| pg | young | 40 | 16000 | ann /g | a page of 1001 | 1001 | 1 | (16000, 15283) | live_everyone_path live_owner_path live_path |
| pg | young | 40 | 16000 | ann /g | a page of 10001 | 10001 | 1 | (16000, 15283) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | young | 40 | 16000 | ann /open | whole, one statement | 16000 | 1 | (16000, 753) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | young | 40 | 16000 | ann /open | whole, in pages of 10,000 | 16000 | 2 | (22000, 1444) | |
| pg | young | 40 | 16000 | ann /open | a page of 1001 | 1001 | 1 | (1001, 1134) | live_everyone_path live_owner_path live_path |
| pg | young | 40 | 16000 | ann /open | a page of 10001 | 10001 | 1 | (16000, 753) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | young | 40 | 16000 | ann /own | whole, one statement | 16000 | 1 | (16000, 647) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | young | 40 | 16000 | ann /own | whole, in pages of 10,000 | 16000 | 2 | (22000, 1228) | |
| pg | young | 40 | 16000 | ann /own | a page of 1001 | 1001 | 1 | (1001, 1027) | live_everyone_path live_owner_path live_path |
| pg | young | 40 | 16000 | ann /own | a page of 10001 | 10001 | 1 | (16000, 647) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | young | 40 | 16000 | ann / | whole, one statement | 48041 | 1 | (48001, 16332) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | young | 40 | 16000 | ann / | whole, in pages of 10,000 | 48041 | 5 | (140205, 27139) | |
| pg | young | 40 | 16000 | ann / | a page of 1001 | 1001 | 1 | (18002, 17084) | live_everyone_path live_owner_path live_path |
| pg | young | 40 | 16000 | ann / | a page of 10001 | 10001 | 1 | (48001, 16324) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | before | 40 | 16000 | system /open | whole, one statement | 16000 | 1 | (16000, 627) | Bitmap Heap Scan live_path |
| pg | before | 40 | 16000 | system /open | whole, in pages of 10,000 | 16000 | 2 | (22000, 1187) | |
| pg | before | 40 | 16000 | system /open | a page of 1001 | 1001 | 1 | (1001, 1008) | live_path |
| pg | before | 40 | 16000 | system /open | a page of 10001 | 10001 | 1 | (16000, 627) | Bitmap Heap Scan live_path |
| pg | before | 40 | 16000 | system / | whole, one statement | 64044 | 1 | (70045, 2277) | Seq Scan |
| pg | before | 40 | 16000 | system / | whole, in pages of 10,000 | 64044 | 7 | (68088, 50095) | |
| pg | before | 40 | 16000 | system / | a page of 1001 | 1001 | 1 | (1001, 1010) | live_path |
| pg | before | 40 | 16000 | system / | a page of 10001 | 10001 | 1 | (10001, 10046) | live_path |
| pg | before | 40 | 16000 | ann /g | whole, one statement | 16040 | 1 | (16000, 1198) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | before | 40 | 16000 | ann /g | whole, in pages of 10,000 | 16040 | 2 | (22080, 1956) | |
| pg | before | 40 | 16000 | ann /g | a page of 1001 | 1001 | 1 | (16000, 1196) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | before | 40 | 16000 | ann /g | a page of 10001 | 10001 | 1 | (16000, 1196) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | before | 40 | 16000 | ann /open | whole, one statement | 16000 | 1 | (16000, 751) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | before | 40 | 16000 | ann /open | whole, in pages of 10,000 | 16000 | 2 | (22000, 1441) | |
| pg | before | 40 | 16000 | ann /open | a page of 1001 | 1001 | 1 | (1001, 1131) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | before | 40 | 16000 | ann /open | a page of 10001 | 10001 | 1 | (16000, 751) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | before | 40 | 16000 | ann /own | whole, one statement | 16000 | 1 | (16000, 648) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | before | 40 | 16000 | ann /own | whole, in pages of 10,000 | 16000 | 2 | (22000, 1231) | |
| pg | before | 40 | 16000 | ann /own | a page of 1001 | 1001 | 1 | (1001, 1027) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | before | 40 | 16000 | ann /own | a page of 10001 | 10001 | 1 | (16000, 648) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | before | 40 | 16000 | ann / | whole, one statement | 48041 | 1 | (48001, 2244) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | before | 40 | 16000 | ann / | whole, in pages of 10,000 | 48041 | 5 | (140205, 7770) | |
| pg | before | 40 | 16000 | ann / | a page of 1001 | 1001 | 1 | (18002, 2994) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | before | 40 | 16000 | ann / | a page of 10001 | 10001 | 1 | (48001, 2236) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | after | 40 | 16000 | system /open | whole, one statement | 16000 | 1 | (16000, 627) | Bitmap Heap Scan live_path |
| pg | after | 40 | 16000 | system /open | whole, in pages of 10,000 | 16000 | 2 | (22000, 1187) | |
| pg | after | 40 | 16000 | system /open | a page of 1001 | 1001 | 1 | (1001, 1008) | live_path |
| pg | after | 40 | 16000 | system /open | a page of 10001 | 10001 | 1 | (16000, 627) | Bitmap Heap Scan live_path |
| pg | after | 40 | 16000 | system / | whole, one statement | 64044 | 1 | (70045, 2277) | Seq Scan |
| pg | after | 40 | 16000 | system / | whole, in pages of 10,000 | 64044 | 7 | (68088, 50098) | |
| pg | after | 40 | 16000 | system / | a page of 1001 | 1001 | 1 | (1001, 1011) | live_path |
| pg | after | 40 | 16000 | system / | a page of 10001 | 10001 | 1 | (10001, 10050) | live_path |
| pg | after | 40 | 16000 | ann /g | whole, one statement | 16040 | 1 | (16000, 1189) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | after | 40 | 16000 | ann /g | whole, in pages of 10,000 | 16040 | 2 | (22080, 1941) | |
| pg | after | 40 | 16000 | ann /g | a page of 1001 | 1001 | 1 | (16000, 1187) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | after | 40 | 16000 | ann /g | a page of 10001 | 10001 | 1 | (16000, 1187) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | after | 40 | 16000 | ann /open | whole, one statement | 16000 | 1 | (16000, 751) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | after | 40 | 16000 | ann /open | whole, in pages of 10,000 | 16000 | 2 | (22000, 1441) | |
| pg | after | 40 | 16000 | ann /open | a page of 1001 | 1001 | 1 | (1001, 1131) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | after | 40 | 16000 | ann /open | a page of 10001 | 10001 | 1 | (16000, 751) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | after | 40 | 16000 | ann /own | whole, one statement | 16000 | 1 | (16000, 647) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | after | 40 | 16000 | ann /own | whole, in pages of 10,000 | 16000 | 2 | (22000, 1229) | |
| pg | after | 40 | 16000 | ann /own | a page of 1001 | 1001 | 1 | (1001, 1025) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | after | 40 | 16000 | ann /own | a page of 10001 | 10001 | 1 | (16000, 647) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | after | 40 | 16000 | ann / | whole, one statement | 48041 | 1 | (48001, 2228) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | after | 40 | 16000 | ann / | whole, in pages of 10,000 | 48041 | 5 | (140205, 7749) | |
| pg | after | 40 | 16000 | ann / | a page of 1001 | 1001 | 1 | (18002, 2983) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | after | 40 | 16000 | ann / | a page of 10001 | 10001 | 1 | (48001, 2226) | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| pg | after | 40, pieces | 16000 | system /open | whole, one statement | 16000 | 1 | (16000, 629) | Bitmap Heap Scan live_path |
| pg | after | 40, pieces | 16000 | system /open | whole, in pages of 10,000 | 16000 | 2 | (22000, 1189) | |
| pg | after | 40, pieces | 16000 | system /open | a page of 1001 | 1001 | 1 | (1001, 1011) | live_path |
| pg | after | 40, pieces | 16000 | system /open | a page of 10001 | 10001 | 1 | (16000, 629) | Bitmap Heap Scan live_path |
| pg | after | 40, pieces | 16000 | system / | whole, one statement | 64044 | 1 | (70045, 2276) | Seq Scan |
| pg | after | 40, pieces | 16000 | system / | whole, in pages of 10,000 | 64044 | 7 | (68088, 50123) | |
| pg | after | 40, pieces | 16000 | system / | a page of 1001 | 1001 | 1 | (1001, 1011) | live_path |
| pg | after | 40, pieces | 16000 | system / | a page of 10001 | 10001 | 1 | (10001, 10048) | live_path |
| pg | after | 40, pieces | 16000 | ann /g | whole, one statement | 16040 | 1 | (16040, 1174) | Bitmap Heap Scan live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| pg | after | 40, pieces | 16000 | ann /g | whole, in pages of 10,000 | 16040 | 2 | (22087, 1777) | |
| pg | after | 40, pieces | 16000 | ann /g | a page of 1001 | 1001 | 1 | (16040, 1165) | Bitmap Heap Scan live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| pg | after | 40, pieces | 16000 | ann /g | a page of 10001 | 10001 | 1 | (16040, 1173) | Bitmap Heap Scan live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| pg | after | 40, pieces | 16000 | ann /open | whole, one statement | 16000 | 1 | (16000, 774) | Bitmap Heap Scan live_everyone_path live_owner_path |
| pg | after | 40, pieces | 16000 | ann /open | whole, in pages of 10,000 | 16000 | 2 | (22000, 1437) | |
| pg | after | 40, pieces | 16000 | ann /open | a page of 1001 | 1001 | 1 | (1001, 1131) | live_everyone_path live_owner_path |
| pg | after | 40, pieces | 16000 | ann /open | a page of 10001 | 10001 | 1 | (16000, 750) | Bitmap Heap Scan live_everyone_path live_owner_path |
| pg | after | 40, pieces | 16000 | ann /own | whole, one statement | 16000 | 1 | (16000, 667) | Bitmap Heap Scan live_everyone_path live_owner_path |
| pg | after | 40, pieces | 16000 | ann /own | whole, in pages of 10,000 | 16000 | 2 | (22000, 1221) | |
| pg | after | 40, pieces | 16000 | ann /own | a page of 1001 | 1001 | 1 | (1001, 1022) | live_everyone_path live_owner_path |
| pg | after | 40, pieces | 16000 | ann /own | a page of 10001 | 10001 | 1 | (16000, 643) | Bitmap Heap Scan live_everyone_path live_owner_path |
| pg | after | 40, pieces | 16000 | ann / | whole, one statement | 48041 | 1 | (48041, 2215) | Bitmap Heap Scan live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| pg | after | 40, pieces | 16000 | ann / | whole, in pages of 10,000 | 48041 | 5 | (140212, 6865) | |
| pg | after | 40, pieces | 16000 | ann / | a page of 1001 | 1001 | 1 | (18042, 2965) | Bitmap Heap Scan live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| pg | after | 40, pieces | 16000 | ann / | a page of 10001 | 10001 | 1 | (48041, 2214) | Bitmap Heap Scan live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |

## The same on SQLite

| engine | statistics | granted folders | files a part | call | read | rows | statements | work | indexes read |
|---|---|---|---|---|---|---|---|---|---|
| sqlite | never | 40 | 16000 | system /open | whole, one statement | 16000 | 2 | (224340,) |  |
| sqlite | never | 40 | 16000 | system /open | whole, in pages of 10,000 | 16000 | 3 | (416400,) | |
| sqlite | never | 40 | 16000 | system /open | a page of 1001 | 1001 | 1 | (26400,) |  |
| sqlite | never | 40 | 16000 | system /open | a page of 10001 | 10001 | 1 | (260420,) |  |
| sqlite | never | 40 | 16000 | system / | whole, one statement | 64044 | 2 | (896980,) |  |
| sqlite | never | 40 | 16000 | system / | whole, in pages of 10,000 | 64044 | 8 | (1665660,) | |
| sqlite | never | 40 | 16000 | system / | a page of 1001 | 1001 | 1 | (26420,) |  |
| sqlite | never | 40 | 16000 | system / | a page of 10001 | 10001 | 1 | (260420,) |  |
| sqlite | never | 40 | 16000 | ann /g | whole, one statement | 16040 | 1 | (706240,) |  |
| sqlite | never | 40 | 16000 | ann /g | whole, in pages of 10,000 | 16040 | 2 | (1265920,) | |
| sqlite | never | 40 | 16000 | ann /g | a page of 1001 | 1001 | 1 | (579060,) |  |
| sqlite | never | 40 | 16000 | ann /g | a page of 10001 | 10001 | 1 | (866840,) |  |
| sqlite | never | 40 | 16000 | ann /open | whole, one statement | 16000 | 1 | (496540,) |  |
| sqlite | never | 40 | 16000 | ann /open | whole, in pages of 10,000 | 16000 | 2 | (864960,) | |
| sqlite | never | 40 | 16000 | ann /open | a page of 1001 | 1001 | 1 | (54620,) |  |
| sqlite | never | 40 | 16000 | ann /open | a page of 10001 | 10001 | 1 | (540440,) |  |
| sqlite | never | 40 | 16000 | ann /own | whole, one statement | 16000 | 1 | (448120,) |  |
| sqlite | never | 40 | 16000 | ann /own | whole, in pages of 10,000 | 16000 | 2 | (800760,) | |
| sqlite | never | 40 | 16000 | ann /own | a page of 1001 | 1001 | 1 | (50440,) |  |
| sqlite | never | 40 | 16000 | ann /own | a page of 10001 | 10001 | 1 | (500440,) |  |
| sqlite | never | 40 | 16000 | ann / | whole, one statement | 48041 | 1 | (2722240,) |  |
| sqlite | never | 40 | 16000 | ann / | whole, in pages of 10,000 | 48041 | 5 | (5581660,) | |
| sqlite | never | 40 | 16000 | ann / | a page of 1001 | 1001 | 1 | (696360,) |  |
| sqlite | never | 40 | 16000 | ann / | a page of 10001 | 10001 | 1 | (2037320,) |  |
| sqlite | after | 40 | 16000 | system /open | whole, one statement | 16000 | 2 | (224760,) |  |
| sqlite | after | 40 | 16000 | system /open | whole, in pages of 10,000 | 16000 | 3 | (416820,) | |
| sqlite | after | 40 | 16000 | system /open | a page of 1001 | 1001 | 1 | (26420,) |  |
| sqlite | after | 40 | 16000 | system /open | a page of 10001 | 10001 | 1 | (260440,) |  |
| sqlite | after | 40 | 16000 | system / | whole, one statement | 64044 | 2 | (897040,) |  |
| sqlite | after | 40 | 16000 | system / | whole, in pages of 10,000 | 64044 | 8 | (1665720,) | |
| sqlite | after | 40 | 16000 | system / | a page of 1001 | 1001 | 1 | (26440,) |  |
| sqlite | after | 40 | 16000 | system / | a page of 10001 | 10001 | 1 | (260440,) |  |
| sqlite | after | 40 | 16000 | ann /g | whole, one statement | 16040 | 1 | (706240,) |  |
| sqlite | after | 40 | 16000 | ann /g | whole, in pages of 10,000 | 16040 | 2 | (1265920,) | |
| sqlite | after | 40 | 16000 | ann /g | a page of 1001 | 1001 | 1 | (579060,) |  |
| sqlite | after | 40 | 16000 | ann /g | a page of 10001 | 10001 | 1 | (866840,) |  |
| sqlite | after | 40 | 16000 | ann /open | whole, one statement | 16000 | 1 | (496540,) |  |
| sqlite | after | 40 | 16000 | ann /open | whole, in pages of 10,000 | 16000 | 2 | (864960,) | |
| sqlite | after | 40 | 16000 | ann /open | a page of 1001 | 1001 | 1 | (54620,) |  |
| sqlite | after | 40 | 16000 | ann /open | a page of 10001 | 10001 | 1 | (540440,) |  |
| sqlite | after | 40 | 16000 | ann /own | whole, one statement | 16000 | 1 | (448120,) |  |
| sqlite | after | 40 | 16000 | ann /own | whole, in pages of 10,000 | 16000 | 2 | (800760,) | |
| sqlite | after | 40 | 16000 | ann /own | a page of 1001 | 1001 | 1 | (50440,) |  |
| sqlite | after | 40 | 16000 | ann /own | a page of 10001 | 10001 | 1 | (500440,) |  |
| sqlite | after | 40 | 16000 | ann / | whole, one statement | 48041 | 1 | (2722240,) |  |
| sqlite | after | 40 | 16000 | ann / | whole, in pages of 10,000 | 48041 | 5 | (5581660,) | |
| sqlite | after | 40 | 16000 | ann / | a page of 1001 | 1001 | 1 | (696360,) |  |
| sqlite | after | 40 | 16000 | ann / | a page of 10001 | 10001 | 1 | (2037320,) |  |
| sqlite | after | 40 | 32000 | system /open | whole, one statement | 32000 | 2 | (448760,) |  |
| sqlite | after | 40 | 32000 | system /open | whole, in pages of 10,000 | 32000 | 5 | (832860,) | |
| sqlite | after | 40 | 32000 | system /open | a page of 1001 | 1001 | 1 | (26420,) |  |
| sqlite | after | 40 | 32000 | system /open | a page of 10001 | 10001 | 1 | (260420,) |  |
| sqlite | after | 40 | 32000 | system / | whole, one statement | 128044 | 2 | (1793040,) |  |
| sqlite | after | 40 | 32000 | system / | whole, in pages of 10,000 | 128044 | 14 | (3329880,) | |
| sqlite | after | 40 | 32000 | system / | a page of 1001 | 1001 | 1 | (26440,) |  |
| sqlite | after | 40 | 32000 | system / | a page of 10001 | 10001 | 1 | (260440,) |  |
| sqlite | after | 40 | 32000 | ann /g | whole, one statement | 32040 | 1 | (1409440,) |  |
| sqlite | after | 40 | 32000 | ann /g | whole, in pages of 10,000 | 32040 | 4 | (3345240,) | |
| sqlite | after | 40 | 32000 | ann /g | a page of 1001 | 1001 | 1 | (1123060,) |  |
| sqlite | after | 40 | 32000 | ann /g | a page of 10001 | 10001 | 1 | (1410840,) |  |
| sqlite | after | 40 | 32000 | ann /open | whole, one statement | 32000 | 1 | (992540,) |  |
| sqlite | after | 40 | 32000 | ann /open | whole, in pages of 10,000 | 32000 | 4 | (1729720,) | |
| sqlite | after | 40 | 32000 | ann /open | a page of 1001 | 1001 | 1 | (54620,) |  |
| sqlite | after | 40 | 32000 | ann /open | a page of 10001 | 10001 | 1 | (540420,) |  |
| sqlite | after | 40 | 32000 | ann /own | whole, one statement | 32000 | 1 | (896120,) |  |
| sqlite | after | 40 | 32000 | ann /own | whole, in pages of 10,000 | 32000 | 4 | (1601540,) | |
| sqlite | after | 40 | 32000 | ann /own | a page of 1001 | 1001 | 1 | (50440,) |  |
| sqlite | after | 40 | 32000 | ann /own | a page of 10001 | 10001 | 1 | (500420,) |  |
| sqlite | after | 40 | 32000 | ann / | whole, one statement | 96041 | 1 | (5441440,) |  |
| sqlite | after | 40 | 32000 | ann / | whole, in pages of 10,000 | 96041 | 10 | (11633340,) | |
| sqlite | after | 40 | 32000 | ann / | a page of 1001 | 1001 | 1 | (1240360,) |  |
| sqlite | after | 40 | 32000 | ann / | a page of 10001 | 10001 | 1 | (2581340,) |  |

## One granted folder, for a page of 1,001 rows at two sizes

| engine | statistics | granted folders | files a part | call | read | rows | statements | work | indexes read |
|---|---|---|---|---|---|---|---|---|---|
| pg | after | 1 | 8000 | system /open | whole, one statement | 8000 | 1 | (8000, 317) | Bitmap Heap Scan live_path |
| pg | after | 1 | 8000 | system /open | whole, in pages of 10,000 | 8000 | 1 | (8000, 317) | |
| pg | after | 1 | 8000 | system /open | a page of 1001 | 1001 | 1 | (1001, 1008) | live_path |
| pg | after | 1 | 8000 | system /open | a page of 10001 | 8000 | 1 | (8000, 317) | Bitmap Heap Scan live_path |
| pg | after | 1 | 8000 | system / | whole, one statement | 32005 | 1 | (38006, 1242) | Seq Scan |
| pg | after | 1 | 8000 | system / | whole, in pages of 10,000 | 32005 | 4 | (34010, 20943) | |
| pg | after | 1 | 8000 | system / | a page of 1001 | 1001 | 1 | (1001, 1008) | live_path |
| pg | after | 1 | 8000 | system / | a page of 10001 | 10001 | 1 | (10001, 10033) | live_path |
| pg | after | 1 | 8000 | ann /g | whole, one statement | 8001 | 1 | (8001, 428) | Bitmap Heap Scan live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| pg | after | 1 | 8000 | ann /g | whole, in pages of 10,000 | 8001 | 1 | (8001, 428) | |
| pg | after | 1 | 8000 | ann /g | a page of 1001 | 1001 | 1 | (1002, 1121) | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| pg | after | 1 | 8000 | ann /g | a page of 10001 | 8001 | 1 | (8001, 427) | Bitmap Heap Scan live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| pg | after | 1 | 8000 | ann /open | whole, one statement | 8000 | 1 | (8000, 393) | Bitmap Heap Scan live_everyone_path live_owner_path |
| pg | after | 1 | 8000 | ann /open | whole, in pages of 10,000 | 8000 | 1 | (8000, 369) | |
| pg | after | 1 | 8000 | ann /open | a page of 1001 | 1001 | 1 | (1001, 1067) | live_everyone_path live_owner_path |
| pg | after | 1 | 8000 | ann /open | a page of 10001 | 8000 | 1 | (8000, 369) | Bitmap Heap Scan live_everyone_path live_owner_path |
| pg | after | 1 | 8000 | ann /own | whole, one statement | 8000 | 1 | (8000, 347) | Bitmap Heap Scan live_everyone_path live_owner_path |
| pg | after | 1 | 8000 | ann /own | whole, in pages of 10,000 | 8000 | 1 | (8000, 323) | |
| pg | after | 1 | 8000 | ann /own | a page of 1001 | 1001 | 1 | (1001, 1020) | live_everyone_path live_owner_path |
| pg | after | 1 | 8000 | ann /own | a page of 10001 | 8000 | 1 | (8000, 323) | Bitmap Heap Scan live_everyone_path live_owner_path |
| pg | after | 1 | 8000 | ann / | whole, one statement | 24002 | 1 | (24002, 949) | Bitmap Heap Scan live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| pg | after | 1 | 8000 | ann / | whole, in pages of 10,000 | 24002 | 3 | (42006, 1865) | |
| pg | after | 1 | 8000 | ann / | a page of 1001 | 1001 | 1 | (3004, 3036) | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| pg | after | 1 | 8000 | ann / | a page of 10001 | 10001 | 1 | (24002, 948) | Bitmap Heap Scan live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| pg | after | 1 | 24000 | system /open | whole, one statement | 24000 | 1 | (24000, 934) | Bitmap Heap Scan live_path |
| pg | after | 1 | 24000 | system /open | whole, in pages of 10,000 | 24000 | 3 | (28000, 11721) | |
| pg | after | 1 | 24000 | system /open | a page of 1001 | 1001 | 1 | (1001, 1010) | live_path |
| pg | after | 1 | 24000 | system /open | a page of 10001 | 10001 | 1 | (10001, 10054) | live_path |
| pg | after | 1 | 24000 | system / | whole, one statement | 96005 | 1 | (102006, 3307) | Seq Scan |
| pg | after | 1 | 24000 | system / | whole, in pages of 10,000 | 96005 | 10 | (102010, 82137) | |
| pg | after | 1 | 24000 | system / | a page of 1001 | 1001 | 1 | (1001, 1011) | live_path |
| pg | after | 1 | 24000 | system / | a page of 10001 | 10001 | 1 | (10001, 10055) | live_path |
| pg | after | 1 | 24000 | ann /g | whole, one statement | 24001 | 1 | (24001, 1265) | Bitmap Heap Scan live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| pg | after | 1 | 24000 | ann /g | whole, in pages of 10,000 | 24001 | 3 | (28003, 12695) | |
| pg | after | 1 | 24000 | ann /g | a page of 1001 | 1001 | 1 | (1002, 1333) | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| pg | after | 1 | 24000 | ann /g | a page of 10001 | 10001 | 1 | (10002, 10375) | Bitmap Heap Scan live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| pg | after | 1 | 24000 | ann /open | whole, one statement | 24000 | 1 | (24000, 1123) | Bitmap Heap Scan live_everyone_path live_owner_path |
| pg | after | 1 | 24000 | ann /open | whole, in pages of 10,000 | 24000 | 3 | (42000, 3097) | |
| pg | after | 1 | 24000 | ann /open | a page of 1001 | 1001 | 1 | (1001, 1174) | live_everyone_path live_owner_path |
| pg | after | 1 | 24000 | ann /open | a page of 10001 | 10001 | 1 | (24000, 1099) | Bitmap Heap Scan live_everyone_path live_owner_path |
| pg | after | 1 | 24000 | ann /own | whole, one statement | 24000 | 1 | (24000, 971) | Bitmap Heap Scan live_everyone_path live_owner_path |
| pg | after | 1 | 24000 | ann /own | whole, in pages of 10,000 | 24000 | 3 | (42000, 2657) | |
| pg | after | 1 | 24000 | ann /own | a page of 1001 | 1001 | 1 | (1001, 1025) | live_everyone_path live_owner_path |
| pg | after | 1 | 24000 | ann /own | a page of 10001 | 10001 | 1 | (24000, 947) | Bitmap Heap Scan live_everyone_path live_owner_path |
| pg | after | 1 | 24000 | ann / | whole, one statement | 72002 | 1 | (72002, 2824) | Bitmap Heap Scan live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| pg | after | 1 | 24000 | ann / | whole, in pages of 10,000 | 72002 | 8 | (282016, 23565) | |
| pg | after | 1 | 24000 | ann / | a page of 1001 | 1001 | 1 | (3004, 3044) | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| pg | after | 1 | 24000 | ann / | a page of 10001 | 10001 | 1 | (58003, 11934) | Bitmap Heap Scan live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| pg | young | 1 | 24000 | system /open | whole, one statement | 24000 | 1 | (24000, 24119) | live_path |
| pg | young | 1 | 24000 | system /open | whole, in pages of 10,000 | 24000 | 3 | (24000, 24125) | |
| pg | young | 1 | 24000 | system /open | a page of 1001 | 1001 | 1 | (1001, 1010) | live_path |
| pg | young | 1 | 24000 | system /open | a page of 10001 | 10001 | 1 | (10001, 10054) | live_path |
| pg | young | 1 | 24000 | system / | whole, one statement | 96005 | 1 | (96005, 96495) | live_path |
| pg | young | 1 | 24000 | system / | whole, in pages of 10,000 | 96005 | 10 | (372023, 76288) | |
| pg | young | 1 | 24000 | system / | a page of 1001 | 1001 | 1 | (1001, 1011) | live_path |
| pg | young | 1 | 24000 | system / | a page of 10001 | 10001 | 1 | (10001, 10055) | live_path |
| pg | young | 1 | 24000 | ann /g | whole, one statement | 24001 | 1 | (636037, 43969) | Seq Scan live_path uq_vfs_entries_path_generation |
| pg | young | 1 | 24000 | ann /g | whole, in pages of 10,000 | 24001 | 3 | (1860110, 83660) | |
| pg | young | 1 | 24000 | ann /g | a page of 1001 | 1001 | 1 | (1002, 1333) | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| pg | young | 1 | 24000 | ann /g | a page of 10001 | 10001 | 1 | (622038, 29896) | Seq Scan live_path uq_vfs_entries_path_generation |
| pg | young | 1 | 24000 | ann /open | whole, one statement | 24000 | 1 | (612036, 19872) | Seq Scan |
| pg | young | 1 | 24000 | ann /open | whole, in pages of 10,000 | 24000 | 3 | (1836108, 59526) | |
| pg | young | 1 | 24000 | ann /open | a page of 1001 | 1001 | 1 | (1001, 1174) | live_everyone_path live_owner_path |
| pg | young | 1 | 24000 | ann /open | a page of 10001 | 10001 | 1 | (612036, 19842) | Seq Scan |
| pg | young | 1 | 24000 | ann /own | whole, one statement | 24000 | 1 | (612036, 19872) | Seq Scan |
| pg | young | 1 | 24000 | ann /own | whole, in pages of 10,000 | 24000 | 3 | (1836108, 59526) | |
| pg | young | 1 | 24000 | ann /own | a page of 1001 | 1001 | 1 | (1001, 1025) | live_everyone_path live_owner_path |
| pg | young | 1 | 24000 | ann /own | a page of 10001 | 10001 | 1 | (612036, 19842) | Seq Scan |
| pg | young | 1 | 24000 | ann / | whole, one statement | 72002 | 1 | (636037, 43969) | Seq Scan live_path uq_vfs_entries_path_generation |
| pg | young | 1 | 24000 | ann / | whole, in pages of 10,000 | 72002 | 8 | (4920290, 182882) | |
| pg | young | 1 | 24000 | ann / | a page of 1001 | 1001 | 1 | (3004, 3044) | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| pg | young | 1 | 24000 | ann / | a page of 10001 | 10001 | 1 | (622038, 29896) | Seq Scan live_path uq_vfs_entries_path_generation |
| sqlite | after | 1 | 8000 | system /open | whole, one statement | 8000 | 2 | (112760,) |  |
| sqlite | after | 1 | 8000 | system /open | whole, in pages of 10,000 | 8000 | 2 | (208800,) | |
| sqlite | after | 1 | 8000 | system /open | a page of 1001 | 1001 | 1 | (26420,) |  |
| sqlite | after | 1 | 8000 | system /open | a page of 10001 | 8000 | 1 | (208420,) |  |
| sqlite | after | 1 | 8000 | system / | whole, one statement | 32005 | 2 | (448500,) |  |
| sqlite | after | 1 | 8000 | system / | whole, in pages of 10,000 | 32005 | 5 | (832620,) | |
| sqlite | after | 1 | 8000 | system / | a page of 1001 | 1001 | 1 | (26440,) |  |
| sqlite | after | 1 | 8000 | system / | a page of 10001 | 10001 | 1 | (260440,) |  |
| sqlite | after | 1 | 8000 | ann /g | whole, one statement | 8001 | 1 | (272720,) |  |
| sqlite | after | 1 | 8000 | ann /g | whole, in pages of 10,000 | 8001 | 1 | (456780,) | |
| sqlite | after | 1 | 8000 | ann /g | a page of 1001 | 1001 | 1 | (57780,) |  |
| sqlite | after | 1 | 8000 | ann /g | a page of 10001 | 8001 | 1 | (456540,) |  |
| sqlite | after | 1 | 8000 | ann /open | whole, one statement | 8000 | 1 | (248540,) |  |
| sqlite | after | 1 | 8000 | ann /open | whole, in pages of 10,000 | 8000 | 1 | (432580,) | |
| sqlite | after | 1 | 8000 | ann /open | a page of 1001 | 1001 | 1 | (54620,) |  |
| sqlite | after | 1 | 8000 | ann /open | a page of 10001 | 8000 | 1 | (432400,) |  |
| sqlite | after | 1 | 8000 | ann /own | whole, one statement | 8000 | 1 | (224120,) |  |
| sqlite | after | 1 | 8000 | ann /own | whole, in pages of 10,000 | 8000 | 1 | (400380,) | |
| sqlite | after | 1 | 8000 | ann /own | a page of 1001 | 1001 | 1 | (50440,) |  |
| sqlite | after | 1 | 8000 | ann /own | a page of 10001 | 8000 | 1 | (400400,) |  |
| sqlite | after | 1 | 8000 | ann / | whole, one statement | 24002 | 1 | (944240,) |  |
| sqlite | after | 1 | 8000 | ann / | whole, in pages of 10,000 | 24002 | 3 | (1971480,) | |
| sqlite | after | 1 | 8000 | ann / | a page of 1001 | 1001 | 1 | (132660,) |  |
| sqlite | after | 1 | 8000 | ann / | a page of 10001 | 10001 | 1 | (1114580,) |  |
| sqlite | after | 1 | 24000 | system /open | whole, one statement | 24000 | 2 | (336780,) |  |
| sqlite | after | 1 | 24000 | system /open | whole, in pages of 10,000 | 24000 | 4 | (624860,) | |
| sqlite | after | 1 | 24000 | system /open | a page of 1001 | 1001 | 1 | (26420,) |  |
| sqlite | after | 1 | 24000 | system /open | a page of 10001 | 10001 | 1 | (260420,) |  |
| sqlite | after | 1 | 24000 | system / | whole, one statement | 96005 | 2 | (1344500,) |  |
| sqlite | after | 1 | 24000 | system / | whole, in pages of 10,000 | 96005 | 11 | (2496780,) | |
| sqlite | after | 1 | 24000 | system / | a page of 1001 | 1001 | 1 | (26440,) |  |
| sqlite | after | 1 | 24000 | system / | a page of 10001 | 10001 | 1 | (260440,) |  |
| sqlite | after | 1 | 24000 | ann /g | whole, one statement | 24001 | 1 | (816720,) |  |
| sqlite | after | 1 | 24000 | ann /g | whole, in pages of 10,000 | 24001 | 3 | (1369860,) | |
| sqlite | after | 1 | 24000 | ann /g | a page of 1001 | 1001 | 1 | (57780,) |  |
| sqlite | after | 1 | 24000 | ann /g | a page of 10001 | 10001 | 1 | (570560,) |  |
| sqlite | after | 1 | 24000 | ann /open | whole, one statement | 24000 | 1 | (744540,) |  |
| sqlite | after | 1 | 24000 | ann /open | whole, in pages of 10,000 | 24000 | 3 | (1297340,) | |
| sqlite | after | 1 | 24000 | ann /open | a page of 1001 | 1001 | 1 | (54620,) |  |
| sqlite | after | 1 | 24000 | ann /open | a page of 10001 | 10001 | 1 | (540420,) |  |
| sqlite | after | 1 | 24000 | ann /own | whole, one statement | 24000 | 1 | (672120,) |  |
| sqlite | after | 1 | 24000 | ann /own | whole, in pages of 10,000 | 24000 | 3 | (1201160,) | |
| sqlite | after | 1 | 24000 | ann /own | a page of 1001 | 1001 | 1 | (50440,) |  |
| sqlite | after | 1 | 24000 | ann /own | a page of 10001 | 10001 | 1 | (500420,) |  |
| sqlite | after | 1 | 24000 | ann / | whole, one statement | 72002 | 1 | (2832240,) |  |
| sqlite | after | 1 | 24000 | ann / | whole, in pages of 10,000 | 72002 | 8 | (6319540,) | |
| sqlite | after | 1 | 24000 | ann / | a page of 1001 | 1001 | 1 | (132660,) |  |
| sqlite | after | 1 | 24000 | ann / | a page of 10001 | 10001 | 1 | (1320660,) |  |

## A small store with no deletes, and the same without the order inside each range

| engine | statistics | granted folders | files a part | call | read | rows | statements | work | indexes read |
|---|---|---|---|---|---|---|---|---|---|
| pg | never | 40, no-deletes | 1200 | system /open | whole, one statement | 1200 | 1 | (1200, 1182) | live_path |
| pg | never | 40, no-deletes | 1200 | system /open | whole, in pages of 10,000 | 1200 | 1 | (1200, 1182) | |
| pg | never | 40, no-deletes | 1200 | system /open | a page of 1001 | 1001 | 1 | (1001, 982) | live_path |
| pg | never | 40, no-deletes | 1200 | system /open | a page of 10001 | 1200 | 1 | (1200, 1182) | live_path |
| pg | never | 40, no-deletes | 1200 | system / | whole, one statement | 4844 | 1 | (4844, 4113) | live_path |
| pg | never | 40, no-deletes | 1200 | system / | whole, in pages of 10,000 | 4844 | 1 | (4844, 4113) | |
| pg | never | 40, no-deletes | 1200 | system / | a page of 1001 | 1001 | 1 | (1001, 991) | live_path |
| pg | never | 40, no-deletes | 1200 | system / | a page of 10001 | 4844 | 1 | (4844, 4113) | live_path |
| pg | never | 40, no-deletes | 1200 | ann /g | whole, one statement | 1240 | 1 | (1280, 777) | live_everyone_path live_owner_path live_path |
| pg | never | 40, no-deletes | 1200 | ann /g | whole, in pages of 10,000 | 1240 | 1 | (1280, 777) | |
| pg | never | 40, no-deletes | 1200 | ann /g | a page of 1001 | 1001 | 1 | (1280, 777) | live_everyone_path live_owner_path live_path |
| pg | never | 40, no-deletes | 1200 | ann /g | a page of 10001 | 1240 | 1 | (1280, 777) | live_everyone_path live_owner_path live_path |
| pg | never | 40, no-deletes | 1200 | ann /open | whole, one statement | 1200 | 1 | (1200, 1203) | live_everyone_path live_owner_path live_path |
| pg | never | 40, no-deletes | 1200 | ann /open | whole, in pages of 10,000 | 1200 | 1 | (1200, 1203) | |
| pg | never | 40, no-deletes | 1200 | ann /open | a page of 1001 | 1001 | 1 | (1001, 1004) | live_everyone_path live_owner_path live_path |
| pg | never | 40, no-deletes | 1200 | ann /open | a page of 10001 | 1200 | 1 | (1200, 1203) | live_everyone_path live_owner_path live_path |
| pg | never | 40, no-deletes | 1200 | ann /own | whole, one statement | 1200 | 1 | (1200, 1197) | live_everyone_path live_owner_path live_path |
| pg | never | 40, no-deletes | 1200 | ann /own | whole, in pages of 10,000 | 1200 | 1 | (1200, 1197) | |
| pg | never | 40, no-deletes | 1200 | ann /own | a page of 1001 | 1001 | 1 | (1001, 998) | live_everyone_path live_owner_path live_path |
| pg | never | 40, no-deletes | 1200 | ann /own | a page of 10001 | 1200 | 1 | (1200, 1197) | live_everyone_path live_owner_path live_path |
| pg | never | 40, no-deletes | 1200 | ann / | whole, one statement | 3641 | 1 | (3681, 3122) | live_everyone_path live_owner_path live_path |
| pg | never | 40, no-deletes | 1200 | ann / | whole, in pages of 10,000 | 3641 | 1 | (3681, 3122) | |
| pg | never | 40, no-deletes | 1200 | ann / | a page of 1001 | 1001 | 1 | (3282, 2723) | live_everyone_path live_owner_path live_path |
| pg | never | 40, no-deletes | 1200 | ann / | a page of 10001 | 3641 | 1 | (3681, 3122) | live_everyone_path live_owner_path live_path |
| pg | never | 40, no-deletes, no-order | 1200 | system /open | whole, one statement | 1200 | 1 | (1200, 1184) | live_path |
| pg | never | 40, no-deletes, no-order | 1200 | system /open | whole, in pages of 10,000 | 1200 | 1 | (1200, 1184) | |
| pg | never | 40, no-deletes, no-order | 1200 | system /open | a page of 1001 | 1001 | 1 | (1001, 985) | live_path |
| pg | never | 40, no-deletes, no-order | 1200 | system /open | a page of 10001 | 1200 | 1 | (1200, 1184) | live_path |
| pg | never | 40, no-deletes, no-order | 1200 | system / | whole, one statement | 4844 | 1 | (4844, 4178) | live_path |
| pg | never | 40, no-deletes, no-order | 1200 | system / | whole, in pages of 10,000 | 4844 | 1 | (4844, 4178) | |
| pg | never | 40, no-deletes, no-order | 1200 | system / | a page of 1001 | 1001 | 1 | (1001, 985) | live_path |
| pg | never | 40, no-deletes, no-order | 1200 | system / | a page of 10001 | 4844 | 1 | (4844, 4178) | live_path |
| pg | never | 40, no-deletes, no-order | 1200 | ann /g | whole, one statement | 1240 | 1 | (387680, 333712) | live_children live_everyone_path live_owner_path |
| pg | never | 40, no-deletes, no-order | 1200 | ann /g | whole, in pages of 10,000 | 1240 | 1 | (1280, 842) | |
| pg | never | 40, no-deletes, no-order | 1200 | ann /g | a page of 1001 | 1001 | 1 | (1280, 842) | live_everyone_path live_owner_path live_path |
| pg | never | 40, no-deletes, no-order | 1200 | ann /g | a page of 10001 | 1240 | 1 | (1280, 842) | live_everyone_path live_owner_path live_path |
| pg | never | 40, no-deletes, no-order | 1200 | ann /open | whole, one statement | 1200 | 1 | (1200, 1205) | live_children live_everyone_path live_owner_path |
| pg | never | 40, no-deletes, no-order | 1200 | ann /open | whole, in pages of 10,000 | 1200 | 1 | (1200, 1205) | |
| pg | never | 40, no-deletes, no-order | 1200 | ann /open | a page of 1001 | 1001 | 1 | (1001, 1007) | live_everyone_path live_owner_path live_path |
| pg | never | 40, no-deletes, no-order | 1200 | ann /open | a page of 10001 | 1200 | 1 | (1200, 1205) | live_everyone_path live_owner_path live_path |
| pg | never | 40, no-deletes, no-order | 1200 | ann /own | whole, one statement | 1200 | 1 | (1200, 1199) | live_children live_everyone_path live_owner_path |
| pg | never | 40, no-deletes, no-order | 1200 | ann /own | whole, in pages of 10,000 | 1200 | 1 | (1200, 1199) | |
| pg | never | 40, no-deletes, no-order | 1200 | ann /own | a page of 1001 | 1001 | 1 | (1001, 999) | live_everyone_path live_owner_path live_path |
| pg | never | 40, no-deletes, no-order | 1200 | ann /own | a page of 10001 | 1200 | 1 | (1200, 1199) | live_everyone_path live_owner_path live_path |
| pg | never | 40, no-deletes, no-order | 1200 | ann / | whole, one statement | 3641 | 1 | (390081, 336061) | live_children live_everyone_path live_owner_path |
| pg | never | 40, no-deletes, no-order | 1200 | ann / | whole, in pages of 10,000 | 3641 | 1 | (3681, 3191) | |
| pg | never | 40, no-deletes, no-order | 1200 | ann / | a page of 1001 | 1001 | 1 | (3282, 2792) | live_everyone_path live_owner_path live_path |
| pg | never | 40, no-deletes, no-order | 1200 | ann / | a page of 10001 | 3641 | 1 | (3681, 3191) | live_everyone_path live_owner_path live_path |
| pg | after | 40, no-deletes | 1200 | system /open | whole, one statement | 1200 | 1 | (1200, 50) | Bitmap Heap Scan live_path |
| pg | after | 40, no-deletes | 1200 | system /open | whole, in pages of 10,000 | 1200 | 1 | (1200, 50) | |
| pg | after | 40, no-deletes | 1200 | system /open | a page of 1001 | 1001 | 1 | (1200, 50) | Bitmap Heap Scan live_path |
| pg | after | 40, no-deletes | 1200 | system /open | a page of 10001 | 1200 | 1 | (1200, 50) | Bitmap Heap Scan live_path |
| pg | after | 40, no-deletes | 1200 | system / | whole, one statement | 4844 | 1 | (4845, 157) | Seq Scan |
| pg | after | 40, no-deletes | 1200 | system / | whole, in pages of 10,000 | 4844 | 1 | (4845, 157) | |
| pg | after | 40, no-deletes | 1200 | system / | a page of 1001 | 1001 | 1 | (1001, 985) | live_path |
| pg | after | 40, no-deletes | 1200 | system / | a page of 10001 | 4844 | 1 | (4845, 157) | Seq Scan |
| pg | after | 40, no-deletes | 1200 | ann /g | whole, one statement | 1240 | 1 | (1280, 316) | Bitmap Heap Scan live_everyone_path live_owner_path uq_vfs_entries_path_generation |
| pg | after | 40, no-deletes | 1200 | ann /g | whole, in pages of 10,000 | 1240 | 1 | (1280, 316) | |
| pg | after | 40, no-deletes | 1200 | ann /g | a page of 1001 | 1001 | 1 | (1280, 316) | Bitmap Heap Scan live_everyone_path live_owner_path uq_vfs_entries_path_generation |
| pg | after | 40, no-deletes | 1200 | ann /g | a page of 10001 | 1240 | 1 | (1280, 316) | Bitmap Heap Scan live_everyone_path live_owner_path uq_vfs_entries_path_generation |
| pg | after | 40, no-deletes | 1200 | ann /open | whole, one statement | 1200 | 1 | (1200, 69) | Bitmap Heap Scan live_everyone_path live_owner_path uq_vfs_entries_path_generation |
| pg | after | 40, no-deletes | 1200 | ann /open | whole, in pages of 10,000 | 1200 | 1 | (1200, 69) | |
| pg | after | 40, no-deletes | 1200 | ann /open | a page of 1001 | 1001 | 1 | (1200, 69) | Bitmap Heap Scan live_everyone_path live_owner_path uq_vfs_entries_path_generation |
| pg | after | 40, no-deletes | 1200 | ann /open | a page of 10001 | 1200 | 1 | (1200, 69) | Bitmap Heap Scan live_everyone_path live_owner_path uq_vfs_entries_path_generation |
| pg | after | 40, no-deletes | 1200 | ann /own | whole, one statement | 1200 | 1 | (1200, 61) | Bitmap Heap Scan live_everyone_path live_owner_path uq_vfs_entries_path_generation |
| pg | after | 40, no-deletes | 1200 | ann /own | whole, in pages of 10,000 | 1200 | 1 | (1200, 61) | |
| pg | after | 40, no-deletes | 1200 | ann /own | a page of 1001 | 1001 | 1 | (1200, 61) | Bitmap Heap Scan live_everyone_path live_owner_path uq_vfs_entries_path_generation |
| pg | after | 40, no-deletes | 1200 | ann /own | a page of 10001 | 1200 | 1 | (1200, 61) | Bitmap Heap Scan live_everyone_path live_owner_path uq_vfs_entries_path_generation |
| pg | after | 40, no-deletes | 1200 | ann / | whole, one statement | 3641 | 1 | (3681, 395) | Bitmap Heap Scan live_everyone_path live_owner_path uq_vfs_entries_path_generation |
| pg | after | 40, no-deletes | 1200 | ann / | whole, in pages of 10,000 | 3641 | 1 | (3681, 395) | |
| pg | after | 40, no-deletes | 1200 | ann / | a page of 1001 | 1001 | 1 | (3681, 395) | Bitmap Heap Scan live_everyone_path live_owner_path uq_vfs_entries_path_generation |
| pg | after | 40, no-deletes | 1200 | ann / | a page of 10001 | 3641 | 1 | (3681, 395) | Bitmap Heap Scan live_everyone_path live_owner_path uq_vfs_entries_path_generation |
| sqlite | never | 40, no-deletes | 1200 | system /open | whole, one statement | 1200 | 2 | (17160,) |  |
| sqlite | never | 40, no-deletes | 1200 | system /open | whole, in pages of 10,000 | 1200 | 2 | (31580,) | |
| sqlite | never | 40, no-deletes | 1200 | system /open | a page of 1001 | 1001 | 1 | (26380,) |  |
| sqlite | never | 40, no-deletes | 1200 | system /open | a page of 10001 | 1200 | 1 | (31580,) |  |
| sqlite | never | 40, no-deletes | 1200 | system / | whole, one statement | 4844 | 2 | (68200,) |  |
| sqlite | never | 40, no-deletes | 1200 | system / | whole, in pages of 10,000 | 4844 | 2 | (126320,) | |
| sqlite | never | 40, no-deletes | 1200 | system / | a page of 1001 | 1001 | 1 | (26440,) |  |
| sqlite | never | 40, no-deletes | 1200 | system / | a page of 10001 | 4844 | 1 | (126360,) |  |
| sqlite | never | 40, no-deletes | 1200 | ann /g | whole, one statement | 1240 | 1 | (55780,) |  |
| sqlite | never | 40, no-deletes | 1200 | ann /g | whole, in pages of 10,000 | 1240 | 1 | (83340,) | |
| sqlite | never | 40, no-deletes | 1200 | ann /g | a page of 1001 | 1001 | 1 | (75860,) |  |
| sqlite | never | 40, no-deletes | 1200 | ann /g | a page of 10001 | 1240 | 1 | (83100,) |  |
| sqlite | never | 40, no-deletes | 1200 | ann /open | whole, one statement | 1200 | 1 | (37740,) |  |
| sqlite | never | 40, no-deletes | 1200 | ann /open | whole, in pages of 10,000 | 1200 | 1 | (65380,) | |
| sqlite | never | 40, no-deletes | 1200 | ann /open | a page of 1001 | 1001 | 1 | (54620,) |  |
| sqlite | never | 40, no-deletes | 1200 | ann /open | a page of 10001 | 1200 | 1 | (65200,) |  |
| sqlite | never | 40, no-deletes | 1200 | ann /own | whole, one statement | 1200 | 1 | (33720,) |  |
| sqlite | never | 40, no-deletes | 1200 | ann /own | whole, in pages of 10,000 | 1200 | 1 | (60380,) | |
| sqlite | never | 40, no-deletes | 1200 | ann /own | a page of 1001 | 1001 | 1 | (50440,) |  |
| sqlite | never | 40, no-deletes | 1200 | ann /own | a page of 10001 | 1200 | 1 | (60400,) |  |
| sqlite | never | 40, no-deletes | 1200 | ann / | whole, one statement | 3641 | 1 | (206980,) |  |
| sqlite | never | 40, no-deletes | 1200 | ann / | whole, in pages of 10,000 | 3641 | 1 | (291240,) | |
| sqlite | never | 40, no-deletes | 1200 | ann / | a page of 1001 | 1001 | 1 | (193100,) |  |
| sqlite | never | 40, no-deletes | 1200 | ann / | a page of 10001 | 3641 | 1 | (291260,) |  |
| sqlite | never | 40, no-deletes | 2400 | system /open | whole, one statement | 2400 | 2 | (33960,) |  |
| sqlite | never | 40, no-deletes | 2400 | system /open | whole, in pages of 10,000 | 2400 | 2 | (62780,) | |
| sqlite | never | 40, no-deletes | 2400 | system /open | a page of 1001 | 1001 | 1 | (26400,) |  |
| sqlite | never | 40, no-deletes | 2400 | system /open | a page of 10001 | 2400 | 1 | (62780,) |  |
| sqlite | never | 40, no-deletes | 2400 | system / | whole, one statement | 9644 | 2 | (135380,) |  |
| sqlite | never | 40, no-deletes | 2400 | system / | whole, in pages of 10,000 | 9644 | 2 | (251120,) | |
| sqlite | never | 40, no-deletes | 2400 | system / | a page of 1001 | 1001 | 1 | (26440,) |  |
| sqlite | never | 40, no-deletes | 2400 | system / | a page of 10001 | 9644 | 1 | (251160,) |  |
| sqlite | never | 40, no-deletes | 2400 | ann /g | whole, one statement | 2440 | 1 | (108520,) |  |
| sqlite | never | 40, no-deletes | 2400 | ann /g | whole, in pages of 10,000 | 2440 | 1 | (162480,) | |
| sqlite | never | 40, no-deletes | 2400 | ann /g | a page of 1001 | 1001 | 1 | (116660,) |  |
| sqlite | never | 40, no-deletes | 2400 | ann /g | a page of 10001 | 2440 | 1 | (162240,) |  |
| sqlite | never | 40, no-deletes | 2400 | ann /open | whole, one statement | 2400 | 1 | (74940,) |  |
| sqlite | never | 40, no-deletes | 2400 | ann /open | whole, in pages of 10,000 | 2400 | 1 | (130180,) | |
| sqlite | never | 40, no-deletes | 2400 | ann /open | a page of 1001 | 1001 | 1 | (54620,) |  |
| sqlite | never | 40, no-deletes | 2400 | ann /open | a page of 10001 | 2400 | 1 | (130000,) |  |
| sqlite | never | 40, no-deletes | 2400 | ann /own | whole, one statement | 2400 | 1 | (67320,) |  |
| sqlite | never | 40, no-deletes | 2400 | ann /own | whole, in pages of 10,000 | 2400 | 1 | (120380,) | |
| sqlite | never | 40, no-deletes | 2400 | ann /own | a page of 1001 | 1001 | 1 | (50440,) |  |
| sqlite | never | 40, no-deletes | 2400 | ann /own | a page of 10001 | 2400 | 1 | (120400,) |  |
| sqlite | never | 40, no-deletes | 2400 | ann / | whole, one statement | 7241 | 1 | (410920,) |  |
| sqlite | never | 40, no-deletes | 2400 | ann / | whole, in pages of 10,000 | 7241 | 1 | (577980,) | |
| sqlite | never | 40, no-deletes | 2400 | ann / | a page of 1001 | 1001 | 1 | (233940,) |  |
| sqlite | never | 40, no-deletes | 2400 | ann / | a page of 10001 | 7241 | 1 | (578000,) |  |
