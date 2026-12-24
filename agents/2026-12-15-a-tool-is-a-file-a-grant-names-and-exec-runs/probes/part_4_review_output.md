# Output of the part 4 review probe

Run on 2026-12-15 on the work branch over `dev` at `c279eb26`, Python 3.13, by [the probe](part_4_review_the_bytes_of_a_schema_and_the_names_a_model_drops.py). Object addresses are cut.

```
pydantic 2.14.0

default generator:
{"additionalProperties":false,"properties":{"text":{"title":"Text","type":"string"},"unique":{"default":false,"title":"Unique","type":"boolean"}},"required":["text"],"title":"word_count","type":"object"}
generator with no field title:
{"additionalProperties":false,"properties":{"text":{"type":"string"},"unique":{"default":false,"type":"boolean"}},"required":["text"],"title":"word_count","type":"object"}
and the object's own title removed:
{"additionalProperties":false,"properties":{"text":{"type":"string"},"unique":{"default":false,"type":"boolean"}},"required":["text"],"type":"object"}
output schema of int: {"type":"integer"}

an author's title, bytes, an optional integer:
{"additionalProperties":false,"properties":{"blob":{"contentEncoding":"base64","type":"string"},"limit":{"anyOf":[{"type":"integer"},{"type":"null"}],"default":null},"text":{"description":"The text to count.","title":"Body","type":"string"}},"required":["text","blob"],"type":"object"}
base64 accepted: b'hi'

parameter names:
  '_private': fields=[] value=None warnings=0
  'model_config': fields=[] value=None warnings=0
  'model_fields': fields=['model_fields'] value='v' warnings=1
  'schema': fields=['schema'] value='v' warnings=1
  'json': fields=['json'] value='v' warnings=1
  'copy': fields=['copy'] value='v' warnings=1
  'validate': fields=['validate'] value='v' warnings=1

a default that is no JSON value:
  {"additionalProperties":false,"properties":{"at":{}},"title":"odd","type":"object"} warnings: ['Default value <object object> is not JSON ']
  {"additionalProperties":false,"properties":{"at":{"default":"/tmp","format":"path","type":"string"},"pair":{"default":[1,2],"maxItems":2,"minItems":2,"prefixItems":[{"type":"integer"},{"type":"integer"}],"type":"array"}},"title":"pathy","type":"object"}

what has hints:
  a callable object: TypeError: <__main__.main.<locals>.Callable_ object> is not a module, cla name=None
  its __call__: {'text': <class 'str'>, 'return': <class 'int'>} name='__call__'
  a partial: TypeError: functools.partial(<function main.<locals>.plain>, n=2) is not  name=None
  one unresolved name: name 'Undefined' is not defined
```
