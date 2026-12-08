# Connect an MCP Client

This guide shows how to point an agent application at a VFS server. It has the setup for Claude Code, Codex, Gemini CLI and opencode, for a Python program, and for the Claude API, each over stdio and over HTTP. Use it once you have a server to connect to.

A client needs to know one of two things. Over stdio it needs **the command that starts the server**, because the client starts it. Over HTTP it needs **the server's URL and a token**, because the server is already running. Every section below gives the client those two things in the form it expects.

## Before You Begin

You need `vfs-py` installed, and you should have finished [Serve a Folder over MCP](../tutorials/serve-a-folder-over-mcp.md). For the HTTP examples you need a running server and a token for it, as [Serve Many People over HTTP](serve-many-people-over-http.md) sets up.

The examples use a server named `files`. The stdio examples serve the folder `/home/ada/handbook`. The HTTP examples reach a server at `https://files.example.com/mcp` with a token held in the environment variable `VFS_TOKEN`.

## Step 1: Give the Client a Command It Can Find

A client starts a stdio server itself, from a folder of its choosing and with its own search path. So the command has to answer two questions for it.

**Which folder is served?** `vfs serve` serves the folder it is started in. Claude Code and Codex start a server in the folder you launched them from, so in that folder `vfs serve` is the whole command. A client that starts its servers somewhere else, as a desktop application does, needs the folder named.

```bash
vfs serve --dir /home/ada/handbook
```

**Where is `vfs`?** When it is installed in a virtual environment the client does not know about, the client cannot find it. Find its full path and use that.

```bash
which vfs
```

```text
/home/ada/project/.venv/bin/vfs
```

If you use `uv`, you can skip the install. This command fetches VFS and runs it, and works from any folder.

```bash
uvx --from vfs-py vfs serve --dir /home/ada/handbook
```

The sections below write the command as `vfs serve --dir /home/ada/handbook`, which works in every client. Leave `--dir` out where the client starts the server in the folder you want, and put the full path of `vfs` or the `uvx` form in its place if your client cannot find it.

## Step 2: Add the Server to Your Client

### Claude Code

Over stdio, everything after `--` is the command. Claude Code starts the server in the folder you launch it from, so `--dir` is only needed to serve a different one.

```bash
claude mcp add files -- vfs serve --dir /home/ada/handbook
```

Over HTTP, give the URL and the header that carries the token.

```bash
claude mcp add --transport http files https://files.example.com/mcp \
  --header "Authorization: Bearer $VFS_TOKEN"
```

To share the setup with everyone who works in a repository, put it in a file named `.mcp.json` at the repository's root. It names no folder, so each person serves their own checkout.

```json
{
  "mcpServers": {
    "files": {
      "command": "vfs",
      "args": ["serve"]
    }
  }
}
```

To run a session in which the VFS server is the agent's only tool, as the tutorial does, start Claude Code this way.

```bash
claude --strict-mcp-config \
  --mcp-config '{"mcpServers":{"files":{"command":"vfs","args":["serve"]}}}' \
  --tools "" \
  --allowedTools "mcp__files__cli"
```

### Codex

Codex reads `~/.codex/config.toml`. Over stdio:

```toml
[mcp_servers.files]
command = "vfs"
args = ["serve", "--dir", "/home/ada/handbook"]
```

Over HTTP, Codex takes the name of the environment variable that holds the token. It does not accept the token itself in the file.

```toml
[mcp_servers.files]
url = "https://files.example.com/mcp"
bearer_token_env_var = "VFS_TOKEN"
```

### Gemini CLI

Gemini CLI reads `~/.gemini/settings.json`. Over stdio:

```json
{
  "mcpServers": {
    "files": {
      "command": "vfs",
      "args": ["serve", "--dir", "/home/ada/handbook"]
    }
  }
}
```

Over HTTP:

```json
{
  "mcpServers": {
    "files": {
      "type": "http",
      "url": "https://files.example.com/mcp",
      "headers": { "Authorization": "Bearer <your token>" }
    }
  }
}
```

### opencode

opencode calls a stdio server `local` and an HTTP server `remote`, and takes the command as one list.

```json
{
  "mcp": {
    "servers": {
      "files": {
        "type": "local",
        "command": ["vfs", "serve", "--dir", "/home/ada/handbook"]
      }
    }
  }
}
```

Over HTTP, turn off opencode's own sign-in when you give it a fixed token, or it will try to sign in first.

```json
{
  "mcp": {
    "servers": {
      "files": {
        "type": "remote",
        "url": "https://files.example.com/mcp",
        "headers": { "Authorization": "Bearer <your token>" },
        "oauth": false
      }
    }
  }
}
```

### A Python Program

The MCP SDK that comes with `vfs-py` has a client. Over stdio it starts the server, as it did in the tutorial.

```python
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

SERVER = StdioServerParameters(
    command="vfs",
    args=["serve", "--dir", "/home/ada/handbook"],
)

async with (
    stdio_client(SERVER) as (read, write),
    ClientSession(read, write) as session,
):
    await session.initialize()
    reply = await session.call_tool("cli", {"command": "ls /"})
```

Over HTTP it takes an HTTP client that carries the token on every request.

```python
import os

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

headers = {"Authorization": f"Bearer {os.environ['VFS_TOKEN']}"}

async with (
    httpx2.AsyncClient(headers=headers) as http,
    streamable_http_client(
        "https://files.example.com/mcp", http_client=http
    ) as (read, write),
    ClientSession(read, write) as session,
):
    await session.initialize()
    reply = await session.call_tool("cli", {"command": "ls /"})
```

### The Claude API

The Claude API reaches an MCP server from Anthropic's own machines, so the server must have a public `https://` address, and stdio is not an option. Name the server in `mcp_servers` and offer its tools with an `mcp_toolset`.

```python
import os

import anthropic

client = anthropic.Anthropic()

response = client.beta.messages.create(
    model="claude-opus-5-5",
    max_tokens=16000,
    betas=["mcp-client-2025-11-20"],
    mcp_servers=[
        {
            "type": "url",
            "name": "files",
            "url": "https://files.example.com/mcp",
            "authorization_token": os.environ["VFS_TOKEN"],
        }
    ],
    tools=[{"type": "mcp_toolset", "mcp_server_name": "files"}],
    messages=[{"role": "user", "content": "What is our MFA policy?"}],
)
```

The same holds for a custom connector in the Claude apps: it needs a public address, and it takes the token as an API key.

### Any Other Client

Every MCP client takes the same two shapes under its own names. For stdio, look for the place it asks for a command and its arguments. For HTTP, look for a URL and a way to set a header, and set `Authorization` to `Bearer` followed by the token. If the client asks which kind of HTTP server it is, the answer is Streamable HTTP, sometimes written `http`.

## Step 3: Check the Connection

Ask the client which servers it has. In Claude Code:

```bash
claude mcp list
```

```text
files: vfs serve --dir /home/ada/handbook - ✓ Connected
```

Then ask the agent something only the files can answer, and watch for a call to `cli`.

When a connection fails, the cause is nearly always one of these.

| What you see | The cause | The fix |
|---|---|---|
| The server fails to start, or "command not found" | The client cannot find `vfs` | Use the full path, as in Step 1 |
| The agent sees the wrong files, or a `.vfs` folder appears somewhere you did not expect | The client started the server in a folder of its own | Name the folder with `--dir` |
| The agent can read and cannot write | The folder's `.vfs/config.toml` gives `read` at that path, or the server was started with `--read-only` | Change the posture in the config file |
| 401 over HTTP | The token is missing, expired, or made for another service | Send a current token whose audience is the server's address |
| The client opens a sign-in page you did not expect | The client sent no token and is trying to sign in by itself | Set the `Authorization` header |
| Over HTTP, the agent sees an empty file system | The caller is named, and holds no grant | Grant the caller access, as in [Control Who Can Access Files](../tutorials/control-who-can-access-files.md) |
| A slow command fails in the client, not in the server | The client waits less time for a tool than the server allows a line | Raise the client's tool timeout above 30 seconds |

## What You Did

You gave a client either the command that starts a server or the address and token of one that is running, and checked that the agent can call `cli`.

## Where to Go Next

- [Serve Many People over HTTP](serve-many-people-over-http.md) sets up the server the HTTP examples reach.
- [The MCP Server](../reference/mcp-server.md) lists what the server answers and why a request is refused.
