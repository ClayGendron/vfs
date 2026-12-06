# The field accepts sync bodies, finds its handle by type or by first position, and has moved toward hiding unexpected errors; no framework surveyed refuses sync bodies or missing hints in the way the vfs draft does

## Sources

Clones, read at the commit given, never fetched or checked out except where stated. `openai-agents-python` a63c6112882b1c6d9bee9a74b057208d6dd10d92, 2026-12-06, `LICENSE`, MIT. `fastmcp` 8202f045cc455278eafc4cb5b7327ae0f939f0de, 2026-12-05, `LICENSE`, Apache-2.0 (the package source sits under `fastmcp_slim/fastmcp/`). `python-sdk` (the MCP Python SDK; its server class is now `MCPServer` under `src/mcp/server/mcpserver/`) 77001c96f9507be0f4d009b83210a384a5e08bda, 2026-11-05, `LICENSE`, MIT. `langchain` 92755211c7b991226b0ff42dfdfffce1b5c7968f, 2026-12-04, `LICENSE`, MIT. `llama_index` abf5e30743f8c2c46fce69c9a935091e10423fb9, 2026-12-02, `LICENSE`, MIT. `haystack` 9ed16e372d84b4f4238b438a81b8ccc36a1a8eea, 2026-12-04, `LICENSE`, Apache-2.0. `adk-python` b454d287d4695307b3584bbc8361eb686f157241, 2026-12-04, `LICENSE`, Apache-2.0. `claude-agent-sdk-python` 6a1d71ee3c28fb5d01bd4a8fe5e6fdcf41ba4981, 2026-12-04, `LICENSE`, MIT. `monty` 41bac04081aaf86c2265a657eb7ce550d4baab5a, 2026-12-06, `LICENSE`, MIT. Three clones were clean, fetched and detached at `origin/HEAD` on 2026-12-06: `griffe` 27a10245138d47ca4d6fb52eb57e72fa3a4ddfaa, 2026-11-28, `LICENSE`, ISC; `pydantic` 10737eebc71a7d079cbd8f8522315c912e89a029, 2026-12-03, `LICENSE`, MIT; `mkdocstrings-python` f5b9e2572850c87740fabac74e57122f0538a4d6, 2026-11-12 (unchanged by the fetch), `LICENSE`, ISC; nothing in `mkdocstrings-python` bore on these questions and no finding cites it.

Web sources, all read 2026-12-06. pydantic-ai: https://pydantic.dev/docs/ai/tools-toolsets/tools/ (the old `ai.pydantic.dev/tools/` URL redirects there), https://pydantic.dev/docs/ai/tools-toolsets/tools-advanced/ (only the first 100,000 of 111,412 characters were read), and the source file https://raw.githubusercontent.com/pydantic/pydantic-ai/main/pydantic_ai_slim/pydantic_ai/_function_schema.py (read through a summarizing fetch with no line numbers, so it is cited by URL alone). smolagents: https://huggingface.co/docs/smolagents/tutorials/tools and https://raw.githubusercontent.com/huggingface/smolagents/main/src/smolagents/_function_type_hints_utils.py (same caveat). AutoGen: https://microsoft.github.io/autogen/stable/user-guide/core-user-guide/components/tools.html. CrewAI: https://docs.crewai.com/en/concepts/tools. Semantic Kernel: https://learn.microsoft.com/en-us/semantic-kernel/concepts/plugins/adding-native-plugins. Typer: https://typer.tiangolo.com/tutorial/parameter-types/bool/. Click was not read. Issue and pull request bodies were read through the `gh` command line tool; every issue cited below had its body read unless the finding says it was not. No host was blocked.

Experiments ran with the standard library alone, under `python3 -I`, on CPython 3.13.9 and 3.14.10, from two scripts in the scratch directory `tool/exp-a/`: `hints_future.py` and `decorate_time.py`.

Labels: EXECUTED means a command ran in this study and the claim reports its output. READ means read in the cited file at the recorded commit, or at the cited URL. INFERRED means reasoning from the evidence; a claim from memory is INFERRED and says so.

## Q1. The decorator's shape

F1. The OpenAI Agents SDK has one free decorator, `function_tool`, in a bare and a parameterized form. It returns a `FunctionTool` object. Its options are `name_override`, `description_override`, `docstring_style`, `use_docstring_info`, `failure_error_function`, `strict_mode`, `is_enabled`, `needs_approval`, input and output guardrails, `timeout`, `timeout_behavior`, `timeout_error_function`, `defer_loading`, `allowed_callers`, `output_type` and `output_json_schema`. READ, `openai-agents-python` src/agents/tool.py:2694-2716.

F2. FastMCP has two decorators. The free `fastmcp.tools.tool` returns the original function with a frozen `ToolMeta` attached as `__fastmcp__`, and it does not register anything; the bound `@server.tool` builds a `FunctionTool` and registers it at once. Both take `name` (also as the first positional string), `title`, `description`, `tags`, `output_schema`, `annotations`, `meta`, `task`, `timeout`, `auth` and `run_in_thread`. READ, `fastmcp` fastmcp_slim/fastmcp/tools/function_tool.py:208-227 and 609-686; fastmcp_slim/fastmcp/server/server.py:2237-2260.

F3. LangChain's free `@tool` takes a name as an optional first positional string, plus `description`, `return_direct`, `args_schema`, `infer_schema`, `response_format`, `parse_docstring`, `error_on_invalid_docstring` and `extras`. It returns a `StructuredTool`. There is no approval option and no timeout option on the decorator. READ, `langchain` libs/core/langchain_core/tools/convert.py:18-70.

F4. pydantic-ai offers three shapes: `@agent.tool` (takes a `RunContext`), `@agent.tool_plain` (does not), and plain functions or `Tool(...)` objects in `Agent(tools=[...])`, plus toolsets. READ, https://pydantic.dev/docs/ai/tools-toolsets/tools/.

F5. The Claude Agent SDK's `@tool(name, description, input_schema, annotations=None)` has no bare form. The name, the description and the schema are all required, and the handler takes one `args` dictionary. Tools are installed with `create_sdk_mcp_server(name, tools=[...])`. READ, `claude-agent-sdk-python` src/claude_agent_sdk/__init__.py:277-282 and 517.

F6. Haystack's `@tool` and `create_tool_from_function` take `name`, `description`, `inputs_from_state` and `outputs_to_string`. LlamaIndex has no decorator: `FunctionTool.from_defaults(fn, name, description, return_direct, fn_schema, async_fn, ...)`. Google ADK wraps a plain function in `FunctionTool(func, require_confirmation=...)`, or accepts the bare function in an agent's tool list. READ, `haystack` haystack/tools/from_function.py:18-24 and 216-246; `llama_index` llama-index-core/llama_index/core/tools/function_tool.py:172-184; `adk-python` src/google/adk/tools/function_tool.py:182-207.

F7. Of the surveyed frameworks, only two have an approval option on the tool itself: OpenAI's `needs_approval` (a boolean or a per-call function) and ADK's `require_confirmation` (a boolean or a callable). pydantic-ai handles approval through "deferred tools" rather than a decorator flag. MCP and FastMCP carry only advisory `annotations` such as `readOnlyHint`. READ, `openai-agents-python` src/agents/tool.py:2747-2751; `adk-python` src/google/adk/tools/function_tool.py:186-207 and 528-553; https://pydantic.dev/docs/ai/tools-toolsets/tools/.

F8. Enable and disable live on the tool in OpenAI (`is_enabled`, a boolean or a function of the run context; a disabled tool is hidden from the model) and in FastMCP (`ToolMeta.enabled`). pydantic-ai uses a per-tool `prepare` function that may return `None` to leave the tool out of one step. READ, `openai-agents-python` src/agents/tool.py:2744-2746; `fastmcp` fastmcp_slim/fastmcp/tools/function_tool.py:226; https://pydantic.dev/docs/ai/tools-toolsets/tools-advanced/.

## Q2. Where the name and the description come from

F9. Every framework that infers a name uses `__name__`. A lambda is refused unless a name is given in FastMCP and in the MCP SDK. OpenAI checks a derived name against ASCII letters, digits, `_` and `-`, at most 64 characters, and asks for `name_override` otherwise. READ, `fastmcp` fastmcp_slim/fastmcp/tools/function_tool.py:357-358; `python-sdk` src/mcp/server/mcpserver/tools/base.py:82-83; `openai-agents-python` src/agents/_tool_identity.py:46-55.

F10. No framework surveyed uses only the docstring's first line. OpenAI takes the first text section that griffe parses, which is everything before the first `Args:` (or other) section. FastMCP does the same: "the free-form text before the first such section". smolagents uses the text up to the first `Args:`, `Returns:` or `Raises:`. LangChain uses the whole docstring, dedented. Haystack, ADK and the MCP SDK use the raw `__doc__`. LlamaIndex sends the name, the full signature and then the docstring. Semantic Kernel's Python default is an empty description: "By default, the function name is the name of the function and the description is empty." READ, `openai-agents-python` src/agents/function_schema.py:275-277; `fastmcp` fastmcp_slim/fastmcp/utilities/docstring_parsing.py:60-68; `langchain` libs/core/langchain_core/tools/structured.py:269 and 293; `haystack` haystack/tools/from_function.py:137; `python-sdk` src/mcp/server/mcpserver/tools/base.py:85; `llama_index` llama-index-core/llama_index/core/tools/function_tool.py:226-231; smolagents source URL above; Semantic Kernel URL above.

F11. A summary sentence wrapped over two lines is cut in half by "first line only". The docstring "Count the words in a text, treating any run of whitespace / as one separator." gives the first line `'Count the words in a text, treating any run of whitespace'`. The first paragraph gives the whole sentence. EXECUTED, `decorate_time.py` on 3.14.10.

F12. Per-parameter descriptions come from griffe in OpenAI, FastMCP and pydantic-ai. OpenAI and pydantic-ai detect Google, NumPy or Sphinx style. FastMCP tries all three parsers in turn and keeps the first that finds a section. LangChain parses only Google style, with its own parser, and only when `parse_docstring=True`. smolagents uses its own regular expressions and requires every argument to be described. READ, `openai-agents-python` src/agents/function_schema.py:244-293; `fastmcp` fastmcp_slim/fastmcp/utilities/docstring_parsing.py:60-84; `langchain` libs/core/langchain_core/utils/function_calling.py:735 and tools/convert.py:150-153; https://pydantic.dev/docs/ai/tools-toolsets/tools/; smolagents source URL above.

F13. griffe now ships style detection publicly: `Parser.auto` and `infer_docstring_style(..., method="heuristics")`. The OpenAI SDK still carries its own copy, with a comment that detection "is an Insiders feature". That comment is now stale. READ, `griffe` packages/griffelib/src/griffe/_internal/enumerations.py:171-181 and docstrings/auto.py:145-160; `openai-agents-python` src/agents/function_schema.py:138-139.

F14. griffe's Google parser drops an `Args:` section that has no blank line above it. It logs a warning, and the raw block leaks into the description. OpenAI inserts the missing blank line before parsing to avoid this. READ, `openai-agents-python` src/agents/function_schema.py:202-217.

F15. `Annotated[T, "text"]` and `Annotated[T, Field(description=...)]` are both read as a parameter description by OpenAI, FastMCP, Haystack, AutoGen and the Claude Agent SDK. In FastMCP and OpenAI, an explicit annotation wins over the docstring. READ, `openai-agents-python` src/agents/function_schema.py:312-318 and 397-398; `fastmcp` fastmcp_slim/fastmcp/tools/function_parsing.py:334-344; `haystack` haystack/tools/from_function.py:182-183; AutoGen URL above; `claude-agent-sdk-python` src/claude_agent_sdk/__init__.py:298-299.

## Q3. How the schema is inferred from the signature

F16. The engines differ. OpenAI builds a model with `pydantic.create_model` from `get_type_hints(include_extras=True)`. FastMCP and pydantic-ai build a `TypeAdapter` over the function, or Pydantic's arguments core schema. The MCP SDK uses `create_model` over `inspect.signature(eval_str=True)`. LangChain still uses Pydantic's deprecated `validate_arguments` decorator; a comment says it "should be re-written". Haystack uses `create_model`. READ, `openai-agents-python` src/agents/function_schema.py:380 and 557-563; `fastmcp` fastmcp_slim/fastmcp/tools/function_parsing.py:315-320; `python-sdk` src/mcp/server/mcpserver/utilities/func_metadata.py:334 and 370-374; `langchain` libs/core/langchain_core/tools/base.py:296-304; `haystack` haystack/tools/from_function.py:186.

F17. A missing annotation becomes `Any` in OpenAI, the MCP SDK (which also publishes it as `{"type": "string"}`), pydantic-ai (with a `# TODO warn?` comment) and Pydantic itself. Haystack and smolagents refuse it when the tool is defined: Haystack raises `ValueError(... does not have a type hint.)`, and smolagents raises "Argument {name} is missing a type hint". READ, `openai-agents-python` src/agents/function_schema.py:443-445; `python-sdk` src/mcp/server/mcpserver/utilities/func_metadata.py:347-353; `pydantic` pydantic/_internal/_generate_schema.py:2123-2124; `haystack` haystack/tools/from_function.py:162-163; pydantic-ai and smolagents source URLs above.

F18. Positional-only parameters, `*args` and `**kwargs` are handled four ways:

- FastMCP refuses all three with `ValueError`, saying "MCP passes tool arguments by name".
- OpenAI accepts `*args` as a list. It refuses `**kwargs` under strict mode and accepts it otherwise as a nested object.
- Haystack silently skips `*args` and `**kwargs`.
- pydantic-ai accepts both.

READ, `fastmcp` fastmcp_slim/fastmcp/tools/function_parsing.py:239-252; `openai-agents-python` src/agents/function_schema.py:464-511; `haystack` haystack/tools/from_function.py:148-150; pydantic-ai source URL above.

F19. Pydantic's own reason for the positional-only rule is that its JSON Schema for a callable's arguments is an object only when no positional-only parameter and no `*args` exist. Otherwise it is an array of positional items, and mixing positional-only with keyword-only raises `PydanticInvalidForJsonSchema`. READ, `pydantic` pydantic/json_schema.py:2049-2064.

F20. Pydantic offers a hook to leave injected parameters out of an arguments schema: `generate_arguments_schema(func, parameters_callback=...)`, whose callback may return `'skip'` for a parameter. It lives under `pydantic.experimental`. READ, `pydantic` pydantic/experimental/arguments_schema.py:15-29.

F21. OpenAI defaults to strict schemas (`strict_mode=True`, "We *strongly* recommend setting this to True"). In pydantic-ai, `strict` is `bool | None` and is decided per provider when `None`. FastMCP has a server-level `strict_input_validation` that turns off lax coercion such as `"10"` to `10`. READ, `openai-agents-python` src/agents/tool.py:2739-2743; https://pydantic.dev/docs/ai/tools-toolsets/tools-advanced/; `fastmcp` fastmcp_slim/fastmcp/tools/function_tool.py:528-530.

F22. A `**kwargs` parameter under OpenAI's non-strict mode sets `extra="forbid"` on the model, so flat unknown keys are refused rather than silently dropped. READ, `openai-agents-python` src/agents/function_schema.py:499-500.

F23. LangChain keeps a list of argument names that collide with what it injects. A parameter named `config` fails at call time with `TypeError`; parameters named `run_manager` or `callbacks` are "silently dropped from the generated schema". The library documents this as a warning on the decorator. READ, `langchain` libs/core/langchain_core/tools/convert.py:104-112 and tools/base.py:75.

F24. Haystack refuses a required parameter whose name starts with `_`, because Pydantic treats such names as private. The MCP SDK refuses any parameter starting with `_`. READ, `haystack` haystack/tools/from_function.py:169-174; `python-sdk` src/mcp/server/mcpserver/utilities/func_metadata.py:342-343.

## Q4. How the framework's own handle is injected

F25. Injection takes four forms:

- **First position.** OpenAI marks a tool as taking context only when the first parameter is `RunContextWrapper` or `ToolContext`. The same type anywhere else raises `UserError("RunContextWrapper/ToolContext param found at non-first position ...")`. pydantic-ai has the same rule: "RunContext annotations can only be used as the first argument".
- **Type anywhere.** FastMCP injects every parameter whose type is `Context` (or `UserSession`), wherever it sits.
- **Type, with a name fallback.** ADK finds a `Context`-typed parameter and falls back to the name `tool_context`.
- **Marker annotation.** LangChain uses `Annotated[T, InjectedToolArg]`, and a direct `ToolRuntime` annotation.

READ, `openai-agents-python` src/agents/function_schema.py:409-431; pydantic-ai source URL above; `fastmcp` fastmcp_slim/fastmcp/server/dependencies.py:389-404; `adk-python` src/google/adk/tools/function_tool.py:204-206; `langchain` libs/core/langchain_core/tools/base.py:1727-1757 and 1786-1832.

F26. When two parameters have the handle type, behaviour diverges:

- FastMCP injects both.
- The MCP SDK, ADK and LlamaIndex take the first match and leave the second to the schema builder. LlamaIndex uses `next(...)` over the parameters.
- OpenAI refuses a second one at any position other than first.

No framework surveyed refuses "two handles" with a message that names the cause. READ, `fastmcp` fastmcp_slim/fastmcp/server/dependencies.py:389-394; `python-sdk` src/mcp/server/mcpserver/utilities/context_injection.py:33-46; `adk-python` src/google/adk/utils/context_utils.py:96-100; `llama_index` llama-index-core/llama_index/core/tools/function_tool.py:110-120; INFERRED for the consequence in the MCP SDK.

F27. A subclass of the handle type, and `Optional[Handle]`, are also handled differently:

- FastMCP counts a subclass and unwraps unions and `Annotated`.
- The MCP SDK counts a subclass and looks one level into generic arguments.
- ADK counts only the exact class (`annotation is Context`), with unions unwrapped.
- LlamaIndex compares the raw annotation with `==`.

READ, `fastmcp` fastmcp_slim/fastmcp/utilities/types.py:146-165; `python-sdk` src/mcp/server/mcpserver/utilities/context_injection.py:34-44; `adk-python` src/google/adk/utils/context_utils.py:39-66; `llama_index` llama-index-core/llama_index/core/tools/function_tool.py:40-44.

F28. Under `from __future__ import annotations`, the raw annotation that `inspect.signature` reports is the string `'Session'`, never the class, so an identity test on it fails. `typing.get_type_hints` and `inspect.signature(eval_str=True)` resolve it when the class is a module global. EXECUTED, `hints_future.py` on 3.13.9 and 3.14.10 (output: `raw annotation is Session: False | raw value: 'Session'`).

F29. LlamaIndex tests the raw annotation (`param.annotation == Context`). By F28, a tool module that uses `from __future__ import annotations` would not have its `Context` parameter detected, so the parameter would stay in the schema. INFERRED from `llama_index` llama-index-core/llama_index/core/tools/function_tool.py:40-44 and 199-207 together with F28. No LlamaIndex issue reporting it was found through two `gh` searches.

F30. One annotation that cannot be resolved makes `get_type_hints` fail for the whole function, which hides the handle parameter too. Two cases were run. A type imported only under `if TYPE_CHECKING:` for another parameter gave `NameError: name 'Decimal' is not defined`. A class defined inside the factory function that builds the tool gave `NameError: name 'Local' is not defined`. Both failed on 3.13 and on 3.14, under `from __future__ import annotations`. EXECUTED, `hints_future.py`.

F31. The frameworks react to that failure in three ways:

- The MCP SDK's context finder catches the exception and returns `None` ("we can't find the context parameter"). Its schema builder then raises `InvalidSignature`, so the tool fails at registration with a message about annotations rather than about the handle.
- FastMCP falls back to the raw `__annotations__` strings, against which its subclass test cannot match.
- OpenAI calls `get_type_hints` without a guard, so the decorator raises.

READ, `python-sdk` src/mcp/server/mcpserver/utilities/context_injection.py:26-30 and func_metadata.py:333-338; `fastmcp` fastmcp_slim/fastmcp/server/dependencies.py:371-374; `openai-agents-python` src/agents/function_schema.py:380.

F32. On Python 3.14 without `from __future__`, annotations are evaluated lazily (PEP 649). A decorator that reads hints when the function is defined fails on a type defined later in the module. Output on 3.14.10: `at decoration: NameError: name 'Later' is not defined`, then after the module had loaded, `{'item': <class '__main__.Later'>, ...}`. EXECUTED, `decorate_time.py`. The MCP SDK has an open issue for exactly this: "`@app.tool()` raises NameError for parameter/return types defined later in the module on Python 3.14+". READ, https://github.com/modelcontextprotocol/python-sdk/issues/3668.

F33. LangChain had the postponed-annotation bug twice. Injected arguments were found from raw `signature().parameters` annotations, so `from __future__` modules got a `TypeError` on invoke. The issue body records that a sibling method "had this exact bug and was fixed" earlier. READ, https://github.com/langchain-ai/langchain/issues/39568 (closed 2026-08-19); https://github.com/langchain-ai/langchain/issues/39582 (title read, body not read).

F34. Injected values can leak through validation. LangChain validated the tool's arguments, then called `model_dump()`, which serialized the injected `ToolRuntime` and raised type warnings. The issue is open. READ, https://github.com/langchain-ai/langchain/issues/34770.

F35. Semantic Kernel (C#) injects framework objects by type at any position: `Kernel`, `KernelArguments`, `ILogger`, `CancellationToken` and others "will not be advertised to the LLM and will be automatically set". The page states this for C#; its Python tab says nothing on it. READ, Semantic Kernel URL above.

## Q5. Sync against async bodies

F36. Every framework surveyed accepts sync bodies. They run them as follows:

- **OpenAI:** `asyncio.to_thread`.
- **FastMCP:** a thread pool by default. `run_in_thread=False` runs the body inline on the loop, for libraries with thread affinity such as Windows COM.
- **MCP SDK:** `anyio.to_thread.run_sync`.
- **pydantic-ai:** `anyio.to_thread.run_sync`, with an optional bounded executor.
- **Haystack:** `asyncio.to_thread`.
- **LlamaIndex:** `loop.run_in_executor` with copied context variables.
- **LangChain:** `run_in_executor`.

READ, `openai-agents-python` src/agents/tool.py:2780 and 2847-2856; `fastmcp` fastmcp_slim/fastmcp/tools/function_tool.py:255-271 and 538-542; `python-sdk` src/mcp/server/mcpserver/utilities/func_metadata.py:174-176; https://pydantic.dev/docs/ai/tools-toolsets/tools-advanced/; `haystack` haystack/tools/tool.py:301-302; `llama_index` llama-index-core/llama_index/core/tools/function_tool.py:47-55; `langchain` libs/core/langchain_core/tools/structured.py:120-123.

F37. Two runtimes run sync bodies inline on the event loop by default. ADK uses a thread pool only when `RunConfig.tool_thread_pool_config` is set, and otherwise calls `target(**kwargs)` inline. Monty runs every host callback "on your event-loop thread, including synchronous functions" and tells authors to "use `asyncio.to_thread()` in coroutine functions for blocking I/O". READ, `adk-python` src/google/adk/utils/_sync_runner.py:186-201 and 225-235; `monty` docs/host-functions.md:243-248.

F38. Users have tripped on both choices:

- **Inline running blocked the loop.** The MCP SDK once ran sync tools inline ("this may block async loop if the func uses block io like requests"). The OpenAI SDK did the same ("Sync function blocks parallel tool calls"). Both were fixed by moving to threads.
- **Thread dispatch broke thread-affine libraries.** FastMCP's thread dispatch broke Windows COM ("CoInitialize not called"), which led to `run_in_thread=False`.
- **A thread cannot be stopped.** pydantic-ai warns that Python "cannot forcibly stop a synchronous tool's worker thread".

READ, https://github.com/modelcontextprotocol/python-sdk/issues/1839; https://github.com/openai/openai-agents-python/issues/2386; https://github.com/PrefectHQ/fastmcp/issues/4003 (title read, body not read); https://pydantic.dev/docs/ai/tools-toolsets/tools-advanced/.

F39. No framework surveyed refuses sync functions at registration. The Claude Agent SDK types the handler as returning an `Awaitable` but does not check it: a sync handler's dict would fail at `await` inside the `try` and come back as an error result. Its docs show only `async def`. READ, `claude-agent-sdk-python` src/claude_agent_sdk/__init__.py:273 and 634-641; INFERRED for the failure path.

F40. `inspect.iscoroutinefunction` returns False for three shapes an author may hand over: an object whose `__call__` is `async def`, a `def` that returns a coroutine, and a sync wrapper around an async function, even one made with `functools.wraps`. It returns True for `functools.partial` of an async function. EXECUTED, `hints_future.py`. OpenAI's sync/async test is `not inspect.iscoroutinefunction(the_func)`, so such a shape is sent to a thread. ADK checks `target.__call__` as well. pydantic-ai awaits the result of a sync body if it is awaitable, per the comment that "a plain `def` may return an awaitable". READ, `openai-agents-python` src/agents/tool.py:2780; `adk-python` src/google/adk/tools/function_tool.py:154-157; pydantic-ai source URL above.

F41. A per-tool timeout and an inline sync body are refused together by FastMCP, because "inline calls have no cancellation checkpoints, so the timeout would be a silent no-op". READ, `fastmcp` fastmcp_slim/fastmcp/tools/function_tool.py:366-378.

## Q6. Return values

F42. OpenAI sends a string as is. A `ToolOutputText`, `ToolOutputImage` or `ToolOutputFileContent`, a dictionary with a matching `type` key, or a list of them becomes structured content. Anything else goes through `str(output)`, so a plain dict reaches the model as Python's repr, with single quotes, not as JSON. READ, `openai-agents-python` src/agents/items.py:947-951 and 954-1007; INFERRED for the repr consequence.

F43. FastMCP converts as follows:

- `None` becomes no content.
- `str` becomes one text block.
- `bytes` becomes UTF-8 text, or base64 text when the bytes do not decode, and never structured content.
- `Image`, `Audio` and `File` become media blocks.
- Anything else is serialized to JSON text.

When the return annotation gives an object schema, FastMCP publishes it as `outputSchema`. A non-object return is wrapped as `{"result": ...}` and marked `x-fastmcp-wrap-result`. READ, `fastmcp` fastmcp_slim/fastmcp/tools/base.py:474-530 and 653-679; fastmcp_slim/fastmcp/tools/function_parsing.py:466-491.

F44. The MCP SDK infers structured output from the return annotation: a `BaseModel`, `TypedDict` or dataclass is published as is, a primitive or generic is wrapped in `{"result": ...}`, and content blocks stay unstructured. `structured_output=True` with no return annotation raises `InvalidSignature`. READ, `python-sdk` src/mcp/server/mcpserver/utilities/func_metadata.py:308-332 and 381-382.

F45. In LangChain, a string passes through. A list of valid content blocks is kept. Anything else goes through `json.dumps(..., ensure_ascii=False)`, falling back to `str`. This happens only when the tool was invoked with a tool-call id; otherwise `ainvoke` returns the raw Python value. READ, `langchain` libs/core/langchain_core/tools/base.py:1391-1414 and 1472-1484.

F46. The remaining frameworks differ as follows:

- **pydantic-ai:** a tool may return "anything that Pydantic can serialize to JSON", plus `ToolReturn` and multimodal parts.
- **Haystack:** a string is kept; anything else is `json.dumps`'d, with a logged fallback to `str`.
- **ADK:** any non-dict is wrapped as `{"result": value}`, because "Specs requires the result to be a dict".
- **LlamaIndex:** anything not a content block or document becomes `str(raw_output)`.
- **Claude Agent SDK:** the handler must return the MCP content dictionary itself.

READ, https://pydantic.dev/docs/ai/tools-toolsets/tools-advanced/; `haystack` haystack/components/agents/tool_calling.py:90-110; `adk-python` src/google/adk/flows/llm_flows/tools/_caller.py:308-310; `llama_index` llama-index-core/llama_index/core/tools/function_tool.py:291-329; `claude-agent-sdk-python` src/claude_agent_sdk/__init__.py:629-638.

## Q7. Errors

F47. The exceptions meant for the model are:

- **FastMCP:** `ToolError`. Its message reaches the client even when masking is on.
- **MCP SDK:** `ToolError` (and `ResourceError`), shown as "Error executing tool <name>: <message>".
- **LangChain:** `ToolException`. It is shown only when `handle_tool_error` is set, and the default is `False`, which re-raises it.
- **pydantic-ai:** `ModelRetry`, which sends the message back and counts against a retry budget (default 1), and `ToolFailed`, which reports a failure without a retry.

READ, `fastmcp` fastmcp_slim/fastmcp/settings.py:207-220; `python-sdk` src/mcp/server/mcpserver/tools/base.py:208-210; `langchain` libs/core/langchain_core/tools/base.py:372-379 and 528-540; https://pydantic.dev/docs/ai/tools-toolsets/tools-advanced/.

F48. The default for an unexpected exception splits four ways:

- **Masked.** The OpenAI SDK now returns the fixed text "An error occurred while running the tool." It switched to this in pull request #5112, merged 2026-09-20, "default tool error handling that could expose sensitive exception text to the model". The MCP SDK shows "Error executing tool <name>" and keeps "the exception's own text ... on the server".
- **Raw.** FastMCP defaults to `mask_error_details=False`, so the raw text is shown as "Error calling tool 'x': <e>". Haystack shows "Failed to invoke Tool `x` with parameters {...}. Error: <e>", echoing the arguments. The Claude Agent SDK returns `str(e)` as an error result.
- **Ends the run.** LangChain re-raises. pydantic-ai lets the exception "propagate out of the agent run and is not sent back to the model".

READ, `openai-agents-python` src/agents/tool.py:2016-2021; https://github.com/openai/openai-agents-python/pull/5112; `python-sdk` src/mcp/server/mcpserver/tools/base.py:211-215; `fastmcp` fastmcp_slim/fastmcp/server/server.py:1820-1821; `haystack` haystack/tools/tool.py:285-288 and 310-313; `claude-agent-sdk-python` src/claude_agent_sdk/__init__.py:640-641; `langchain` libs/core/langchain_core/tools/base.py:1128-1133; https://pydantic.dev/docs/ai/tools-toolsets/tools-advanced/.

F49. The wording of the masked message has caused a bug. OpenAI's earlier default text ended "Please try again." An issue showed it made a model repeat a write whose reply was lost, so a service held two orders. The current text no longer invites a retry. READ, https://github.com/openai/openai-agents-python/issues/5573 (closed 2026-11-07); `openai-agents-python` src/agents/tool.py:2021.

F50. Even with masking on, FastMCP lets two kinds of upstream fault through with fixed, actionable text: an HTTP 429 becomes "Rate limited by upstream API, please retry later", and a timeout becomes "Upstream request timed out, please retry". It logs the error with a traceback, except for upstream HTTP status errors. READ, `fastmcp` fastmcp_slim/fastmcp/server/server.py:1802-1821.

F51. Argument-validation errors are treated as the model's mistake and shown in full. The MCP SDK reports them "like a deliberate ToolError". FastMCP converts them to its `ValidationError` at warning level. ADK returns a dict naming the missing parameters with "You could retry calling this tool". READ, `python-sdk` src/mcp/server/mcpserver/tools/base.py:153-158; `fastmcp` fastmcp_slim/fastmcp/tools/function_tool.py:503-509; `adk-python` src/google/adk/tools/function_tool.py:516-526.

## Q8. Registration and removal at run time

F52. FastMCP accepts `tools=[...]` at construction, `add_tool(tool_or_fn)` and `remove_tool(name, version=None)`. Its duplicate policy is `on_duplicate` with four values: `"error"` raises `ValueError`, `"warn"` logs and replaces, `"replace"` replaces silently, and `"ignore"` keeps the existing tool. The server default is `"warn"`; a bare `LocalProvider` defaults to `"error"`. `on_duplicate_tools` is deprecated in its favour. READ, `fastmcp` fastmcp_slim/fastmcp/server/server.py:286, 446-459, 506-527; fastmcp_slim/fastmcp/server/providers/local_provider/local_provider.py:91-105 and 186-195.

F53. The MCP SDK's `ToolManager` warns on a duplicate (`warn_on_duplicate_tools=True`) and keeps the existing tool. `remove_tool` of an unknown name raises `ToolError("Unknown tool: ...")`. READ, `python-sdk` src/mcp/server/mcpserver/tools/tool_manager.py:22-29 and 63-72.

F54. List-change notification is not automatic in either MCP server. FastMCP's `notify_tools_changed()` says "Adding or removing tools never calls this automatically". The MCP SDK has open issues on dynamic tool management, one of them reporting that "`ctx.notify_tools_changed()` is a silent no-op on handshake-era ... connections". READ, `fastmcp` fastmcp_slim/fastmcp/server/server.py:2117-2130; https://github.com/modelcontextprotocol/python-sdk/issues/3862 and https://github.com/modelcontextprotocol/python-sdk/issues/1429 (titles read, bodies not read).

F55. smolagents exposes `agent.tools` as a plain dictionary to add or replace tools in. No duplicate check is described. READ, https://huggingface.co/docs/smolagents/tutorials/tools.

## Q9. Accepting another framework's tool object

F56. The adapters found are all explicit, never duck-typed:

- ADK's LangChain adapter imports `langchain_core` and unwraps a `StructuredTool` to its `func` or `coroutine`. It refuses a `StructuredTool` with neither, because `StructuredTool._run` "takes a config argument the model cannot supply".
- smolagents offers `Tool.from_langchain(...)` and `ToolCollection.from_mcp(...)`.
- ADK also ships a CrewAI adapter.

READ, `adk-python` src/google/adk/integrations/langchain/langchain_tool.py:21-23 and 64-97; https://huggingface.co/docs/smolagents/tutorials/tools; `adk-python` src/google/adk/tools/crewai_tool.py (file name only).

F57. LangChain's tool shape has four traps for a duck-typing reader:

- `args_schema` may be a Pydantic model or a plain dict (`ArgsSchema = TypeBaseModel | dict[str, Any]`).
- `args_schema` includes injected arguments; the schema without them is the separate `tool_call_schema` property ("excluding injected arguments").
- `ainvoke(input, config=None, **kwargs)` takes `str | dict | ToolCall`. A plain dict returns the raw Python value, not a message.
- A `ToolException` is re-raised unless `handle_tool_error` is set.

READ, `langchain` libs/core/langchain_core/tools/base.py:382, 678-697, 768-774, 1122-1133 and 1411-1414.

F58. Reading `args_schema` would therefore offer the model a `ToolRuntime` or `InjectedToolArg` parameter it cannot supply, and calling `ainvoke` with only the model's arguments would leave that parameter unfilled. INFERRED from F57.

## Q10. A per-tool timeout

F59. Four frameworks have a per-tool timeout:

- **OpenAI:** `timeout` seconds, enforced with `asyncio.wait_for`. `timeout_behavior` is `"error_as_result"` (the default: the model sees "Tool 'x' timed out after Ns.") or `"raise_exception"`, which ends the run.
- **FastMCP:** `timeout`, enforced with `anyio.fail_after`. It returns an MCP error "execution timed out" and logs a hint to use background tasks.
- **pydantic-ai:** an agent-wide `tool_timeout` and a per-tool `timeout`. A timeout is a retryable failure that counts against the retry budget, and only `FunctionToolset` enforces it.
- **Monty:** has `docs/resource-limits.md` (not read).

LangChain, Haystack, LlamaIndex, ADK FunctionTool, the MCP SDK and the Claude Agent SDK have no per-tool timeout on their function tools. READ, `openai-agents-python` src/agents/tool.py:2030-2032 and 2303-2353; `fastmcp` fastmcp_slim/fastmcp/tools/function_tool.py:473-498; https://pydantic.dev/docs/ai/tools-toolsets/tools-advanced/; absence INFERRED from the decorator signatures read in F1-F6.

F60. A timeout must also bound the cancellation cleanup. OpenAI's timeout waited indefinitely when a cancelled tool's `finally` block awaited slow cleanup, since `asyncio.wait_for` waits for the cancellation to finish. FastMCP rejects a worker thread's result if it arrived after the deadline, because "worker threads shield cancellation until they finish". READ, https://github.com/openai/openai-agents-python/issues/4899 (closed 2026-09-07); `fastmcp` fastmcp_slim/fastmcp/tools/function_tool.py:480-483.

## Across frameworks

| Framework | Decorator and registration | Name and description | Schema inference | Handle injection | Sync or async | Return conversion | "Tell the model" exception; other exceptions by default | Approval | Per-tool timeout |
|---|---|---|---|---|---|---|---|---|---|
| OpenAI Agents SDK | free `@function_tool` / `@function_tool(...)` returns `FunctionTool`; `Agent(tools=[...])` | `__name__`, checked ASCII ≤ 64; first griffe text section; griffe parameter descriptions, style detected | `create_model` from `get_type_hints`; missing hint → `Any`; strict by default; `**kwargs` refused when strict | `RunContextWrapper`/`ToolContext` as first parameter only; elsewhere `UserError` | both; sync via `asyncio.to_thread` | `str` kept; known output types structured; else `str(output)` | none dedicated; masked "An error occurred while running the tool." since 2026-09 | `needs_approval` bool or function | `timeout`, result or raise |
| FastMCP | free `@tool` attaches metadata and returns the function; bound `@mcp.tool` registers; `tools=`, `add_tool`, `remove_tool` | `__name__`; text before the first griffe section; griffe tries three styles | `TypeAdapter` over the function; positional-only, `*args`, `**kwargs` refused | any parameter typed `Context` (subclass, union, `Annotated`), all of them | both; sync in a thread pool, `run_in_thread=False` inline | `None` → nothing; `str` text; `bytes` UTF-8 or base64; media; else JSON; object return annotation → `outputSchema` | `ToolError`; raw text by default, masked with `mask_error_details=True` | advisory `annotations` only | `timeout`; inline sync plus timeout refused |
| MCP Python SDK (`MCPServer`) | bound `@app.tool()`; `add_tool`, `remove_tool`; duplicates warn and keep | `__name__`; raw `__doc__`; no parameter parsing | `create_model` over `signature(eval_str=True)`; missing hint → `Any` as string; `_` names refused | first parameter whose hint is a `Context` subclass; unresolvable hints → none found | both; sync via `anyio.to_thread` | structured from return annotation, wrapped `{"result"}` for non-objects | `ToolError`; "Error executing tool x", text kept on server | none | none |
| LangChain | free `@tool` returns `StructuredTool` | `__name__`; whole docstring; Google parameters only with `parse_docstring=True` | deprecated `validate_arguments`; `config`, `run_manager`, `callbacks` reserved | `Annotated[..., InjectedToolArg]`, direct `ToolRuntime` | both; sync via `run_in_executor` | `str` kept; content blocks kept; else `json.dumps` | `ToolException` shown only if `handle_tool_error`; others re-raised | none on tool | none |
| pydantic-ai | `@agent.tool`, `@agent.tool_plain`, `tools=[fn or Tool]`, toolsets | `__name__`; griffe description and parameters, `docstring_format` auto | Pydantic arguments schema; missing hint → `Any`; `*args`/`**kwargs` accepted | `RunContext` as first parameter only | both; sync via `anyio.to_thread` | anything Pydantic serializes to JSON; `ToolReturn`; media | `ModelRetry` (budget default 1), `ToolFailed`; others end the run | deferred tools | `timeout` per tool, `tool_timeout` per agent |
| Google ADK | `FunctionTool(func, require_confirmation=)` or a bare function | `__name__`; raw `__doc__` | own declaration builder; defaults refused in some schema variants | first `Context`-typed parameter (exact class or union), else the name `tool_context` | both; sync inline unless a thread pool is configured | non-dict wrapped `{"result": v}` | none dedicated; validation errors as `{"error": ...}` | `require_confirmation` | none on FunctionTool |
| LlamaIndex | `FunctionTool.from_defaults(fn, ...)` | `__name__`; "name + signature + docstring" | `create_schema_from_function` | `param.annotation == Context` on the raw annotation | both; sync via `run_in_executor` | blocks or documents kept; else `str` | none dedicated | none | none |
| Haystack | free `@tool`, `create_tool_from_function` | `__name__`; raw `__doc__`; `Annotated` metadata | `create_model`; missing hint refused; `*args`/`**kwargs` skipped | `State`-typed parameters and `inputs_from_state` | both; sync via `asyncio.to_thread` | `str` kept; else `json.dumps` | none dedicated; "Failed to invoke Tool ... with parameters {...}. Error: e" | none | none |
| Claude Agent SDK | `@tool(name, description, input_schema)`; `create_sdk_mcp_server(tools=[...])` | both required | given: dict of types, `TypedDict` or JSON Schema | none; handler takes one `args` dict | async by type, not checked | handler returns the MCP content dict | `is_error: True` in the result; exceptions → `str(e)` | none | none |
| smolagents | `@tool` or a `Tool` subclass; `agent.tools` dict | `__name__`; text before `Args:`; every argument must be described | own regex parser; missing hint refused | none found | sync `forward` (async not checked) | typed `output_type` | not read | none found | none found |
| Monty | `external_lookup={name: callable}` | the dict key | none | none | both on `AsyncMonty`; sync inline on the loop | values Monty can represent | host exception crosses as a Python exception by type name | none | resource limits (not read) |

## What follows for vfs's `@tool`

All of this section is INFERRED from the findings above, set against the draft described in the study's brief.

1. The decorator's shape. A free decorator that returns a frozen descriptor, installed with `VirtualFileSystem(tools=[...])` or `fs.add_tool`, matches OpenAI (F1) and LangChain (F3). It differs from FastMCP, whose free decorator returns the function itself (F2). The draft's options cover name, description, schema, approval, deadline and capabilities. It has no strictness switch (OpenAI, F21) and no enable flag (OpenAI, FastMCP, F8). An enable flag matters less in vfs, because visibility is already a rights question. Only OpenAI and ADK put approval on the tool (F7), so an `approval=` option puts vfs with the minority. The draft's options are otherwise close to the field's.

2. Name and description. The default name from `__name__` agrees with every framework surveyed. The default description from the first docstring line is stricter than every one of them (F10), and it cuts a wrapped summary in half (F11). The strongest evidence for the first line: the manual's `description` row is one line, and the rest of the docstring can go into the manual's body. The strongest evidence against: authors write docstrings for OpenAI, FastMCP and griffe, where the first paragraph is the description, and a tool ported from them would lose words silently. Taking the first paragraph, joined onto one line, keeps the one-line row and loses nothing. Per-parameter descriptions are not in the draft. griffe gives Google, NumPy and Sphinx parsing with public style detection (F12, F13), and `Annotated[..., Field(description=...)]` is the cross-framework spelling (F15).

3. Schema inference. Refusing positional-only parameters and `*args`/`**kwargs` agrees with FastMCP (F18), and Pydantic's own schema rule gives the reason (F19). Refusing a missing hint at decoration agrees with Haystack and smolagents (F17) and is stricter than OpenAI, the MCP SDK and pydantic-ai, which quietly use `Any`. The evidence for refusing is that `Any` produces a schema with no type, and the MCP SDK even publishes it as a string. One caution concerns when hints are resolved, not whether they are required. A missing hint can be seen on the raw signature at decoration without evaluating anything. Resolving the hints into a schema at decoration fails on Python 3.14 for a type defined later in the module (F32, MCP SDK issue 3668), and under `from __future__` for a `TYPE_CHECKING` import or a local class (F30). Checking for missing hints at decoration, and building the schema when the tool is installed, keeps the draft's strictness without those failures. The flags generated from the schema (`--text hi`) follow Typer's pattern, where a `bool` becomes `--x/--no-x`. Names that collide with the shell's own flags should be refused when the tool is defined, as a lesson from LangChain's reserved names (F23).

4. Injecting the handle. Finding the `AsyncSession` parameter by type annotation alone, at any position and under any name, agrees with FastMCP and the MCP SDK (F25). It is the opposite of OpenAI and pydantic-ai, which require the first position. Evidence for the draft: a name rule (ADK's `tool_context`) and a first-position rule are both conventions an author must learn, and a type is what the type checker sees. Evidence against comes from the failure modes others hit:

- An annotation that cannot be resolved hides the handle, so it lands in the schema or the tool fails with a misleading message (F29-F31).
- Two parameters of the type are handled silently and inconsistently (F26).
- Subclass and `Optional` rules differ between frameworks (F27).

The draft can close these gaps by:

- resolving hints with `get_type_hints(include_extras=True)` and refusing the tool when resolution fails, never falling back to raw strings;
- refusing two handle parameters with a message that names both;
- deciding in writing whether a subclass or `AsyncSession | None` counts. Refusing `Optional` is the simpler rule, since the handle is always given.

Keeping the handle out of argument validation also avoids LangChain's leak through `model_dump` (F34).

5. Async only. No framework surveyed is async-only (F36, F39), so the draft is stricter than the whole field. Evidence for it: every way of running a sync body has hurt someone. Inline running blocked the loop (MCP SDK 1839, OpenAI 2386). Threads broke thread-affine libraries (FastMCP 4003). A thread cannot be cancelled, so a deadline cannot stop it (pydantic-ai, F38; FastMCP's refusal, F41). vfs also has a `deadline=` option, which only an async body can honour. Evidence against: authors coming from any other framework will write `def`, and must wrap blocking calls in `asyncio.to_thread` themselves, as Monty's docs tell its users (F37). The refusal test matters too. `inspect.iscoroutinefunction` returns False for a callable object with an `async __call__` and for sync wrappers around async functions (F40). A refusal built on it alone would turn away some valid async tools, so the check should also look at `__call__` and name the shape it refused.

6. Return values. `str` as text, `None` as nothing and a Pydantic model as JSON agree with FastMCP and LangChain (F43, F45). They are better than OpenAI's `str(dict)`, which gives Python's repr (F42). `bytes` as raw output differs from FastMCP, which decodes bytes as UTF-8 or base64 text (F43); in vfs the output is a byte stream, so raw bytes are the natural reading. "One line of JSON" for a JSON value agrees with LangChain and Haystack (F45, F46). An output schema from the return annotation is something FastMCP and the MCP SDK publish (F43, F44); the draft's manual has room for it under "schemas".

7. Errors. A dedicated `ToolError` whose message reaches the caller matches FastMCP and the MCP SDK by name and meaning (F47). Masking every other exception as "<name>: tool failed" and logging it on the host follows OpenAI's 2026-09 change and the MCP SDK (F48). It is stricter than FastMCP's default and Haystack's, which echo the raw text, and in Haystack's case the arguments too. Evidence for masking: OpenAI's stated reason, exception text exposing sensitive details, fits a governed namespace even better. Evidence to weigh: argument-validation errors are the caller's own mistake, and every framework shows them in full (F51); vfs should too. The masked text should not invite a retry, the bug in OpenAI issue 5573 (F49). "<name>: tool failed" already avoids that.

8. Registration and removal. `tools=[...]`, `add_tool` and `remove_tool` match FastMCP and the MCP SDK (F52, F53). The draft does not say what a duplicate name does. FastMCP's server defaults to warn and replace, its provider to error, and the MCP SDK to warn and keep. Of these, an error is the only choice that cannot silently change what an agent runs, so it fits a governed system. `remove_tool` of an unknown name raises in the MCP SDK (F53). Since tools appear as files under `/.vfs/bin`, a change in the tool list is a change in a directory listing. Neither MCP server sends list-change notices automatically (F54), so vfs's MCP front has to decide this itself.

9. The adapter shape. Every adapter found is explicit and imports the other framework (F56). The draft's import-free duck typing is new in the field. Evidence for it: vfs need not depend on LangChain. Evidence against: LangChain's shape carries four traps (F57). `args_schema` can be a dict, and it includes injected arguments that the model cannot supply (F58). `ainvoke` with a dict returns a raw Python value, which then needs the draft's return conversion. A `ToolException` is re-raised by default, so it would be masked unless the adapter maps it to `ToolError`. The adapter should therefore:

- prefer `tool_call_schema` when present;
- refuse a tool whose `args_schema` names injected arguments;
- map an exception type named `ToolException` to a shown message;
- refuse a sync-only tool (no `ainvoke`, or a `StructuredTool` without a coroutine), which would otherwise go through LangChain's own thread fallback (F36).

10. A per-tool timeout. A `deadline=` option agrees with OpenAI, FastMCP and pydantic-ai (F59). The lessons from those frameworks:

- The deadline must also bound cancellation cleanup (F60).
- The caller should see a fixed timeout message rather than an exception.
- A deadline cannot stop a sync body, which supports the async-only rule.

## Not checked

LangGraph's `ToolNode` default for `handle_tool_errors` was not read; no clone exists and no docs were fetched. The pydantic-ai and smolagents source files were read through a summarizing fetch with no line numbers. pydantic-ai's `_utils.run_in_executor` was not read; the docs page states `anyio.to_thread.run_sync`. The last 11,412 characters of the pydantic-ai advanced tools page were not read. Click, Typer's rule for which parameters become arguments rather than options, AutoGen's handling of sync functions and of a missing description, and CrewAI's argument inference were not read. smolagents async support was not checked. ADK's CrewAI adapter was seen by file name only. FastMCP issue 4003, LangChain issue 39582 and MCP SDK issues 1429 and 3862 were read by title only. No LlamaIndex issue on its raw-annotation `Context` test was found; F29 rests on code and the experiment, and no run of LlamaIndex code. No code from any clone was run.

## One line

The field accepts both sync and async bodies, takes the description from more than the first docstring line, and injects its handle by position or by type with known holes. vfs's draft is stricter on all three counts. The evidence supports its async-only rule, its type-based injection (if unresolvable hints and duplicate handles are refused), its masked errors and its deadline; it argues for taking the first paragraph rather than the first line, for building the schema when the tool is installed rather than when it is decorated, and for guarding the duck-typed LangChain adapter against injected arguments and dict schemas.
