#!/bin/sh
# Probe E: trace one replace. Usage: e_syscalls.sh <scratch directory>
set -eu
mkdir -p "$1/notes" "$1/.vfs/tmp"
printf 'old\n' > "$1/notes/a.txt"
chmod 755 "$1/notes/a.txt"
timeout 60 strace -f -e trace=file,desc -o "$1/trace.txt" uv run --no-project python "$(dirname "$0")/e_syscalls.py" "$1" 2>/dev/null
sed -n '/MARK begin/,/MARK end/p' "$1/trace.txt" | grep -v 'MARK\|ioctl\|lseek' | sed -E "s#\"$1/#\"#g" | sed -E 's/^[0-9]+ +//; s/\.vfs-tmp-[0-9]+-1/.vfs-tmp-PID-1/g; s/st_[a-z]+=[^,}]*(, )?//g; s/\{\.\.\.\}|\{\}/{..}/'
