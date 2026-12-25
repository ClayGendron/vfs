# What order each table and each class lists the ops in

ops: 28; the plan's order covers them: True

Op literal: read write edit delete restore destroy accept_body stat versions mkdir mkedge rmedge move copy chmod ls tree glob grep search traverse exec grant revoke grants set_posture add_member remove_member 

## Module-level dicts that hold a key for every op

- vfs.base.VERB_RUNGS: 28 ops, other keys [], in Op's order: False
   read stat versions ls tree glob grep search traverse write edit chmod mkdir delete restore move copy mkedge rmedge grant revoke set_posture grants exec destroy accept_body add_member remove_member
- vfs.base.ANSWERS: 28 ops, other keys ['cli', 'rebuild', 'refresh', 'install_extensions', 'holds', 'admits'], in Op's order: False
   read stat versions ls tree glob grep search traverse write edit chmod delete restore destroy accept_body mkdir move copy mkedge rmedge grant revoke grants set_posture add_member remove_member exec
- vfs.base.STEPS: 28 ops, other keys [], in Op's order: True
- vfs.call_log.PARAMS: 28 ops, other keys [], in Op's order: True
- vfs.call_log.OP_PATHS: 28 ops, other keys [], in Op's order: False
   read stat ls versions delete restore chmod traverse edit write tree mkdir destroy accept_body exec grant revoke grants set_posture add_member remove_member move copy mkedge rmedge glob grep search
- vfs.call_log.CALL_PATHS: 28 ops, other keys ['cli', 'add_mount', 'remove_mount', 'update_mount'], in Op's order: False
   read stat ls versions delete restore chmod traverse edit write tree mkdir destroy accept_body exec grant revoke grants set_posture add_member remove_member move copy mkedge rmedge glob grep search
- vfs.call_log._OP_PARAM_KINDS: 28 ops, other keys [], in Op's order: True
- vfs.call_log._OP_PATH_COLS: 28 ops, other keys [], in Op's order: False
   read stat ls versions delete restore chmod traverse edit write tree mkdir destroy accept_body exec grant revoke grants set_posture add_member remove_member move copy mkedge rmedge glob grep search
- vfs.results.projection._DEFAULT_PROJECTION: 28 ops, other keys [], in Op's order: False
   grep glob search ls tree read stat versions exec traverse mkdir edit add_member copy remove_member move accept_body revoke delete chmod write rmedge restore grant destroy grants mkedge set_posture

## Module-level dicts that hold ops only, and not every op

- vfs.call_log.LOGGED_TEXT: 11 ops
- vfs.mcp.schemas.TOOL_DESCRIPTIONS: 23 ops
- vfs.mcp.verb_tool._WIRE_BOUNDS: 6 ops
- vfs.ops.REPLAY: 17 ops
- vfs.params.RULES: 16 ops
- vfs.params.VALUE_RULES: 6 ops
- vfs.results.render._EMPTY_WORDS: 5 ops
- vfs.results.render._NARROWING: 7 ops
- vfs.storage.CHANGING_CALL_TYPES: 17 ops
- vfs.storage.KEYED_CALL_TYPES: 11 ops

## Classes whose own body defines at least 20 ops

- vfs.session.AsyncSession: 29 verbs, already in the plan's order: False
   order: read stat versions ls tree write edit delete restore destroy accept_body mkdir mkedge rmedge move copy chmod glob grep search traverse cli exec grant revoke grants set_posture add_member remove_member
   public members among or after the verbs that are no verb: []
- vfs.session_guard.SessionGuard: 26 verbs, already in the plan's order: False
   order: read write edit delete move copy chmod restore accept_body destroy mkdir mkedge rmedge grant revoke set_posture add_member remove_member stat versions ls glob grep search traverse grants
   public members among or after the verbs that are no verb: ['remember', 'hop_budget', 'keeps_homes', 'exec_takes_input', 'exec_streams']
- vfs.base.AsyncVirtualFileSystem: 29 verbs, already in the plan's order: False
   order: read stat versions ls tree write edit delete restore destroy accept_body mkdir mkedge rmedge move copy chmod glob grep search traverse cli exec grant revoke grants set_posture add_member remove_member
   public members among or after the verbs that are no verb: ['shell_deadline_ms', 'hop_budget', 'keeps_homes', 'default_authority', 'exec_takes_input', 'exec_streams']
- vfs.storage.backends.database.backend.DatabaseStorage: 27 verbs, already in the plan's order: False
   order: read stat versions ls tree traverse glob grep search write chmod edit delete restore destroy accept_body mkdir move copy mkedge rmedge grant revoke set_posture grants add_member remove_member
   public members among or after the verbs that are no verb: ['read_versions', 'holds', 'rungs_at', 'open_postures', 'session_changes', 'find_entries', 'entries_beneath', 'end_session_changes', 'keep_session_folders', 'keep_homes', 'keep_tools', 'stored_tools', 'write_tools', 'session_folder_life', 'make_session_folder', 'delete_session_folder', 'purge_session_folder', 'admits', 'lookup_replay', 'first_touch', 'install_extensions', 'set_trash_days', 'set_history_days', 'rebuild', 'refresh', 'close']
- vfs.shell.invocation.Router: 20 verbs, already in the plan's order: False
   order: read stat versions ls glob grep search traverse write edit mkdir delete copy move chmod mkedge rmedge grant revoke grants
   public members among or after the verbs that are no verb: ['exec_takes_input', 'exec_streams', 'hop_budget', 'keeps_homes']
- vfs.sync_session.Session: 29 verbs, already in the plan's order: False
   order: read stat versions ls tree write edit delete restore destroy accept_body mkdir mkedge rmedge move copy chmod glob grep search traverse exec cli grant revoke grants set_posture add_member remove_member
   public members among or after the verbs that are no verb: []
- vfs.sync.VirtualFileSystem: 29 verbs, already in the plan's order: False
   order: read stat versions ls tree write edit delete restore destroy accept_body mkdir mkedge rmedge move copy chmod glob grep search traverse exec cli grant revoke grants set_posture add_member remove_member
   public members among or after the verbs that are no verb: []
- vfs.tool_context.VerbHost: 29 verbs, already in the plan's order: False
   order: read stat versions ls tree write edit delete restore destroy accept_body mkdir mkedge rmedge move copy chmod glob grep search traverse cli exec grant revoke grants set_posture add_member remove_member
   public members among or after the verbs that are no verb: []
- vfs.tool_context.AsyncToolContext: 29 verbs, already in the plan's order: False
   order: read stat versions ls tree write edit delete restore destroy accept_body mkdir mkedge rmedge move copy chmod glob grep search traverse cli exec grant revoke grants set_posture add_member remove_member
   public members among or after the verbs that are no verb: []
- vfs.tool_context.ToolContext: 29 verbs, already in the plan's order: False
   order: read stat versions ls tree write edit delete restore destroy accept_body mkdir mkedge rmedge move copy chmod glob grep search traverse cli exec grant revoke grants set_posture add_member remove_member
   public members among or after the verbs that are no verb: []

# The same, on the regrouped copy, for the lists this part orders

- vfs.base.VERB_RUNGS: 28 ops, other keys [], in Op's order: True
- vfs.base.STEPS: 28 ops, other keys [], in Op's order: True
- vfs.call_log.PARAMS: 28 ops, other keys [], in Op's order: True
- vfs.session.AsyncSession: 29 verbs, already in the plan's order: True
- vfs.base.AsyncVirtualFileSystem: 29 verbs, already in the plan's order: True
- vfs.sync_session.Session: 29 verbs, already in the plan's order: True
- vfs.sync.VirtualFileSystem: 29 verbs, already in the plan's order: True
