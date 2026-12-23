#!/bin/bash
M=/tmp/claude-0/s/369549116152/scratchpad/agents/rev140/mut
cd $M
r() { echo "== $1"; ./run_mut.sh "$@"; }
r M1_trash_restore storage/backends/database/trash.py 'await record_lex_drift\(session, tables, profile, membership_budget, drifted, epoch=0\)'
r M3_move storage/backends/database/topology.py 'await record_lex_drift\(session, tables, profile, call\.membership_budget, drifted, epoch=0\)'
r M2_replace_copy storage/backends/database/topology.py 'await record_lex_drift\(session, tables, profile, call\.membership_budget, \[occ_id\], epoch=0\)'
r M4_accept storage/backends/database/acceptance.py 'await record_lex_drift\(session, tables, profile, host\.membership_budget, \[candidate\.entry_id\], epoch=0\)'
r M5_resplit storage/backends/database/indexing.py 'await record_lex_drift\(session, tables, profile, membership_budget, previously_indexed, epoch=0\)'
r M6_publish_delta storage/backends/database/indexing.py 'await record_lex_drift\(session, tables, profile, membership_budget, drifted_base, epoch=state\.base\)'
r M7_purge storage/backends/database/trash.py 'await record_lex_drift\(session, tables, profile, membership_budget, drifted, epoch=0\)\n            #'
r M8_publish_seal storage/backends/database/indexing.py 'await session\.execute\(update\(tables\.lex_drift\)[^\n]*'
echo ALLDONE
