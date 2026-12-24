"""The most each count reached over ``links`` rows on stdin, for Markdown and for Python."""

import sys
rows=[l.rstrip('\n').split('\t') for l in sys.stdin]
names="bytes parses calls reads state rec bad maxcalls".split()
for g in ("markdown","python"):
    v=[r for r in rows if r[0]==g]
    print(g,len(v))
    for i,n in enumerate(names[1:],2):
        m=max(v,key=lambda r:int(r[i])); q=max((r for r in v),key=lambda r:int(r[i])/max(int(r[1]),4096))
        print("  ",n,"max",m[i],"of",m[1],"bytes; per KB (4KB floor)",round(int(q[i])*1024/max(int(q[1]),4096),1),q[1],q[-1][-50:])
