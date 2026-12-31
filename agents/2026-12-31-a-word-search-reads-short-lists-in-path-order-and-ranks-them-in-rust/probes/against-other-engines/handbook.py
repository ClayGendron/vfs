"""A test collection from a real company wiki, the public handbook of GitLab: the pages as they stood on 2026-01-01, and searches whose right page is known.

    handbook.py SNAPSHOT HISTORY OUT     SNAPSHOT holds `content/` at commit 0d3a35a8, HISTORY is a clone with the year after it

No label was made for this test. Three sets of searches, each with the page it is about:
  titles     the title of a later commit that changed one page. The page is the answer.
  messages   the title and body of such a commit, where they hold 15 distinct words or more.
  links      a sentence of one page that links to another. The linked page is the answer, and the page the sentence stands on is taken out of every result.
OUT gets `chunks.tsv` (number, path, text, as COPY text, in path order), cut by vfs's own chunker, and `queries.jsonl`.
"""
import json, random, re, subprocess, sys
from collections import Counter
from pathlib import Path
from vfs.grammar import GrammarPool
from vfs.models.chunking import plan_code, split_planned
from vfs.models.lexical import tokenize
START, END = "0d3a35a8d5a4365e34c60b818e1853e37188d22b", "663bdc3b9ede31b6ce4f6ef68fe7e0f1570c7435"
DULL = re.compile(r"(?i)^(update|edit|updating|updated|edited|add|added|upload)? ?(new )?(file )?\S*(\.md)?$|^apply |^merge |^revert|^correction|^fix(es|ed)? (typos?|links?|lint\S*|markdown\S*)( .{0,12})?$")
TRAILER = re.compile(r"(?im)^\s*(co-authored-by|signed-off-by|changelog|see merge|merge request|closes|refs?|related|claude-session|ee|assisted-by|approved-by|reviewed-by)\b.*$|https?://\S+")

def copied(s: str) -> str: return s.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r").replace("\0", "")
def distinct(s: str) -> int: return len(set(tokenize(s)))
def pages(root: Path) -> dict[str, str]: return {"/" + str(p.relative_to(root / "content")): p.read_text(errors="replace") for p in sorted((root / "content").rglob("*.md"))}

def commits(history: Path, held: dict[str, str]) -> list[dict]:
    raw = subprocess.run(["git", "log", "--no-merges", "--no-renames", "--name-status", "--format=%x01%H%x02%s%x02%b%x03", f"{START}..{END}"], cwd=history, check=True, capture_output=True, text=True, errors="replace", timeout=60).stdout
    rows = []
    for r in raw.split("\x01")[1:]:
        head, files = r.split("\x03"); sha, title, body = head.split("\x02"); touched = [f.split("\t") for f in files.strip().split("\n") if f]; md = [f for f in touched if f[1].endswith(".md")]
        if len(md) != 1 or md[0][0] != "M" or not (path := md[0][1].removeprefix("content")) in held or DULL.match(title.strip()): continue
        rows.append((sha, title.strip(), TRAILER.sub(" ", body).strip(), path))
    seen, out = Counter(t for _, t, _, _ in rows), []
    for sha, title, body, path in rows:
        if seen[title] > 1: continue
        if distinct(title) >= 2: out.append({"id": f"t{sha[:10]}", "set": "titles", "text": title, "want": {path: 1}})
        if distinct(whole := f"{title}\n{body}") >= 15: out.append({"id": f"m{sha[:10]}", "set": "messages", "text": whole[:2000], "want": {path: 1}})
    return out

def links(held: dict[str, str], most: int) -> list[dict]:
    LINK = re.compile(r"\[([^\]\[]+)\]\((/(?:handbook|job-families|teamops)/[^)\s#]*)(?:#[^)]*)?\)"); found, times = [], Counter()
    for path, text in held.items():
        for line in text.split("\n"):
            for s in re.split(r"(?<=[.!?]) +(?=[A-Z\[])", line.strip().lstrip("-*#>0123456789. |")):
                at = {u.rstrip("/") for _, u in LINK.findall(s)}
                if len(at) != 1 or "|" in s: continue
                u = at.pop(); to = [p for p in (f"{u}/_index.md", f"{u}/index.md", f"{u}.md") if p in held and p != path]; plain = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s); plain = re.sub(r"[*`_]{1,2}(?=\S)|(?<=\S)[*`]{1,2}|<[^>]+>", "", plain).strip(); times[plain] += 1
                if to and distinct(plain) >= 8: found.append((plain, path, to[0]))
    rng = random.Random(7); rng.shuffle(found); per, out = Counter(), []
    for plain, path, to in found:
        if times[plain] > 1 or per[to] >= 3 or len(out) >= most: continue
        per[to] += 1; out.append({"id": f"l{len(out)}", "set": "links", "text": plain[:2000], "want": {to: 1}, "drop": path})
    return out

if __name__ == "__main__":
    held = pages(Path(sys.argv[1])); out = Path(sys.argv[3]); out.mkdir(exist_ok=True, parents=True); asks = commits(Path(sys.argv[2]), held) + links(held, 2000)
    (out / "queries.jsonl").write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for a in asks)); paths = sorted(held, key=lambda p: p.encode())
    pool = GrammarPool(); n = 0
    with open(out / "chunks.tsv", "w") as f:
        for path, pieces in zip(paths, split_planned([plan_code(held[p], language="markdown") for p in paths], pool)):
            for text, _, _ in pieces: n += 1; f.write(f"{n}\t{path}\t{copied(text)}\n")
    size = {s: [distinct(a["text"]) for a in asks if a["set"] == s] for s in ("titles", "messages", "links")}
    print(json.dumps({"pages": len(held), "chunks": n, "characters": sum(map(len, held.values())), "searches": {s: {"n": len(v), "distinct words, median": sorted(v)[len(v) // 2], "15 or more": sum(x >= 15 for x in v)} for s, v in size.items()}}))
