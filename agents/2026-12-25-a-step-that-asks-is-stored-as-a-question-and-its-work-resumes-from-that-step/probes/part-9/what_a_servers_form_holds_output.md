# Output of `what_a_servers_form_holds.py`

Run on 2026-12-25 at `0b0dbfda` with `uv run --no-sync python`, Python 3.13.

```text
== the form the SDK's server writes for a model of flat fields
  Every: flat by the check: True
    language: {"enum": ["french", "german"], "title": "Language", "type": "string"}
    count: {"default": 3, "maximum": 9, "minimum": 1, "title": "Count", "type": "integer"}
    share: {"title": "Share", "type": "number"}
    sure: {"default": false, "title": "Sure", "type": "boolean"}
    tags: {"items": {"enum": ["a", "b"], "type": "string"}, "title": "Tags", "type": "array"}
    name: {"description": "Who", "maxLength": 5, "minLength": 1, "title": "Name", "type": "string"}
  Reference: refused by the SDK: Elicitation schema field 'colour' rendered as {'$ref': '#/$defs/Colour'}, which is not a valid PrimitiveSchemaDefinition
  Nested: refused by the SDK: Elicitation schema field 'inner' rendered as {'$ref': '#/$defs/Every'}, which is not a valid PrimitiveSchemaDefinition
== answers against a hand-written form of every kind the protocol names
  {"language": "french"}: fits
  {"language": "french", "colour": "r", "count": 9, "share": 1, "sure": false, "tags": ["a"], "name": "abc"}: fits
  {}: language is missing
  {"language": "dutch"}: language: one of ['french', 'german']
  {"language": "french", "count": true}: count: a integer
  {"language": "french", "count": 2.5}: count: a integer
  {"language": "french", "count": 10}: count: another size
  {"language": "french", "tags": ["a", "b"]}: tags: another number of items
  {"language": "french", "name": "abcd"}: name: another length
  {"language": "french", "other": 1}: other is not asked
  "french": an object
  true: an object
  an empty form takes {}: fits
  a nested object is flat: False
  a reference is flat: False
  not an object is flat: False
```
