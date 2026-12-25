# Output of `what_answers_before_a_script_starts.py`

Captured on 2026-12-25 at `0b0dbfda`, with `uv run python`, on SQLite in memory.

| The script before it is run | Run by | The answer of the call | Machines made for the script | Handed to a program | The fallback ran |
|---|---|---|---|---|---|
| unchanged | its path | output | 1 | no | no |
| unchanged | bash | output | 1 | no | no |
| text_changed | its path | output | 1 | no | no |
| text_changed | bash | output | 1 | no | no |
| deleted | its path | refused 127, No such file or directory | 0 | no | yes |
| deleted | bash | refused 127, No such file or directory | 0 | no | yes |
| bit_removed | its path | refused 126, Permission denied | 0 | no | yes |
| bit_removed | bash | output | 1 | no | no |
| right_revoked | its path | refused 127, No such file or directory | 0 | no | yes |
| right_revoked | bash | refused 127, No such file or directory | 0 | no | yes |
| denied_by_a_policy | its path | refused 126, Permission denied | 0 | no | yes |
| denied_by_a_policy | bash | output | 1 | no | no |
| past_the_source_budget | its path | refused 137, source budget of 1048576 exceeded | 0 | no | yes |
| past_the_source_budget | bash | refused 137, source budget of 1048576 exceeded | 0 | no | yes |
| first_line_names_a_program | its path | refused 126, python3: bad interpreter: No such file or directory | 0 | python3 | yes |
| first_line_names_a_program | bash | output | 0 | no | yes |

In the last row the text is no shell script, so the shell refuses to parse it before a host is made.
