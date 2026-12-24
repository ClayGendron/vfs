# Give an Agent Skills

This guide shows how to install a skill where an agent can find it, check that it is well-formed, and let the agent list and open it. Use it when you want an agent to find instructions and scripts for a task by itself, such as building a report or filling a form.

**A skill is a directory that holds a well-formed `SKILL.md`, stored anywhere.** Nothing else marks it. There is no skills folder to configure and no list to keep: a skill is installed by an ordinary write, shared by a grant and removed by a delete.

**An agent is shown a skill it may read, and no other.** So a skill is opened to an agent by a grant where the skill is stored, as any file is.

## Before You Begin

You need Python 3.11 or later with `vfs-py` installed, and you should know how to run a line with `cli`, as shown in [The Shell](../reference/shell.md).

## Install a Skill

`Skill` holds a skill's name, its description and its instructions, and checks them as it is made. `to_entries(at=...)` gives the entries that store it beneath a directory you choose, and an ordinary write stores them.

```python
from vfs import Authority, Principal, VirtualFileSystem
from vfs.skills import Skill

fs = VirtualFileSystem()
system = Authority.system()
report = Skill(
    name="quarterly-report",
    description=(
        "Build the quarterly report from the sales tables. "
        "Use when asked for a quarter's numbers or its report."
    ),
    instructions="1. Run scripts/build.py with the quarter.",
)
fs.write(
    entries=report.to_entries(at="/team/skills"),
    parents=True,
    authority=system,
)
```

The skill is the directory `/team/skills/quarterly-report`, and its manifest is `/team/skills/quarterly-report/SKILL.md`. The directory's name is the manifest's `name`. A manifest written by hand follows [the format of a skill](../reference/skill-format.md): its `name` and `description` keep the rules stated there, a name that YAML would read as a number or a boolean is quoted, and the frontmatter closes within 64 KiB.

## Check It

`skills --check` says whether the skill is well-formed, and names each rule it breaks. A line runs as a named caller, never as the system, so the skill's author, Ann, runs it:

```python
fs.grant("/team", "ann", "read_write", authority=system)
ann = Authority.of(Principal("ann"))
checked = fs.cli(
    "skills --check /team/skills/quarterly-report",
    authority=ann,
)
assert checked.stdout == (
    "/team/skills/quarterly-report/SKILL.md: ok\n"
)
```

A line other than `ok` names the field and what is wrong with it. [The format of a skill](../reference/skill-format.md) lists every line the check prints beside what mends it.

## Open It to an Agent

Grant the agent `read` where the skill is stored. Then `skills` in a line, run as the agent, prints the skill's directory, a tab, and its description:

```python
fs.grant("/team", "scout", "read", authority=system)
scout = Authority.of(Principal("scout", kind="service"))
listed = fs.cli("skills", authority=scout)
assert listed.stdout == (
    "/team/skills/quarterly-report\t"
    "Build the quarterly report from the sales tables. "
    "Use when asked for a quarter's numbers or its report.\n"
)
```

`skills /team` looks beneath `/team` alone, and `skills -n 20` stops at twenty. The agent then reads the instructions with `cat`:

```python
manifest = fs.cli(
    "cat /team/skills/quarterly-report/SKILL.md",
    authority=scout,
)
head = "---\nname: quarterly-report\n"
assert manifest.stdout.startswith(head)
```

A skill the agent may not read is not listed, and nothing says it is there.

## Find a Skill's Files

A skill's files are ordinary files. `grep`, `glob` and `search` find them as they find any file:

```python
found = fs.cli(
    "grep -rl build.py /team/skills",
    authority=scout,
)
manifest_path = "/team/skills/quarterly-report/SKILL.md"
assert found.stdout == manifest_path + "\n"
```

## See Also

- [The format of a skill](../reference/skill-format.md): the manifest in full, and every line `skills --check` prints.
- [The Shell](../reference/shell.md): `skills` among the builtins vfs runs itself.
