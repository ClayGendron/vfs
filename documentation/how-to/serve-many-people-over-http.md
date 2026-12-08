# Serve Many People over HTTP

This guide shows how to run one VFS server that a whole team's agents share. The tutorial served one person's folder to one agent on one machine. This server holds its files in a database, is reached over the network, and answers each person under that person's own access. Each request carries a token from your identity provider, the server proves the token, and the call runs with the access of the person the token names. Use it when the agents are not all on one machine, or when the files belong to more than one person.

**The server does not decide who a person is, and it does not decide what they may do.** Your identity provider says who is calling, and the grants in the file system say what that person may see and change. The server stands between the two: it proves the token and passes the name on. So this guide has three parts. You set the grants, you tell the server how to prove a token, and you start it.

## Before You Begin

You need `vfs-py` installed, and you should have finished [Serve a Folder over MCP](../tutorials/serve-a-folder-over-mcp.md) and [Control Who Can Access Files](../tutorials/control-who-can-access-files.md). The file system should be on a database, as [Take VFS to Production](take-vfs-to-production.md) describes.

You also need an identity provider that issues access tokens as signed JWTs, such as Microsoft Entra, Okta, Auth0 or Keycloak. From it you need three facts.

| Fact | Example in this guide |
|---|---|
| The issuer, the `iss` value in its tokens | `https://login.example.com/` |
| Where it publishes its signing keys | `https://login.example.com/.well-known/jwks.json` |
| What the `sub` of a person's token looks like | `ada@example.com` |

The examples serve the file system at `https://files.example.com`.

## Step 1: Close the File System and Grant by Name

A new file system gives everyone `read_write`. On a shared server that would let every person change every file, so close it first. Then grant access to the names your tokens carry.

```python
from vfs import Authority

system = Authority.system()

await fs.set_posture("/", "none", authority=system)

await fs.add_member("group:eng", "ada@example.com", authority=system)
await fs.add_member("group:eng", "grace@example.com", authority=system)

await fs.grant("/handbook", "group:eng", "read", authority=system)
await fs.grant("/eng", "group:eng", "contribute", authority=system)
```

**The name in a grant is the `sub` of the token, character for character.** The server keeps `sub` exactly as it was signed. If your provider puts an opaque id there, such as `00u1a2b3c4`, then that id is the name you grant to and the name you add to a group.

Groups are kept in the file system, as the example shows. The server does not read a `groups` claim from a token, so a change at your provider does not change access here until you call `add_member` or `remove_member`.

## Step 2: Tell Your Provider about the Server

Register the server with your identity provider as an API, or a resource, with this identifier:

```text
https://files.example.com/mcp
```

A token made for the server then carries that value as its audience, `aud`. **The server accepts only tokens made for it.** A token a person holds for another service, or one a client got for signing that person in, is refused. That is what stops a token stolen from one service being replayed at this one.

## Step 3: Build the Verifier

The verifier is the object that proves a token. Give it the three facts.

```python
from vfs.mcp import PyJWTVerifier

verifier = PyJWTVerifier(
    issuer="https://login.example.com/",
    audience="https://files.example.com/mcp",
    jwks_url="https://login.example.com/.well-known/jwks.json",
)
```

The verifier fetches the provider's keys from `jwks_url` and keeps them. When the provider starts signing with a new key, the verifier sees a key it does not know, fetches the keys again, and carries on. You do not restart the server when keys rotate.

It allows 60 seconds of difference between the provider's clock and the server's. Pass `leeway=` to change that.

If your tokens are not JWTs, or you prove them some other way, write a verifier of your own. It is any object with one method, `verify_token`, as [The MCP Server](../reference/mcp-server.md#the-token-verifier) describes.

## Step 4: Start the Server

Save this as `server.py`.

```python
import asyncio

from vfs import AsyncVirtualFileSystem, PostgresStorage
from vfs.mcp import PyJWTVerifier, serve


async def main():
    fs = AsyncVirtualFileSystem(
        storage=PostgresStorage(
            url="postgresql+asyncpg://vfs@db.internal/files",
            schema="files",
        ),
    )
    verifier = PyJWTVerifier(
        issuer="https://login.example.com/",
        audience="https://files.example.com/mcp",
        jwks_url="https://login.example.com/.well-known/jwks.json",
    )
    try:
        await serve(
            fs,
            transport="http",
            token_verifier=verifier,
            host="0.0.0.0",
            port=8000,
            public_url="https://files.example.com",
        )
    finally:
        await fs.close()


asyncio.run(main())
```

```text
vfs: serving https://files.example.com/mcp (cli) and /mcp/verbs (verbs), callers named by tokens from https://login.example.com/
```

`host` and `port` are where the server listens. `public_url` is the address clients use, which is different whenever a proxy stands in front. The server needs it for two things: to recognise requests that were sent to it, and to tell a client where to sign in.

The same server starts from the command line. Put the file system in a module, here `app.py`, under a name, here `fs`, and the command builds the verifier from its options.

```bash
vfs serve app:fs --transport http --host 0.0.0.0 --port 8000 \
  --public-url https://files.example.com \
  --issuer https://login.example.com/ \
  --audience https://files.example.com/mcp \
  --jwks-url https://login.example.com/.well-known/jwks.json
```

## Step 5: Put It behind HTTPS

The server speaks plain HTTP. A token sent over plain HTTP can be read by anyone on the path, so on any network you do not control, put a proxy or a load balancer in front that accepts HTTPS and forwards to port 8000. Every common one works. The proxy must pass the `Authorization` header through unchanged.

You can run more than one copy of the server behind the proxy. **No request depends on the one before it**, so any copy can answer any request, and you need no sticky routing.

## Step 6: Check Each Kind of Request

Send a request with no token.

```bash
curl -i -X POST https://files.example.com/mcp \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

```text
HTTP/1.1 401 Unauthorized
WWW-Authenticate: Bearer resource_metadata="https://files.example.com/.well-known/oauth-protected-resource/mcp"
```

The server refuses it, and tells the client where to learn how to sign in. A client that can sign a person in by itself follows that address to your provider. Now send the same request with a token for Ada.

```bash
curl -s -X POST https://files.example.com/mcp \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $VFS_TOKEN" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"cli","arguments":{"command":"ls /"}}}'
```

```text
{"jsonrpc":"2.0","id":1,"result":{"content":[{"type":"text","text":"eng\nhandbook\n"}],"isError":false}}
```

Ada sees the two folders her group was granted. A person in no group sees an empty file system. A file system that looks empty to a named caller nearly always means that caller holds no grant.

## Step 7: Connect the Agents

Give each person's client the address `https://files.example.com/mcp` and a token. [Connect an MCP Client](connect-an-mcp-client.md) has the setup for each client.

## Step 8: Read Who Called What

The server writes one log record for each tool call, on the `vfs.mcp` logger.

```text
INFO vfs.mcp call subjects=ada@example.com actor=claude-code client=claude-code/2.1 tool=cli outcome=ok
INFO vfs.mcp call subjects=grace@example.com actor=service:mcp client=codex/0.9 tool=cli outcome=vfs.permission_denied
```

`subjects` is the person the call was made for. `actor` is the program that made it, read from the token where the token names one. `client` is what the client says about itself, which nothing proves. A record holds no command, no path and no token, so the log can be kept and shared like any other.

## Serving Callers with No Name

To serve files that anyone may read without signing in, such as public documentation, say so when you start the server.

```python
await fs.set_posture("/", "none", authority=system)
await fs.set_posture("/docs", "read", authority=system)

await serve(
    fs,
    transport="http",
    token_verifier=verifier,
    allow_anonymous=True,
    host="0.0.0.0",
    port=8000,
    public_url="https://files.example.com",
)
```

A request with no token then runs as the anonymous caller, who holds exactly what the posture gives everyone: here, reading under `/docs` and nothing else. A request with a token still runs as the person it names. A request with a bad token is still refused.

**Set the posture before you allow anonymous callers.** The server applies the posture it finds and adds no check of its own, and a new file system's posture is `read_write`.

## What You Did

You closed the file system and granted access by the names your tokens carry, built a verifier from your provider's issuer and keys, started the server, and checked that it refuses a request with no token and answers one with a good token as the person it names.

## Where to Go Next

- [The MCP Server](../reference/mcp-server.md) lists every argument of `serve`, every status the server answers, and what it leaves to a gateway.
- [How VFS Is Served over MCP](../explanation/how-vfs-is-served-over-mcp.md) explains why the server keeps no session and what access control does and does not protect against.
