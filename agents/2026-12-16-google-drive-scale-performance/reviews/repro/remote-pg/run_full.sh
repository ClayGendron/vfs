#!/bin/bash
# usage: run_full.sh <checkout> <db> <proxyport> <statsport> <tag> [full|light]
set -u
co=$1; db=$2; pp=$3; sp=$4; tag=$5; mode=${6:-full}
D=/tmp/claude-0/s/369549116152/scratchpad/agents/remote-pg
cd /tmp/claude-0/s/369549116152/scratchpad/wt/$co
URL=postgresql+asyncpg://vfs:vfs@127.0.0.1:$pp/$db
out=$D/m_${tag}.jsonl; rm -f $out
R() { timeout 1500 uv run --no-sync python $D/drive.py measure $URL $sp $out "$@" 2>&1 | grep -v UV_NATIVE; }
R stat,read,ls,tree,glob,grep,search,traverse system,c50,c1000
R write1,edit,batch1k system,c50,c1000
if [ $mode = full ]; then
  R batch10k system,c1000
  R grant,revoke,add_member,remove_member,refresh system
fi
