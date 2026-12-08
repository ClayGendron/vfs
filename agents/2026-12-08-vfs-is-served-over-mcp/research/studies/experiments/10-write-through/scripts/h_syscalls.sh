#!/bin/sh
# Probe H: trace one replace. Usage: h_syscalls.sh <scratch directory>
set -eu
mkdir -p "$1"
printf 'old\n' > "$1/a.txt"
chmod 755 "$1/a.txt"
timeout 60 strace -f -e trace=file,desc -o "$1/trace.txt" uv run --no-project python "$(dirname "$0")/h_syscalls.py" "$1/a.txt" 2>/dev/null
sed -n '/MARK begin/,/MARK end/p' "$1/trace.txt" | grep -v 'MARK\|ioctl\|lseek' | sed -E 's/^[0-9]+ +//; s#/[^"]*/([^/"]+)"#\1"#g; s/\.vfs-tmp-[a-z0-9_]+/.vfs-tmp-XXXX/g; s/st_[a-z]+=[^,}]*(, )?//g; s/\{\.\.\.\}|\{\}/{..}/'
