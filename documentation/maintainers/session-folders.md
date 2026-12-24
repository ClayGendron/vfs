# Session Folders

This page says how the folder of a [session](../reference/glossary.md#session) is built in the code, and why. It is for people who change VFS.

## The folder and its keeper

A [session folder](../reference/glossary.md#session-folder) is the directory `/tmp/<owner's segment>/<id>` in the root storage. The owner's segment is the session's [owner id](../reference/glossary.md#owner-id) written as one path segment by `owner_segment`, defined in `vfs.paths` and re-exported from `vfs.session_folders`: a common id is its own segment, any other character is written `%XX`, and an id too long to escape is a digest. The rule is frozen by a test that holds the segment of a list of ids as literal strings, because a change to it would move every folder that stands. A caller's [home](../reference/glossary.md#home), `/home/<owner's segment>`, is named by the same rule, through `home_path` in `vfs.paths`.

The root storage is the keeper. It keeps folders when it has the five members of `SupportsSessionFolders`, and both built-in storages do. A root without them keeps none: `session.temp_path` is `None`, no `TMPDIR` is set, and `/tmp` there is an ordinary directory. No storage is ever mounted at `/tmp` or beneath it — the same rule holds for every [reserved name](../reference/glossary.md#reserved-name) at the root — so every folder is in one storage and one judgement covers them all.

## Who reaches a folder

The rule is one sentence: beneath `/tmp`, a call holds its own folder and nothing else. It is built from two parts that never touch a stored row.

The first part is the seal. When the keeper compiles a caller's rights, it cuts `/tmp` out of them for every caller but the system authority. A grant at `/`, a label everyone holds and the owner's floor all stop at `/tmp`. The second part is the join. A handle that `fs.session` returns carries an authority made by `Authority.in_session(folder)`, and for a call with that authority the keeper joins the folder to the sealed rights: `read_write` beneath the folder, `read` on the folder itself, and the two directories above it as the road. The join is made for that call alone. Nothing is stored, so there is no grant row to revoke, to list or to forget.

The seal is told to the storage object, by `keep_session_folders`, when a file system takes it as its root. It is not in the database. The posture row at `/tmp` is stored, and it stops a caller who holds only everyone's posture, but it does not stop a named grant at `/`. So a second file system that mounts a root's database through another storage object is not sealed out of that database's `/tmp`, and a grant at or above `/tmp` there reaches every session's folder. A database that is a root is mounted nowhere else.

`Authority.in_session` is the one door, and a lint holds that only the kernel's `session` calls it. A folder rides on the authority and on no context variable, so a verb run in another task still holds it and a call nested inside another session's work holds no folder of that session.

Because the answer comes from the one judgement, every verb answers at another session's folder as it does at any path its caller cannot see. `tests/base/test_session_folder_leak.py` walks every op of `ALL_OPS` there for five callers, at a folder that stands and at one that never stood, and holds the two answers equal. It fails when a verb is added with no case.

Only the answer is promised to be equal: the result, the error, the exit status and the output. The number of statements a call sends to the database is not promised, and so neither is the time it takes. This holds wherever the caller's level is `none` at both paths, in a session folder or beneath any directory closed to the caller. Today, for a named caller, the number differs from that of an absent path for `search`, `edit`, `delete` and several other verbs at a hidden file, and for most verbs at a hidden directory.

Three things are refused whatever a caller holds. A session cannot delete, move or `chmod` its own folder, its owner's directory or `/tmp`: the rights judgement refuses them, because a session holds what is in its folder and not the folder's own row, which is the kernel's record that a session stands. No right is stored at or beneath `/tmp` by any caller, the system authority included, since a grant row there would admit nobody and mislead whoever listed it: the kernel refuses the rights verbs there before it dispatches them. And no storage is mounted there, or at or beneath any other reserved name at the root.

## The hint

A caller refused beneath `/tmp` has usually guessed a path. `with_folder_hint` adds one sentence to a `vfs.not_found` or `vfs.permission_denied` error whose path is beneath `/tmp` and outside the caller's folder, and puts the folder in the error's `data` under `temp_path`. Through no session the sentence says so and the value is `None`. The function reads the errors and the authority and nothing else, so the hint is the same whether or not the path stands. In a line of the shell the program prints its usual words first and the sentence follows on standard error.

## The life of a folder

`fs.session` makes the folder, and every `fs.session` call makes sure it stands. The folder row carries the session's life, the random id the session row was made with, in a column no verb writes. That is how a folder is known to belong to the session that stands and not to an earlier session of the same name. A call for a session that is there reads the folder's life once and writes nothing. A folder of another life is ended before the caller is given a handle. Before it ends one, and again after it makes one, the call reads the kernel's store to see that its session still stands, so a call that opened a session since removed never deletes the folder of the session made again under the name, and never leaves a folder for a session that is gone.

Only the system authority can write at a folder's path through no session. A directory it makes there carries no life. It is no session's, so the next `fs.session` call for the name ends it, with everything in it, and makes the session's own, and a removal of the session ends it too. Two kernels on one database share its folders: the life on the folder row and the life on the session row are both in the database, so each kernel judges a folder the same way.

A folder is ended by a delete by its life and then a purge in slices of `SESSION_FOLDER_SLICE` rows, deepest first, each slice a transaction of its own. A slice is bounded so that ending a folder of 10,000 files never holds one long transaction beside the day's writes. The ending is one of the kernel's endings by name: it runs when a session is removed and when the pass frees an expired session, and it answers the names whose folder it could not end, which are then not freed.

## What a folder is not

A file in a folder is an ordinary row, and it is temporary. Nothing beneath `/tmp` of a keeper is chunked, embedded or returned by a search, and a row moved or restored across the line is stamped so the next index pass treats it correctly. A `grep` still finds a session's own files. A file written beneath `/tmp` waits among the rows every `grep` scans only until the next chunk pass, which stamps it as awaiting nothing. After that a `grep` reads it by the range of the caller's own folder, so the files standing in other sessions' folders cost another caller's `grep` nothing. A named caller's retention pass leaves `/tmp` to the system authority's, and where the storage keeps homes it leaves `/home` the same way: the two are the `KeptApart` bound of the pass, and the posture rows at `/tmp` and at and beneath `/home` are left out of its posture test. A keyed resend is answered only inside its session, because the folder is part of the name a kept answer is stored under.
