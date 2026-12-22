"""Which of the 31 wasiverse words the shell's tables hold today, by the one predicate part 6 makes public.

Run in the vfs project environment:

    cd /home/user/vfs && timeout 120 uv run --no-sync python <this file>

It prints the clash of each word and the count; it times nothing.
"""

from vfs.tools import _shell_clash

WORDS = (
    "python python3 js node bun qjs perl jq jaq awk utils comm paste readlink realpath ln du df yes "
    "md5sum sha256sum base64 diff cmp rev column less sqlite3 rg ripgrep sed"
).split()

held = {w: _shell_clash(w) for w in WORDS if _shell_clash(w) is not None}
print("words:", len(WORDS))
print("held by the shell:", held)
print("served if all installed:", len(WORDS) - len(held))
