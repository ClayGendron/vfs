"""What a shell line answers today when a name pattern or a glob operand is a dot-dot segment. Texts and statuses."""

import asyncio, logging
from vfs import AsyncVirtualFileSystem, Authority, Entry
from vfs.authority import Principal
S=Authority.system(); A=Authority.of(Principal("ada")); logging.disable(50)
async def main():
    fs=AsyncVirtualFileSystem()
    await fs.write([Entry(path="/kb/a.md",content="abc\n")],parents=True,authority=S)
    await fs.grant("/","ada","read_write",authority=S); await fs.cli("true",authority=A)
    for l in ["grep -r --include='a**b' abc /kb","grep -r --exclude='a**b' abc /kb","find /kb -name '..'","find /kb -path '/kb/../*'","grep -r --include='..' abc /kb","grep -r --exclude='..' abc /kb","glob '../*.md' /kb","ls /kb/../kb/*.md","cd /kb; ls ../kb/*.md","find /kb -name 'a**b'","find /kb -path '/kb//*'"]:
        r=await fs.cli(l,authority=A); print(repr(l),r.exit_code,repr(r.stdout),repr(r.stderr))
    await fs.close()
asyncio.run(main())
