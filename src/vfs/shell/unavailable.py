"""Programs a shell line names that vfs does not run, each with what the line prints for it.

Each name answers 127, as bash answers a command it cannot find, and the line prints
``command not found;`` and a short hint: what does the work here, or why the program has no
place inside a line. A name that is later served leaves this table in the change that serves
it. A program some hosts serve has no hint: where it is not served it is a name like any other.
"""

from __future__ import annotations

from typing import Final

_BUILD: Final = "host build and package tools are unavailable inside this shell"
_HOST: Final = "this program needs the host environment"
_NETWORK: Final = "this shell has no access to host networking or remote processes"
_PROCESSES: Final = "this shell cannot inspect or control host processes"
_RIGHTS: Final = "a line runs with its caller's rights; grant and revoke manage access to paths"
_SYSTEM: Final = "host system and terminal information is unavailable inside this shell"

DEVELOPER_VERBS: Final = (
    "destroy",
    "set_posture",
    "add_member",
    "remove_member",
    "add_mount",
    "remove_mount",
    "update_mount",
    "install_extensions",
)
"""Verbs with no command spelling, kept from the tools a line is given: a command word is a
spelling of a verb an agent is given, or a builtin, and these are neither."""

NETWORK_REFUSAL: Final = (
    "network access is not available inside vfs; read a file with cat, or find one with grep or search"
)
"""What a line prints for a network program: vfs knows it and does not run it, so it exits 126."""

REFUSED_PROGRAMS: Final[dict[str, str]] = {"curl": NETWORK_REFUSAL, "wget": NETWORK_REFUSAL}
"""Programs vfs knows and will not run, each with what the line prints; the command exits 126."""

UNAVAILABLE_PROGRAMS: Final[dict[str, str]] = {
    name: f"command not found; {hint}"
    for name, hint in {
        **dict.fromkeys(("uv", "cargo", "npm", "npx", "pip", "make"), _BUILD),
        **dict.fromkeys(("gh", "tokei", "odbcinst", "pdftotext", "vfs"), _HOST),
        **dict.fromkeys(
            ("docker", "psql", "ssh", "scp", "sftp", "ping", "dig", "nc", "host", "ifconfig", "ip", "netstat", "route"),
            _NETWORK,
        ),
        **dict.fromkeys(("ps", "pkill", "pgrep", "top", "nohup", "systemctl"), _PROCESSES),
        **dict.fromkeys(("su", "chown", "chgrp", "mount", "umount", "chroot"), _RIGHTS),
        **dict.fromkeys(
            (
                "uptime",
                "nproc",
                "sysctl",
                "pmset",
                "free",
                "open",
                "sync",
                "tty",
                "stty",
                "clear",
                "reset",
                "who",
                "users",
                "id",
            ),
            _SYSTEM,
        ),
        "scrub": "storage maintenance is unavailable inside a shell line",
        **{verb: f"{verb} is a developer's verb, left off the tools a line is given" for verb in DEVELOPER_VERBS},
    }.items()
}
"""Each name vfs does not run and what the line prints after it; the command exits 127 and the line keeps
one ``unrecognized`` warning naming the program."""

UNKNOWN_PROGRAMS: Final[dict[str, str]] = {
    "git": "command not found; vfs keeps versions itself: stat shows a version, /trash holds deleted files",
    "sudo": "command not found; a line runs with its caller's rights and no others",
    "python3": "command not found; vfs runs no interpreter inside a line",
    "python": "command not found; vfs runs no interpreter inside a line",
    **UNAVAILABLE_PROGRAMS,
}
"""All names vfs refuses as not found (status 127), with their hints."""
