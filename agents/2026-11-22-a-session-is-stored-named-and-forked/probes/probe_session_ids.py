"""Probe: which session ids a vfs path allows as the folder `/tmp/<id>`, and what the owner key's encoding does.

Run from a checkout with the environment built:
    uv run python agents/2026-11-22-a-session-is-stored-named-and-forked/probes/probe_session_ids.py

It reads only the path and authority modules, and writes nothing.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import unicodedata

from vfs.authority import Authority, Principal
from vfs.paths import MAX_SEGMENT_LENGTH, Path, check_target_path, normalize_path, validate_segment

CANDIDATES = {
    "plain": "conv_123",
    "uuid": "0b0e7c1e-3c55-4b8f-9d0e-2f1a6b9a7c11",
    "colon": "user:42",
    "slash": "user:42/conv:7",
    "empty": "",
    "inner space": "a b",
    "leading space": " a",
    "trailing space": "a ",
    "newline": "a\nb",
    "nul": "a\x00b",
    "zero width": "a​b",
    "nfc e acute": "café",
    "nfd e acute": "café",
    "cjk": "会話",
    "emoji": "\U0001f600",
    "dot": ".",
    "dotdot": "..",
    "dotfile": ".x",
    ".vfs": ".vfs",
    ".agents": ".agents",
    "star": "*",
    "quote": "it's",
    "255 ascii": "a" * 255,
    "256 ascii": "a" * 256,
    "128 e acute": "é" * 128,
}


def lawful(value: str) -> tuple[bool, str]:
    """The rule under test: one lawful segment, unchanged by normalisation, at most 255 UTF-8 bytes."""
    try:
        validate_segment(value, "a session id")
    except ValueError as exc:
        return False, str(exc)
    folder = "/tmp/" + value
    if normalize_path(folder) != folder:
        return False, f"normalises to {normalize_path(folder)!r}"
    if len(value.encode()) > MAX_SEGMENT_LENGTH:
        return False, "over 255 bytes"
    return True, ""


def main() -> None:
    print("== ids ==")
    for label, value in CANDIDATES.items():
        ok, why = lawful(value)
        reserved = ""
        if ok:
            # A storage mounted at /tmp sees the folder as /<id> in its own coordinates.
            local_ok, local_why = check_target_path(Path("/" + value), verb="mkdir")
            if not local_ok:
                reserved = f" | as a mount's own path: {local_why}"
        print(f"{label:16} {'lawful' if ok else 'refused':8} {why}{reserved}")
    print("NFC of the NFD form equals the NFC form:", unicodedata.normalize("NFC", "café") == "café")

    print("== made ids ==")
    made = {"ses_" + base64.b32encode(secrets.token_bytes(16)).decode("ascii").rstrip("=").lower() for _ in range(100_000)}
    lengths = {len(value) for value in made}
    print("distinct:", len(made), "lengths:", lengths, "all lawful:", all(lawful(value)[0] for value in made))

    print("== owner key ==")

    def owner_key(authority: Authority) -> str:
        names = sorted(set(authority.subject_names))
        payload = json.dumps(["vfs.owner.v1", authority.actor.sub, names], ensure_ascii=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode("ascii")).hexdigest()

    agent = Principal("a:b", kind="agent")
    other = Principal("a", kind="agent")
    one = owner_key(Authority.on_behalf_of(frozenset({Principal("c")}), actor=agent))
    two = owner_key(Authority.on_behalf_of(frozenset({Principal("b:c")}), actor=other))
    print("joined names differ:", one != two)
    scoped = Authority.of(Principal("ada", scopes=frozenset({"x"})))
    plain = Authority.of(Principal("ada"))
    print("scopes ignored:", owner_key(scoped) == owner_key(plain))
    print("anonymous and system differ:", owner_key(Authority.anonymous()) != owner_key(Authority.system()))
    print("system names:", Authority.system().subject_names, Authority.system().actor.sub)
    print("anonymous names:", Authority.anonymous().subject_names, Authority.anonymous().actor.sub)
    try:
        Principal("ada\ud800")
        print("a lone surrogate in a sub: accepted by Principal")
        print("its key:", len(owner_key(Authority.of(Principal("ada\ud800")))))
    except ValueError as exc:
        print("a lone surrogate in a sub: refused by Principal:", exc)
    print("pinned key for Authority.of(Principal('ada')):", owner_key(plain))


if __name__ == "__main__":
    main()
