# The output of `what_a_job_on_an_answer_meets.py`

Run on 2026-12-25 at `0b0dbfda` with `timeout 200 uv run python what_a_job_on_an_answer_meets.py`, on SQLite in memory.

```text
== the replay codec meets a dataclass on an answer
TypeError: WithJob.job has no rule in the answer codec
== a payload
round trip equal True | path type Path
a malformed job: None [('vfs.internal', 'warning')]
a build with no such field keeps it as an extra: ['job']
== what keeps the field and what drops it
model_copy: True
with_mount: True
merge: False
merge_branches: False
filter: False
union: False
run_of: False
run copied: True
== the one output schema of MCP, whose budget in the tests is 16384 bytes
today 9255 bytes; job in it: False Job defined: False
with a job 10470 bytes; job in it: True Job defined: True
with a job left out of schemas 9255 bytes; job in it: False Job defined: False
left out of schemas, its payload still round trips: True
== the three kinds, before they are members
vfs.interrupted family None status 126 raises VFSError
vfs.interrupt.denied family None status 126 raises VFSError
vfs.interrupt.cancelled family None status 126 raises VFSError
== Approval
'True' -> approved=True reason=None
'False' -> approved=False reason=None
"{'approved': True, 'reason': 'ok'}" -> approved=True reason=ok
'approved=False reason=None' -> approved=False reason=None
'yes' refused: model_type
'1' refused: model_type
'0' refused: model_type
'None' refused: model_type
"{'approved': 1}" refused: bool_type
"{'approved': True, 'by': 'x'}" refused: extra_forbidden
"{'approved': True, 'reason': 'xxxxxxxxxx" refused: string_too_long
a denial in a truth test: True
pydantic's own schema has anyOf: False
== an answer kept as JSON and read back by its own schema
a date -> 2027-01-01 00:00:00+00:00
a list of ints -> [1, 2]
a choice -> b
not a choice refused: Input should be 'a' or 'b'
a float that is not finite refused: Input should be a valid number
a class pydantic cannot check raises PydanticSchemaGenerationError a TypeError or ValueError: False
a JSON Schema raises SchemaError a TypeError or ValueError: False
== a model with a field named schema
['Field name "schema" in "Shadow" shadows an attribute in pare']
```
