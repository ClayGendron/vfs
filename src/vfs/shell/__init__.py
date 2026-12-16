"""The shell: a line of bash, run inside vfs with every effect a public verb.

The interpreter is the ``vfs-shell`` crate, which parses a line whole, runs it
and does no IO of its own: it asks for every file it reads or writes as a
request. :func:`run_line` is its host here. Each request becomes one call of a
public verb of the router, with the caller's authority, so every effect of the
line passes the same gate as the caller's own call would.

    answer = await fs.cli("grep -rn TODO /docs | head -3", authority=alice)
    print(answer.stdout)

A line run with ``fs.cli`` starts a new shell and keeps nothing. A line run
through a session starts where the session's last line ended: the session
keeps the shell's directory and its exported variables, and nothing else of
the shell. A function, an alias, an option, a variable that is not exported
and ``OLDPWD`` end with their line.

    await session.cli("cd /docs && export TEAM=core")
    answer = await session.cli("pwd; echo $TEAM")   # /docs, then core
"""

from __future__ import annotations

from vfs.shell.host import refused_line, run_line

__all__ = ["refused_line", "run_line"]
