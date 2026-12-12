/* Scratch SQLite probe for file-backed, multi-handle WAL traffic.
 * Delegate each lock unchanged to the file's original implementation.
 * Keep the library loaded with ctypes until all connections close.
 */
#include <sqlite3ext.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>
SQLITE_EXTENSION_INIT1

enum { ROLES = 8, GROUPS = 8, FIELDS = 2 };
static atomic_llong counts[ROLES][GROUPS][FIELDS];

typedef struct {
    sqlite3_io_methods methods;
    const sqlite3_io_methods *original;
    int role;
    int begin;
    int queued;
} Probe;

static int trace(unsigned event, void *ctx, void *statement, void *detail) {
    (void)statement;
    Probe *probe = ctx;
    probe->begin = 0;
    probe->queued = 0;
    if (event == SQLITE_TRACE_STMT && detail && !strncmp(detail, "BEGIN IMMEDIATE", 15)) {
        probe->begin = strstr(detail, "vfs_statistics") ? 7 : 6;
        atomic_fetch_add(&counts[probe->role][probe->begin][0], 1);
    }
    return 0;
}

static int observe(sqlite3_file *file, int offset, int n, int flags) {
    Probe *probe = (Probe *)file->pMethods;
    int rc = probe->original->xShmLock(file, offset, n, flags);
    if (flags & SQLITE_SHM_LOCK) {
        int group = (flags & SQLITE_SHM_SHARED) ? 2 : offset == 0 ? 0 : 1;
        atomic_fetch_add(&counts[probe->role][group][0], 1);
        if ((rc & 255) == SQLITE_BUSY) {
            atomic_fetch_add(&counts[probe->role][group][1], 1);
            if (group == 0 && probe->begin && !probe->queued) {
                atomic_fetch_add(&counts[probe->role][probe->begin][1], 1);
                probe->queued = 1;
            }
        }
        if (group == 1) {
            int category = offset == 1 ? 3 : offset == 2 ? 4 : 5;
            atomic_fetch_add(&counts[probe->role][category][0], 1);
            if ((rc & 255) == SQLITE_BUSY) {
                atomic_fetch_add(&counts[probe->role][category][1], 1);
            }
        }
    }
    return rc;
}

static int detach(sqlite3_file *file) {
    Probe *probe = (Probe *)file->pMethods;
    file->pMethods = probe->original;
    free(probe);
    return file->pMethods->xClose(file);
}

static void attach(sqlite3_context *c, int argc, sqlite3_value **argv) {
    int role = sqlite3_value_int(argv[0]);
    sqlite3_file *file = NULL;
    int rc = sqlite3_file_control(sqlite3_context_db_handle(c), "main", SQLITE_FCNTL_FILE_POINTER, &file);
    if (rc != SQLITE_OK || !file || !file->pMethods ||
        file->pMethods->iVersion < 2 || !file->pMethods->xShmLock ||
        file->pMethods->xShmLock == observe || role < 0 || role >= ROLES) {
        sqlite3_result_error(c, "Expected a fresh WAL-capable file", -1);
        return;
    }
    Probe *probe = malloc(sizeof(*probe));
    if (!probe) {
        sqlite3_result_error_nomem(c);
        return;
    }
    probe->role = role;
    probe->begin = probe->queued = 0;
    rc = sqlite3_trace_v2(sqlite3_context_db_handle(c), SQLITE_TRACE_STMT | SQLITE_TRACE_PROFILE, trace, probe);
    if (rc != SQLITE_OK) {
        free(probe);
        sqlite3_result_error(c, "Trace unavailable", -1);
        return;
    }
    probe->original = file->pMethods;
    probe->methods = *file->pMethods;
    probe->methods.xShmLock = observe;
    probe->methods.xClose = detach;
    file->pMethods = &probe->methods;
    sqlite3_result_int(c, argc);
}

long long load_count(int role, int group, int field) {
    if (role < 0 || role >= ROLES || group < 0 || group >= GROUPS || field < 0 || field >= FIELDS)
        return -1;
    return atomic_load(&counts[role][group][field]);
}

int sqlite3_extension_init(sqlite3 *db, char **error, const sqlite3_api_routines *api) {
    (void)error;
    SQLITE_EXTENSION_INIT2(api)
    return sqlite3_create_function(db, "observe_locks", 1, SQLITE_UTF8 | SQLITE_DIRECTONLY, NULL, attach, NULL, NULL);
}
