#!/bin/bash
PGPASSWORD=vfs psql -q -h localhost -p 15416 -U vfs -d rv_readwrite137 -c 'DROP SCHEMA public CASCADE; CREATE SCHEMA public; CREATE EXTENSION vector;'
