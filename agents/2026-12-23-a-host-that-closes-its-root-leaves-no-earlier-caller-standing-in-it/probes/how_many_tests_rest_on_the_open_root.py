"""A pytest plugin that builds one side of the change by patching, to count the tests that rest on today's rule.

    PYTHONPATH=<this directory> RULE=named uv run --no-sync pytest -p how_many_tests_rest_on_the_open_root -p no:cacheprovider

``RULE`` is ``named`` (a posture gives no right to change rights), ``mcp`` (rights beneath /mcp are the system's
alone) or ``closed`` (a storage made with no ``posture`` starts at ``none``). It changes no file.
"""

from __future__ import annotations

import os

from vfs import base
from vfs.authority import caller_for
from vfs.results import ErrorKind, classified, refused
from vfs.storage.backends.database import backend, engine, rights
from vfs.storage.backends import postgres, sqlite

RULE = os.environ["RULE"]

if RULE == "named":
    asked = rights.grant_refusal

    async def by_a_grant_alone(session, tables, profile, budget, op, gate, path, principal, level, *, subtree):
        refusal = await asked(session, tables, profile, budget, op, gate, path, principal, level, subtree=subtree)
        if refusal is not None or gate.authority.is_system:
            return refusal
        if gate.resolution.at(gate.needs.primary).covers(str(path)):
            return None
        kind = ErrorKind.unauthenticated if gate.authority.is_anonymous else ErrorKind.permission_denied
        return classified(kind, path)

    rights.grant_refusal = by_a_grant_alone

if RULE == "mcp":
    routed = base.AsyncVirtualFileSystem._route_grant

    async def held(self, op, path, *, call, authority, **kwargs):
        full = self._resolve_face_path(path)
        beneath = str(full) == "/mcp" or str(full).startswith("/mcp/")
        who = caller_for(authority, self._default_authority, op=op)
        if op in ("grant", "revoke", "set_posture") and beneath and not who.is_system:
            return refused(op, classified(ErrorKind.permission_denied, full))
        return await routed(self, op, path, call=call, authority=authority, **kwargs)

    base.AsyncVirtualFileSystem._route_grant = held

if RULE == "closed":
    changed = 0
    for module in (backend, engine, postgres, sqlite):
        for made in vars(module).values():
            defaults = getattr(getattr(made, "__init__", None), "__kwdefaults__", None)
            if isinstance(made, type) and defaults and defaults.get("posture") == "read_write":
                defaults["posture"] = "none"
                changed += 1
    assert changed, "no storage takes a posture"
