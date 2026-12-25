# What the stamp must hold

## Written again with the text it had, then a refresh
- its chunk hash is kept: refresh success=True; chunked=1 encoded=1 indexable=1 render=None chunks=0 fresh=0
  - search zebracorn: rows=[] bodies fetched=0 errors=[]
- its chunk hash is cleared: refresh success=True; chunked=1 encoded=1 indexable=1 render=None chunks=1 fresh=0
  - search zebracorn: rows=['/bad.md'] bodies fetched=0 errors=[]

## The stamped file, before it is written again
- grep zebracorn: rows=['/bad.md'] bodies fetched=1 errors=[]
- grep quagga: rows=['/bad.md'] bodies fetched=1 errors=[]
- grep absentword: rows=[] bodies fetched=1 errors=[]
- search quagga: rows=['/bad.md'] bodies fetched=2 errors=[]
- refresh: success=True errors=0; chunked=1 encoded=0 indexable=0 render=None chunks=0 fresh=0
- rebuild: success=True errors=0; chunked=1 encoded=0 indexable=0 render=None chunks=0 fresh=0
- rebuild with work to do: success=True; chunked=1 encoded=0 indexable=0 render=None chunks=0 fresh=0
- rebuild under a new chunk generation meets the body again: success=False (today it fails there)

## The signature of the text the file had, kept or removed
- kept: chunked=1 encoded=0 indexable=0 render=None chunks=0 fresh=1
  - grep zebracorn: rows=['/bad.md'] bodies fetched=1 errors=[]
  - grep quagga: rows=[] bodies fetched=0 errors=[]
  - grep absentword: rows=[] bodies fetched=0 errors=[]
- removed: chunked=1 encoded=0 indexable=0 render=None chunks=0 fresh=0
  - grep zebracorn: rows=['/bad.md'] bodies fetched=1 errors=[]
  - grep quagga: rows=['/bad.md'] bodies fetched=1 errors=[]
  - grep absentword: rows=[] bodies fetched=1 errors=[]

## A damaged rendering put back to wait
- before: chunked=1 encoded=0 indexable=0 render=pending chunks=0 fresh=0
- search zebracorn: rows=[] bodies fetched=1 errors=['Unavailable: 1 binary in scope is still pending a rendering and not searched; run refresh']
- refresh: success=True rendering=rendered=1 empty=0 unsupported=0 failed=0 cached=0 unrendered=0; chunked=1 encoded=1 indexable=1 render=ok chunks=1 fresh=0
- grep zebracorn: rows=['/a.pdf'] bodies fetched=1 errors=[]
