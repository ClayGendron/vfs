"""C5: the owner a legacy HTTP session is bound to is the request's subjects and actor, encoded so no two callers share it.

Pairs of authorities built to read alike under a joined-string encoding (a separator or a quote inside a name, a
subject set against a single subject, the same subjects under another actor, a service acting for a user against
the user) must give different SDK owner keys; the same subjects and actor through another build must give the same.
Run from the worktree: uv run --no-sync python <this file>
"""
import importlib
import itertools

from mcp.server.auth.middleware.bearer_auth import authorization_context

from vfs.authority import Authority, Principal

owner = importlib.import_module("vfs.mcp.serve")._session_owner  # the module's own helper, read directly


def key(authority: Authority):
    return tuple(sorted(authorization_context(owner(authority)).items()))


def user(name: str) -> Principal:
    return Principal(name, kind="user")


def svc(name: str) -> Principal:
    return Principal(name, kind="service")


cases = {
    "alice": Authority.of(user("alice")),
    "alice again": Authority.of(user("alice")),
    "alice,bob via svc": Authority.on_behalf_of({user("alice"), user("bob")}, actor=svc("svc")),
    "'alice,user:bob' as one name via svc": Authority.on_behalf_of({user("alice,user:bob")}, actor=svc("svc")),
    "quote in name via svc": Authority.on_behalf_of({user('alice","user'), user("bob")}, actor=svc("svc")),
    "alice via svc": Authority.on_behalf_of({user("alice")}, actor=svc("svc")),
    "alice via svc2": Authority.on_behalf_of({user("alice")}, actor=svc("svc2")),
    "service svc acting as itself": Authority.of(svc("svc")),
    "user named svc": Authority.of(user("svc")),
}
broken = 0
same = {("alice", "alice again")}
for (a, x), (b, y) in itertools.combinations(cases.items(), 2):
    equal = key(x) == key(y)
    expected = (a, b) in same
    ok = equal == expected
    broken += not ok
    if not ok or expected:
        print(f"{'HOLDS ' if ok else 'BROKEN'}: {a} / {b}: same owner {equal}, expected {expected}")
print(f"{'HOLDS ' if not broken else 'BROKEN'}: {len(cases) * (len(cases) - 1) // 2} pairs checked")
print(f"total: {broken} broken")
