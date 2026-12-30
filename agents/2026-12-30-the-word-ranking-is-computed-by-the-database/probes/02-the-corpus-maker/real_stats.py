import sqlite3, sys, collections, json
sys.path.insert(0,"/home/user/vfs")
db = sqlite3.connect(sys.argv[1])
S="/tmp/claude-0/s/584050242253/scratchpad/work/"
e = db.execute("select max(epoch) from vfs_lex_stats").fetchone()[0]
print("stats", db.execute("select * from vfs_lex_stats").fetchall())
print("terms", db.execute("select count(*), sum(df), sum(df=1), sum(df<=128) from vfs_lex_df").fetchone())
print("blocks", db.execute("select count(*), sum(doc_count), sum(length(doc_ids)+length(tfs)+length(dls)) from vfs_lex_postings").fetchone())
dls = [r[0] for r in db.execute("select dl from vfs_lex_docs order by dl")]
q = [dls[int((i+.5)*len(dls)/1000)] for i in range(1000)]
print("dl quantiles 0,10,50,90,99,100", [dls[int(p*(len(dls)-1))] for p in (0,.1,.5,.9,.99,1)])
if len(sys.argv)>2: open(sys.argv[2],"w").write("\n".join(map(str,q))+"\n")
n=len(dls)
def dec(b):
    out=[];v=s=0
    for x in b:
        v|=(x&127)<<s
        if x<128: out.append(v);v=s=0
        else: s+=7
    return out
for lo,hi in ((.08,.13),(.008,.013),(.0008,.0013)):
    t = db.execute("select term,df from vfs_lex_df where df between ? and ? order by term",(int(lo*n),int(hi*n))).fetchall()
    c=collections.Counter()
    for term,df in t[::max(1,len(t)//40)][:40]:
        for (b,) in db.execute("select tfs from vfs_lex_postings where term=?",(term,)):
            c.update(dec(b))
    tot=sum(c.values()); print("df share",lo,hi,"terms",len(t),"tf>=2",round(1-c[1]/tot,3),"tf>=3",round(1-(c[1]+c[2])/tot,3),"tf>=6",round(sum(v for k,v in c.items() if k>=6)/tot,3),"tf>=11",round(sum(v for k,v in c.items() if k>=11)/tot,3),"tf>=50",round(sum(v for k,v in c.items() if k>=50)/tot,4))
# is chunk id order path order?
rows=db.execute("select c.id,e.path from vfs_chunks c join vfs_entries e on e.entry_id=c.entry_id order by c.id").fetchall()
print("path order breaks", sum(a[1]>b[1] for a,b in zip(rows,rows[1:])), "of", len(rows))
for r in db.execute("select name,sum(pgsize) from dbstat where name like '%lex%' group by name"): print(r)
