# Serve a Folder over MCP

In this tutorial, you will serve a folder on your disk to an AI agent over the Model Context Protocol, MCP. You will start the server with one command, run an agent whose only tool is that server, watch the agent read and change your files, and then limit what it may change.

MCP is the protocol that agent applications such as Claude Code, Codex and Gemini CLI use to reach tools they do not ship with. In [Give an AI Agent the File System](give-an-ai-agent-the-file-system.md) you wrote the tool yourself, inside your own program. Here you write no tool and no Python. **You run `vfs serve` in a folder, and any MCP client can work in that folder through VFS.**

It takes about ten minutes and runs in a terminal.

## Before You Begin

You need Python 3.11 or later with `vfs-py` installed.

```bash
pip install vfs-py
```

You also need [Claude Code](https://code.claude.com/docs), which this tutorial uses as the agent. Any other MCP client works the same way, and [Connect an MCP Client](../how-to/connect-an-mcp-client.md) has the setup for each.

## Step 1: Make a Folder with a Few Files

Create a folder with three short files in it, and move into it.

```bash
mkdir -p handbook/policies handbook/runbooks
cd handbook

printf 'All logins require MFA.\nReport a lost device within 24 hours.\n' \
  > policies/mfa.md
printf 'Passwords rotate every 90 days.\nMFA is required to reset a password.\n' \
  > policies/passwords.md
printf 'To reset MFA, open a ticket with the service desk.\n' \
  > runbooks/reset-mfa.md
```

These are ordinary files on your disk. If you would rather use a folder of your own, move into it and skip this step.

## Step 2: Start the Server

Run `vfs serve` in the folder.

```bash
vfs serve
```

```text
vfs: indexing /home/ada/handbook
  ████████████████████  3 of 3 files  100%
vfs: indexed 3 files into .vfs/storage.db in 0.1s
vfs: serving the cli tool over stdio, as local_mcp; everyone holds read_write
```

The command did three things.

**It read the folder into a database.** VFS created a folder named `.vfs` and, inside it, the database `storage.db`. Every file under `handbook` now has a row there, indexed so that a search does not have to open each file. Your files have not moved and have not changed.

The second line of output is a progress bar. With three files it is full before you can read it. On a folder of thousands of files it fills as the files are read, and shows how many are done and how many are left, so you can see that a long first run is working and how far along it is. This happens once. A later start reads only what changed.

**It served this folder and nothing else.** To a client, the folder you ran the command in is `/`. The file `policies/mfa.md` is `/policies/mfa.md`. Nothing above the folder exists, so an agent cannot reach the rest of your disk.

**It named the caller.** Every call a client makes runs as a caller named `local_mcp`. You did not have to say who is calling. The last line of output says what that caller may do: everyone holds `read_write`, so the agent may read and change any file here. You will narrow that in Step 6.

The server is now waiting for a client on its standard input, and it will answer on its standard output. That pair of streams is called stdio, and it is how a client talks to a server it started itself. Nothing listens on the network.

Press Ctrl+C to stop it. From here on, the client will start the server for you.

## Step 3: Start an Agent Whose Only Tool Is VFS

Claude Code comes with tools of its own for reading files and running commands. Turn all of them off and give it the VFS server instead, so that everything the agent does goes through VFS. Run this in the `handbook` folder.

```bash
claude --strict-mcp-config \
  --mcp-config '{"mcpServers":{"files":{"command":"vfs","args":["serve"]}}}' \
  --tools "" \
  --allowedTools "mcp__files__cli"
```

| Part | What it does |
|---|---|
| `--mcp-config '…'` | Tells Claude Code about one MCP server, named `files`, and the command that starts it: `vfs serve` |
| `--strict-mcp-config` | Uses that server only, and ignores any other MCP server you have set up |
| `--tools ""` | Turns off every tool Claude Code ships with |
| `--allowedTools "mcp__files__cli"` | Lets the agent call the server's tool without asking you each time |

Claude Code starts `vfs serve` itself, in the folder you are in. The server finds `.vfs/storage.db` already there, checks it against the folder, and is ready at once. That is why you ran the command by hand first: the indexing was done where you could watch it, and the agent does not wait for it.

Ask the agent what it can do.

```text
> What tools do you have?
```

It has one. **The server offers a single tool, named `cli`**, which takes a line of bash in its `command` argument and replies with what the line printed. It is the same call as `fs.cli` in [Use the CLI](use-the-cli.md). An agent already knows `grep`, `cat` and `ls`, so one tool is all it needs.

## Step 4: Ask a Question

Ask something the files can answer.

```text
> What do I do if I lose my phone and can't pass MFA?
```

You will see calls like these as the agent works. The exact commands differ from one run to the next.

```text
files - cli (command: "grep -ril mfa /")
files - cli (command: "cat /policies/mfa.md /runbooks/reset-mfa.md")
```

It then answers from what it read: report the lost device within 24 hours, and open a ticket with the service desk to reset MFA. Nobody told the agent which files to read. It searched, found them, and read them, and every one of those steps was a command it already knew.

## Step 5: Change a File from Each Side

Ask the agent to change a file.

```text
> Add a line to /policies/mfa.md saying hardware keys are preferred.
```

```text
files - cli (command: "echo 'Hardware keys are preferred.' >> /policies/mfa.md")
```

Now open a second terminal, move into `handbook`, and look at the file on your disk.

```bash
cat policies/mfa.md
```

```text
All logins require MFA.
Report a lost device within 24 hours.
Hardware keys are preferred.
```

**The agent's change is in your file.** VFS wrote it to the database and to the disk, so the two agree.

It works the other way too. In the second terminal, change a file yourself.

```bash
echo 'The service desk answers within one hour.' >> runbooks/reset-mfa.md
```

Then ask the agent about it.

```text
> How fast does the service desk answer?
```

The agent finds the line you just wrote. While the server runs, it watches the folder, and a file you add, change or delete is brought into the database within moments. You do not restart anything, and you do not ask for a sync.

## Step 6: Limit What the Agent May Change

So far the agent may change any file. You set what it may do in a file named `config.toml` in the `.vfs` folder. In the second terminal, create it.

```bash
cat > .vfs/config.toml <<'EOF'
[posture]
"/" = "read"
"/runbooks" = "read_write"
EOF
```

A posture is the access everyone holds at a path. This file says that everyone may read the whole folder, and may also write under `/runbooks`. **The running server picks the change up as soon as you save the file.** Go back to the agent and ask it to change a policy.

```text
> Add a line to /policies/passwords.md saying passphrases are allowed.
```

```text
files - cli (command: "echo 'Passphrases are allowed.' >> /policies/passwords.md")
bash: line 1: /policies/passwords.md: Permission denied
[exit code: 1]
```

The write is refused, and the agent tells you it is not allowed to change that file. The file on your disk is untouched. Now ask it to change a runbook.

```text
> Add a line to /runbooks/reset-mfa.md saying tickets are tracked in the help portal.
```

That write succeeds, and the line is in the file on your disk. You changed what the agent may do by changing one line of a config file. You did not change the server, the tool or the agent.

To serve a folder with no writing at all, without a config file, start the server with `vfs serve --read-only`.

## What You Did

You served a folder over MCP, ran an agent that could act only through VFS, watched edits pass in both directions, and limited the agent to writing in one folder.

- **One command serves a folder.** `vfs serve` reads the folder into `.vfs/storage.db`, keeps the two in step, and serves that folder and nothing above it.
- **The server offers one tool.** `cli` runs a line of bash and replies with what it printed and how it ended.
- **A config file says what the agent may do.** `.vfs/config.toml` sets the access at each path, and a change to it takes effect on the running server.

To clean up, leave Claude Code and delete the `handbook` folder. To stop serving a folder of your own and keep its files, delete only its `.vfs` folder.

## Where to Go Next

- [Connect an MCP Client](../how-to/connect-an-mcp-client.md) has the setup for Codex, Gemini CLI and other clients.
- [Serve Many People over HTTP](../how-to/serve-many-people-over-http.md) runs one server for a whole team, where each request carries a token that names its caller.
- [The MCP Server](../reference/mcp-server.md) lists every option of `vfs serve`, every key of the config file and every part of a reply.
- [How VFS Is Served over MCP](../explanation/how-vfs-is-served-over-mcp.md) explains why there is one tool and why a folder is kept in a database.
