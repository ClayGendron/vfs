# Which questions can be put as a form: output

Run on 2026-12-25 at `0b0dbfda`, MCP SDK 2.3.0.

```text
the schema of Approval sent as it is stored: refused, 9 errors
Approval: accepted; {"approved": {"type": "boolean", "title": "Approve"}, "reason": {"type": "string", "title": "Reason", "maxLength": 2000}}; required ['approved']
Choice: accepted; {"answer": {"type": "string", "title": "Choice", "enum": ["keep", "drop"]}}; required ['answer']
int: accepted; {"answer": {"type": "integer"}}; required ['answer']
   comes back as 30
int, sent as 30.0: accepted; {"answer": {"type": "integer"}}; required ['answer']
   comes back as 30
bool: accepted; {"answer": {"type": "boolean"}}; required ['answer']
   comes back as True
date: accepted; {"answer": {"type": "string", "format": "date"}}; required ['answer']
   comes back as datetime.date(2027, 1, 31)
an Enum: accepted; {"answer": {"type": "string", "title": "Tone", "enum": ["warm", "cool"]}}; required ['answer']
   comes back as <Tone.WARM: 'warm'>
Literal['go']: accepted; {"answer": {"type": "string", "enum": ["go"]}}; required ['answer']
   comes back as 'go'
a flat model: accepted; {"ticket": {"type": "string", "title": "Ticket", "maxLength": 20}, "days": {"type": "integer", "title": "Days", "minimum": 1, "maximum": 90}, "on": {"type": "string", "title": "On", "format": "date"}, "tone": {"type": "string", "title": "Tone", "enum": ["warm", "cool"]}, "note": {"type": "string", "title": "Note"}, "regions": {"type": "array", "title": "Regions", "default": [], "items": {"type": "string", "enum": ["eu", "us"]}}}; required ['ticket', 'days', 'on', 'tone']
   comes back as Flat(ticket='T-7', days=45, on=datetime.date(2027, 1, 31), tone=<Tone.COOL: 'cool'>, note=None, regions=['eu'])
a flat model, a rule the form cannot say: accepted; {"ticket": {"type": "string", "title": "Ticket", "maxLength": 20}, "days": {"type": "integer", "title": "Days", "minimum": 1, "maximum": 90}, "on": {"type": "string", "title": "On", "format": "date"}, "tone": {"type": "string", "title": "Tone", "enum": ["warm", "cool"]}, "note": {"type": "string", "title": "Note"}, "regions": {"type": "array", "title": "Regions", "default": [], "items": {"type": "string", "enum": ["eu", "us"]}}}; required ['ticket', 'days', 'on', 'tone']
   does not fit: ('ticket',) String should match pattern '^T-\d+$'
a nested model: no form
a field that must be given and may be null: no form
a list of free text: no form
int or str: no form
dict[str, int]: no form
Literal[1, 2]: no form
a model with no field: no form
```
