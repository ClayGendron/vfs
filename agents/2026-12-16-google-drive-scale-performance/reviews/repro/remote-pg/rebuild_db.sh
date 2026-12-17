#!/bin/bash
# usage: rebuild_db.sh <checkout> <db>
co=$1; db=$2
PGPASSWORD=vfs psql -h localhost -p 15416 -U vfs -d vfs -qc "DROP DATABASE IF EXISTS $db WITH (FORCE)" -c "CREATE DATABASE $db"
PGPASSWORD=vfs psql -h localhost -p 15416 -U vfs -d $db -qc "CREATE EXTENSION vector"
cd /tmp/claude-0/s/369549116152/scratchpad/wt/$co && timeout 900 uv run --no-sync python /tmp/claude-0/s/369549116152/scratchpad/agents/remote-pg/drive.py build postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/$db 2>&1 | grep -v UV_NATIVE
