# What a kept answer does with the owner, on a SQLite file

The answer is that of a `write` of 300 files.

- the format number the copy reads: 4
- an answer kept before the field reads back: True with 300 rows
- its first row's owner and whether the mask names it: None False
- an answer of the copy with the key taken out reads back equal: True
- bytes one null owner adds to a row, before compression: 16.0
- the same old answer under a moved number: None

The test of the codec's rules, over the copy:

- FAILED tests/storage/database/test_replays.py::test_the_codec_has_a_rule_for_every_field_an_answer_can_carry
- 1 failed
