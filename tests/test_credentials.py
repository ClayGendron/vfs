"""A credential: a secret that shows nothing of itself, one header, and the request a store is asked with."""

from __future__ import annotations

import copy
import dataclasses
import io
import json
import pickle
import traceback
from typing import Any

import pytest

import vfs
from vfs.authority import MAX_TOKEN_BYTES, Authority, Principal
from vfs.credentials import (
    Credential,
    CredentialRequest,
    CredentialStore,
    inbound_credential,
    inbound_token,
    resource_of,
)

SECRET = "s3cr3t-planted-7f1c0e"
# The six values a token is refused for: empty, two words, a line break, a letter outside ASCII, too long, no str.
REFUSED_STRINGS = ("", "two words", "line\nbreak", "caf\u00e9-token", "x" * (MAX_TOKEN_BYTES + 1))


def _traceback_with_locals(exc: BaseException) -> str:
    out = io.StringIO()
    for line in traceback.TracebackException.from_exception(exc, capture_locals=True).format():
        out.write(line)
    return out.getvalue()


def _credential_frames_locals(exc: BaseException) -> str:
    """The locals of every frame of ``vfs.credentials`` a traceback printed with its locals would show."""
    stack = traceback.TracebackException.from_exception(exc, capture_locals=True).stack
    frames = [frame for frame in stack if frame.filename.endswith("credentials.py") and "src" in frame.filename]
    assert frames
    return repr([frame.locals for frame in frames])


def test_a_credential_shows_nothing_of_itself() -> None:
    cred = Credential.bearer(SECRET)
    shown = (repr(cred), str(cred), f"{cred}", format(cred, ""), f"{cred} {cred!r}")
    for text in shown:
        assert SECRET not in text
    assert repr(cred) == "Credential(bearer=<hidden>)"
    assert str(cred) == repr(cred)
    assert f"{cred:>40}" == repr(cred)
    with pytest.raises(TypeError) as pickled:
        pickle.dumps(cred)
    assert SECRET not in str(pickled.value)
    with pytest.raises(TypeError) as dumped:
        json.dumps({"c": cred})
    assert SECRET not in str(dumped.value)
    assert copy.copy(cred) is cred
    assert copy.deepcopy(cred) is cred
    assert copy.deepcopy([cred])[0] is cred
    twin = Credential.bearer(SECRET)
    assert cred == cred
    assert cred != twin
    assert hash(cred) != hash(twin) or cred is not twin
    assert not hasattr(cred, "__dict__")
    held: Any = cred
    with pytest.raises(AttributeError):
        held._secret = "other"
    with pytest.raises(AttributeError):
        del held._secret
    with pytest.raises(TypeError, match=r"Credential\.bearer or Credential\.header"):
        Credential()
    try:
        raise RuntimeError("boom")
    except RuntimeError as exc:
        local_cred = cred
        rendered = _traceback_with_locals(exc)
    assert local_cred is cred
    assert SECRET not in rendered
    for refused in REFUSED_STRINGS:
        try:
            Credential.bearer(refused)
        except ValueError as exc:
            rendered = _credential_frames_locals(exc)
        else:
            pytest.fail("a refused token was accepted")
        if refused:
            assert refused not in rendered
    not_a_str: Any = 12345
    with pytest.raises(TypeError):
        Credential.bearer(not_a_str)


def test_a_token_that_could_break_a_header_is_refused_without_being_repeated() -> None:
    for refused in REFUSED_STRINGS:
        with pytest.raises(ValueError) as caught:
            Credential.bearer(refused)
        if refused:
            assert refused not in str(caught.value)
        with pytest.raises(ValueError) as named:
            Credential.header("X-Api-Key", refused)
        if refused:
            assert refused not in str(named.value)
    raw: Any = b"bytes-token"
    with pytest.raises(TypeError) as not_str:
        Credential.bearer(raw)
    assert "bytes-token" not in str(not_str.value)
    assert repr(Credential.bearer("x" * MAX_TOKEN_BYTES)) == "Credential(bearer=<hidden>)"
    assert repr(Credential.bearer("a")) == "Credential(bearer=<hidden>)"


def test_a_credential_in_an_errors_data_stops_the_payload() -> None:
    cred = Credential.bearer(SECRET)
    with pytest.raises(TypeError) as caught:
        json.dumps({"kind": "vfs.unavailable", "data": {"credential": cred}})
    assert "Credential" in str(caught.value)
    assert SECRET not in str(caught.value)


def test_a_named_header_is_one_header_and_its_value_is_hidden() -> None:
    cred = Credential.header("X-Api-Key", SECRET)
    headers: dict[str, str] = {}
    cred.write_header(headers)
    assert headers == {"X-Api-Key": SECRET}
    assert repr(cred) == "Credential(header='X-Api-Key', value=<hidden>)"
    assert cred.header_name == "X-Api-Key"
    assert Credential.bearer(SECRET).header_name == "Authorization"
    assert SECRET not in repr(cred)
    bearer_headers: dict[str, str] = {}
    Credential.bearer(SECRET).write_header(bearer_headers)
    assert bearer_headers == {"Authorization": f"Bearer {SECRET}"}
    refused_names = (
        "Authorization",
        "Proxy-Authorization",
        "Host",
        "Cookie",
        "Accept",
        "Content-Type",
        "Content-Length",
        "Transfer-Encoding",
        "Connection",
        "Last-Event-ID",
        "Mcp-Session-Id",
        "Mcp-Protocol-Version",
    )
    for name in refused_names:
        for spelling in (name, name.lower(), name.upper()):
            with pytest.raises(ValueError):
                Credential.header(spelling, "value")
    with pytest.raises(ValueError):
        Credential.header("mcp-anything", "value")
    for bad_name in ("", "X_Api_Key", "X Api", "x" * 65, "X-Api:"):
        with pytest.raises(ValueError):
            Credential.header(bad_name, "value")
    seven: Any = 7
    with pytest.raises(TypeError):
        Credential.header(seven, "value")
    with pytest.raises(ValueError) as blank:
        Credential.header("X-Api-Key", "has a blank")
    assert "has a blank" not in str(blank.value)
    assert Credential.header("x-api-key", "v").found_in("...v...")
    assert Credential.bearer(SECRET).same_as(Credential.header("X-Api-Key", SECRET))
    assert not Credential.bearer(SECRET).same_as(Credential.bearer(SECRET + "x"))
    plain: Any = SECRET
    assert not Credential.bearer(SECRET).same_as(plain)
    assert cred.found_in(f"echo {SECRET} back")
    assert cred.found_in(f"echo {SECRET} back".encode())
    assert not cred.found_in("nothing here")
    assert not cred.found_in(b"nothing here")
    nothing: Any = None
    assert not cred.found_in(nothing)


def test_a_credential_request_is_a_frozen_value_of_three_fields() -> None:
    ann = Authority.of(Principal("ann"))
    request = CredentialRequest(server="mail", resource=resource_of("https://mail.example/mcp"), authority=ann)
    assert [f.name for f in dataclasses.fields(CredentialRequest)] == ["server", "resource", "authority"]
    mutable: Any = request
    with pytest.raises(dataclasses.FrozenInstanceError):
        mutable.server = "other"
    assert request == CredentialRequest(server="mail", resource="https://mail.example/mcp", authority=ann)
    assert resource_of("HTTPS://Mail.EXAMPLE:8443/Mcp?Tenant=A#frag") == "https://mail.example:8443/Mcp?Tenant=A"
    assert resource_of("http://127.0.0.1:8000/mcp") == "http://127.0.0.1:8000/mcp"


def test_the_inbound_token_is_set_for_one_request_and_never_raises() -> None:
    assert inbound_credential() is None
    with inbound_token(SECRET):
        held = inbound_credential()
        assert held is not None
        assert held.same_as(Credential.bearer(SECRET))
        assert repr(held) == "Credential(bearer=<hidden>)"
    assert inbound_credential() is None
    with inbound_token("not a token"):
        assert inbound_credential() is None
    with inbound_token(None):
        assert inbound_credential() is None
    assert inbound_credential() is None


def test_the_three_names_are_exported_and_a_store_is_structural() -> None:
    assert vfs.Credential is Credential
    assert vfs.CredentialRequest is CredentialRequest
    assert vfs.CredentialStore is CredentialStore

    class _Store:
        async def get(self, request: CredentialRequest) -> Credential | None:
            return None

    store: CredentialStore = _Store()
    assert store is not None
