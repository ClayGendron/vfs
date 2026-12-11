"""Held battery: forged, malformed and confused tokens against PyJWTVerifier, authority_from_token and authority_from_attestation.

Each line names the forgery and what the verifier or the door answered; no forged token is accepted.

Run from the pull request worktree: uv run --no-sync python <this file>
"""
import os, sys
sys.path.insert(0, os.getcwd()); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import asyncio, sys, os, json, base64, time, hmac, hashlib
sys.path.insert(0, os.getcwd())
import jwt
from jwt.api_jws import PyJWS
from tests.support.tokens import *
from vfs.mcp import PyJWTVerifier
from vfs.mcp.auth import MAX_LEEWAY_SECONDS
from vfs.authority import authority_from_token, authority_from_attestation, Principal, Authority, ATTEST_MEMBERS_SCOPE
from vfs.result_errors import ResultError

def b64(b): return base64.urlsafe_b64encode(b).rstrip(b"=").decode()
def raw(header, payload, sig=b""):
    return b64(json.dumps(header).encode()) + "." + b64(json.dumps(payload).encode()) + "." + b64(sig)

async def ok(v, tok):
    r = await v.verify_token(tok)
    return not isinstance(r, ResultError)

async def main():
    v = verifier(); pem = public_pem()
    good = sign(lawful_claims())
    print("good:", await ok(v, good))
    # alg none
    print("alg none:", await ok(v, raw({"alg": "none", "typ": "JWT"}, lawful_claims())))
    print("alg None caps:", await ok(v, raw({"alg": "None"}, lawful_claims())))
    # HS256 with public PEM as secret (algorithm confusion)
    for secret in (pem, pem.strip(), pem.decode().replace("\n", "").encode()):
        h = {"alg": "HS256", "typ": "JWT"}
        signing = (b64(json.dumps(h).encode()) + "." + b64(json.dumps(lawful_claims()).encode())).encode()
        sig = hmac.new(secret, signing, hashlib.sha256).digest()
        print("HS256 confusion:", await ok(v, signing.decode() + "." + b64(sig)))
    # PS256 / RS384 / RS512 signed with the right key
    for alg in ("PS256", "RS384", "RS512"):
        print(alg, "with right key:", await ok(v, jwt.encode(lawful_claims(), private_key(), algorithm=alg)))
    # wrong key
    print("wrong key:", await ok(v, sign(lawful_claims(), key=other_private_key())))
    # claims
    for name, ch in [("no exp", dict(exp=None)), ("no aud", dict(aud=None)), ("no iss", dict(iss=None)), ("exp past", dict(exp=PAST)),
                     ("aud other", dict(aud="other")), ("aud list containing", dict(aud=["x", AUDIENCE])), ("aud list not containing", dict(aud=["x"])),
                     ("aud empty list", dict(aud=[])), ("aud prefix", dict(aud=AUDIENCE + "/")), ("iss list", dict(iss=[ISSUER])), ("iss other", dict(iss=ISSUER + "/")),
                     ("nbf future", dict(nbf=LIVE)), ("iat future", dict(iat=LIVE)), ("exp string", dict(exp=str(LIVE))), ("exp float", dict(exp=float(LIVE))),
                     ("exp bool", dict(exp=True)), ("exp huge", dict(exp=10**30)), ("exp 1e400", dict(exp=float("1e308"))),
                     ("nbf string", dict(nbf="0")), ("iat string", dict(iat="x")), ("iat neg", dict(iat=-10**30)), ("exp now-1", dict(exp=int(time.time()) - 1)),
                     ("exp now+2", dict(exp=int(time.time()) + 2)), ("aud dict", dict(aud={"a": 1})), ("aud int", dict(aud=5)), ("sub int", dict(sub=5)),
                     ]:
        try:
            tok = sign(lawful_claims(**ch))
        except Exception as e:
            tok = sign_raw(json.dumps({k: v2 for k, v2 in {**lawful_claims(), **ch}.items() if v2 is not None}))
        print(f"{name}:", await ok(v, tok))
    # NaN / Infinity through raw JSON
    for lit in ("NaN", "Infinity", "-Infinity", "1e999", "4e9", "null", "[]", "{}", '"4000000000"'):
        payload = '{"iss":"%s","aud":"%s","sub":"x","exp":%s}' % (ISSUER, AUDIENCE, lit)
        try:
            print(f"exp={lit}:", await ok(v, sign_raw(payload)))
        except Exception as e:
            print(f"exp={lit}: EXC", type(e).__name__, e)
        payload = '{"iss":"%s","aud":"%s","sub":"x","exp":%d,"nbf":%s}' % (ISSUER, AUDIENCE, LIVE, lit)
        try:
            print(f"nbf={lit}:", await ok(v, sign_raw(payload)))
        except Exception as e:
            print(f"nbf={lit}: EXC", type(e).__name__, e)
    # duplicate keys in payload: last wins
    payload = '{"iss":"%s","aud":"%s","sub":"low","exp":%d,"sub":"admin"}' % (ISSUER, AUDIENCE, LIVE)
    r = await v.verify_token(sign_raw(payload)); print("dup sub ->", r if isinstance(r, ResultError) else r.get("sub"))
    # payload not an object
    for p in ('[]', '"x"', '1', 'null'):
        try: print("payload", p, await ok(v, sign_raw(p)))
        except Exception as e: print("payload", p, "EXC", type(e).__name__, e)
    # deep nesting bomb
    deep = '{"iss":"%s","aud":"%s","sub":"x","exp":%d,"a":%s}' % (ISSUER, AUDIENCE, LIVE, "[" * 5000 + "]" * 5000)
    try: print("deep nest:", await ok(v, sign_raw(deep)))
    except BaseException as e: print("deep nest EXC", type(e).__name__)
    # header tricks
    for name, hdr in [("jku", {"jku": "http://127.0.0.1:1/x"}), ("x5u", {"x5u": "http://127.0.0.1:1/x"}), ("jwk embedded", {"jwk": {"kty": "RSA", "n": "AQAB", "e": "AQAB"}}),
                      ("crit", {"crit": ["exp"]}), ("b64 false", {"b64": False, "crit": ["b64"]}), ("kid", {"kid": "../../etc/passwd"}), ("typ at+jwt", {"typ": "at+jwt"}), ("typ id", {"typ": "id_token"})]:
        try: print("hdr", name, await ok(v, sign(lawful_claims(), headers=hdr)))
        except Exception as e: print("hdr", name, "EXC", type(e).__name__, e)
    # kid mapping mode
    vk = PyJWTVerifier(issuer=ISSUER, audience=AUDIENCE, public_keys={"k1": public_pem(), "k2": public_pem(other_private_key())})
    print("kid k1 right key:", await ok(vk, sign(lawful_claims(), headers={"kid": "k1"})))
    print("kid k2 but key1 sig:", await ok(vk, sign(lawful_claims(), headers={"kid": "k2"})))
    print("kid missing:", await ok(vk, sign(lawful_claims())))
    print("kid int:", await ok(vk, sign_raw(json.dumps(lawful_claims())) ))
    for kid in ("K1", "k1 ", "k1\x00", ["k1"], 1, None, {"k1": 1}):
        h = {"alg": "RS256", "kid": kid}
        tok = PyJWS().encode(json.dumps(lawful_claims()).encode(), private_key(), algorithm="RS256", headers={"kid": kid} if isinstance(kid, str) else None)
        if not isinstance(kid, str):
            # hand-build header
            signing = (b64(json.dumps(h).encode()) + "." + b64(json.dumps(lawful_claims()).encode())).encode()
            from cryptography.hazmat.primitives import hashes
            from cryptography.hazmat.primitives.asymmetric import padding
            sig = private_key().sign(signing, padding.PKCS1v15(), hashes.SHA256())
            tok = signing.decode() + "." + b64(sig)
        try: print("kid", repr(kid), await ok(vk, tok))
        except Exception as e: print("kid", repr(kid), "EXC", type(e).__name__, e)
    # sequence mode fallthrough: token signed by second key
    vs = PyJWTVerifier(issuer=ISSUER, audience=AUDIENCE, public_keys=[public_pem(other_private_key()), public_pem()])
    print("seq second key:", await ok(vs, good), "third key:", await ok(vs, sign(lawful_claims(), key=third_private_key())))
    print("seq second key expired:", await ok(vs, sign(lawful_claims(exp=PAST))))
    # leeway
    vl = PyJWTVerifier(issuer=ISSUER, audience=AUDIENCE, public_key=pem, leeway=300)
    now = int(time.time())
    print("leeway300 exp now-299:", await ok(vl, sign(lawful_claims(exp=now - 290))), "exp now-310:", await ok(vl, sign(lawful_claims(exp=now - 310))))
    print("leeway300 nbf now+290:", await ok(vl, sign(lawful_claims(nbf=now + 290))), "nbf now+320:", await ok(vl, sign(lawful_claims(nbf=now + 320))))
    for lw in (True, -1, 301, float("nan"), float("inf"), "5", None, 300.0000001, 1e-320):
        try:
            PyJWTVerifier(issuer=ISSUER, audience=AUDIENCE, public_key=pem, leeway=lw); print("leeway", repr(lw), "ACCEPTED")
        except ValueError as e: print("leeway", repr(lw), "refused")
        except Exception as e: print("leeway", repr(lw), "EXC", type(e).__name__, e)
    # token length / non-ascii / whitespace
    for t in ("", " " + good, good + " ", good + "\n", good + ".x", "é" + good, good.replace(".", "..", 1), "A" * 20000, good + "=" , None, b"x", 5):
        try: print("tok shape", repr(t)[:20], await ok(v, t))
        except Exception as e: print("tok shape", repr(t)[:20], "EXC", type(e).__name__, e)
    # token door
    for name, claims in [("kind service", dict(kind="service", scope=ATTEST_MEMBERS_SCOPE)), ("kind system", dict(kind="system")), ("kind anonymous", dict(kind="anonymous")),
                         ("sub system", dict(sub="system")), ("sub anon", dict(sub="anon")), ("sub *", dict(sub="*")), ("sub group:", dict(sub="group:x")), ("sub ' alice'", dict(sub=" alice")),
                         ("sub Group:", dict(sub="Group:x")), ("sub SYSTEM", dict(sub="SYSTEM")), ("sub nul", dict(sub="a\x00b")), ("sub 256", dict(sub="a"*256)), ("sub newline", dict(sub="a\nb")),
                         ("scope list", dict(scope=["vfs:attest-members"])), ("scp claim", dict(scp=["vfs:attest-members"], kind="service")),
                         ("act user", dict(act={"sub": "bot"})), ("act system", dict(act={"sub": "system", "kind": "system"})), ("act sub=system", dict(act={"sub": "system"})),
                         ("act str", dict(act="bot")), ("act iss other", dict(act={"sub": "b", "iss": "evil"})), ("act == sub service", dict(kind="service", scope=ATTEST_MEMBERS_SCOPE, act={"sub": SUBJECT, "kind": "service"})),
                         ]:
        a = authority_from_token(lawful_claims(**claims))
        if isinstance(a, ResultError): print("door", name, "-> refused", a.kind)
        else:
            print("door", name, "-> subj", [(p.sub, p.kind, sorted(p.scopes)) for p in a.subjects], "actor", (a.actor.sub, a.actor.kind, sorted(a.actor.scopes)), a.provenance)
            att = authority_from_attestation(a, ["victim"])
            print("     attest ->", att.kind if isinstance(att, ResultError) else ("ATTESTED", att.subject_names, att.actor.sub))
asyncio.run(main())
