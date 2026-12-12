"""P7: which bind hosts get DNS-rebinding protection, and which loopback spellings still get none?"""

from __future__ import annotations

import socket

import importlib

serve = importlib.import_module("vfs.mcp.serve")

for host in ["127.0.0.1", "localhost", "LOCALHOST", "::1", "127.0.0.2", "127.1", "2130706433", "0x7f.1", "ip6-localhost", "localhost.localdomain", "0.0.0.0", "::"]:
    settings = serve._security_settings_for(host)
    try:
        resolved = sorted({info[4][0] for info in socket.getaddrinfo(host, 8000, type=socket.SOCK_STREAM)})
    except OSError as exc:
        resolved = [f"unresolved: {exc}"]
    print(f"{host!r:24} protection={'on ' if settings is not None else 'OFF'} binds to {resolved}")
