"""Functions that can call themselves, by a crude call graph over C or Rust sources. ``recursion.py FILE..``, one graph for all."""
import re, sys
defs = {}
for f in sys.argv[1:]:
    s = open(f, encoding="utf-8", errors="replace").read()
    s = re.sub(r"/\*.*?\*/", "", s, flags=re.S); s = re.sub(r"//[^\n]*", "", s)
    s = re.sub(r"""'(?:\\.[^']*|[^'\\\n])'|"(?:\\.|[^"\\\n])*\"""", "0", s)
    if f.endswith(".rs"): s = s.split("#[cfg(test)]")[0]
    heads = r"\bfn (\w+)[^;{]*\{" if f.endswith(".rs") else r"^[ \t]*(?:[A-Za-z_][\w \t\*]*?)\b(\w+)[ \t]*\([^;{}]*\)\s*\{"
    for m in re.finditer(heads, s, re.M):
        if m[1] in ("if","for","while","switch"): continue
        i, d = m.end(), 1
        while d and i < len(s): d += (s[i] == "{") - (s[i] == "}"); i += 1
        defs.setdefault(m[1], set()).update(re.findall(r"(?<!->)(?<!\.)\b(\w+)\s*\(", s[m.end():i]))
def reach(a):
    seen, st = set(), [c for c in defs[a] if c in defs]
    while st:
        c = st.pop()
        if c not in seen: seen.add(c); st += [x for x in defs[c] if x in defs]
    return seen
for a in defs:
    if a in reach(a): print(sys.argv[1], a)
