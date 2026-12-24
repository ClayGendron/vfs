# The Format of a Skill

This page states the format of a skill in full. It is the one place the format is written down: [Give an agent skills](../how-to/give-an-agent-skills.md) and the manual of `skills` point here.

**A skill is a directory that holds a file named exactly `SKILL.md`, and that file is well-formed.** Nothing else marks a skill. There is no setting to turn on, no reserved directory and no list of skills: a skill is stored anywhere, granted, moved and searched as any other directory. The file `SKILL.md` is the skill's [manifest](glossary.md#manifest). `skill.md`, in lower case, is no manifest.

## An Example

A skill named `quarterly-report`, stored under `/team/skills`:

```text
/team/skills/quarterly-report/
  SKILL.md
  scripts/build.py
  templates/report.md
```

Its `SKILL.md`:

```markdown
---
name: quarterly-report
description: >-
  Build the quarterly report from the sales tables.
  Use when asked for a quarter's numbers or its report.
license: MIT
metadata:
  owner: finance
---

# Quarterly report

1. Run `scripts/build.py` with the quarter, such as `2026-Q3`.
2. Fill `templates/report.md` with what it prints.
```

`skills /team` in a line prints one line for it, the directory, a tab, and the description:

```text
/team/skills/quarterly-report	Build the quarterly report from the sales tables. Use when asked for a quarter's numbers or its report.
```

## The Frontmatter

The manifest begins with its frontmatter, a block of YAML.

- The first line is exactly `---`.
- A later line that is exactly `---` closes it. That line ends within the first 65,536 bytes of the file, counted as UTF-8. A manifest whose frontmatter runs longer is no skill.
- Between the two, the lines are `key: value` pairs of YAML, a mapping. A list, or nothing at all, is not.
- No mapping in it holds a YAML merge key, `<<`, which copies another mapping's keys. Write the keys out. A manifest that holds one is no skill, and the check prints it as YAML that is not valid.
- A line may end with LF or with CRLF. A file that begins with a byte-order mark is refused.

Only `name` and `description` decide whether the directory is a skill. Of a key written twice, the last is read.

## `name`

`name` is 1 to 64 characters of lower-case letters, digits and single hyphens. It does not begin or end with a hyphen and holds no two hyphens together, so `pdf-tools` is a name and `Pdf_Tools`, `-pdf` and `pdf--tools` are not. **The name is the name of the directory that holds the manifest**, so the skill above lives in a directory named `quarterly-report`. A `SKILL.md` at `/` makes no skill, since `/` has no name.

## `description`

`description` is 1 to 1,024 characters of text, not blank, with no `<` or `>`. Write it to say what the skill does and when to use it: it is the one line `skills` shows, and an agent decides from it whether to open the skill. A description written over several lines is shown on one, with each run of white space made one space.

## The Keys vfs Keeps and Does Not Read

A manifest may hold three more keys. vfs keeps them, and they decide nothing about whether the directory is a skill. `Skill`, the type that writes a manifest, holds them to these rules:

- `license`: text, not blank, such as `MIT`.
- `compatibility`: text of at most 512 characters, not blank, such as `Needs Python 3.11`.
- `metadata`: a mapping of text to text.

None of them holds `<` or `>`.

## The Body

After the closing `---` comes the body, ordinary Markdown: the skill's instructions. vfs does not judge it. A skill's other files, such as `scripts/build.py`, are ordinary files beside the manifest.

## Mistakes YAML Invites

- **A name YAML reads as something else.** `name: 123` is a number, `name: true` and `name: yes` are booleans, `name: null` is nothing and `name: 2026-01-01` is a date, and none is text. Put such a name in quotes: `name: '123'`.
- **A colon in the description.** `description: Note: read first` is not valid YAML. Put the description in quotes, or write it as a block:

    ```yaml
    description: >
      Note: read first. Use when the notes are long.
    ```

- **Line ends.** LF and CRLF both work.
- **A byte-order mark.** Save the file without one.
- **Bytes.** Write a manifest as text, with `content=`, and not as bytes with `data=`. A `SKILL.md` stored as bytes is no manifest, even when its bytes are plain ASCII.

## Checking a Skill

`skills --check` says whether a skill is well-formed. Give it the skill's directory, or its `SKILL.md`:

```text
$ skills --check /team/skills/quarterly-report
/team/skills/quarterly-report/SKILL.md: ok
$ skills --check /home/ann/skills/tidy-notes
/home/ann/skills/tidy-notes/SKILL.md: name: must be lower-case letters, digits and single hyphens
/home/ann/skills/tidy-notes/SKILL.md: name: must be the name of its directory, `tidy-notes`
/home/ann/skills/tidy-notes/SKILL.md: description: is missing
```

That second manifest holds `name: Tidy Notes` and no `description`. The check prints `MANIFEST: ok`, or one line `MANIFEST: FIELD: WORDS` for each rule the manifest breaks. It exits 0 when every path is `ok`, 1 when any path has a fault, and 2 on trouble, such as a path that is not there, which outranks a fault. A directory is listed by `skills` exactly where `skills --check` of it prints `ok`. `glob -t f SKILL.md /team | skills --check --files-from=-` checks every manifest beneath `/team`.

## Every Line the Check Prints

| Field | Words | What mends it |
|---|---|---|
| `file` | is not named SKILL.md | Rename the file to `SKILL.md`. Its text is still judged. |
| `file` | holds no SKILL.md | The directory holds no manifest you may see. Write one, or check another directory. |
| `file` | is not text; write it as text | Write the manifest again with `content=`. |
| `file` | is beneath /tmp, where no skill is kept | Store the skill outside a session's folder. |
| `file` | is not where a skill is kept | The path is beneath a view of the root, such as `/trash` or `/mcp`. Check the skill where it is stored. |
| `file` | begins with a byte-order mark; remove it | Save the file without the mark. |
| `file` | is at `/`, which has no name a skill can take | Move the manifest into a directory named as the skill. |
| `frontmatter` | the first line must be `---` | Begin the file with a line `---`. |
| `frontmatter` | no line `---` closes it | Add a line `---` after the last key. |
| `frontmatter` | does not close within 65,536 bytes | Shorten the frontmatter: only `name` and `description` are read. |
| `frontmatter` | is not valid YAML, near line `N` | Mend the YAML near that line. A colon in a value needs quotes, and a merge key, `<<`, is written out as the keys it copies. |
| `frontmatter` | must be lines of `key: value` | Write the frontmatter as keys and values, not as a list. |
| `name` | is missing | Add `name:` with the directory's name. |
| `name` | must be text; put the value in quotes | Quote the name, such as `name: '123'`. |
| `name` | is `N` characters; at most 64 | Shorten the name, and rename the directory to match. |
| `name` | must be lower-case letters, digits and single hyphens | Use only `a` to `z`, `0` to `9` and single hyphens. A directory whose own name breaks this rule is renamed too. |
| `name` | must be the name of its directory, `` `NAME` `` | Make the name and the directory's name the same. |
| `description` | is missing | Add `description:`. |
| `description` | must be text; put the value in quotes | Quote the description. |
| `description` | is blank | Write what the skill does and when to use it. |
| `description` | is `N` characters; at most 1,024 | Shorten the description. |
| `description` | holds `<` or `>`; remove them | Remove the angle brackets. |

A fault of the file or of the frontmatter is printed alone, since nothing after it can be judged, but for the one of `/`. Every fault of `name` and of `description` is printed together. No line holds any text of the manifest: only fixed words, a count, a line number and the name of the directory.
