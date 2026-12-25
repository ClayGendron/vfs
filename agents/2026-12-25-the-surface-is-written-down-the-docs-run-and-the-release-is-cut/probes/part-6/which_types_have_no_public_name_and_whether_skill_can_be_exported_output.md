# Types with no public name, and Skill as an export

Run on 2026-12-25 against `0b0dbfda`, Python 3.13.

```text
279 objects listed; 5 types with no public name
  vfs.mcp.budgets.WireBudgets, named by 5: vfs.mcp.HttpTransport.__init__, vfs.mcp.HttpTransport.budgets
  vfs.mcp.serve._HTTPAuthMiddleware, named by 1: vfs.mcp.http_app
  vfs.mcp.serve._ToolsSelection, named by 2: vfs.mcp.HttpTransport.selection, vfs.mcp.StdioTransport.selection
  vfs.results.execution.ExecStreams, named by 1: vfs.AsyncVirtualFileSystem.exec_streams
  vfs.vid.VidOrAbsent, named by 6: vfs.storage.SupportsMutation.copy, vfs.storage.SupportsMutation.delete
Skill alone: refused: public signatures name types that vfs.__all__ does not export: vfs.skills.SkillResource, named by vfs.Skill.resources
Skill and SkillResource: refused: public signatures name types that vfs.__all__ does not export: vfs.paths.RelativePath, named by vfs.SkillResource.path
and RelativePath: 182 names exported
vfs.__version__ is in __all__: False
a class of vfs that opens with `async with`: []
```
