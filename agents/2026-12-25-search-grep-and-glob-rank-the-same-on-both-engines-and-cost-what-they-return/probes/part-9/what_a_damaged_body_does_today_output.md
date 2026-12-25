# What a damaged body does today

## The verb, over a file awaiting the index
- lines, the bad byte on no line that is served: success=True rows=['/bad.md', '/bin/break', '/bin/wait', '/ok.md'] errors=[]
- lines, with a context line that holds it: RAISED UnicodeDecodeError: "'utf-8' codec can't decode byte 0xff in position 17: invalid start byte"
- count: success=True rows=['/bad.md', '/bin/break', '/bin/wait', '/ok.md'] errors=[]
- files: success=True rows=['/bad.md', '/bin/break', '/bin/wait', '/ok.md'] errors=[]
- lines, content asked for, clean lines: RAISED UnicodeDecodeError: "'utf-8' codec can't decode byte 0xff in position 17: invalid start byte"
- an encoded surrogate in a line is served as 'needle \ud800'
- and the answer does not turn into JSON: PydanticSerializationError

## A pass, by when the damage was done
- before any pass, refresh: success=False rows=[] errors=[('error', 'None', "Unavailable: refresh failed: Could not decode to UTF-8 column 'content' with text 'needle �\n'")]
  - /bad.md: chunked=0 encoded=0 indexable=0 render=None chunks=0 fresh=1
  - /new.md: chunked=0 encoded=0 indexable=0 render=None chunks=0 fresh=1
- before any pass, rebuild: success=False rows=[] errors=[('error', 'None', "Unavailable: rebuild failed: Could not decode to UTF-8 column 'content' with text 'needle �\n'")]
  - /bad.md: chunked=0 encoded=0 indexable=0 render=None chunks=0 fresh=1
  - /new.md: chunked=0 encoded=0 indexable=0 render=None chunks=0 fresh=1
- after the pass that indexed it, refresh: success=True rows=[] errors=[]
  - /bad.md: chunked=1 encoded=1 indexable=1 render=None chunks=1 fresh=0
  - /new.md: chunked=1 encoded=1 indexable=1 render=None chunks=1 fresh=0
- after the pass that indexed it, rebuild: success=False rows=[] errors=[('error', 'None', "Unavailable: rebuild failed: Could not decode to UTF-8 column 'content' with text 'needle �\n'")]
  - /bad.md: chunked=1 encoded=1 indexable=1 render=None chunks=1 fresh=0
  - /new.md: chunked=1 encoded=0 indexable=1 render=None chunks=1 fresh=1

## A damaged rendering, and a twin of its bytes
- rebuild: success=True rows=[] errors=[]
- refresh over a new file of the same bytes: RAISED OperationalError: "(sqlite3.OperationalError) Could not decode to UTF-8 column 'content' with text 'needle � in a pdf\n'\n[SQL: SEL"
  - /b.pdf: chunked=0 encoded=0 indexable=0 render=pending chunks=0 fresh=0

## What mends the file
- /a.md after the same body is written again: chunked=0 encoded=0 indexable=0 render=None chunks=1 fresh=1
-   read: success=True rows=['/a.md'] errors=[]
-   refresh: success=True rows=[] errors=[]
  - then: chunked=1 encoded=1 indexable=1 render=None chunks=1 fresh=0
- /a.pdf after the same body is written again: chunked=1 encoded=1 indexable=1 render=ok chunks=1 fresh=0
-   read: success=True rows=['/a.pdf'] errors=[('warning', '/a.pdf', 'Unavailable: the stored rendering is not UTF-8')]
-   refresh: success=True rows=[] errors=[]
  - then: chunked=1 encoded=1 indexable=1 render=ok chunks=1 fresh=0

## Postgres 16, a UTF-8 database
- server_encoding: UTF8
- E'needle \xff': refused, <class 'asyncpg.exceptions.CharacterNotInRepertoireError'>: invalid byte sequence for encoding "UTF8": 0xff
- convert_from('\x6eff'::bytea, 'UTF8'): refused, <class 'asyncpg.exceptions.CharacterNotInRepertoireError'>: invalid byte sequence for encoding "UTF8": 0xff
- E'\xed\xa0\x80': refused, <class 'asyncpg.exceptions.CharacterNotInRepertoireError'>: invalid byte sequence for encoding "UTF8": 0xed 0x
