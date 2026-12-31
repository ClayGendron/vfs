"""The words of a collection, cut once by vfs's own tokenizer, so every engine is given the same ones.

    words.py DIR     DIR/chunks.tsv in, DIR/words.txt out: a line a chunk, its path, a tab, its words. DIR/queries.jsonl gains each search's distinct words, and asks_words.txt and asks_english.txt hold the searches for LuceneBench.
"""
import json, os, re, sys
from multiprocessing import Pool
from pathlib import Path
from vfs.models.lexical import tokenize
MARKS = {"\\\\": "\\", "\\t": "\t", "\\n": "\n", "\\r": "\r"}
def plain(s: str) -> str: return re.sub(r"\\[\\tnr]", lambda m: MARKS[m[0]], s) if "\\" in s else s
def cut(line: str) -> str: _, path, text = line.rstrip("\n").split("\t"); return f"{path}\t{' '.join(tokenize(plain(text)))}\n"
if __name__ == "__main__":
    at = Path(sys.argv[1])
    with Pool(os.cpu_count()) as pool, open(at / "chunks.tsv", newline="\n") as f, open(at / "words.txt", "w") as o: n = sum(1 for x in pool.imap(cut, f, 2000) if o.write(x))
    asks = [json.loads(x) for x in open(at / "queries.jsonl")]
    with open(at / "queries.jsonl", "w") as o:
        for a in asks: a["words"] = list(dict.fromkeys(tokenize(a["text"]))); o.write(json.dumps(a, ensure_ascii=False) + "\n")
    copied = lambda s: s.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")
    for kind, cell in (("words", lambda a: " ".join(a["words"])), ("english", lambda a: copied(a["text"]))): (at / f"asks_{kind}.txt").write_text("".join(f"{a['id']}\t{cell(a)}\n" for a in asks))
    print(json.dumps({"chunks": n, "searches": len(asks)}))
