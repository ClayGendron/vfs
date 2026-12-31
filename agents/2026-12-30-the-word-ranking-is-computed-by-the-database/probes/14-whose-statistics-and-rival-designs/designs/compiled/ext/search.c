/*
 * search.c
 *		vw_search: the best k chunks of a word search, for a caller who reads some ranges of paths.
 *
 * The search has four steps.
 *	1. Reach. The caller's path ranges become runs of chunk numbers, by a walk of vw_paths.
 *	2. Words. The rows of each word are listed from the index alone. A word with few postings in reach is gathered into
 *	   memory, its unreadable and dead postings left out. The others stay where they are.
 *	3. Statistics. Chunks, words and chunks holding each word, over what the caller reads or over the whole index.
 *	4. Ranking. Windows of chunk numbers from the best bound to the worst, until no bound reaches the k-th score. In a
 *	   window the words whose bounds together cannot reach it are only looked up, never listed.
 *
 * Bounds and running sums are floats and only ever throw chunks away, with room for their rounding. The scores that
 * decide are whole numbers of 2^-32, worked out in float8 in one fixed order.
 */
#include "vfs_words.h"

#include <math.h>
#ifdef __SSE2__
#include <emmintrin.h>
#endif

#include "access/genam.h"
#include "access/relscan.h"
#include "access/table.h"
#include "access/tableam.h"
#include "access/visibilitymap.h"
#include "catalog/namespace.h"
#include "catalog/pg_collation.h"
#include "catalog/pg_type.h"
#include "executor/tuptable.h"
#include "fmgr.h"
#include "funcapi.h"
#include "miscadmin.h"
#include "storage/bufmgr.h"
#include "utils/acl.h"
#include "utils/array.h"
#include "utils/builtins.h"
#include "utils/fmgroids.h"
#include "utils/lsyscache.h"
#include "utils/memutils.h"
#include "utils/rel.h"
#include "utils/relcache.h"
#include "utils/snapmgr.h"
#include "utils/tuplestore.h"

#define OUTER_BITS 16			/* the windows that are put in order of their bounds */
#define INNER 8192				/* the windows that are worked out at once */
#define SLOTS (INNER / 64)				/* blocks of a word kept unpacked: more than one inner window can touch */
#define GATHER_WHOLE 65536		/* a word with this many postings or fewer in reach is always gathered */
#define GATHER_MOST 2500000		/* postings gathered for all the words of one search, at eight bytes each */
#define FIRST 32				/* outer windows taken by their bounds before the rest are taken in order */
#define FEW 6					/* so few chunks in a block are looked up one by one */
#define RATHER_LOOK_UP 8		/* one list is looked up in another that is this many times as long, not run beside it */

/* A second copy of a function for processors that count bits in one instruction, chosen when the library is loaded. */
#if defined(__x86_64__) && defined(__GNUC__) && !defined(__clang__) && defined(__GLIBC__)
#define HOT __attribute__((target_clones("popcnt", "default")))
#else
#define HOT
#endif

typedef struct Rel
{
	Relation	heap;
	Relation	index;
	TupleTableSlot *slot;
} Rel;

typedef struct Run
{
	uint32		f,
				t;				/* closed */
	uint32		before;			/* chunks of the intervals before this one */
} Run;

typedef struct RowRef
{
	uint32		first,
				last;
	uint32		df;
	float		top;
	ItemPointerData tid;
} RowRef;

typedef struct Word
{
	Datum		term;
	int64		df;				/* the count the statistics use */
	double		idf;
	float		scale;			/* idf * 2.2 */
	float		bound_scale;	/* turns a stored bound into a score */
	bool		gathered;
	/* gathered: the readable live postings, in order */
	uint32	   *docs;
	uint32	   *held;			/* count << 16 | length */
	int			n,
				cap;
	int			at;				/* the first posting not before the window */
	int			upto;			/* the first posting after the window */
	float	   *scores;			/* the window's */
	/* not gathered: rows, one of them in memory */
	RowRef	   *rows;
	int			nrows;
	int			row;			/* the first row that ends at or after the window */
	int			loaded;			/* the row at hand, or -1 */
	TupleTableSlot *slot;		/* holds its page */
	const uint32 *data;
	uint32	   *copy;
	const BlockHead *heads;
	int			nblocks;
	int			b0,
				b1;				/* the blocks that meet the window */
	uint32	   *slots;			/* SLOTS blocks of chunk numbers */
	float	   *slot_scores;
	int			tags[SLOTS];	/* the block in a slot, or -1 */
	bool		scored[SLOTS];
	/* this window */
	float		most;
	int			count;			/* postings in the blocks that meet it */
	bool		mapped;			/* those blocks are all maps */
	struct Piece *pieces;
	int			npieces;
	uint16	   *found;			/* found[c]: where candidate c stands in the word, for words that were met */
} Word;

/* Chunk numbers of a word inside the window, and where the first of them stands in the word's slots, or in its window. */
typedef struct Piece
{
	const uint32 *docs;
	int			n;
	int			at;
} Piece;

typedef struct Hit
{
	int64		score;
	uint32		doc;
} Hit;

typedef struct Counters
{
	int64		seeks,
				path_rows,
				intervals,
				rows_listed,
				rows_loaded,
				blocks_unpacked,
				blocks_scored,
				gathered,
				windows,
				windows_worked,
				candidates,
				scored;
} Counters;

static Counters counters;

typedef struct Search
{
	Snapshot	snapshot;
	Rel			posts;
	Buffer		vm;
	bool		everything;
	bool		compact;		/* every word is gathered, and numbers are places among the chunks in reach */
	Run   *iv;
	int			niv;
	int64		reach_chunks;
	int64		reach_words;
	uint32	   *dead;
	uint16	   *dead_dl;
	int			ndead;
	Word	   *words;
	int			nwords;
	int64		n;
	double		avg;
	float		k0,
				k1;				/* the length part of a score: k0 + k1 * length */
	double		slack;
	/* the best so far: a heap with the worst on top */
	Hit		   *heap;
	int			k,
				nheap,
				heap_cap;
	float		theta;			/* a little under the k-th score, or 0 with fewer than k */
	/* the inner window */
	int			ip,
				dp;
	uint16	   *place;			/* place[x]: where the chunk stands in the block looked up last */
	uint16	   *mark;			/* mark[x]: one more than where a chunk stands in a word or a list, or 0 */
	float	   *sums;
	uint64		marks[INNER / 64];
	uint32	   *cand;
	float	   *cand_sum;
	int			ncand;
	float	   *norm;			/* the length part of each candidate's scores */
	int32	   *numbers;
	uint32		scratch[3][BLOCK + 4];
} Search;

/* ---------------------------------------------------------------- the tables */

static Oid
relation_named(const char *name)
{
	Oid			oid = RelnameGetRelid(name);

	if (!OidIsValid(oid))
		ereport(ERROR, (errcode(ERRCODE_UNDEFINED_TABLE), errmsg("relation \"%s\" does not exist on the search path", name)));
	if (pg_class_aclcheck(oid, GetUserId(), ACL_SELECT) != ACLCHECK_OK)
		aclcheck_error(ACLCHECK_NO_PRIV, OBJECT_TABLE, name);
	return oid;
}

static Rel
open_rel(const char *name)
{
	Rel			r;
	Oid			pk;

	r.heap = table_open(relation_named(name), AccessShareLock);
#if PG_VERSION_NUM >= 180000
	pk = RelationGetPrimaryKeyIndex(r.heap, false);
#else
	pk = RelationGetPrimaryKeyIndex(r.heap);
#endif
	if (!OidIsValid(pk))
		ereport(ERROR, (errcode(ERRCODE_UNDEFINED_OBJECT), errmsg("\"%s\" has no primary key", name)));
	r.index = index_open(pk, AccessShareLock);
	r.slot = table_slot_create(r.heap, NULL);
	return r;
}

static void
close_rel(Rel *r)
{
	ExecDropSingleTupleTableSlot(r->slot);
	index_close(r->index, AccessShareLock);
	table_close(r->heap, AccessShareLock);
}

static IndexScanDesc
begin_scan(Rel *r, Snapshot snapshot, int nkeys)
{
#if PG_VERSION_NUM >= 180000
	return index_beginscan(r->heap, r->index, snapshot, NULL, nkeys, 0);
#else
	return index_beginscan(r->heap, r->index, snapshot, nkeys, 0);
#endif
}

static void
key_text(ScanKey key, int attno, int strategy, RegProcedure proc, Datum value)
{
	ScanKeyEntryInitialize(key, 0, attno, strategy, InvalidOid, C_COLLATION_OID, proc, value);
}

/* The chunks and the words of the whole index. */
static void
read_corpus_statistics(Snapshot snapshot, int64 *chunks, double *words)
{
	Relation	rel = table_open(relation_named("corpus_statistics"), AccessShareLock);
	TupleTableSlot *slot = table_slot_create(rel, NULL);
	TableScanDesc scan = table_beginscan(rel, snapshot, 0, NULL);
	bool		isnull;

	*chunks = 0;
	*words = 0;
	if (table_scan_getnextslot(scan, ForwardScanDirection, slot))
	{
		*chunks = DatumGetInt64(slot_getattr(slot, 1, &isnull));
		*words = (double) DatumGetInt64(slot_getattr(slot, 2, &isnull));
	}
	table_endscan(scan);
	ExecDropSingleTupleTableSlot(slot);
	table_close(rel, AccessShareLock);
}

static void
read_corpus_words(Search *s)
{
	Rel			r = open_rel("corpus_words");
	IndexScanDesc scan = begin_scan(&r, s->snapshot, 1);

	for (int i = 0; i < s->nwords; i++)
	{
		ScanKeyData key;
		bool		isnull;

		key_text(&key, 1, BTEqualStrategyNumber, F_TEXTEQ, s->words[i].term);
		index_rescan(scan, &key, 1, NULL, 0);
		s->words[i].df = 0;
		if (index_getnext_slot(scan, ForwardScanDirection, r.slot))
			s->words[i].df = DatumGetInt64(slot_getattr(r.slot, 2, &isnull));
	}
	index_endscan(scan);
	close_rel(&r);
}

/* ---------------------------------------------------------------- reach */

typedef struct Segment
{
	int32		no;
	uint32		first,
				end;			/* the first number after it */
	int64		words;
} Segment;

typedef struct Ask
{
	const char *lo,
			   *hi;
	int			lo_len,
				hi_len;
} Ask;

/* A place in one segment's files, in path order. It only moves forward. */
typedef struct PathCursor
{
	Rel			rel;
	IndexScanDesc scan;
	text	   *probe;
	Segment    *seg;
	const uint8 *data;			/* the row, or NULL before the first */
	uint32	   *copy;			/* where a row that is not aligned is copied */
	int			size;
	const PathHead *head;
	const Map  *keys;
	const PathGroup *groups;
	const char *last;			/* the row's last path, in `last_copy` */
	int			last_len;
	char	   *last_copy;
	uint32		file;			/* the file at hand, within the row */
	const uint8 *next;
	char	   *path;
	int			len;
	uint32		chunks,
				words;			/* of the row, before the file at hand */
	uint32		own_chunks,
				own_words;
	bool		end;
} PathCursor;

static inline int
compare(const char *a, int alen, const char *b, int blen)
{
	int			c = memcmp(a, b, Min(alen, blen));

	return c ? c : alen - blen;
}

static inline uint32
get_varint(PathCursor *c)
{
	const uint8 *end = c->data + c->size;
	uint32		v = 0;

	for (int shift = 0; shift < 35; shift += 7)
	{
		uint8		b;

		if (c->next >= end)
			break;
		b = *c->next++;
		v |= (uint32) (b & 127) << shift;
		if (b < 128)
			return v;
	}
	ereport(ERROR, (errcode(ERRCODE_DATA_CORRUPTED), errmsg("a row of paths ends in the middle of a file")));
}

static inline void
read_file(PathCursor *c)
{
	uint32		shared = get_varint(c),
				more = get_varint(c);

	if (shared > (uint32) c->len || shared + more > BLCKSZ || more > (uint32) (c->data + c->size - c->next))
		ereport(ERROR, (errcode(ERRCODE_DATA_CORRUPTED), errmsg("a path does not fit its row")));
	memcpy(c->path + shared, c->next, more);
	c->len = shared + more;
	c->next += more;
	c->own_chunks = get_varint(c);
	c->own_words = get_varint(c);
}

static void
to_group(PathCursor *c, uint32 g)
{
	if (c->groups[g].at >= (uint32) c->size)
		ereport(ERROR, (errcode(ERRCODE_DATA_CORRUPTED), errmsg("a group of paths lies outside its row")));
	c->next = c->data + c->groups[g].at;
	c->file = g * GROUP;
	c->chunks = c->groups[g].chunks;
	c->words = c->groups[g].words;
	c->len = 0;
	read_file(c);
}

/* Whether a group's first path is below p. */
static bool
group_below(PathCursor *c, uint32 g, const char *p, int len)
{
	const uint8 *keep = c->next;
	uint32		klen;
	bool		below;

	if (c->groups[g].at >= (uint32) c->size)
		ereport(ERROR, (errcode(ERRCODE_DATA_CORRUPTED), errmsg("a group of paths lies outside its row")));
	c->next = c->data + c->groups[g].at;
	(void) get_varint(c);
	klen = get_varint(c);
	if (klen > (uint32) (c->data + c->size - c->next))
		ereport(ERROR, (errcode(ERRCODE_DATA_CORRUPTED), errmsg("a path does not fit its row")));
	below = compare((const char *) c->next, klen, p, len) < 0;
	c->next = keep;
	return below;
}

/* Take up the row at hand. No file of it is read yet. */
static bool
load_paths(PathCursor *c)
{
	bool		isnull;
	bytea	   *data;

	if (!index_fetch_heap(c->scan, c->rel.slot))
		return false;
	data = (bytea *) PG_DETOAST_DATUM_PACKED(slot_getattr(c->rel.slot, 3, &isnull));
	c->size = VARSIZE_ANY_EXHDR(data);
	c->data = (const uint8 *) VARDATA_ANY(data);
	if ((uintptr_t) c->data % 4 != 0)
	{
		if (c->size > BLCKSZ)
			ereport(ERROR, (errcode(ERRCODE_DATA_CORRUPTED), errmsg("a row of paths is longer than a page")));
		memcpy(c->copy, c->data, c->size);
		c->data = (const uint8 *) c->copy;
	}
	c->head = (const PathHead *) c->data;
	c->keys = (const Map *) (c->data + sizeof(PathHead));
	if (c->size < (int) sizeof(PathHead) || c->head->files == 0 || c->head->groups != (c->head->files + GROUP - 1) / GROUP
		|| sizeof(PathHead) + (uint64) c->head->groups * (sizeof(uint64) + sizeof(PathGroup)) > (uint64) c->size)
		ereport(ERROR, (errcode(ERRCODE_DATA_CORRUPTED), errmsg("a row of paths has a broken head")));
	c->groups = (const PathGroup *) (c->keys + c->head->groups);
	c->file = PG_UINT32_MAX;
	counters.path_rows++;
	return true;
}

/* The key of the index entry at hand is the row's last path. */
static void
take_last(PathCursor *c)
{
	bool		isnull;
	text	   *t = DatumGetTextPP(index_getattr(c->scan->xs_itup, 2, c->scan->xs_itupdesc, &isnull));

	c->last_len = VARSIZE_ANY_EXHDR(t);
	c->last = VARDATA_ANY(t);
}

/* Move to the first file whose path is not below p. The rows are keyed by their last path, so the row is the first with a key not below p. */
static void
seek_path(PathCursor *c, const char *p, int len)
{
	uint32		at,
				shared;

	if (c->end || (c->data && compare(c->path, c->len, p, len) >= 0))
		return;
	if (c->data == NULL || compare(c->last_copy, c->last_len, p, len) < 0)
	{
		bool		found = false;

		if (c->data)
			for (int step = 0; step < 16 && !found; step++)
			{
				if (index_getnext_tid(c->scan, ForwardScanDirection) == NULL)
				{
					c->end = true;
					return;
				}
				take_last(c);
				if (compare(c->last, c->last_len, p, len) >= 0)
					found = load_paths(c);
			}
		if (!found)
		{
			ScanKeyData keys[2];
			text	   *old = c->probe;

			/* The scan compares with its key as long as it runs, so the key is kept until the next one. */
			c->probe = cstring_to_text_with_len(p, len);
			counters.seeks++;
			ScanKeyInit(&keys[0], 1, BTEqualStrategyNumber, F_INT4EQ, Int32GetDatum(c->seg->no));
			key_text(&keys[1], 2, BTGreaterEqualStrategyNumber, F_TEXT_GE, PointerGetDatum(c->probe));
			c->scan->xs_want_itup = true;
			index_rescan(c->scan, keys, 2, NULL, 0);
			if (old)
				pfree(old);
			while (!found)
			{
				if (index_getnext_tid(c->scan, ForwardScanDirection) == NULL)
				{
					c->end = true;
					return;
				}
				take_last(c);
				found = load_paths(c);
			}
		}
		memcpy(c->last_copy, c->last, c->last_len);
	}
	/* The last group that starts below p, or the one at hand. All of the row is below p or not below it where p leaves what the paths share. */
	at = c->file == PG_UINT32_MAX ? 0 : c->file / GROUP;
	shared = c->head->shared;
	if (at + 1 < c->head->groups && shared <= (uint32) c->last_len && len >= (int) shared && memcmp(p, c->last_copy, shared) == 0)
	{
		uint64		key = path_key(p + shared, len - (int) shared);
		uint32		lo = at,
					hi = c->head->groups;

		while (lo + 1 < hi)
		{
			uint32		mid = (lo + hi) / 2;

			if (c->keys[mid] < key || (c->keys[mid] == key && group_below(c, mid, p, len)))
				lo = mid;
			else
				hi = mid;
		}
		if (lo > at)
		{
			at = lo;
			c->file = PG_UINT32_MAX;
		}
	}
	if (c->file == PG_UINT32_MAX)
		to_group(c, at);
	while (compare(c->path, c->len, p, len) < 0)
	{
		if (++c->file >= c->head->files)
			ereport(ERROR, (errcode(ERRCODE_DATA_CORRUPTED), errmsg("a row of paths ends before its last path")));
		c->chunks += c->own_chunks;
		c->words += c->own_words;
		if (c->file % GROUP == 0)
			c->len = 0;
		read_file(c);
	}
}

static inline uint32
chunk_at(PathCursor *c)
{
	return c->end ? c->seg->end : c->head->first_chunk + c->chunks;
}

static inline int64
words_at(PathCursor *c)
{
	return c->end ? c->seg->words : (int64) (((uint64) c->head->words_before_hi << 32 | c->head->words_before_lo) + c->words);
}

static int
by_lo(const void *a, const void *b)
{
	const Ask  *x = a,
			   *y = b;
	int			c = compare(x->lo, x->lo_len, y->lo, y->lo_len);

	return c ? c : compare(x->hi, x->hi_len, y->hi, y->hi_len);
}

/* The caller's path ranges in order, those that touch, overlap or nest made one. */
static Ask *
read_asks(ArrayType *lo, ArrayType *hi, int *n)
{
	Datum	   *los,
			   *his;
	bool	   *lo_null,
			   *hi_null;
	int			nlo,
				nhi,
				m = 0,
				out = 0;
	bool		sorted = true;
	Ask		   *a;

	deconstruct_array(lo, TEXTOID, -1, false, TYPALIGN_INT, &los, &lo_null, &nlo);
	deconstruct_array(hi, TEXTOID, -1, false, TYPALIGN_INT, &his, &hi_null, &nhi);
	if (nlo != nhi)
		ereport(ERROR, (errcode(ERRCODE_INVALID_PARAMETER_VALUE), errmsg("the path ranges have %d starts and %d ends", nlo, nhi)));
	a = palloc(sizeof(Ask) * (nlo + 1));
	for (int i = 0; i < nlo; i++)
	{
		text	   *l,
				   *h;

		if (lo_null[i] || hi_null[i])
			continue;
		l = DatumGetTextPP(los[i]);
		h = DatumGetTextPP(his[i]);
		a[m] = (Ask) {VARDATA_ANY(l), VARDATA_ANY(h), VARSIZE_ANY_EXHDR(l), VARSIZE_ANY_EXHDR(h)};
		if (compare(a[m].lo, a[m].lo_len, a[m].hi, a[m].hi_len) >= 0)
			continue;
		if (m && compare(a[m - 1].lo, a[m - 1].lo_len, a[m].lo, a[m].lo_len) > 0)
			sorted = false;
		m++;
	}
	if (!sorted)
		qsort(a, m, sizeof(Ask), by_lo);
	for (int i = 0; i < m; i++)
	{
		if (out && compare(a[i].lo, a[i].lo_len, a[out - 1].hi, a[out - 1].hi_len) <= 0)
		{
			if (compare(a[i].hi, a[i].hi_len, a[out - 1].hi, a[out - 1].hi_len) > 0)
			{
				a[out - 1].hi = a[i].hi;
				a[out - 1].hi_len = a[i].hi_len;
			}
		}
		else
			a[out++] = a[i];
	}
	*n = out;
	return a;
}

static int
by_first(const void *a, const void *b)
{
	uint32		x = ((const Segment *) a)->first,
				y = ((const Segment *) b)->first;

	return x < y ? -1 : x > y;
}

static Segment *
read_segments(Snapshot snapshot, int *n)
{
	Rel			r = open_rel("vw_segments");
	IndexScanDesc scan = begin_scan(&r, snapshot, 0);
	int			cap = 64;
	Segment    *segs = palloc(sizeof(Segment) * cap);

	*n = 0;
	index_rescan(scan, NULL, 0, NULL, 0);
	while (index_getnext_slot(scan, ForwardScanDirection, r.slot))
	{
		bool		isnull;

		if (*n == cap)
			segs = repalloc(segs, sizeof(Segment) * (cap *= 2));
		segs[*n].no = DatumGetInt32(slot_getattr(r.slot, 1, &isnull));
		segs[*n].first = DatumGetInt32(slot_getattr(r.slot, 2, &isnull));
		segs[*n].end = (uint32) DatumGetInt32(slot_getattr(r.slot, 3, &isnull)) + 1;
		segs[*n].words = DatumGetInt64(slot_getattr(r.slot, 4, &isnull));
		(*n)++;
	}
	index_endscan(scan);
	close_rel(&r);
	qsort(segs, *n, sizeof(Segment), by_first);
	return segs;
}

/* The caller's chunk numbers as closed runs in order, and what they hold, dead ones counted. */
static void
find_reach(Search *s, ArrayType *lo, ArrayType *hi)
{
	int			nasks,
				nsegs,
				cap = 256;
	Ask		   *asks = read_asks(lo, hi, &nasks);
	Segment    *segs = read_segments(s->snapshot, &nsegs);
	PathCursor	c;

	s->iv = palloc(sizeof(Run) * cap);
	if (nasks == 0)
		return;
	memset(&c, 0, sizeof(c));
	c.rel = open_rel("vw_paths");
	c.scan = begin_scan(&c.rel, s->snapshot, 2);
	c.path = palloc(BLCKSZ + 8);
	c.last_copy = palloc(BLCKSZ + 8);
	c.copy = palloc(BLCKSZ + 8);
	for (int g = 0; g < nsegs; g++)
	{
		int			i = 0;

		c.seg = &segs[g];
		c.data = NULL;
		c.end = false;
		seek_path(&c, asks[0].lo, asks[0].lo_len);
		while (!c.end && i < nasks)
		{
			uint32		f;
			int64		words;

			if (compare(asks[i].hi, asks[i].hi_len, c.path, c.len) <= 0)
			{
				/* Gallop to the first range that ends after the file at hand. */
				int			step = 1,
							low = i,
							high;

				while (low + step < nasks && compare(asks[low + step].hi, asks[low + step].hi_len, c.path, c.len) <= 0)
				{
					low += step;
					step *= 2;
				}
				high = Min(low + step, nasks);
				while (low + 1 < high)
				{
					int			mid = (low + high) / 2;

					if (compare(asks[mid].hi, asks[mid].hi_len, c.path, c.len) <= 0)
						low = mid;
					else
						high = mid;
				}
				i = high;
				if (i >= nasks)
					break;
			}
			if (compare(asks[i].lo, asks[i].lo_len, c.path, c.len) > 0)
			{
				CHECK_FOR_INTERRUPTS();
				seek_path(&c, asks[i].lo, asks[i].lo_len);
				continue;
			}
			f = chunk_at(&c);
			words = words_at(&c);
			seek_path(&c, asks[i].hi, asks[i].hi_len);
			i++;
			if (chunk_at(&c) > f)
			{
				uint32		t = chunk_at(&c) - 1;

				s->reach_words += words_at(&c) - words;
				if (s->niv && s->iv[s->niv - 1].t + 1 == f)
					s->iv[s->niv - 1].t = t;
				else
				{
					if (s->niv == cap)
						s->iv = repalloc_huge(s->iv, sizeof(Run) * (Size) (cap *= 2));
					s->iv[s->niv].f = f;
					s->iv[s->niv++].t = t;
				}
			}
		}
	}
	for (int i = 0; i < s->niv; i++)
	{
		s->iv[i].before = (uint32) s->reach_chunks;
		s->reach_chunks += (int64) s->iv[i].t - s->iv[i].f + 1;
	}
	counters.intervals = s->niv;
	index_endscan(c.scan);
	close_rel(&c.rel);
}

/* The dead numbers in reach, in order, with their lengths. */
static void
read_dead(Search *s)
{
	Rel			r = open_rel("vw_dead");
	IndexScanDesc scan = begin_scan(&r, s->snapshot, 2);
	int			cap = 1024,
				ip = 0;

	s->dead = palloc(cap * sizeof(uint32));
	s->dead_dl = palloc(cap * sizeof(uint16));
	while (ip < s->niv)
	{
		ScanKeyData keys[2];
		int			from = s->iv[ip].f >> PART_BITS,
					to = s->iv[s->niv - 1].t >> PART_BITS;
		bool		again = false;

		/* A long way between two runs is jumped over, not read through. */
		ScanKeyInit(&keys[0], 1, BTGreaterEqualStrategyNumber, F_INT4GE, Int32GetDatum(from));
		ScanKeyInit(&keys[1], 1, BTLessEqualStrategyNumber, F_INT4LE, Int32GetDatum(to));
		index_rescan(scan, keys, 2, NULL, 0);
		while (!again && ip < s->niv && index_getnext_slot(scan, ForwardScanDirection, r.slot))
		{
			bool		isnull;
			int			part = DatumGetInt32(slot_getattr(r.slot, 1, &isnull)),
						n = DatumGetInt32(slot_getattr(r.slot, 2, &isnull));
			bytea	   *data;
			const char *docs,
					   *dls;

			CHECK_FOR_INTERRUPTS();
			while (ip < s->niv && s->iv[ip].t >> PART_BITS < (uint32) part)
				ip++;
			if (ip == s->niv)
				break;
			if (s->iv[ip].f >> PART_BITS > (uint32) part)
			{
				again = s->iv[ip].f >> PART_BITS > (uint32) part + 16;
				continue;
			}
			data = PG_DETOAST_DATUM_PACKED(slot_getattr(r.slot, 4, &isnull));
			if (VARSIZE_ANY_EXHDR(data) != (Size) n * 6)
				ereport(ERROR, (errcode(ERRCODE_DATA_CORRUPTED), errmsg("the dead numbers of part %d are broken", part)));
			docs = VARDATA_ANY(data);
			dls = docs + (Size) n * 4;
			if (s->ndead + n > cap)
			{
				cap = Max(cap * 2, s->ndead + n);
				s->dead = repalloc_huge(s->dead, cap * sizeof(uint32));
				s->dead_dl = repalloc_huge(s->dead_dl, cap * sizeof(uint16));
			}
			for (int i = 0; i < n; i++)
			{
				uint32		doc;

				memcpy(&doc, docs + i * 4, 4);
				while (ip < s->niv && s->iv[ip].t < doc)
					ip++;
				if (ip == s->niv)
					break;
				if (doc < s->iv[ip].f)
					continue;
				s->dead[s->ndead] = doc;
				memcpy(&s->dead_dl[s->ndead++], dls + i * 2, 2);
			}
			/* A run may go on into the next part. */
			while (ip < s->niv && s->iv[ip].t < ((uint32) part + 1) << PART_BITS)
				ip++;
		}
		if (!again)
			break;
	}
	index_endscan(scan);
	close_rel(&r);
}

/* ---------------------------------------------------------------- the rows of a word */

/* The rows of a word that meet the caller's reach, read from the index alone where the visibility map allows. */
static void
list_rows(Search *s, IndexScanDesc scan, Word *w)
{
	ScanKeyData keys[2];
	int			cap = 16,
				ip = 0;

	w->rows = palloc(sizeof(RowRef) * cap);
	key_text(&keys[0], 1, BTEqualStrategyNumber, F_TEXTEQ, w->term);
	ScanKeyInit(&keys[1], 2, BTGreaterEqualStrategyNumber, F_INT4GE, Int32GetDatum((int32) s->iv[0].f));
	index_rescan(scan, keys, 2, NULL, 0);
	for (;;)
	{
		ItemPointer tid;
		Datum		v[INDEX_MAX_KEYS];
		bool		isnull[INDEX_MAX_KEYS];
		RowRef	   *r;

		CHECK_FOR_INTERRUPTS();
		tid = index_getnext_tid(scan, ForwardScanDirection);
		if (tid == NULL)
			break;
		counters.rows_listed++;
		index_deform_tuple(scan->xs_itup, scan->xs_itupdesc, v, isnull);
		if (w->nrows == cap)
			w->rows = repalloc_huge(w->rows, sizeof(RowRef) * (Size) (cap *= 2));
		r = &w->rows[w->nrows];
		r->last = DatumGetInt32(v[1]);
		r->first = DatumGetInt32(v[2]);
		r->df = DatumGetInt32(v[3]);
		r->top = DatumGetFloat4(v[4]);
		r->tid = *tid;
		while (ip < s->niv && s->iv[ip].t < r->first)
			ip++;
		if (ip == s->niv)
			break;
		if (s->iv[ip].f > r->last)
			continue;
		if (!VM_ALL_VISIBLE(s->posts.heap, ItemPointerGetBlockNumber(tid), &s->vm) && !index_fetch_heap(scan, s->posts.slot))
			continue;
		w->nrows++;
	}
	w->loaded = -1;
}

static void
load_row(Search *s, Word *w, int row)
{
	bool		isnull;
	bytea	   *data;
	int			size,
				words;
	uint32		before;

	if (w->loaded == row)
		return;
	CHECK_FOR_INTERRUPTS();
	if (w->slot == NULL)
		w->slot = table_slot_create(s->posts.heap, NULL);
	w->loaded = -1;
	if (!table_tuple_fetch_row_version(s->posts.heap, &w->rows[row].tid, s->snapshot, w->slot))
		ereport(ERROR, (errcode(ERRCODE_DATA_CORRUPTED), errmsg("a row of postings is gone")));
	data = (bytea *) DatumGetPointer(slot_getattr(w->slot, 6, &isnull));
	if (VARATT_IS_EXTERNAL(data) || VARATT_IS_COMPRESSED(data) || VARSIZE_ANY_EXHDR(data) > BLCKSZ || VARSIZE_ANY_EXHDR(data) < 4)
		ereport(ERROR, (errcode(ERRCODE_DATA_CORRUPTED), errmsg("a row of postings is not stored plain in its page")));
	size = VARSIZE_ANY_EXHDR(data);
	if (size <= SHORT_ROW)
	{
		if (w->copy == NULL)
			w->copy = palloc(SHORT_ROW + PADDING * 4);
		memcpy(w->copy, VARDATA_ANY(data), size);
		memset((char *) w->copy + size, 0, PADDING * 4);
		w->data = w->copy;
		size += PADDING * 4;
	}
	else if ((uintptr_t) VARDATA_ANY(data) % 4 != 0)
		ereport(ERROR, (errcode(ERRCODE_DATA_CORRUPTED), errmsg("a row of postings is not aligned in its page")));
	else
		/* A long row is read where it lies: the slot keeps its page pinned until the next one. */
		w->data = (const uint32 *) VARDATA_ANY(data);
	w->nblocks = *(const uint16 *) w->data;
	w->heads = (const BlockHead *) (w->data + 1);
	words = size / 4 - PADDING;
	before = w->rows[row].first - 1;
	if (w->nblocks == 0 || 1 + w->nblocks * 4 > words)
		ereport(ERROR, (errcode(ERRCODE_DATA_CORRUPTED), errmsg("a row of postings has a broken head")));
	for (int b = 0; b < w->nblocks; b++)
	{
		const BlockHead *h = &w->heads[b];
		int			n = h->less_one + 1;

		if (n > BLOCK || (h->w_doc > 32 && h->w_doc != MAPPED) || h->w_tf > 16 || h->w_dl > 16 || h->last <= before
			|| h->docs + (h->w_doc == MAPPED ? map_words(before, h->last) * 2 : packed_words(n, h->w_doc)) > words
			|| h->numbers + packed_words(n, h->w_tf + h->w_dl) > words)
			ereport(ERROR, (errcode(ERRCODE_DATA_CORRUPTED), errmsg("a block of postings is broken")));
		before = h->last;
	}
	if (before != w->rows[row].last)
		ereport(ERROR, (errcode(ERRCODE_DATA_CORRUPTED), errmsg("a row of postings does not end where its key says")));
	memset(w->tags, -1, sizeof(w->tags));
	w->b0 = 0;
	w->loaded = row;
	counters.rows_loaded++;
}

static inline uint32
block_base(const Word *w, int b)
{
	return b ? w->heads[b - 1].last : w->rows[w->loaded].first - 1;
}

static inline int
block_count(const Word *w, int b)
{
	return w->heads[b].less_one + 1;
}

static inline bool
is_map(const Word *w, int b)
{
	return w->heads[b].w_doc == MAPPED;
}

static void
block_docs(const Word *w, int b, uint32 *out)
{
	const BlockHead *h = &w->heads[b];

	unpack_docs(w->data + h->docs, out, h->less_one + 1, h->w_doc, block_base(w, b));
	if (out[h->less_one] != h->last)
		ereport(ERROR, (errcode(ERRCODE_DATA_CORRUPTED), errmsg("a block of postings does not end where its head says")));
	counters.blocks_unpacked++;
}

/* One posting's count and length. */
static inline void
posting(const Word *w, int b, int i, uint32 *tf, uint32 *dl)
{
	const BlockHead *h = &w->heads[b];
	uint32		v = pick(w->data + h->numbers, h->less_one + 1, i, h->w_tf + h->w_dl);

	*tf = (v & width_mask(h->w_tf)) + 1;
	*dl = (v >> h->w_tf) + h->dl_min;
}

/* The counts and lengths of a whole block. */
static void
block_numbers(const Word *w, int b, uint32 *restrict tfs, uint32 *restrict dls)
{
	const BlockHead *h = &w->heads[b];
	int			n = h->less_one + 1,
				shift = h->w_tf;
	uint32		mask = width_mask(shift),
				least = h->dl_min;

	unpack_numbers(w->data + h->numbers, dls, n, h->w_tf + h->w_dl, 0);
	for (int i = 0; i < n; i++)
	{
		tfs[i] = (dls[i] & mask) + 1;
		dls[i] = (dls[i] >> shift) + least;
	}
}

/* A walk along one map: how many of its numbers lie below ones that rise. */
typedef struct Walk
{
	const Map  *map;
	uint32		first;			/* the 64-number word the map starts with */
	uint32		word;			/* words counted, and the numbers in them */
	int			before;
} Walk;

static inline Walk
walk_of(const Word *w, int b)
{
	return (Walk) {(const Map *) (w->data + w->heads[b].docs), (block_base(w, b) + 1) >> 6, 0, 0};
}

/* The numbers of the map below v, for v inside the block. */
static inline int
walk_to(Walk *k, uint32 v)
{
	uint32		word = (v >> 6) - k->first;

	while (k->word < word)
		k->before += __builtin_popcountll(k->map[k->word++]);
	return k->before + __builtin_popcountll(k->map[word] & (((uint64) 1 << (v & 63)) - 1));
}

static inline bool
walk_has(const Walk *k, uint32 v)
{
	return k->map[(v >> 6) - k->first] >> (v & 63) & 1;
}

/* The first of n ascending numbers that is not below v. */
static inline int
not_below(const uint32 *a, int n, uint32 v)
{
	int			at = 0;

	while (n > 1)
	{
		int			half = n / 2;

		at += (a[at + half - 1] < v) ? half : 0;
		n -= half;
	}
	return n == 1 && a[at] < v ? at + 1 : at;
}

/* The first block from b on that does not end before v, or nblocks. */
static inline int
block_from(const Word *w, int b, uint32 v)
{
	int			step = 1,
				high;

	if (b >= w->nblocks || w->heads[b].last >= v)
		return b;
	while (b + step < w->nblocks && w->heads[b + step].last < v)
	{
		b += step;
		step *= 2;
	}
	high = Min(b + step, w->nblocks);
	while (b + 1 < high)
	{
		int			mid = (b + high) / 2;

		if (w->heads[mid].last < v)
			b = mid;
		else
			high = mid;
	}
	return high;
}

static inline void *
aligned(Size bytes)
{
	return (void *) TYPEALIGN(64, MemoryContextAllocHuge(CurrentMemoryContext, bytes + 64));
}

/* Room for some more gathered postings. False when it would take more than is allowed. */
static bool
make_room(Word *w, int more, int64 left)
{
	if (w->n + more <= w->cap)
		return true;
	if (w->n + more > left)
		return false;
	w->cap = (int) Min((int64) Max(w->cap * 2, 1024), left);
	w->docs = w->docs ? repalloc_huge(w->docs, w->cap * sizeof(uint32)) : palloc(w->cap * sizeof(uint32));
	w->held = w->held ? repalloc_huge(w->held, w->cap * sizeof(uint32)) : palloc(w->cap * sizeof(uint32));
	return true;
}

/* Bring a word's readable live postings into memory. False when it would take more than is allowed. */
HOT static bool
gather(Search *s, Word *w, int64 *left)
{
	int			ip = 0,
				dp = 0;
	uint32	   *docs = (uint32 *) TYPEALIGN(16, s->scratch[0]),
			   *tfs = (uint32 *) TYPEALIGN(16, s->scratch[1]),
			   *dls = (uint32 *) TYPEALIGN(16, s->scratch[2]);

	w->n = 0;
	for (int r = 0; r < w->nrows; r++)
	{
		int			b = 0,
					have = -1,
					have_numbers = -1;
		Walk		walk = {0};

		load_row(s, w, r);
		while (ip < s->niv && s->iv[ip].t < w->rows[r].first)
			ip++;
		while (ip < s->niv && s->iv[ip].f <= w->rows[r].last)
		{
			uint32		f = s->iv[ip].f,
						t = s->iv[ip].t;
			uint32		shift = s->compact ? f - s->iv[ip].before : 0;

			for (b = block_from(w, b, f); b < w->nblocks && block_base(w, b) < t; b++)
			{
				uint32		base = block_base(w, b),
							last = w->heads[b].last;
				bool		map = is_map(w, b);
				int			n = block_count(w, b),
							from,
							upto,
							more,
							out = w->n;

				if (have != b)
				{
					if (map)
						walk = walk_of(w, b);
					else
						block_docs(w, b, docs);
					have = b;
				}
				if (map)
				{
					from = base + 1 >= f ? 0 : walk_to(&walk, f);
					upto = last <= t ? n : walk_to(&walk, t + 1);
				}
				else
				{
					from = base + 1 >= f ? 0 : not_below(docs, n, f);
					upto = last <= t ? n : not_below(docs, n, t + 1);
				}
				more = upto - from;
				if (more > 0)
				{
					uint32	   *out_docs,
							   *out_held;

					if (!make_room(w, more, *left))
						return false;
					out_docs = w->docs + out;
					out_held = w->held + out;
					if (map)
					{
						/* The numbers of the map from f on. */
						uint32		at = Max(base + 1, f),
									word = (at >> 6) - walk.first;
						uint64		bits = walk.map[word] & (~(uint64) 0 << (at & 63));

						for (int i = 0; i < more; i++)
						{
							while (bits == 0)
								bits = walk.map[++word];
							out_docs[i] = (walk.first + word) * 64 + __builtin_ctzll(bits) - shift;
							bits &= bits - 1;
						}
					}
					else
						for (int i = 0; i < more; i++)
							out_docs[i] = docs[from + i] - shift;
					if (more > 16 && have_numbers != b)
					{
						block_numbers(w, b, tfs, dls);
						have_numbers = b;
					}
					if (have_numbers == b)
						for (int i = 0; i < more; i++)
							out_held[i] = tfs[from + i] << 16 | dls[from + i];
					else
						for (int i = 0; i < more; i++)
						{
							uint32		tf,
										dl;

							posting(w, b, from + i, &tf, &dl);
							out_held[i] = tf << 16 | dl;
						}
					out = more;
					while (dp < s->ndead && s->dead[dp] < f)
						dp++;
					if (dp < s->ndead && s->dead[dp] <= Min(t, last))
					{
						out = 0;
						for (int i = 0; i < more; i++)
						{
							uint32		doc = out_docs[i] + shift;

							while (dp < s->ndead && s->dead[dp] < doc)
								dp++;
							if (dp < s->ndead && s->dead[dp] == doc)
								continue;
							out_docs[out] = out_docs[i];
							out_held[out++] = out_held[i];
						}
					}
					w->n += out;
				}
				if (last >= t)
					break;
			}
			if (t > w->rows[r].last)
				break;			/* the run goes on in the next row */
			ip++;
			b = Min(b, w->nblocks - 1);
		}
	}
	w->gathered = true;
	*left -= w->n;
	counters.gathered += w->n;
	return true;
}

/* How many readable live chunks hold a word that was not gathered. Rows and blocks inside a run are counted from their heads. */
HOT static int64
count_rows(Search *s, Word *w)
{
	int64		df = 0;
	int			ip = 0,
				dp = 0;
	uint32	   *docs = (uint32 *) TYPEALIGN(16, s->scratch[0]);

	for (int r = 0; r < w->nrows; r++)
	{
		RowRef	   *row = &w->rows[r];
		bool		whole;

		while (ip < s->niv && s->iv[ip].t < row->first)
			ip++;
		if (ip == s->niv)
			break;
		while (dp < s->ndead && s->dead[dp] < row->first)
			dp++;
		whole = s->iv[ip].f <= row->first && s->iv[ip].t >= row->last;
		if (whole)
			df += row->df;
		if (whole && (dp == s->ndead || s->dead[dp] > row->last))
			continue;
		load_row(s, w, r);
		for (int b = 0; b < w->nblocks; b++)
		{
			uint32		base = block_base(w, b),
						last = w->heads[b].last;
			int			n = block_count(w, b);
			bool		have = false;

			while (ip < s->niv && s->iv[ip].t <= base)
				ip++;
			if (!whole)
			{
				if (ip == s->niv || s->iv[ip].f > row->last)
					break;
				if (s->iv[ip].f <= base + 1 && s->iv[ip].t >= last)
					df += n;
				else
					for (int q = ip; q < s->niv && s->iv[q].f <= last; q++)
					{
						if (!have)
							block_docs(w, b, docs);
						have = true;
						df += (s->iv[q].t >= last ? n : not_below(docs, n, s->iv[q].t + 1)) - not_below(docs, n, s->iv[q].f);
					}
			}
			while (dp < s->ndead && s->dead[dp] <= last)
			{
				/* Every dead number listed is in reach. */
				if (s->dead[dp] > base)
				{
					if (is_map(w, b))
					{
						Walk		k = walk_of(w, b);

						df -= walk_has(&k, s->dead[dp]);
					}
					else
					{
						int			at;

						if (!have)
							block_docs(w, b, docs);
						have = true;
						at = not_below(docs, n, s->dead[dp]);
						df -= at < n && docs[at] == s->dead[dp];
					}
				}
				dp++;
			}
		}
	}
	return df;
}

/* ---------------------------------------------------------------- the best k */

static inline bool
worse(const Hit *a, const Hit *b)
{
	return a->score < b->score || (a->score == b->score && a->doc > b->doc);
}

static void
offer(Search *s, int64 score, uint32 doc)
{
	Hit			hit = {score, doc};
	int			i;

	if (s->nheap < s->k)
	{
		if (s->nheap == s->heap_cap)
			s->heap = repalloc_huge(s->heap, sizeof(Hit) * (Size) (s->heap_cap = Min((int64) s->heap_cap * 2, s->k)));
		i = s->nheap++;
		while (i > 0 && worse(&hit, &s->heap[(i - 1) / 2]))
		{
			s->heap[i] = s->heap[(i - 1) / 2];
			i = (i - 1) / 2;
		}
		s->heap[i] = hit;
		if (s->nheap < s->k)
			return;
	}
	else
	{
		if (!worse(&s->heap[0], &hit))
			return;
		i = 0;
		for (;;)
		{
			int			c = 2 * i + 1;

			if (c >= s->nheap)
				break;
			if (c + 1 < s->nheap && worse(&s->heap[c + 1], &s->heap[c]))
				c++;
			if (!worse(&s->heap[c], &hit))
				break;
			s->heap[i] = s->heap[c];
			i = c;
		}
		s->heap[i] = hit;
	}
	s->theta = (float) ((double) s->heap[0].score / 4294967296.0 * (1 - s->slack));
}

static int
best_first(const void *a, const void *b)
{
	const Hit  *x = a,
			   *y = b;

	return worse(x, y) ? 1 : worse(y, x) ? -1 : 0;
}

static inline int64
exact(double idf, uint32 count, uint32 length, double avg)
{
	double		tf = count,
				dl = length;

	return (int64) floor(idf * tf * 2.2 / (tf + 1.2 * (1.0 - 0.75 + 0.75 * dl / avg)) * 4294967296.0 + 0.5);
}

/* ---------------------------------------------------------------- a word in one window */

static inline float
near_score(const Search *s, const Word *w, uint32 tf, uint32 dl)
{
	float		t = (float) (int32) tf;

	return w->scale * t / (t + (s->k0 + s->k1 * (float) (int32) dl));
}

static const uint32 *
slot_docs(Word *w, int b)
{
	int			slot = b % SLOTS;

	if (w->tags[slot] != b)
	{
		if (w->slots == NULL)
		{
			w->slots = aligned(SLOTS * BLOCK * sizeof(uint32));
			w->slot_scores = aligned(SLOTS * BLOCK * sizeof(float));
		}
		block_docs(w, b, w->slots + slot * BLOCK);
		w->tags[slot] = b;
		w->scored[slot] = false;
	}
	return w->slots + slot * BLOCK;
}

static const float *
slot_scores(Search *s, Word *w, int b)
{
	int			slot = b % SLOTS,
				n = block_count(w, b);
	uint32	   *tfs = (uint32 *) TYPEALIGN(16, s->scratch[1]),
			   *dls = (uint32 *) TYPEALIGN(16, s->scratch[2]);
	const float scale = w->scale,
				k0 = s->k0,
				k1 = s->k1;
	float	   *restrict out;

	(void) slot_docs(w, b);
	out = w->slot_scores + slot * BLOCK;
	if (w->scored[slot])
		return out;
	block_numbers(w, b, tfs, dls);
	for (int i = 0; i < n; i++)
	{
		float		t = (float) (int32) tfs[i];

		out[i] = scale * t / (t + (k0 + k1 * (float) (int32) dls[i]));
	}
	w->scored[slot] = true;
	counters.blocks_scored++;
	return out;
}

/* Where a chunk stands in a block, or -1. */
static inline int
place_of(Word *w, int b, uint32 doc)
{
	if (is_map(w, b))
	{
		Walk		k = walk_of(w, b);

		return walk_has(&k, doc) ? walk_to(&k, doc) : -1;
	}
	else
	{
		const uint32 *docs = slot_docs(w, b);
		int			n = block_count(w, b),
					i = not_below(docs, n, doc);

		return i < n && docs[i] == doc ? i : -1;
	}
}

/* Bring in the row that a window meets and find its blocks. The window never crosses the end of a row. */
static void
meet_blocks(Search *s, Word *w, uint32 ws, uint32 we)
{
	uint16		top = 0;
	int			b;

	load_row(s, w, w->row);
	if (w->b0 > 0 && w->heads[w->b0 - 1].last >= ws)
		w->b0 = 0;
	w->b0 = b = block_from(w, w->b0, ws);
	w->mapped = true;
	for (; b < w->nblocks && block_base(w, b) + 1 < we; b++)
	{
		top = Max(top, w->heads[b].top);
		w->mapped &= is_map(w, b);
	}
	w->b1 = b;
	w->count = (b - w->b0) * BLOCK;
	w->most = top * (1.0f / 65535.0f) * w->bound_scale;
}

/* Every posting of a word in the window whose score is at least `need` becomes a candidate. */
static void
list_word(Search *s, Word *w, uint32 ws, uint32 we, float need)
{
	int			n = 0;
	uint32	   *cand = s->cand;
	float	   *sum = s->cand_sum;
	uint32		width = we - ws;

	if (w->gathered)
	{
		for (int i = w->at; i < w->upto; i++)
		{
			float		x = w->scores[i - w->at];

			cand[n] = w->docs[i] - ws;
			sum[n] = x;
			n += x >= need;
		}
		s->ncand = n;
		return;
	}
	for (int b = w->b0; b < w->b1; b++)
	{
		int			count = block_count(w, b);
		const uint32 *docs;
		const float *scores;
		int			i = 0;

		if (w->heads[b].top * (1.0f / 65535.0f) * w->bound_scale < need)
			continue;
		scores = slot_scores(s, w, b);
		docs = slot_docs(w, b);
#ifdef __SSE2__
		{
			const __m128 line = _mm_set1_ps(need);

			for (; i + 16 <= count; i += 16)
			{
				unsigned	hits = _mm_movemask_ps(_mm_cmpge_ps(_mm_load_ps(scores + i), line))
					| _mm_movemask_ps(_mm_cmpge_ps(_mm_load_ps(scores + i + 4), line)) << 4
					| _mm_movemask_ps(_mm_cmpge_ps(_mm_load_ps(scores + i + 8), line)) << 8
					| _mm_movemask_ps(_mm_cmpge_ps(_mm_load_ps(scores + i + 12), line)) << 12;

				while (hits)
				{
					int			j = i + __builtin_ctz(hits);

					hits &= hits - 1;
					cand[n] = docs[j] - ws;
					sum[n] = scores[j];
					n += cand[n] < width;
				}
			}
		}
#endif
		for (; i < count; i++)
		{
			cand[n] = docs[i] - ws;
			sum[n] = scores[i];
			n += (cand[n] < width) & (scores[i] >= need);
		}
	}
	s->ncand = n;
}

/* Add a word's scores into the window. */
static void
add_word(Search *s, Word *w, uint32 ws, uint32 we)
{
	uint32		width = we - ws;

	if (w->gathered)
	{
		for (int i = w->at; i < w->upto; i++)
		{
			uint32		x = w->docs[i] - ws;

			s->sums[x] += w->scores[i - w->at];
			s->marks[x >> 6] |= (uint64) 1 << (x & 63);
		}
		return;
	}
	for (int b = w->b0; b < w->b1; b++)
	{
		const float *scores = slot_scores(s, w, b);
		const uint32 *docs = slot_docs(w, b);
		int			count = block_count(w, b);

		for (int i = 0; i < count; i++)
		{
			uint32		x = docs[i] - ws;

			if (x < width)
			{
				s->sums[x] += scores[i];
				s->marks[x >> 6] |= (uint64) 1 << (x & 63);
			}
		}
	}
}

/* Look the candidates up in one more word, and keep those that `rest` more could bring to the k-th score. */
HOT static void
look_up(Search *s, Word *w, uint32 ws, float rest)
{
	uint32	   *cand = s->cand;
	float	   *sum = s->cand_sum;
	float		need = s->theta - rest;
	int			n = 0,
				c = 0;

#define KEEP(x) (cand[n] = cand[c], sum[n] = (x), n += sum[n] >= need)
	if (w->gathered)
	{
		int			i = w->at;

		for (; c < s->ncand; c++)
		{
			uint32		doc = ws + cand[c];

			while (i < w->upto && w->docs[i] < doc)
				i++;
			KEEP(sum[c] + (i < w->upto && w->docs[i] == doc ? w->scores[i - w->at] : 0));
		}
		s->ncand = n;
		return;
	}
	for (int b = w->b0; b < w->b1 && c < s->ncand; b++)
	{
		uint32		base = block_base(w, b),
					last = w->heads[b].last;

		/* Candidates between two rows, or before the first. */
		for (; c < s->ncand && ws + cand[c] <= base; c++)
			KEEP(sum[c]);
		if (c == s->ncand || ws + cand[c] > last)
			continue;
		if (is_map(w, b))
		{
			Walk		k = walk_of(w, b);

			for (; c < s->ncand && ws + cand[c] <= last; c++)
			{
				uint32		doc = ws + cand[c];
				float		x = sum[c];

				if (walk_has(&k, doc))
				{
					uint32		tf,
								dl;

					posting(w, b, walk_to(&k, doc), &tf, &dl);
					x += near_score(s, w, tf, dl);
				}
				KEEP(x);
			}
		}
		else
		{
			const uint32 *docs = slot_docs(w, b);
			int			count = block_count(w, b);
			bool		few = c + FEW >= s->ncand || ws + cand[c + FEW] > last;
			uint16	   *place = s->place;

			/* A stale place points at some other number, so nothing has to be cleared. Numbers outside the window share the last place. */
			if (!few)
				for (int i = 0; i < count; i++)
				{
					uint32		x = docs[i] - ws;

					place[x < INNER ? x : INNER] = i;
				}
			for (; c < s->ncand && ws + cand[c] <= last; c++)
			{
				uint32		doc = ws + cand[c];
				float		x = sum[c];
				int			i = few ? not_below(docs, count, doc) : place[cand[c]] % BLOCK;

				if (i < count && docs[i] == doc)
				{
					uint32		tf,
								dl;

					posting(w, b, i, &tf, &dl);
					x += near_score(s, w, tf, dl);
				}
				KEEP(x);
			}
		}
	}
	for (; c < s->ncand; c++)
		KEEP(sum[c]);
#undef KEEP
	s->ncand = n;
}

/* Leave out what the caller may not read and what is dead. Candidates are in order, and so are the runs. */
static void
leave_out(Search *s, uint32 ws)
{
	int			n = 0,
				ip = s->ip,
				dp = s->dp;

	for (int c = 0; c < s->ncand; c++)
	{
		uint32		doc = ws + s->cand[c];

		while (ip < s->niv && s->iv[ip].t < doc)
			ip++;
		while (dp < s->ndead && s->dead[dp] < doc)
			dp++;
		s->cand[n] = s->cand[c];
		s->cand_sum[n] = s->cand_sum[c];
		n += (ip < s->niv && s->iv[ip].f <= doc) && !(dp < s->ndead && s->dead[dp] == doc);
	}
	s->ncand = n;
}

/* The word's numbers inside the window, block by block. */
static void
cut_pieces(Word *w, uint32 ws, uint32 we)
{
	w->npieces = 0;
	if (w->gathered)
	{
		w->pieces[w->npieces++] = (Piece) {w->docs + w->at, w->upto - w->at, 0};
		return;
	}
	for (int b = w->b0; b < w->b1; b++)
	{
		const uint32 *docs = slot_docs(w, b);
		int			n = block_count(w, b),
					from;

		if (w->heads[b].last >= we)
			n = not_below(docs, n, we);
		from = docs[0] >= ws ? 0 : not_below(docs, n, ws);
		if (from < n)
			w->pieces[w->npieces++] = (Piece) {docs + from, n - from, (b - w->b0) * BLOCK + from};
	}
}

/* The chunks of the window that hold both words. */
static void
meet_two(Search *s, Word *a, Word *b, uint32 ws, uint32 we)
{
	uint16	   *restrict mark = s->mark;
	uint32	   *restrict cand = s->cand;
	uint16	   *restrict in_a = a->found;
	uint16	   *restrict in_b = b->found;
	int			n = 0;

	cut_pieces(a, ws, we);
	cut_pieces(b, ws, we);
	for (int p = 0; p < a->npieces; p++)
	{
		const Piece q = a->pieces[p];

		for (int i = 0; i < q.n; i++)
			mark[q.docs[i] - ws] = q.at + i + 1;
	}
	for (int p = 0; p < b->npieces; p++)
	{
		const Piece q = b->pieces[p];

		for (int i = 0; i < q.n; i++)
		{
			uint32		x = q.docs[i] - ws;
			uint16		m = mark[x];

			cand[n] = x;
			in_a[n] = m - 1;
			in_b[n] = q.at + i;
			n += m != 0;
		}
	}
	for (int p = 0; p < a->npieces; p++)
	{
		const Piece q = a->pieces[p];

		for (int i = 0; i < q.n; i++)
			mark[q.docs[i] - ws] = 0;
	}
	s->ncand = n;
}

#define WINDOW_WORDS (INNER / 64 + 1)

/* The maps of a word's blocks, as one map of `nwords` 64-number words from number `from * 64` on. */
static inline void
window_bits(const Word *w, uint32 from, int nwords, uint64 *restrict bits)
{
	memset(bits, 0, sizeof(uint64) * nwords);
	for (int b = w->b0; b < w->b1; b++)
	{
		const Map  *restrict map = (const Map *) (w->data + w->heads[b].docs);
		int			first = (int) (((block_base(w, b) + 1) >> 6) - from),
					i = Max(0, -first),
					upto = Min((int) ((w->heads[b].last >> 6) - from) + 1, nwords) - first;

		for (; i < upto; i++)
			bits[first + i] |= map[i];
	}
}

/* The set bits between ws and we, as candidates. */
static inline void
take_bits(Search *s, uint64 *bits, uint32 from, int nwords, uint32 ws, uint32 we)
{
	int			n = 0;

	bits[0] &= ~(uint64) 0 << (ws & 63);
	bits[nwords - 1] &= ~(uint64) 0 >> (63 - ((we - 1) & 63));
	for (int i = 0; i < nwords; i++)
		for (uint64 left = bits[i]; left; left &= left - 1)
			s->cand[n++] = (from + i) * 64 + __builtin_ctzll(left) - ws;
	s->ncand = n;
}

/*
 * The chunks of the window that could reach the k-th score, when some of its words stand as maps. A chunk that holds
 * no other word that has to be listed needs enough of the mapped ones: their greatest bounds, with those of the other
 * words that are only looked up, must reach the score.
 */
#define LEVELS 8
HOT static void
list_maps(Search *s, Word **live, int nlive, int easy, uint32 ws, uint32 we)
{
	uint64		held[LEVELS][WINDOW_WORDS],
				one[WINDOW_WORDS];
	uint32		from = ws >> 6;
	int			nwords = (int) (((we - 1) >> 6) - from) + 1,
				least = 0;
	float		reach = 0;

	for (int i = 0; i < easy; i++)
		if (!live[i]->mapped)
			reach += live[i]->most;
	/* The words come by rising bound. */
	for (int i = nlive - 1; i >= 0; i--)
		if (live[i]->mapped && (least == 0 || reach * (1 + 1e-6f) < s->theta))
		{
			reach += live[i]->most;
			least++;
		}
	memset(held, 0, sizeof(held[0]) * Min(least, LEVELS));
	if (least > 0 && reach * (1 + 1e-6f) >= s->theta)
	{
		int			levels = Min(least, LEVELS);

		for (int i = 0; i < nlive; i++)
			if (live[i]->mapped)
			{
				window_bits(live[i], from, nwords, one);
				for (int l = levels - 1; l > 0; l--)
					for (int j = 0; j < nwords; j++)
						held[l][j] |= held[l - 1][j] & one[j];
				for (int j = 0; j < nwords; j++)
					held[0][j] |= one[j];
			}
		memcpy(one, held[levels - 1], sizeof(uint64) * nwords);
	}
	else
		memset(one, 0, sizeof(uint64) * nwords);
	for (int i = easy; i < nlive; i++)
		if (!live[i]->mapped)
		{
			cut_pieces(live[i], ws, we);
			for (int p = 0; p < live[i]->npieces; p++)
			{
				const Piece q = live[i]->pieces[p];

				for (int j = 0; j < q.n; j++)
					one[(q.docs[j] >> 6) - from] |= (uint64) 1 << (q.docs[j] & 63);
			}
		}
	take_bits(s, one, from, nwords, ws, we);
	memset(s->cand_sum, 0, sizeof(float) * s->ncand);
}

/* The chunks of the window that hold every one of some words that all stand as maps. */
HOT static void
meet_maps(Search *s, Word **met, int nmet, uint32 ws, uint32 we)
{
	uint64		all[WINDOW_WORDS],
				one[WINDOW_WORDS];
	uint32		from = ws >> 6;
	int			nwords = (int) (((we - 1) >> 6) - from) + 1;

	window_bits(met[0], from, nwords, all);
	for (int j = 1; j < nmet; j++)
	{
		window_bits(met[j], from, nwords, one);
		for (int i = 0; i < nwords; i++)
			all[i] &= one[i];
	}
	take_bits(s, all, from, nwords, ws, we);
	memset(s->cand_sum, 0, sizeof(float) * s->ncand);
}

/* The candidates that hold one more word too. */
static void
meet_more(Search *s, Word **met, int nmet, Word *w, uint32 ws, uint32 we)
{
	uint16	   *restrict mark = s->mark;
	uint32	   *cand = s->cand;
	int			n = 0;

	cut_pieces(w, ws, we);
	for (int c = 0; c < s->ncand; c++)
		mark[cand[c]] = c + 1;
	/* Both lists rise, so a place is read before it is written over. */
	for (int p = 0; p < w->npieces; p++)
	{
		const Piece q = w->pieces[p];

		for (int i = 0; i < q.n; i++)
		{
			uint32		x = q.docs[i] - ws;
			uint16		m = mark[x];

			if (m)
			{
				cand[n] = x;
				for (int j = 0; j < nmet; j++)
					met[j]->found[n] = met[j]->found[m - 1];
				w->found[n++] = q.at + i;
			}
		}
	}
	memset(mark, 0, sizeof(uint16) * INNER);
	s->ncand = n;
}

/* The scores of the words that were met, and the candidates that `rest` more could bring to the k-th score. */
static void
score_met(Search *s, Word **met, int nmet, float rest)
{
	const float need = s->theta - rest,
				k0 = s->k0,
				k1 = s->k1;
	float	   *restrict sum = s->cand_sum;
	float	   *restrict norm = s->norm;
	int32	   *restrict numbers = s->numbers;
	int			ncand = s->ncand,
				n = 0;

	memset(sum, 0, sizeof(float) * ncand);
	for (int j = 0; j < nmet; j++)
	{
		const Word *w = met[j];
		const uint16 *restrict found = w->found;
		const float scale = w->scale;

		if (w->gathered)
		{
			for (int c = 0; c < ncand; c++)
				sum[c] += w->scores[found[c]];
			continue;
		}
		for (int c = 0; c < ncand; c++)
		{
			uint32		tf,
						dl;

			posting(w, w->b0 + found[c] / BLOCK, found[c] % BLOCK, &tf, &dl);
			numbers[c] = tf;
			norm[c] = k0 + k1 * (float) (int32) dl;
		}
		for (int c = 0; c < ncand; c++)
		{
			float		t = (float) numbers[c];

			sum[c] += scale * t / (t + norm[c]);
		}
	}
	for (int c = 0; c < ncand; c++)
	{
		s->cand[n] = s->cand[c];
		sum[n] = sum[c];
		n += sum[n] >= need;
	}
	s->ncand = n;
}

static int64
exact_sum(Search *s, uint32 doc)
{
	int64		total = 0;

	for (int i = 0; i < s->nwords; i++)
	{
		Word	   *w = &s->words[i];

		if (w->most == 0)
			continue;
		if (w->gathered)
		{
			int			at = w->at + not_below(w->docs + w->at, w->upto - w->at, doc);

			if (at < w->upto && w->docs[at] == doc)
				total += exact(w->idf, w->held[at] >> 16, w->held[at] & 0xffff, s->avg);
		}
		else
		{
			int			b = w->b0;

			while (b < w->b1 && w->heads[b].last < doc)
				b++;
			if (b < w->b1 && block_base(w, b) < doc)
			{
				int			at = place_of(w, b, doc);

				if (at >= 0)
				{
					uint32		tf,
								dl;

					posting(w, b, at, &tf, &dl);
					total += exact(w->idf, tf, dl, s->avg);
				}
			}
		}
	}
	return total;
}

/* Every chunk of the window that some of these words hold and that `rest` more could bring to the k-th score. */
static void
list_any(Search *s, Word **words, int n, uint32 ws, uint32 we, float rest)
{
	float		need = s->theta - rest;
	int			out = 0;

	for (int i = 0; i < n; i++)
		add_word(s, words[i], ws, we);
	for (int m = 0; m < INNER / 64; m++)
	{
		uint64		bits = s->marks[m];

		s->marks[m] = 0;
		while (bits)
		{
			uint32		x = m * 64 + __builtin_ctzll(bits);

			bits &= bits - 1;
			s->cand[out] = x;
			s->cand_sum[out] = s->sums[x];
			out += s->sums[x] >= need;
			s->sums[x] = 0;
		}
	}
	s->ncand = out;
}

/*
 * One window. A word without which the bounds of the others cannot reach the k-th score is needed: only chunks that hold
 * every needed word are looked at. Without a needed word, the words of the greatest bounds are listed, as many as it
 * takes for the others not to reach that score alone.
 */
static void
work_window(Search *s, uint32 ws, uint32 we, Word **live, int nlive)
{
	bool		filter = !s->compact && (!s->everything || s->ndead);
	float		sum = 0,
				rest;
	int			needed = 0;

	/* The words by rising bound: the needed ones are the last. */
	for (int i = 1; i < nlive; i++)
	{
		Word	   *w = live[i];
		int			j = i;

		for (; j > 0 && live[j - 1]->most > w->most; j--)
			live[j] = live[j - 1];
		live[j] = w;
	}
	for (int i = 0; i < nlive; i++)
		sum += live[i]->most;
	while (needed < nlive && (sum - live[nlive - 1 - needed]->most) * (1 + 1e-6f) < s->theta)
		needed++;
	counters.windows_worked++;
	if (needed > 0)
	{
		Word	  **must = live + nlive - needed;
		int			met = 0;

		/* The needed words by rising count, and the others left before them by rising bound. */
		for (int i = 1; i < needed; i++)
		{
			Word	   *w = must[i];
			int			j = i;

			for (; j > 0 && must[j - 1]->count > w->count; j--)
				must[j] = must[j - 1];
			must[j] = w;
		}
		if (needed == 1 || must[0]->count * RATHER_LOOK_UP < must[1]->count)
		{
			rest = 0;
			for (int i = 0; i < nlive; i++)
				if (live[i] != must[0])
					rest += live[i]->most;
			list_word(s, must[0], ws, we, s->theta - rest * (1 + 1e-6f));
			met = 1;
			if (filter && s->ncand)
				leave_out(s, ws);
		}
		else
		{
			int			maps = 0;

			/* Maps are met by whole words of bits, others number by number. */
			for (int i = 0; i < needed; i++)
				if (must[i]->mapped)
				{
					Word	   *w = must[i];

					must[i] = must[maps];
					must[maps++] = w;
				}
			if (maps >= 2)
			{
				meet_maps(s, must, maps, ws, we);
				met = 0;
				rest = sum;
			}
			else
			{
				meet_two(s, must[0], must[1], ws, we);
				for (met = 2; met < needed && s->ncand * RATHER_LOOK_UP >= must[met]->count; met++)
					meet_more(s, must, met, must[met], ws, we);
				rest = 0;
				for (int i = 0; i < nlive - needed; i++)
					rest += live[i]->most;
				for (int i = met; i < needed; i++)
					rest += must[i]->most;
				score_met(s, must, met, rest * (1 + 1e-6f));
			}
			if (filter && s->ncand)
				leave_out(s, ws);
		}
		counters.candidates += s->ncand;
		for (; met < needed && s->ncand > 0; met++)
		{
			rest -= must[met]->most;
			look_up(s, must[met], ws, Max(rest, 0) * (1 + 1e-6f));
		}
		nlive -= needed;
	}
	else
	{
		int			easy = 0;
		bool		maps = false;

		rest = 0;
		while (easy < nlive - 1 && (rest + live[easy]->most) * (1 + 1e-6f) < s->theta)
			rest += live[easy++]->most;
		for (int i = easy; i < nlive; i++)
			maps |= live[i]->mapped;
		if (maps && s->theta > 0)
		{
			list_maps(s, live, nlive, easy, ws, we);
			easy = nlive;
			rest = sum;
		}
		else
			list_any(s, live + easy, nlive - easy, ws, we, rest * (1 + 1e-6f));
		counters.candidates += s->ncand;
		if (filter && s->ncand)
			leave_out(s, ws);
		nlive = easy;
	}
	while (nlive > 0 && s->ncand > 0)
	{
		rest -= live[--nlive]->most;
		look_up(s, live[nlive], ws, Max(rest, 0) * (1 + 1e-6f));
	}
	for (int c = 0; c < s->ncand; c++)
		if (s->cand_sum[c] >= s->theta)
		{
			uint32		doc = ws + s->cand[c];

			counters.scored++;
			offer(s, exact_sum(s, doc), doc);
		}
}

static void
rank_outer(Search *s, uint32 outer, uint32 end, Word **live)
{
	uint32		ws = outer << OUTER_BITS,
				oe = Min(end, ws + (1 << OUTER_BITS));

	for (int i = 0; i < s->nwords; i++)
	{
		Word	   *w = &s->words[i];

		if (w->df == 0)
			continue;
		if (w->gathered)
			w->upto = not_below(w->docs, w->n, ws);
		else
		{
			int			low = 0,
						high = w->nrows;

			while (low < high)
			{
				int			mid = (low + high) / 2;

				if (w->rows[mid].last < ws)
					low = mid + 1;
				else
					high = mid;
			}
			w->row = low;
		}
	}
	if (!s->compact)
	{
		int			low = 0,
					high = s->niv;

		while (low < high)
		{
			int			mid = (low + high) / 2;

			if (s->iv[mid].t < ws)
				low = mid + 1;
			else
				high = mid;
		}
		s->ip = low;
		s->dp = not_below(s->dead, s->ndead, ws);
	}
	while (ws < oe)
	{
		uint32		we;
		float		sum = 0;
		int			nlive = 0;

		CHECK_FOR_INTERRUPTS();
		counters.windows++;
		if (!s->compact)
		{
			while (s->ip < s->niv && s->iv[s->ip].t < ws)
				s->ip++;
			if (s->ip == s->niv || s->iv[s->ip].f >= oe)
				break;
			ws = Max(ws, s->iv[s->ip].f);
			while (s->dp < s->ndead && s->dead[s->dp] < ws)
				s->dp++;
		}
		we = Min(oe, (ws & ~(uint32) (INNER - 1)) + INNER);
		for (int i = 0; i < s->nwords; i++)
		{
			Word	   *w = &s->words[i];

			if (w->gathered || w->df == 0)
				continue;
			while (w->row < w->nrows && w->rows[w->row].last < ws)
				w->row++;
			if (w->row < w->nrows && w->rows[w->row].first < we)
				we = Min(we, w->rows[w->row].last + 1);
		}
		for (int i = 0; i < s->nwords; i++)
		{
			Word	   *w = &s->words[i];

			w->most = 0;
			if (w->df == 0)
				continue;
			if (w->gathered)
			{
				float		most = 0;
				int			j;

				w->at = w->upto;
				while (w->at < w->n && w->docs[w->at] < ws)
					w->at++;
				for (j = w->at; j < w->n && w->docs[j] < we; j++)
				{
					float		x = near_score(s, w, w->held[j] >> 16, w->held[j] & 0xffff);

					w->scores[j - w->at] = x;
					most = Max(most, x);
				}
				w->upto = j;
				w->count = j - w->at;
				w->mapped = false;
				w->most = most * 1.000001f;
			}
			else if (w->row < w->nrows && w->rows[w->row].first < we)
				w->most = w->rows[w->row].top * w->bound_scale;
			if (w->most > 0)
			{
				sum += w->most;
				live[nlive++] = w;
			}
		}
		if (nlive > 0 && sum >= s->theta)
		{
			int			kept = 0;

			sum = 0;
			for (int i = 0; i < nlive; i++)
			{
				if (!live[i]->gathered)
					meet_blocks(s, live[i], ws, we);
				sum += live[i]->most;
				if (live[i]->most > 0)
					live[kept++] = live[i];
			}
			if (kept > 0 && sum >= s->theta)
				work_window(s, ws, we, live, kept);
		}
		ws = we;
	}
}

typedef struct Outer
{
	float		bound;
	uint32		no;
} Outer;

static int
by_bound(const void *a, const void *b)
{
	const Outer *x = a,
			   *y = b;

	if (x->bound != y->bound)
		return x->bound > y->bound ? -1 : 1;
	return x->no < y->no ? -1 : x->no > y->no;
}

static int
by_number(const void *a, const void *b)
{
	uint32		x = ((const Outer *) a)->no,
				y = ((const Outer *) b)->no;

	return x < y ? -1 : x > y;
}

static void
rank(Search *s, uint32 end)
{
	int			n = (int) ((end + (1 << OUTER_BITS) - 1) >> OUTER_BITS);
	Outer	   *outers = palloc0(sizeof(Outer) * (Size) (n + 1));
	float	   *most = palloc(sizeof(float) * (Size) (n + 1));
	Word	  **live = palloc(sizeof(Word *) * s->nwords);
	int			o;

	for (o = 0; o < n; o++)
		outers[o].no = o;
	for (int i = 0; i < s->nwords; i++)
	{
		Word	   *w = &s->words[i];

		if (w->df == 0)
			continue;
		memset(most, 0, sizeof(float) * n);
		if (w->gathered)
			for (int j = 0; j < w->n; j++)
			{
				float		x = near_score(s, w, w->held[j] >> 16, w->held[j] & 0xffff);
				uint32		o = w->docs[j] >> OUTER_BITS;

				most[o] = Max(most[o], x);
			}
		else
			for (int r = 0; r < w->nrows; r++)
				for (uint32 o = w->rows[r].first >> OUTER_BITS; o <= w->rows[r].last >> OUTER_BITS && o < (uint32) n; o++)
					most[o] = Max(most[o], w->rows[r].top * w->bound_scale);
		for (o = 0; o < n; o++)
			outers[o].bound += most[o] * 1.000001f;
	}
	qsort(outers, n, sizeof(Outer), by_bound);
	s->place = palloc0(sizeof(uint16) * (INNER + 1));
	s->mark = palloc0(sizeof(uint16) * INNER);
	s->sums = palloc0(sizeof(float) * INNER);
	s->cand = palloc(sizeof(uint32) * (INNER + SLOTS * BLOCK));
	s->norm = palloc(sizeof(float) * (INNER + 1));
	s->numbers = palloc(sizeof(int32) * (INNER + 1));
	s->cand_sum = palloc(sizeof(float) * (INNER + SLOTS * BLOCK));
	/* A few of the best first, to raise the k-th score. The others follow in the order the rows lie in, so that a row is read once. */
	for (o = 0; o < n && (o < FIRST || s->nheap < s->k); o++)
		if (outers[o].bound > 0 && outers[o].bound >= s->theta)
			rank_outer(s, outers[o].no, end, live);
	qsort(outers + o, n - o, sizeof(Outer), by_number);
	for (; o < n; o++)
		if (outers[o].bound > 0 && outers[o].bound >= s->theta)
			rank_outer(s, outers[o].no, end, live);
}

/* A place among the chunks in reach, back to a chunk number. */
static uint32
number_at(const Search *s, uint32 place)
{
	int			low = 0,
				high = s->niv;

	while (low + 1 < high)
	{
		int			mid = (low + high) / 2;

		if (s->iv[mid].before <= place)
			low = mid;
		else
			high = mid;
	}
	return s->iv[low].f + (place - s->iv[low].before);
}

PG_FUNCTION_INFO_V1(vw_search);
/* vw_search(terms text[], k int, lo text[], hi text[], everything bool, corpus bool) returns setof (chunk int, score bigint) */
Datum
vw_search(PG_FUNCTION_ARGS)
{
	ReturnSetInfo *rsinfo = (ReturnSetInfo *) fcinfo->resultinfo;
	Search	   *s;
	MemoryContext work,
				old;
	Datum	   *terms;
	bool	   *term_null;
	bool		everything = !PG_ARGISNULL(4) && PG_GETARG_BOOL(4),
				corpus = !PG_ARGISNULL(5) && PG_GETARG_BOOL(5);
	int			nterms;
	int64		upper = 0;

	if (PG_ARGISNULL(0) || PG_ARGISNULL(1) || PG_GETARG_INT32(1) < 1 || (!everything && (PG_ARGISNULL(2) || PG_ARGISNULL(3))))
		ereport(ERROR, (errcode(ERRCODE_INVALID_PARAMETER_VALUE), errmsg("a word search needs words, a count of one or more, and the path ranges the caller reads")));
	InitMaterializedSRF(fcinfo, 0);
	/* Everything lives in one context, and goes with it when the search ends or is stopped. */
	work = AllocSetContextCreate(CurrentMemoryContext, "vfs word search", ALLOCSET_DEFAULT_SIZES);
	old = MemoryContextSwitchTo(work);
	memset(&counters, 0, sizeof(counters));
	s = palloc0(sizeof(Search));
	s->snapshot = GetActiveSnapshot();
	s->everything = everything;
	s->k = PG_GETARG_INT32(1);
	s->vm = InvalidBuffer;
	deconstruct_array(PG_GETARG_ARRAYTYPE_P(0), TEXTOID, -1, false, TYPALIGN_INT, &terms, &term_null, &nterms);
	s->words = palloc0(sizeof(Word) * (Size) (nterms + 1));
	for (int i = 0; i < nterms; i++)
		if (!term_null[i])
			s->words[s->nwords++].term = terms[i];

	/* 1. Reach. */
	if (everything)
	{
		s->iv = palloc(sizeof(Run));
		s->iv[0] = (Run) {1, PG_INT32_MAX, 0};
		s->niv = 1;
	}
	else
		find_reach(s, PG_GETARG_ARRAYTYPE_P(2), PG_GETARG_ARRAYTYPE_P(3));
	if (s->niv > 0 && s->nwords > 0)
	{
		IndexScanDesc scan;
		double		total;
		uint32		end = 0;
		int64		left = GATHER_MOST;
		bool		fits;

		read_dead(s);

		/* 2. Words. */
		s->posts = open_rel("vw_posts");
		scan = begin_scan(&s->posts, s->snapshot, 2);
		scan->xs_want_itup = true;
		for (int i = 0; i < s->nwords; i++)
		{
			Word	   *w = &s->words[i];
			double		held = 0,
						span = 0;

			list_rows(s, scan, w);
			for (int r = 0; r < w->nrows; r++)
			{
				held += w->rows[r].df;
				span += (double) w->rows[r].last - w->rows[r].first + 1;
				end = Max(end, w->rows[r].last + 1);
			}
			w->df = (int64) held;	/* for now: the most it can be */
			upper += (int64) (everything ? held : Min(held, held * (s->reach_chunks / Max(span, 1)) * 1.1 + 1024));
		}
		index_endscan(scan);
		fits = !everything && upper < GATHER_MOST;
		if (fits)
		{
			s->compact = true;
			for (int i = 0; fits && i < s->nwords; i++)
				fits = gather(s, &s->words[i], &left);
			if (fits)
				end = (uint32) s->reach_chunks;
			else
			{
				/* The guess was too low: start again, with only the rare words gathered. */
				s->compact = false;
				left = GATHER_MOST;
				for (int i = 0; i < s->nwords; i++)
				{
					Word	   *w = &s->words[i];

					if (w->docs)
					{
						pfree(w->docs);
						pfree(w->held);
						w->docs = w->held = NULL;
					}
					w->cap = w->n = 0;
					w->gathered = false;
				}
			}
		}
		if (!s->compact)
			for (int i = 0; i < s->nwords; i++)
				if (s->words[i].df <= Min(GATHER_WHOLE, left))
					gather(s, &s->words[i], &left);

		/* 3. Statistics. */
		if (everything || corpus)
		{
			read_corpus_statistics(s->snapshot, &s->n, &total);
			read_corpus_words(s);
		}
		else
		{
			s->n = s->reach_chunks - s->ndead;
			total = (double) s->reach_words;
			for (int i = 0; i < s->ndead; i++)
				total -= s->dead_dl[i];
			for (int i = 0; i < s->nwords; i++)
				s->words[i].df = s->words[i].gathered ? s->words[i].n : count_rows(s, &s->words[i]);
		}
		s->avg = s->n > 0 ? total / (double) s->n : 0;
		s->slack = 2e-6 + 4e-7 * s->nwords;
		s->k0 = (float) (1.2 * 0.25);
		s->k1 = (float) (1.2 * 0.75 / Max(s->avg, 1e-9));
		for (int i = 0; i < s->nwords; i++)
		{
			Word	   *w = &s->words[i];

			if (w->nrows == 0 || (w->gathered && w->n == 0))
				w->df = 0;
			if (w->df <= 0)
				continue;
			w->idf = Max(1.0, floor(log(1 + ((double) s->n - w->df + 0.5) / (w->df + 0.5)) * 1048576.0 + 0.5)) / 1048576.0;
			w->scale = (float) (w->idf * 2.2);
			w->bound_scale = (float) (w->idf * 2.2 * Max(1.0, s->avg / REF_LENGTH) * (1 + s->slack));
			if (w->gathered)
				w->scores = palloc(sizeof(float) * INNER);
			w->pieces = palloc(sizeof(Piece) * SLOTS);
			w->found = palloc(sizeof(uint16) * (INNER + 1));
		}

		/* 4. Ranking. */
		if (s->n > 0 && end > 0)
		{
			s->heap_cap = Min(s->k, 1024);
			s->heap = palloc(sizeof(Hit) * s->heap_cap);
			rank(s, end);
			for (int i = 0; s->compact && i < s->nheap; i++)
				s->heap[i].doc = number_at(s, s->heap[i].doc);
			qsort(s->heap, s->nheap, sizeof(Hit), best_first);
			for (int i = 0; i < s->nheap; i++)
			{
				Datum		values[2] = {Int32GetDatum((int32) s->heap[i].doc), Int64GetDatum(s->heap[i].score)};
				bool		nulls[2] = {false, false};

				tuplestore_putvalues(rsinfo->setResult, rsinfo->setDesc, values, nulls);
			}
		}
		if (BufferIsValid(s->vm))
			ReleaseBuffer(s->vm);
		for (int i = 0; i < s->nwords; i++)
			if (s->words[i].slot)
				ExecDropSingleTupleTableSlot(s->words[i].slot);
		close_rel(&s->posts);
	}
	MemoryContextSwitchTo(old);
	MemoryContextDelete(work);
	PG_RETURN_NULL();
}

PG_FUNCTION_INFO_V1(vw_counters);
/* What the last search of this session did. It depends on hidden files, so it is for measuring alone. */
Datum
vw_counters(PG_FUNCTION_ARGS)
{
	PG_RETURN_TEXT_P(cstring_to_text(psprintf(
		"{\"seeks\":%lld,\"path_rows\":%lld,\"intervals\":%lld,\"rows_listed\":%lld,\"rows_loaded\":%lld,\"blocks_unpacked\":%lld,\"blocks_scored\":%lld,"
		"\"gathered\":%lld,\"windows\":%lld,\"windows_worked\":%lld,\"candidates\":%lld,\"scored\":%lld}",
		(long long) counters.seeks, (long long) counters.path_rows, (long long) counters.intervals, (long long) counters.rows_listed, (long long) counters.rows_loaded,
		(long long) counters.blocks_unpacked, (long long) counters.blocks_scored, (long long) counters.gathered, (long long) counters.windows,
		(long long) counters.windows_worked, (long long) counters.candidates, (long long) counters.scored)));
}
