import contest, random, time, json
a=contest.load("kernel")("kernel","c100m"); b=contest.load("faster")("kernel","c100m"); w=contest.Wire(b.port); far=contest.load("faster")("kernel","c100m",w.port); folders=a.run("select count(*)/10 from files where base")[0][0]
def without(cut):
    lo,hi,at=[],[],"/"
    for x,y in cut:
        if at<x: lo.append(at); hi.append(x)
        at=y
    lo.append(at); hi.append("0"); return lo,hi
def homes(n,s): return without([(f"/d{f:07d}/",f"/d{f:07d}0") for f in sorted(random.Random(s).sample(range(folders),n))])
def files(n,s): return without([(f"/d{f//10:07d}/f{f%10}",f"/d{f//10:07d}/f{f%10}\x01") for f in sorted(random.Random(s).sample(range(folders*10),n))])
half=(["/"],[f"/d{folders//2:07d}/"]); tenth=(["/"],[f"/d{folders//10:07d}/"])
same=asked=0; t0=time.time()
for name,(lo,hi) in {"one range":(["/"],["0"]),"half":half,"a tenth":tenth,"but 1,000 folders":homes(1000,3),"but 10,000 folders":homes(10000,3),"but 2,500 files":files(2500,4),"but 42,000 files":files(42000,4)}.items():
    for q in ("one common","one rare") if "one rare" in contest.QUERIES else ("one common",):
        for k in (10,1000):
            x=(contest.QUERIES[q],k,lo,hi,False); b.search(*x); t=time.perf_counter(); p=b.search(*x); t1=time.perf_counter(); o=a.search(*x); t2=time.perf_counter(); far.search(*x); w.bytes=0; far.search(*x); asked+=1; same+=p==o
            print(json.dumps({"caller":name,"words":q,"k":k,"now ms":round((t1-t)*1e3,1),"before ms":round((t2-t1)*1e3,1),"mb":round(w.bytes/1e6,2),"same":p==o}),flush=True)
print(json.dumps({"asked":asked,"same":same}))
