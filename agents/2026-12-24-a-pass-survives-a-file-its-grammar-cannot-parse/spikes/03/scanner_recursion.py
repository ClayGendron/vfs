import subprocess,resource,sys,json
P=sys.argv[1]; opts=sys.argv[2:]
B={'ocaml':"(*",'fsharp':"(*",'elm':"{-",'perl':"q(",'perl2':"(",'svelte':"`${"}
def b(g,n):
    if g=='perl2': return b"x = q"+b"("*n
    if g=='perl': return b"$x = qq("+b"("*n
    if g=='svelte': return b"{#if "+b"`${"*(n//3)
    if g=='elm': return b"x = 1\n"+b"{-"*(n//2)
    if g=='fsharp': return b"let x = 1\n"+b"(*"*(n//2)
    return b"let x = 1\n"+b"(*"*(n//2)
for g in B:
  for n in (20000,60000,120000,300000,2000000):
    f=f"rc/{g}"; open(f,"wb").write(b(g,n))
    def lim(): resource.setrlimit(resource.RLIMIT_AS,(4<<30,)*2); resource.setrlimit(resource.RLIMIT_CORE,(0,0)); resource.setrlimit(resource.RLIMIT_STACK,(2<<20,)*2)
    try: d=subprocess.run([P,"one",g.rstrip('2'),f,"chunk=1024","aligned",*opts],capture_output=True,text=True,timeout=20,preexec_fn=lim)
    except subprocess.TimeoutExpired: print(g,n,'20s'); continue
    if d.returncode: print(g,n,'DIED',d.returncode,d.stderr.strip()[-60:]); break
    r=json.loads(d.stdout); print(g,n,r['parsed'],r['calls'],r['reads'],r['recover'],r['total_s'])
