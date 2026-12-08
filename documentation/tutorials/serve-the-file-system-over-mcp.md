# Serve the File System over MCP

In this tutorial, you will serve a file system to an AI agent over the Model Context Protocol, MCP. You will start the server with one command, call its tool yourself to see what an agent sees, connect a real agent, and then limit what that agent may change.

MCP is the protocol that agent applications such as Claude Code, Codex and Gemini CLI use to reach tools they do not ship with. In [Give an AI Agent the File System](give-an-ai-agent-the-file-system.md) you wrote the tool yourself, inside your own program. Here you write no tool. **VFS serves one, and any MCP client can use it.**

It takes about ten minutes and runs in a terminal, because an MCP client starts the server as a program of its own.

## Before You Begin

You need Python 3.11 or later, and you should have finished [Keep Your Files in a Database](keep-your-files-in-a-database.md) and [Control Who Can Access Files](control-who-can-access-files.md). Install VFS with its MCP extra.

```bash
pip install "vfs-py[mcp]"
```

The extra brings the MCP SDK and the `vfs` command. The last two steps use Claude Code as the agent. Any other MCP client works the same way, and [Connect an MCP Client](../how-to/connect-an-mcp-client.md) has the setup for each.

## Step 1: Create a File System on a Database

A server and the program that fills it are two programs, so the files must live somewhere both can reach. Save this as `make_files.py` in an empty folder and run it with `python make_files.py`.

```python
from vfs import SQLiteStorage, VirtualFileSystem

fs = VirtualFileSystem(storage=SQLiteStorage(path="notes.db"))

files = {
    "/policies/mfa.md": (
        "All logins require MFA.\n"
        "Report a lost device within 24 hours.\n"
    ),
    "/policies/passwords.md": (
        "Passwords rotate every 90 days.\n"
        "MFA is required to reset a password.\n"
    ),
    "/runbooks/reset-mfa.md": (
        "To reset MFA, open a ticket with the service desk.\n"
    ),
}

for path, content in files.items():
    fs.write(path=path, content=content, parents=True)

fs.close()
```

The script prints nothing. The folder now holds `notes.db`, a SQLite database with three files in it.

## Step 2: Start the Server

Start the server from the same folder.

```bash
vfs serve --db notes.db --as ada
```

```text
vfs: serving the cli tool over stdio, as ada through service:mcp
```

The command prints one line and then waits. `--db` names the database to serve. `--as` names the person every call is made for, here Ada. **The server never runs a call for nobody.** You either name the caller, as you did here, or you say in so many words that callers with no name are admitted.

The server is waiting for a client to speak to it on its standard input, and it will answer on its standard output. That pair of streams is called stdio, and it is how a client talks to a server it started itself. Nothing listens on the network.

Press Ctrl+C to stop it. From here on, a client will start the server for you.

## Step 3: Call the Tool Yourself

Before you hand the server to an agent, see what the agent will see. Save this as `try_it.py` beside `notes.db`.

```python
import asyncio

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

SERVER = StdioServerParameters(
    command="vfs",
    args=["serve", "--db", "notes.db", "--as", "ada"],
)


async def main():
    async with (
        stdio_client(SERVER) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()

        listed = await session.list_tools()
        print([tool.name for tool in listed.tools])

        reply = await session.call_tool(
            "cli", {"command": "grep -rl MFA / | sort"}
        )
        print(reply.content[0].text)


asyncio.run(main())
```

Run it with `python try_it.py`.

```text
['cli']
/policies/mfa.md
/policies/passwords.md
/runbooks/reset-mfa.md
```

The script started the server, asked which tools it offers, and called one. **The server offers one tool, named `cli`.** It takes a line of bash in its `command` argument and replies with what the line printed, exactly as `fs.cli` did in [Use the CLI](use-the-cli.md).

An agent already knows `grep`, `cat` and `ls`, so one tool is all it needs. It does not have to learn a tool for each kind of search, and its context holds one tool description, not twenty.

## Step 4: See What a Failure Looks Like

An agent reads only the text of a reply, so the text has to say how the line ended. Replace the command in `try_it.py` with one that finds nothing, and run the script again.

```python
        reply = await session.call_tool(
            "cli", {"command": "grep -c Kerberos /policies/mfa.md"}
        )
        print(reply.content[0].text)
        print(reply.is_error)
```

```text
['cli']
0
[exit code: 1]
False
```

`grep` found no match, so it printed a count of `0` and exited with code 1, as it does in a terminal. The reply ends with that exit code on a line of its own. **The call itself did not fail**, so `is_error` is `False`. The line ran to its end, and the agent can read the result and go on.

`is_error` is `True` only when the line could not run as written: it did not parse, it ran out of time, or it was ended by a budget.

## Step 5: Connect an Agent

Register the server with Claude Code. Use the full path of `notes.db`, because Claude Code starts the server from its own folder.

```bash
claude mcp add notes -- vfs serve --db /full/path/to/notes.db --as ada
```

Start Claude Code and ask a question the files can answer.

```text
> Using the notes server, what do I do if I lose my phone and can't pass MFA?
```

The agent searches the files and reads what it finds. You will see calls like these as it works. The exact commands differ from one run to the next.

```text
notes - cli (command: "grep -ril mfa /")
notes - cli (command: "cat /policies/mfa.md /runbooks/reset-mfa.md")
```

It then answers from what it read: report the lost device within 24 hours, and open a ticket with the service desk to reset MFA. Nobody told the agent which files to read. It found them, as it did in the earlier tutorial, and this time it did so through a server that any agent can use.

## Step 6: Limit What the Agent May Change

The agent runs as Ada, and a new file system is open, so the agent can change or delete any file. Ask it to try.

```text
> Add a line to /policies/mfa.md saying hardware keys are preferred.
```

The agent appends the line, and the file changes. That is right for a folder of your own notes and wrong for a company's policies. Close the file system and give Ada read access only. Save this as `lock.py` and run it.

```python
from vfs import Authority, SQLiteStorage, VirtualFileSystem

fs = VirtualFileSystem(storage=SQLiteStorage(path="notes.db"))
system = Authority.system()

fs.set_posture("/", "none", authority=system)
fs.grant("/", "ada", "read", authority=system)

fs.close()
```

The script prints nothing. Now nobody gets in without a grant, and Ada's grant lets her read. You do not need to restart anything, because every call is judged when it is made. Ask the agent to change the file again.

```text
> Add another line to /policies/mfa.md.
```

```text
notes - cli (command: "echo 'Keys are replaced every 3 years.' >> /policies/mfa.md")
bash: line 1: /policies/mfa.md: Permission denied
[exit code: 1]
```

The write is refused, and the agent tells you it is not allowed to change the file. It can still read and search every file. **The agent can do exactly what Ada can do, and nothing more.** You changed what the agent may do by changing a grant. You did not change the server, the tool or the agent.

## What You Did

You served a file system over MCP, called its tool by hand, connected an agent, and limited that agent to reading.

- **One command serves the file system.** `vfs serve` needs a database and the name of the caller.
- **The server offers one tool.** `cli` runs a line of bash and replies with what it printed and how it ended.
- **Every call is made for a named caller.** The agent holds that caller's access and no more, and a change to a grant takes effect on the next call.

When you are done, remove the server from Claude Code with `claude mcp remove notes`, and delete the folder.

## Where to Go Next

- [Connect an MCP Client](../how-to/connect-an-mcp-client.md) has the setup for Codex, Gemini CLI, VS Code and other clients.
- [Serve Many People over HTTP](../how-to/serve-many-people-over-http.md) runs one server for a whole team, where each request carries a token that names its caller.
- [The MCP Server](../reference/mcp-server.md) lists every option of `vfs serve` and every part of a reply.
- [How VFS Is Served over MCP](../explanation/how-vfs-is-served-over-mcp.md) explains why there is one tool and why every call names its caller.
