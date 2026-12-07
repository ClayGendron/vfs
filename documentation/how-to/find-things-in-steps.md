# Find Things in Steps

This guide shows how to chain `glob`, `grep`, `search` and `traverse` in one line of the shell, so that each step narrows or follows what the step before it found. Use it when no single verb answers the question, such as "which of the files with a security note are about token expiry" or "what links to the best matches for refunds".

**A step prints paths, one a line, and the next step reads them when it is told to, with `--files-from=-`.** That one option is the whole of it. The four programs print paths already. With the option, each of them also reads paths, so the output of any one can be the input of any other.

**A step never reads a list it was not told to read.** A step that is handed a pipe without the option says so and runs nothing. So a forgotten option is an error you see, never a search of everything that looks like an answer.

## Before You Begin

You need Python 3.11 or later with `vfs-py` installed, and you should know how to run a line with `cli`, as shown in [The Shell](../reference/shell.md).

The examples use nine small files, four links between them, and an agent named Scout. Create them once.

```python
from vfs import Authority, Principal, VirtualFileSystem

fs = VirtualFileSystem()
system = Authority.system()
files = {
    "/docs/refunds.md": (
        "Refund policy\nA refund is paid within 30 days.\n"
    ),
    "/docs/billing.md": "Billing\nSee the refund policy.\n",
    "/docs/sessions.md": (
        "Session design\nA token expiry of one hour.\n"
    ),
    "/docs/outage.md": (
        "Outage postmortem\n"
        "TODO(security): rotate the token.\n"
    ),
    "/docs/faq.md": "VAT: yes\n",
    "/repo/auth.py": (
        "# TODO(security): check the token expiry\n"
    ),
    "/repo/pay.py": "# refund helper\n",
    "/repo/migrations/001.sql": (
        "CREATE TABLE refunds (id int);\n"
    ),
    "/repo/old/migrations/000.sql": "DROP TABLE refunds;\n",
}
for path, content in files.items():
    fs.write(
        path=path, content=content, parents=True,
        authority=system,
    )
links = [
    ("/docs/billing.md", "/docs/refunds.md"),
    ("/docs/outage.md", "/docs/billing.md"),
    ("/docs/outage.md", "/docs/sessions.md"),
    ("/repo/pay.py", "/docs/refunds.md"),
]
for source, target in links:
    fs.mkedge(
        source=source, target=target, edge_type="links",
        authority=system,
    )
fs.grant("/", "scout", "read_write", authority=system)
scout = Authority.of(Principal("scout", kind="service"))


def run(line):
    result = fs.cli(line, authority=scout)
    print(result.stdout + result.stderr, end="")
```

Each `bash` block below is one line of the shell. Pass it to `run` as a string. The `text` block after it shows what it prints.

## Ten Uses

### 1. Rank the Files That Hold a Marker

`grep -l` finds the files that hold an exact text. `search` then ranks those files, and only those, by what they are about.

```bash
grep -rlF 'TODO(security)' / |
  search 'token expiry' --files-from=-
```

```text
/repo/auth.py
/docs/outage.md
```

The first step hands on the two files that hold the marker. `/docs/sessions.md` is about token expiry too, and it is left out, because it was not in the list.

### 2. See What Links to the Best Matches

`search` finds the best matches. `traverse inbound` then starts from each of them and prints what links to it.

```bash
search -n 2 'refund policy' /docs |
  traverse inbound --files-from=-
```

```text
/docs/billing.md
/docs/refunds.md
/docs/outage.md
/repo/pay.py
```

The first step hands on two paths, and each is a start of the walk. The walk prints its starts, then the two files that link to them.

### 3. Print the Matching Lines of Ranked Files

`grep` over a list reads the listed files alone. With `--files-from`, `grep` needs no `-r`.

```bash
search 'refund policy' /docs |
  grep -n '30 days' --files-from=-
```

```text
/docs/refunds.md:2:A refund is paid within 30 days.
```

### 4. Keep a Ranking Through a `grep` Step

`grep` prints in the order of its list. So when the list is a ranking, the output is still best first.

```bash
search 'refund policy' /docs |
  grep -c refund --files-from=-
```

```text
/docs/billing.md:1
/docs/refunds.md:1
```

`glob` prints its paths sorted, `search` best first and `traverse` nearest first. Only `grep` keeps the order it was given.

### 5. Find What Joins Two Results

A group of commands prints one list. `traverse meet` then finds the nodes that hold the starts together.

```bash
{
  search -n 1 'refund policy' /docs
  search -n 1 'session design' /docs
} | traverse meet --files-from=-
```

```text
/docs/billing.md
/docs/sessions.md
/docs/outage.md
```

The group hands on one path from each search. The outage page links to both, so it is what joins them.

### 6. Look Inside the Directories a Step Found

A path of a list counts exactly as a path typed on the line. A file is that file. A directory is everything beneath it.

```bash
glob -t d migrations / |
  grep -l 'DROP TABLE' --files-from=-
```

```text
/repo/old/migrations/000.sql
```

The first step hands on two directories, `/repo/migrations` and `/repo/old/migrations`, and `grep` reads every file beneath them.

### 7. Keep the Files That Do Not Say Something

`grep -L` prints the files with no match. Over a list, that is "these files, but not the ones that say this".

```bash
glob -t f '*.md' /docs |
  grep -L refund --files-from=-
```

```text
/docs/faq.md
/docs/outage.md
/docs/sessions.md
```

### 8. Trim a List With Any Text Program

A list is plain lines, so `head`, `sort`, `grep -v` and every other text program can stand between two steps.

```bash
search refund | grep -v '^/repo/' |
  traverse outbound --files-from=-
```

```text
/docs/billing.md
/docs/refunds.md
```

`search` finds three files. The `grep -v` in the middle is the ordinary one: it reads its input as text and drops the line under `/repo`. The walk starts from the one file that has a link going out.

### 9. Follow One Column of the Edges

`traverse -e` prints each edge as `SOURCE`, `TYPE` and `TARGET`, separated by tabs. A list reads the text of each line before its first tab, so the edges are a list of their sources as they stand. Use `cut` to hand on the targets.

```bash
traverse -e outbound /docs/outage.md | cut -f3 |
  search token --files-from=-
```

```text
/docs/sessions.md
```

### 10. Keep a List in a File

`--files-from` takes a path of the file system as well as `-`. So a list can be found once and used by many lines.

```bash
search refund > /docs/hits
grep -c refund --files-from=/docs/hits
```

```text
/repo/pay.py:1
/docs/refunds.md:1
/docs/billing.md:1
```

The file is read as the caller, so a caller who may not read it gets a refusal and no answer.

## One Answer for Each Path

A list gives one answer for the whole list. When you want one answer for each path, read the lines in a loop and pass each path as an operand.

```bash
grep -rl refund /docs | while read f; do
  search -n 1 policy "$f"
done
```

```text
/docs/billing.md
/docs/refunds.md
```

The `search` in the loop takes none of the loop's lines. A finding program reads its standard input only when it is given `--files-from=-`.

## Two Mistakes, and What Each Prints

**The option is left out.** The step is handed a pipe and was not told to read it. Without this refusal it would search every mount and print an answer that looks right.

```bash
grep -rl refund /docs | search policy
```

```text
search: standard input was not read; add --files-from=- to read paths from it
```

The line exits 2 and `search` calls nothing. Add `--files-from=-` to it.

**The list holds something other than paths.** Here the first step is `grep -n`, which prints matching lines, not paths.

```bash
grep -rn VAT /docs | search tax --files-from=-
```

```text
search: /docs/faq.md:1:VAT: yes: No such file or directory
```

Each line that names nothing is reported, the paths that are there still answer, and the line exits 2. Print paths with `grep -l` in place of `grep -n`.

One more case looks like a mistake and is not. When the step before finds nothing, the list is empty, and a step with an empty list prints nothing and exits 1. It never falls back to searching everything.

A step can also run out of time, when its list is thousands of paths and the store is large. A `search` or `grep` step then prints what it found, says `the answer is incomplete` on standard error with what would shrink the work, and exits 2. `glob`'s time budget covers matching its pattern, not reading the rows, so a listed `glob` whose rows take long to read runs to the line's deadline, which ends the line with status 124. Hand the step fewer paths, or a directory in place of the files beneath it. The [shell reference](../reference/shell.md#steps) has the measured cost.

## Where to Go Next

[The Shell](../reference/shell.md) has the rules of a list in full, under "Steps", and the forms of `grep` that take one. [Hand One Search to the Next](hand-one-search-to-the-next.md) does the same chaining in Python, where each call takes the `paths` of the answer before it.
