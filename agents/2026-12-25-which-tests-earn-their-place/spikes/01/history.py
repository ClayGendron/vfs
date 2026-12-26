"""For each row's tests, the commit whose diff first added a definition of that name, and whether its subject names a fault.
Reads ``git log --reverse -p -U0 -- tests`` from a file: ``python history.py <log>``. Writes history.tsv."""
import collections, re, sys, pathlib
log, sys.argv = sys.argv[1], ["x"]
import rows
first, last_sha = {}, None
subject = {}
for line in open(log, errors="replace"):
    if line.startswith("\x01"):
        sha, date, subj = line[1:].rstrip("\n").split("\x02"); subject[sha] = (date, subj); last = sha
    elif line.startswith("+"):
        m = re.match(r"\+\s*(?:async )?def (test_\w+)", line)
        if m: first.setdefault(m[1], last)
FIX = re.compile(r"\b(fix|fixes|fixed|bug|repair|regress|wrong|broke|broken|leak|race|crash|lost|loses|hang|no longer|never|stops?|refus|instead)", re.I)
out = []
for key, r in rows.ROWS.items():
    names = sorted({i.split("[")[0] for b in rows.BOOKS for i in rows.ids_of(r, b)})
    for n in names:
        sha = first.get(n.rsplit("::", 1)[1])
        date, subj = subject.get(sha, ("", "not found"))
        out.append((key, r["kind"], r["conf"], n, sha or "", date, subj, "fault?" if FIX.search(subj) else ""))
(rows.HERE/"history.tsv").write_text("".join("\t".join(o)+"\n" for o in out))
print(len(out), collections.Counter(o[7] for o in out), sum(o[4] == "" for o in out))
seen = collections.OrderedDict()
for o in out:
    if o[1] in ("remove", "merge") and o[0] != "03-memory": seen.setdefault((o[4], o[5], o[6], o[7]), []).append(o[0]+":"+o[3].rsplit("::",1)[1])
for (sha, date, subj, f), tests in sorted(seen.items(), key=lambda kv: kv[0][1]): print(f or "      ", sha, date, subj[:95], "|", len(tests), "; ".join(t[:80] for t in tests[:6]))
