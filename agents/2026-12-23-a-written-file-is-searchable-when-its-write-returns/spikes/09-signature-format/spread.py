import sys
sys.path.insert(0,'/home/user/vfs/agents/2026-12-23-a-written-file-is-searchable-when-its-write-returns/spikes/09-signature-format')
from data import *
from vfs.models.code_grams import *
d=load()
def spread(v):
    v=sorted(v); return dict(n=len(v),mean=round(sum(v)/len(v)),**{f'p{q}':v[min(len(v)-1,len(v)*q//100)] for q in (10,25,50,75,90,95,99)},max=v[-1])
rows=[(len(t.encode()),distinct_gram_count(folded_bytes(t),1<<24),k) for _,k,t in d['tier']]
out={'bytes':spread([r[0] for r in rows]),'grams':spread([r[1] for r in rows])}
for k in ('prose','code'): out[k+'_bytes']=spread([r[0] for r in rows if r[2]==k]); out[k+'_grams']=spread([r[1] for r in rows if r[2]==k])
bands=[(0,1024),(1024,3072),(3072,5120),(5120,10240),(10240,32768),(32768,131072),(131072,1<<22)]
out['by_size']={f'{a}-{b}':{k:spread([r[1] for r in rows if a<=r[0]<b and r[2]==k]) for k in('prose','code')} for a,b in bands}
import collections
out['checkouts']=dict(collections.Counter(n.split('/')[0] for n,_,_ in d['tier']))
out['refused']=[{'name':n,'bytes':len(t.encode()),'grams':distinct_gram_count(folded_bytes(t),1<<24)} for n,_,t in d['refused']]
RESULTS.joinpath('corpus.json').write_text(json.dumps(out,indent=1)+'\n')
for k,v in out.items(): print(k,json.dumps(v)[:1500])
