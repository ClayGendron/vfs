# How Jobs, Sessions and Turns Fit Together

This page explains the ideas behind two features that were designed together: a job that is interrupted to ask a person and resumed with the answer, and a session that remembers what an agent has read across a conversation. It says what each thing is, why they are separate things, and why each is stored in the database and not in your program's memory.

> **Sessions and turns are built. Jobs and interrupts are designed and not yet built.** What this page says of a job is written so the design can be agreed before the code is written, and its names may still change.

## The Problem Both Features Solve

An agent's work on one task is spread over time. It reads a file, thinks, and changes the file a minute later. It reaches a change that needs a person's approval, and the person answers after lunch. A chat application handles each message in a new request, often in another process.

Two things go wrong when nothing connects those moments. The agent writes over a change somebody else made after it read the file. And work that stopped to wait for a person cannot carry on, because the program that stopped it is gone.

VFS connects the moments with records it keeps in the database, each named by an id your application holds. Nothing important lives in one process's memory, so any process can pick the work up.

## VFS Never Waits

When a change needs a person, VFS does not ask the person and does not hold the call open. It stops before the change, saves what it needs to carry on, and returns at once. Your application asks the person in its own way, in a chat window or a ticket or an email. When the answer comes, your application hands it to VFS, and the work carries on from where it stopped.

What is saved is never a snapshot of a running program. It is the inputs of the work and the answers given so far, as plain data. To carry on, VFS starts the work again and feeds it the saved answers, so it arrives at the same point without doing anything twice. Every durable system studied for this design works this way, and none saves a running program.

## The Six Things

A [step](../reference/glossary.md#step) is one verb about to run, such as an edit of one file, with its arguments already checked.

A [policy](../reference/glossary.md#policy) is a function you write. VFS shows it each step before the step runs. The policy allows the step, denies it, or says a person must decide. It decides on what the step reaches, which is `step.reach` and what `step.touches(path)` reads, and never on the `paths` argument the caller wrote: a step reaches paths the caller did not write, such as the original path of a file in the trash and the destination of a move.

A [job](../reference/glossary.md#job) is one call you make through VFS. A direct call is a job of one step. A line of shell is a job of many. Most jobs finish inside the call and leave nothing behind. A job is stored only when it is stopped to wait for a person.

An [interrupt](../reference/glossary.md#interrupt) is what a stopped job is waiting for: a message for the person, the shape the answer must have, and a preview of what would change.

A [session](../reference/glossary.md#session) is VFS's side of one conversation: who it is for, what the agent has been shown, where its shell is, and a folder of its own.

A [turn](../reference/glossary.md#turn) is one message from the user and everything the agent does in answer. It divides a session's work into parts, and it is the point a session is taken back to.

## Why a Session Is Three Separate Things

The word "session" has meant several different things in the history of computing, and designs have failed where those things were merged. VFS keeps three apart.

The first is a context: who is acting, under which name, and where its shell is. The second is a record of what the agent has been shown. VFS calls each entry in that record a [stamp](../reference/glossary.md#stamp), and it is what stops a stale write. The third is the work the session started, which is its jobs.

They are separate because they behave differently. The record of what was seen may be lost without breaking anything. A session refuses a change only when it holds a stamp that says the file has moved on, so a forgotten stamp never causes a refusal: the file is changed as the call is written, as one the agent never read. So that record can be written a moment after each read and trimmed when it grows. A job is the opposite: a person may be about to answer it, so it must never be lost or copied. A fork of a session therefore copies what the session has seen and never takes its jobs. If the three were one object, a fork would have to choose one rule for all of them.

## Why a Session Is Stored Under Its Owner

Your application chooses a session's id, usually the id it already has for the conversation, or lets VFS make one. VFS stores the session under two names together: the [owner id](../reference/glossary.md#owner-id) of the people it is for, and the id. The owner is one person, an [audience](../reference/glossary.md#audience) of several, or the system authority. The program that makes the calls is no part of it.

So the id opens nothing by itself. A caller who passes another person's id is not refused: that caller reaches a session of their own under the same id, and nothing of the other person's. Several projects that were studied skipped this and let any caller who knew an id use the session behind it. An id that was unique across the whole file system, and refused to everyone but its first user, would let one caller take the id another caller was about to use. Under an owner, an id cannot be taken from anyone.

The people are what an application must get right. They come from its own check of who the user is, never from the browser, as [Keep a Session for Each Conversation](../how-to/keep-a-session-for-each-conversation.md) says.

## Where Each Thing a Session Keeps Lives

| What | Where it is kept | Why there |
|---|---|---|
| The session, its turns, its stamps and its shell's place | The kernel's own records, in the root storage's database | They are about calls, not files, and they must be found from any mount |
| The session's folder | The root storage, as ordinary files under `/tmp` | An agent reads and writes it with the ordinary verbs |
| The record of what the session changed | Each mount the change was made on, beside the files | It is written in the change's own transaction, so a change and its record cannot part |

The third row is the one that is not with the rest. A rewind that puts files back must know exactly what the session did to each file. If the record were written after the change, in another database, a crash between the two would leave a change with no record, and a rewind would leave that file as it was without saying so. So the record is a row on the same mount, committed with the change or not at all. It is filed under the session's *life*, a name VFS gives each stored session once, so the record of a removed session is never taken for the record of a new session that was given the same id.

## Why a Turn Has an Id of Its Own

A chat application lets a user edit an earlier message. The conversation keeps its id, and everything after that message is thrown away. No chat protocol tells the server this has happened. The server only receives a shorter history.

Your application knows which message was edited, so it tells VFS, by the turn's id. The same id can name the turn in your chat history and in your agent framework too, which is what lets all three go back to one point together. VFS does not try to detect an edit by itself. Servers that guess from the message list get it wrong.

## What a Rewind and a Fork Change

Both change what a session remembers, and both leave the files alone unless you ask otherwise.

A rewind takes one session back to before a turn. It forgets what the agent saw from that turn on, and what earlier turns saw comes back as it was. A fork starts a new session from that point and leaves the first one as it is.

A fork may be for other people than its parent, as when someone joins a conversation. When every one of the new people was in the first session, the fork is given what that session was shown and where its shell stood. When any of them was not, the fork is given the turns alone. What a session was shown is what its people were allowed to read, and a stamp says that a file existed and at which version. Handing that to a person who was not there would tell them of files they may have no right to see.

The files are shared. There is one file system, and a fork works on the same files as its parent. Each session is protected from the other by its own record of what it has seen: when one changes a file, the other's next write to that file is refused until its agent reads it again. Every agent system that was studied shares files across a fork. The ones that tried to give each branch its own copy paid for it on every read.

A rewind can also put files back. VFS records what a session changed in each turn, so a rewind can restore exactly those files. It restores a file only when nobody else has changed it since, and it is all or nothing: one file that cannot go back stops the whole rewind, which then changes nothing and names each such file. A conversation taken half way back would match neither what the agent remembers nor what the user sees. It never restores from a snapshot of a whole directory, which is how other tools came to overwrite other people's work.

## Why a Policy That Fails Refuses

A policy is a guard, and a broken guard should stop the work. If a policy raises an error, returns something that is not a decision, or takes too long, the step is refused. The other choice, letting the step through when its guard breaks, would turn every bug in a policy into a hole in it.

For the same reason a policy can only narrow what a caller may do. For a change, VFS checks the caller's rights first, and a policy is asked only about a change the caller already has the right to make.

## Where to Go Next

- [Keep a Session for Each Conversation](../how-to/keep-a-session-for-each-conversation.md) shows a session in use.
- [Interrupt a Job and Ask a Person](../how-to/interrupt-a-job-and-ask-a-person.md) shows a policy, an interrupt and a resume.
- [Planned API](../reference/planned-api/index.md) lists every name and argument.
