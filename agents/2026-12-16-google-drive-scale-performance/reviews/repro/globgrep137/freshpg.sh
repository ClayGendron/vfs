#!/usr/bin/env bash
export PGPASSWORD=vfs
psql -q -h localhost -p 15416 -U vfs -d vfs -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='rv_globgrep137'" >/dev/null
psql -q -h localhost -p 15416 -U vfs -d vfs -c 'DROP DATABASE IF EXISTS rv_globgrep137' -c 'CREATE DATABASE rv_globgrep137'
psql -q -h localhost -p 15416 -U vfs -d rv_globgrep137 -c 'CREATE EXTENSION vector'
