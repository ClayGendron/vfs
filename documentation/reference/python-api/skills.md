# Skills

A [skill](../glossary.md#skill) is a directory that holds a well-formed `SKILL.md`, its [manifest](../glossary.md#manifest). These names read a manifest's text back: `manifest_head` answers its `name` and `description` where the text is well-formed, and `manifest_faults` names each rule the text breaks. Both are one reading of the text, so `skills` in a line and `skills --check` never disagree. [The format of a skill](../skill-format.md) states every rule.

```python
from vfs import manifest_faults, manifest_head

text = (
    "---\nname: tidy-notes\n"
    "description: Tidy a notes file.\n---\n"
)
assert manifest_head(text).name == "tidy-notes"
assert manifest_faults(text, directory="tidy-notes") == ()
```

::: vfs.manifest_head

::: vfs.ManifestHead

::: vfs.manifest_faults

::: vfs.ManifestFault
