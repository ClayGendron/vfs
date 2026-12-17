# Credentials

A [credential](../glossary.md#credential) is the secret a [connected server](../glossary.md#connected-server) asks of whoever calls it, with the one header it is sent in. A host connects a server with one credential of its own, or with a [credential store](../glossary.md#credential-store) that answers the credential for each caller. vfs keeps no credential and runs no sign-in of its own.

```python
from vfs import (
    Authority,
    Credential,
    CredentialRequest,
    Principal,
)

token = Credential.bearer("an-opaque-token")
assert repr(token) == "Credential(bearer=<hidden>)"

key = Credential.header("X-Api-Key", "an-opaque-key")
headers: dict[str, str] = {}
key.write_header(headers)
assert list(headers) == ["X-Api-Key"]

request = CredentialRequest(
    server="mail",
    resource="https://mail.example/mcp",
    authority=Authority.of(Principal("ann")),
)


class Vault:
    async def get(
        self, request: CredentialRequest
    ) -> Credential | None:
        if request.authority.actor.sub == "ann":
            return Credential.bearer("anns-token")
        return None


answer = await Vault().get(request)
assert answer is not None
assert answer.same_as(Credential.bearer("anns-token"))
```

::: vfs.Credential

::: vfs.CredentialRequest

::: vfs.CredentialStore
