# What the review asked to be run

## Pending binaries where the store keeps session folders
- one outside /tmp and one beneath, grep by index: ['first scan holds 2 pending', 'second scan holds 0 pending']
- one outside /tmp and one beneath, grep by scan: ['first scan holds 2 pending']
- one outside /tmp and one beneath, search: [{'leg': 'vector', 'reason': 'no_provider'}, {'reason': 'pending_rendering', 'unrendered': 1, 'exact': True}]
- a third is written between the renderings and the chunk pass: refresh success=True
  - the row it leaves: chunked=1 encoded=1 indexable=0 render=pending
- after that pass, grep by index: ['second scan holds 1 pending']
- after that pass, grep by scan: ['first scan holds 1 pending']
- after that pass, search: [{'leg': 'vector', 'reason': 'no_provider'}]

## A phase that raises after the publish
- rebuild, its embed step meets a driver's error: RAISED OperationalError: '(builtins.Exception) disk I/O error\n[SQL: SELECT 1]\n(Background on thi'
- the row: chunked=1 encoded=1 indexable=1 render=None

## A damaged chunk row of a file whose body is healthy
- search over it: success=False rows=[] errors=[('None', "Unavailable: search failed: Could not decode to UTF-8 column 'content' with text 'zebracor")]
- grep over it: success=True rows=['/bad.md'] errors=[]
- read with verify: success=True rows=['/bad.md'] errors=[]
- rebuild with no work: success=True rows=[] errors=[]
- refresh with another file to index: success=True rows=[] errors=[]
- rebuild with another file to index: success=False rows=[] errors=[('None', "Unavailable: rebuild failed: Could not decode to UTF-8 column 'content' with text 'zebraco")]
- rebuild after the same text is written again: success=False rows=[] errors=[('None', "Unavailable: rebuild failed: Could not decode to UTF-8 column 'content' with text 'zebraco")]
- rebuild after another text is written: success=True rows=[] errors=[]

## A damaged rendering whose file has lost its bytes
- put back to pending
- pass 1: success=True rows=[] errors=[('None', 'Unavailable: 1 binaries are still pending a rendering; run rebuild again')]
- pass 2: success=True rows=[] errors=[('None', 'Unavailable: 1 binaries are still pending a rendering; run rebuild again')]
  - the row: chunked=1 encoded=0 indexable=0 render=pending
- grep, by count: success=True rows=[] errors=[]
- stamped as a damaged text
- pass 1: success=True rows=[] errors=[]
- pass 2: success=True rows=[] errors=[]
  - the row: chunked=1 encoded=0 indexable=0 render=ok
- grep, by count: success=True rows=['/a.pdf'] errors=[]

## What read says
- read /bad.md: success=False rows=[] errors=[('/bad.md', 'Integrity check failed: the body does not match its recorded hash')]
- read /a.pdf: success=True rows=['/a.pdf'] errors=[('/a.pdf', 'Unavailable: the stored rendering is not UTF-8')]

## A write inside a slice, and one before the publish
- at rebuild:before-chunk-split: the write [(False, ['vfs.conflict'])]; rebuild success=True; chunked=1 encoded=1 indexable=1 render=None
- at rebuild:before-publish: the write [(True, [])]; rebuild success=True; chunked=0 encoded=0 indexable=0 render=None
