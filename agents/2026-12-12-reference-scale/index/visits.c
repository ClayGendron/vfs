/* Attach to all local handles in a single process built with SQLITE_ENABLE_STMT_SCANSTATUS.
 * Do not install a competing trace callback or interleave probes. */
#include <sqlite3.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stddef.h>

static _Atomic int64_t visits = 0;
static _Atomic int64_t statements = 0;

int64_t bench_visits(void) {
    return atomic_exchange(&visits, 0);
}

int64_t bench_statements(void) {
    return atomic_exchange(&statements, 0);
}

static int profile(unsigned event, void *context, void *statement, void *duration) {
    (void)event;
    (void)context;
    (void)duration;
    sqlite3_stmt *s = statement;
    sqlite3_int64 rows;
    for (int i = 0; !sqlite3_stmt_scanstatus(s, i, SQLITE_SCANSTAT_NVISIT, &rows); ++i) {
        if (rows > 0) atomic_fetch_add(&visits, rows);
    }
    sqlite3_stmt_scanstatus_reset(s);
    atomic_fetch_add(&statements, 1);
    return 0;
}

static int attach(sqlite3 *db, char **err, const sqlite3_api_routines *api) {
    (void)err;
    (void)api;
    return sqlite3_trace_v2(db, SQLITE_TRACE_PROFILE, profile, NULL);
}

__attribute__((constructor)) static void enable(void) {
    sqlite3_auto_extension((void (*)(void))attach);
}
