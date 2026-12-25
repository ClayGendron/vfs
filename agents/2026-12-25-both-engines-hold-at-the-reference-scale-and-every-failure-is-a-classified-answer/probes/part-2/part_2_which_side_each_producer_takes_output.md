# What part_2_which_side_each_producer_takes.py printed

Run on 2026-12-25 against `dev` at `0b0dbfda`, by [the probe beside this page](part_2_which_side_each_producer_takes.py). The columns are the side, the place under `src/vfs/`, the kind as it is written there, the function, and whether the call builds an advisory. `default` means that the call passes no flag and takes its kind's.

```text
False                      base.py:3827                                  kind                                     _with_saved_output advisory
False                      base.py:1439                                  unavailable                              _fork 
default                    base.py:1692                                  unavailable                              _end_sessions advisory
False                      base.py:6432                                  busy                                     _busy_guard 
default                    base.py:1685                                  unavailable                              _end_sessions advisory
default                    base.py:4372                                  backend_unavailable                      _bin_entry 
default                    base.py:4366                                  kind                                     _bin_entry 
default                    base.py:6712                                  backend_unavailable                      _anonymous_view_refusal 
default                    base.py:2837                                  unavailable                              destroy advisory
False                      cursor.py:218                                 backend_unavailable                      _skip_covered 
False                      kernel_store/sessions.py:554                  unavailable                              remove_session 
False                      kernel_store/sessions.py:803                  unavailable                              _end_or_raise 
False                      kernel_store/sessions.py:806                  unavailable                              _end_or_raise 
deployment                 kernel_store/store.py:1072                    unavailable                              _classify 
False                      kernel_store/store.py:395                     unavailable                              record_after advisory
False                      kernel_store/store.py:766                     backend_unavailable                      _enter 
False                      kernel_store/store.py:839                     backend_unavailable                      _try 
default                    manual_search.py:654                          unavailable                              _embedder_silent advisory
default                    mcp/testing.py:454                            truncated if decoded.exceeded_budget els _attach_legacy_data advisory
the carrier's own flag     mcp_servers/batch.py:180                      opened.kind                              _open_named 
default                    mcp_servers/batch.py:334                      timeout                                  _materialize_batch_target 
the carrier's own flag     mcp_servers/batch.py:337                      fetched.error_kind                       _materialize_batch_target 
the carrier's own flag     mcp_servers/call.py:493                       refusal.error_kind                       _settle_reply_refusal 
the carrier's own flag     mcp_servers/call.py:356                       outcome.error_kind                       answer_mcp_exec 
the carrier's own flag     mcp_servers/call.py:417                       kind                                     _fixed_refusal 
default                    mcp_servers/directory.py:149                  backend_unavailable                      stale_warning advisory
the carrier's own flag     mcp_servers/directory.py:529                  opened.kind                              answer_mcp_read 
the carrier's own flag     mcp_servers/directory.py:1038                 fetched.error_kind                       _answer_leaf 
default                    mcp_servers/fanout.py:226                     unavailable                              answer_mcp_search 
the carrier's own flag     mcp_servers/fanout.py:851                     opened.kind                              _open_beneath 
False                      mounts.py:773                                 backend_unavailable                      closed_error 
default                    mounts.py:420                                 backend_unavailable                      rights_refusal 
default                    mounts.py:443                                 backend_unavailable                      admits_refusal 
default                    mounts.py:470                                 backend_unavailable                      replay_lookup 
False                      pairs.py:672                                  unavailable                              _read_page_bodies 
False                      programs/caller_files.py:1023                 unavailable                              _gathered 
not stopped part way       programs/words.py:300                         answer.kind                              _error_of 
default                    rewind.py:919                                 kind                                     _block 
the line never started     shell/budgets.py:254                          cancelled                                ended_fact 
the line never started     shell/budgets.py:256                          timeout                                  ended_fact 
default                    shell/host.py:756                             _FAILURE_KIND.get(kind, ErrorKind.intern _driven 
default                    storage/backends/database/backend.py:1734     unavailable                              make_session_folder 
default                    storage/backends/database/backend.py:2259     unavailable                              _homed 
False                      storage/backends/database/core.py:255         backend_unavailable                      classify_failure 
False                      storage/backends/database/embed.py:664        unavailable                              vector_leg_for advisory
deployment                 storage/backends/database/engine.py:598       unavailable                              _refuse_old_server 
deployment                 storage/backends/database/engine.py:637       unavailable                              _probe_vector_function 
False                      storage/backends/database/engine.py:431       unavailable                              detect_due advisory
corrupt                    storage/backends/database/engine.py:729       unavailable                              _provisioning_pass 
False                      storage/backends/database/engine.py:992       unavailable                              _analysis_transaction advisory
False                      storage/backends/database/indexing.py:330     unavailable                              grammar_record advisory
False                      storage/backends/database/integrity.py:240    unavailable                              screen advisory
False                      storage/backends/database/point_reads.py:358  unavailable                              _cut_rows advisory
default                    storage/backends/database/replays.py:495      kind                                     _refused 
default                    storage/backends/database/replays.py:439      unavailable                              reclaim advisory
deployment                 storage/backends/database/schemas.py:186      unavailable                              table_refusal 
deployment                 storage/backends/database/schemas.py:204      unavailable                              _schema_refusal 
deployment                 storage/backends/database/schemas.py:167      unavailable                              first_touch_refusal 
deployment                 storage/backends/database/schemas.py:173      unavailable                              first_touch_refusal 
False                      storage/backends/database/signals.py:232      unavailable                              signal_factors advisory
the op only reads          storage/dispatch.py:145                       backend_unavailable                      dispatch_storage 
False                      sync.py:1104                                  backend_unavailable                      _run 
False                      sync.py:1086                                  backend_unavailable                      _result 
False                      sync.py:1095                                  backend_unavailable                      _line 
False                      tool_context.py:2156                          kind                                     _refusal_answer 
the carrier's own flag     tool_edges.py:306                             opened.kind                              _open_servers 
the call never started     tool_input.py:314                             timeout                                  timeout_run 
default                    tool_input.py:320                             timeout                                  unsent_timeout_run 
False                      tool_input.py:709                             unavailable                              _refused_file_run 
default                    tool_input.py:652                             unavailable                              _read_at_path 
False                      views.py:157                                  unavailable                              ask_rungs 
default                    views.py:151                                  backend_unavailable                      ask_rungs 
False                      views.py:154                                  unavailable                              ask_rungs 
73 calls pass no flag: {'False': 28, 'default': 23, 'deployment': 7, "the carrier's own flag": 9, 'not stopped part way': 1, 'the line never started': 2, 'corrupt': 1, 'the op only reads': 1, 'the call never started': 1}
of them build an advisory: 16
```
