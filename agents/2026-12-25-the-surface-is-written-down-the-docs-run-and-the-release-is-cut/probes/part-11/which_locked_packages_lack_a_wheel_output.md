# Output of `which_locked_packages_lack_a_wheel.py`

Run on 2026-12-25 at `0b0dbfda`. A set is walked from `uv.lock` with the markers of one Python on one platform.

```
== the whole set: postgres, documents, mcp and the dev group
linux-x86_64, 3.11: 127 packages, no wheel: none
linux-x86_64, 3.13: 126 packages, no wheel: none
linux-aarch64, 3.11: 127 packages, no wheel: none
linux-aarch64, 3.13: 126 packages, no wheel: none
macos-aarch64, 3.11: 128 packages, no wheel: none
macos-aarch64, 3.13: 127 packages, no wheel: none
macos-x86_64, 3.11: 128 packages, no wheel: cbor2 6.1.5, cryptography 51.0.1, llvmlite 0.50.0, numba 0.68.1
macos-x86_64, 3.13: 127 packages, no wheel: cbor2 6.1.5, cryptography 51.0.1, llvmlite 0.50.0, numba 0.68.1
windows-x64, 3.11: 128 packages, no wheel: none
windows-x64, 3.13: 127 packages, no wheel: none

== the short set's: postgres, documents and five test tools
linux-x86_64, 3.13: 33 packages, no wheel: none
linux-aarch64, 3.13: 33 packages, no wheel: none
macos-aarch64, 3.13: 33 packages, no wheel: none
macos-x86_64, 3.13: 33 packages, no wheel: none
windows-x64, 3.13: 34 packages, no wheel: none
```
