/*
 * build.c
 *		Writes one segment of the index: the base after a rebuild, or what one partial pass added.
 *
 * In vfs the Rust builder would write these rows with COPY. Here they are made from the contest's own tables, a segment
 * at a time, in bounded memory: one row being filled, and the chunk lengths of 128 ranges.
 */
#include "vfs_words.h"

#include <math.h>

#include "access/htup_details.h"
#include "catalog/pg_type.h"
#include "executor/spi.h"
#include "fmgr.h"
#include "miscadmin.h"
#include "nodes/bitmapset.h"
#include "utils/array.h"
#include "utils/builtins.h"
#include "utils/memutils.h"

#define RANGE 16000
#define CACHED 128
#define BATCH 200

/* The layouts pgvector stores: they are read here only to turn the contest's tables into rows of our own. */
typedef struct Sparse
{
	int32		vl_len_;
	int32		dim;
	int32		nnz;
	int32		unused;
	int32		indices[FLEXIBLE_ARRAY_MEMBER];
} Sparse;

typedef struct Half
{
	int32		vl_len_;
	int16		dim;
	int16		unused;
	uint16		x[FLEXIBLE_ARRAY_MEMBER];
} Half;

static inline uint32
half_to_int(uint16 h)
{
	int			e = (h >> 10) & 31;
	uint32		m = (h & 1023) | 1024;

	if (e == 0)
		return 0;
	return e >= 25 ? m << (e - 25) : m >> (25 - e);
}

typedef struct Writer
{
	SPIPlanPtr	insert;
	char	   *term;			/* the word of the row being filled, or NULL */
	int			term_len;
	uint32		docs[BLOCK];
	uint32		tfs[BLOCK];
	uint32		dls[BLOCK];
	int			n;				/* postings waiting for their block */
	uint32		first;			/* the first number of the row */
	uint32		last;			/* the last number written into the row */
	int64		df;
	int			top;
	int			blocks;
	int			doc_words;		/* four-byte words of chunk numbers, and of counts and lengths */
	int			words;
	BlockHead	heads[1024];
	uint32		docs_body[BLCKSZ / 4 + 1024];
	uint32		body[BLCKSZ / 4 + 1024];
	int64		rows;
} Writer;

static void
end_row(Writer *w)
{
	int			head = 4 + w->blocks * sizeof(BlockHead);
	int			size = head + (w->doc_words + w->words + PADDING) * 4;
	bytea	   *data;
	Datum		values[6];

	if (w->blocks == 0)
		return;
	if (size - PADDING * 4 <= SHORT_ROW)
		size -= PADDING * 4;
	data = palloc0(VARHDRSZ + size);
	SET_VARSIZE(data, VARHDRSZ + size);
	*(uint16 *) VARDATA(data) = w->blocks;
	for (int b = 0; b < w->blocks; b++)
	{
		w->heads[b].docs += head / 4;
		w->heads[b].numbers += head / 4 + w->doc_words;
	}
	memcpy(VARDATA(data) + 4, w->heads, w->blocks * sizeof(BlockHead));
	memcpy(VARDATA(data) + head, w->docs_body, w->doc_words * 4);
	memcpy(VARDATA(data) + head + w->doc_words * 4, w->body, w->words * 4);
	values[0] = PointerGetDatum(cstring_to_text_with_len(w->term, w->term_len));
	values[1] = Int32GetDatum((int32) w->first);
	values[2] = Int32GetDatum((int32) w->last);
	values[3] = Int32GetDatum((int32) w->df);
	values[4] = Float4GetDatum((float4) (w->top / 65535.0));
	values[5] = PointerGetDatum(data);
	SPI_execute_plan(w->insert, values, NULL, false, 0);
	pfree(DatumGetPointer(values[0]));
	pfree(data);
	w->blocks = w->doc_words = w->words = w->top = 0;
	w->df = 0;
	w->rows++;
}

static void
end_block(Writer *w)
{
	uint32		steps[BLOCK],
				least = PG_UINT32_MAX,
				most[3] = {0, 0, 0};
	int			widths[3],
				map,
				doc_words,
				words,
				limit = MaxHeapTupleSize - 24 - 8 - w->term_len - 16 - 8 - 8 - 4;
	double		top = 0;
	uint32		before;
	BlockHead  *h;

	if (w->n == 0)
		return;
again:
	before = w->blocks ? w->last : w->docs[0] - 1;
	for (int i = 0; i < w->n; i++)
		least = Min(least, w->dls[i]);
	most[0] = most[1] = most[2] = 0;
	for (int i = 0; i < w->n; i++)
	{
		double		tf = w->tfs[i];

		steps[i] = w->docs[i] - (i ? w->docs[i - 1] : before) - 1;
		most[0] |= steps[i];
		most[1] |= w->tfs[i] - 1;
		most[2] |= w->dls[i] - least;
		top = Max(top, tf / (tf + 1.2 * (0.25 + 0.75 * w->dls[i] / REF_LENGTH)));
	}
	for (int s = 0; s < 3; s++)
		widths[s] = width_of(most[s]);
	map = map_words(before, w->docs[w->n - 1]);
	if (map * 64 <= w->n * 16)
		widths[0] = MAPPED;
	doc_words = widths[0] == MAPPED ? map * 2 : packed_words(w->n, widths[0]);
	words = packed_words(w->n, widths[1] + widths[2]);
	if (w->blocks && 4 + (w->blocks + 1) * (int) sizeof(BlockHead) + (w->doc_words + doc_words + w->words + words + PADDING) * 4 > limit)
	{
		end_row(w);
		goto again;
	}
	if (w->blocks == 0)
		w->first = w->docs[0];
	h = &w->heads[w->blocks++];
	memset(h, 0, sizeof(BlockHead));
	h->last = w->last = w->docs[w->n - 1];
	h->top = (uint16) Min(65535, (int) ceil(top * 65535 + 1e-6));
	h->dl_min = least;
	h->docs = w->doc_words;
	h->numbers = w->words;
	h->less_one = w->n - 1;
	h->w_doc = widths[0];
	h->w_tf = widths[1];
	h->w_dl = widths[2];
	memset(w->docs_body + w->doc_words, 0, doc_words * 4);
	memset(w->body + w->words, 0, words * 4);
	if (widths[0] == MAPPED)
	{
		Map		   *bits = (Map *) (w->docs_body + w->doc_words);

		for (int i = 0; i < w->n; i++)
			bits[(w->docs[i] >> 6) - ((before + 1) >> 6)] |= (uint64) 1 << (w->docs[i] & 63);
	}
	else
		pack_numbers(steps, w->docs_body + w->doc_words, w->n, widths[0]);
	w->doc_words += doc_words;
	for (int i = 0; i < w->n; i++)
		steps[i] = (w->dls[i] - least) << widths[1] | (w->tfs[i] - 1);
	pack_numbers(steps, w->body + w->words, w->n, widths[1] + widths[2]);
	w->words += words;
	w->df += w->n;
	w->top = Max(w->top, h->top);
	w->n = 0;
}

static inline void
add_posting(Writer *w, uint32 doc, uint32 tf, uint32 dl)
{
	if (tf == 0 || dl > 65535 || tf > 65535)
		ereport(ERROR, (errcode(ERRCODE_DATA_EXCEPTION), errmsg("posting %u has a count of %u and a length of %u", doc, tf, dl)));
	w->docs[w->n] = doc;
	w->tfs[w->n] = tf;
	w->dls[w->n] = dl;
	if (++w->n == BLOCK)
		end_block(w);
}

/* The lengths of one range, from a small cache. */
static const uint16 *
lengths(SPIPlanPtr plan, uint16 *cache, int *held, int range)
{
	int			at = range % CACHED;
	uint16	   *into = cache + (Size) at * RANGE;

	if (held[at] != range)
	{
		Datum		arg = Int32GetDatum(range);
		bool		isnull;
		Datum		d;
		Half	   *h;

		if (SPI_execute_plan(plan, &arg, NULL, true, 1) != SPI_OK_SELECT || SPI_processed != 1)
			ereport(ERROR, (errcode(ERRCODE_DATA_CORRUPTED), errmsg("range %d has no lengths", range)));
		d = SPI_getbinval(SPI_tuptable->vals[0], SPI_tuptable->tupdesc, 1, &isnull);
		h = (Half *) PG_DETOAST_DATUM(d);
		for (int i = 0; i < RANGE; i++)
			into[i] = i < h->dim ? half_to_int(h->x[i]) : 0;
		if ((Pointer) h != DatumGetPointer(d))
			pfree(h);
		SPI_freetuptable(SPI_tuptable);
		held[at] = range;
	}
	return into;
}

static SPIPlanPtr
prepared(const char *sql, int nargs, Oid *types)
{
	SPIPlanPtr	p = SPI_prepare(sql, nargs, types);

	if (p == NULL)
		elog(ERROR, "could not prepare: %s", SPI_result_code_string(SPI_result));
	return p;
}

PG_FUNCTION_INFO_V1(vw_write_posts);
/* vw_write_posts(segment int) returns bigint: the rows of vw_posts for one segment. */
Datum
vw_write_posts(PG_FUNCTION_ARGS)
{
	Datum		segment = Int32GetDatum(PG_GETARG_INT32(0));
	Oid			int4s[1] = {INT4OID};
	Oid			row[6] = {TEXTOID, INT4OID, INT4OID, INT4OID, FLOAT4OID, BYTEAOID};
	SPIPlanPtr	source,
				dls;
	Portal		portal;
	Writer	   *w;
	uint16	   *cache;
	int			held[CACHED];
	MemoryContext work,
				old;

	SPI_connect();
	source = prepared("select h.term::text, h.range_no, h.held, null::int[], null::int[] from heavy h, segments s where s.segment = $1 and h.range_no between s.first_range and s.last_range "
					  "union all select term::text, 0, null, chunks, packed from light where segment = $1 order by 1, 2", 1, int4s);
	dls = prepared("select dls from ranges where range_no = $1", 1, int4s);
	w = palloc0(sizeof(Writer));
	w->insert = prepared("insert into vw_posts (term, first_chunk, last_chunk, df, top, data) values ($1, $2, $3, $4, $5, $6)", 6, row);
	cache = palloc((Size) CACHED * RANGE * sizeof(uint16));
	memset(held, -1, sizeof(held));
	work = AllocSetContextCreate(CurrentMemoryContext, "one batch of source rows", ALLOCSET_DEFAULT_SIZES);
	portal = SPI_cursor_open(NULL, source, &segment, NULL, true);
	for (;;)
	{
		SPITupleTable *got;
		uint64		rows;

		SPI_cursor_fetch(portal, true, BATCH);
		got = SPI_tuptable;
		rows = SPI_processed;
		if (rows == 0)
			break;
		for (uint64 r = 0; r < rows; r++)
		{
			bool		isnull;
			text	   *term;
			Datum		held_d;

			CHECK_FOR_INTERRUPTS();
			old = MemoryContextSwitchTo(work);
			term = DatumGetTextPP(SPI_getbinval(got->vals[r], got->tupdesc, 1, &isnull));
			MemoryContextSwitchTo(old);
			if (w->term == NULL || w->term_len != (int) VARSIZE_ANY_EXHDR(term) || memcmp(w->term, VARDATA_ANY(term), w->term_len) != 0)
			{
				end_block(w);
				end_row(w);
				if (w->term)
					pfree(w->term);
				w->term_len = VARSIZE_ANY_EXHDR(term);
				w->term = pnstrdup(VARDATA_ANY(term), w->term_len);
			}
			held_d = SPI_getbinval(got->vals[r], got->tupdesc, 3, &isnull);
			if (!isnull)
			{
				int			range = DatumGetInt32(SPI_getbinval(got->vals[r], got->tupdesc, 2, &isnull));
				const uint16 *dl = lengths(dls, cache, held, range);
				Sparse	   *v;
				float	   *x;

				old = MemoryContextSwitchTo(work);
				v = (Sparse *) PG_DETOAST_DATUM(held_d);
				MemoryContextSwitchTo(old);
				x = (float *) (v->indices + v->nnz);
				for (int i = 0; i < v->nnz; i++)
					add_posting(w, (uint32) range * RANGE + v->indices[i] + 1, (uint32) x[i] & 4095, dl[v->indices[i]]);
			}
			else
			{
				ArrayType  *chunks,
						   *packed;
				int			n;

				old = MemoryContextSwitchTo(work);
				chunks = DatumGetArrayTypeP(SPI_getbinval(got->vals[r], got->tupdesc, 4, &isnull));
				packed = DatumGetArrayTypeP(SPI_getbinval(got->vals[r], got->tupdesc, 5, &isnull));
				MemoryContextSwitchTo(old);
				n = ArrayGetNItems(ARR_NDIM(chunks), ARR_DIMS(chunks));
				for (int i = 0; i < n; i++)
				{
					uint32		doc = ((uint32 *) ARR_DATA_PTR(chunks))[i];

					add_posting(w, doc, ((uint32 *) ARR_DATA_PTR(packed))[i] & 4095, lengths(dls, cache, held, (doc - 1) / RANGE)[(doc - 1) % RANGE]);
				}
			}
			MemoryContextReset(work);
		}
		SPI_freetuptable(got);
	}
	end_block(w);
	end_row(w);
	SPI_cursor_close(portal);
	{
		int64		written = w->rows;

		SPI_finish();
		PG_RETURN_INT64(written);
	}
}

typedef struct PathWriter
{
	SPIPlanPtr	insert;
	Datum		segment;
	PathHead	head;
	PathGroup	groups[BLCKSZ / sizeof(PathGroup)];
	uint64		keys[BLCKSZ / sizeof(PathGroup)];
	uint8		body[BLCKSZ];
	int			size;
	char	   *path;			/* the last file's path */
	int			len;
	uint64		words_before;
} PathWriter;

static inline int
put_varint(uint8 *out, uint32 v)
{
	int			n = 0;

	while (v > 127)
	{
		out[n++] = (v & 127) | 128;
		v >>= 7;
	}
	out[n++] = v;
	return n;
}

/* The whole path a group starts with. */
static const char *
read_first(const PathWriter *w, uint32 g, int *len)
{
	const uint8 *p = w->body + w->groups[g].at;
	int			shift = 0;

	*len = 0;
	p++;						/* it shares nothing with the path before it */
	do
	{
		*len |= (*p & 127) << shift;
		shift += 7;
	} while (*p++ & 128);
	return (const char *) p;
}

static void
end_paths(PathWriter *w)
{
	int			keys = w->head.groups * sizeof(uint64),
				head = sizeof(PathHead) + keys + w->head.groups * sizeof(PathGroup);
	bytea	   *data;
	Datum		values[3];
	const char *first;
	int			first_len;

	if (w->head.files == 0)
		return;
	/* The paths are in order, so what the first and the last share, all share. */
	first = read_first(w, 0, &first_len);
	while (w->head.shared < (uint32) Min(first_len, w->len) && first[w->head.shared] == w->path[w->head.shared])
		w->head.shared++;
	for (uint32 g = 0; g < w->head.groups; g++)
	{
		int			len;
		const char *p = read_first(w, g, &len);

		w->keys[g] = path_key(p + w->head.shared, len - (int) w->head.shared);
	}
	data = palloc0(VARHDRSZ + head + w->size);
	SET_VARSIZE(data, VARHDRSZ + head + w->size);
	for (uint32 g = 0; g < w->head.groups; g++)
		w->groups[g].at += head;
	memcpy(VARDATA(data), &w->head, sizeof(PathHead));
	memcpy(VARDATA(data) + sizeof(PathHead), w->keys, keys);
	memcpy(VARDATA(data) + sizeof(PathHead) + keys, w->groups, w->head.groups * sizeof(PathGroup));
	memcpy(VARDATA(data) + head, w->body, w->size);
	values[0] = w->segment;
	values[1] = PointerGetDatum(cstring_to_text_with_len(w->path, w->len));
	values[2] = PointerGetDatum(data);
	SPI_execute_plan(w->insert, values, NULL, false, 0);
	pfree(DatumGetPointer(values[1]));
	pfree(data);
	w->words_before += w->head.words;
	memset(&w->head, 0, sizeof(PathHead));
	w->size = 0;
}

PG_FUNCTION_INFO_V1(vw_write_paths);
/* vw_write_paths(segment int) returns bigint: the rows of vw_paths for one segment, and the files in them. */
Datum
vw_write_paths(PG_FUNCTION_ARGS)
{
	Datum		segment = Int32GetDatum(PG_GETARG_INT32(0));
	Oid			int4s[1] = {INT4OID};
	Oid			row[3] = {INT4OID, TEXTOID, BYTEAOID};
	SPIPlanPtr	source;
	Portal		portal;
	PathWriter *w;
	int64		files = 0;
	uint32		next = 0;

	SPI_connect();
	source = prepared("select f.path, f.first_chunk, f.last_chunk, f.words from files f, segments s where s.segment = $1 and f.base = (s.segment = 0) "
					  "and f.first_chunk between s.first_range * 16000 + 1 and (s.last_range + 1) * 16000 order by f.path, f.first_chunk", 1, int4s);
	w = palloc0(sizeof(PathWriter));
	w->segment = segment;
	w->path = palloc(BLCKSZ);
	w->insert = prepared("insert into vw_paths (segment, last_path, data) values ($1, $2, $3)", 3, row);
	portal = SPI_cursor_open(NULL, source, &segment, NULL, true);
	for (;;)
	{
		SPITupleTable *got;
		uint64		rows;

		SPI_cursor_fetch(portal, true, 5000);
		got = SPI_tuptable;
		rows = SPI_processed;
		if (rows == 0)
			break;
		for (uint64 r = 0; r < rows; r++)
		{
			bool		isnull;
			text	   *path = DatumGetTextPP(SPI_getbinval(got->vals[r], got->tupdesc, 1, &isnull));
			uint32		first = DatumGetInt32(SPI_getbinval(got->vals[r], got->tupdesc, 2, &isnull));
			uint32		last = DatumGetInt32(SPI_getbinval(got->vals[r], got->tupdesc, 3, &isnull));
			uint32		words = DatumGetInt32(SPI_getbinval(got->vals[r], got->tupdesc, 4, &isnull));
			const char *p = VARDATA_ANY(path);
			int			len = VARSIZE_ANY_EXHDR(path),
						shared = 0;
			int			most = MaxHeapTupleSize - 24 - 4 - 8 - 8 - 8;

			CHECK_FOR_INTERRUPTS();
			if (files && first != next)
				ereport(ERROR, (errcode(ERRCODE_DATA_CORRUPTED), errmsg("the numbers of a segment do not follow the order of its paths at chunk %u", first)));
			next = last + 1;
			if (2 * len + 80 > most)
				ereport(ERROR, (errcode(ERRCODE_PROGRAM_LIMIT_EXCEEDED), errmsg("a path of %d bytes is too long for the index", len)));
			/* The row's key repeats its last path, so room is kept for it. */
			if ((int) (sizeof(PathHead) + (w->head.groups + 1) * (sizeof(uint64) + sizeof(PathGroup))) + w->size + len + 20 + len > most)
				end_paths(w);
			if (w->head.files == 0)
			{
				w->head.first_chunk = first;
				w->head.words_before_lo = (uint32) w->words_before;
				w->head.words_before_hi = (uint32) (w->words_before >> 32);
			}
			if (w->head.files % GROUP == 0)
			{
				PathGroup  *g = &w->groups[w->head.groups++];

				g->chunks = w->head.chunks;
				g->words = w->head.words;
				g->at = w->size;
			}
			else
				while (shared < len && shared < w->len && p[shared] == w->path[shared])
					shared++;
			w->size += put_varint(w->body + w->size, shared);
			w->size += put_varint(w->body + w->size, len - shared);
			memcpy(w->body + w->size, p + shared, len - shared);
			w->size += len - shared;
			w->size += put_varint(w->body + w->size, last - first + 1);
			w->size += put_varint(w->body + w->size, words);
			memcpy(w->path, p, len);
			w->len = len;
			w->head.files++;
			w->head.chunks += last - first + 1;
			w->head.words += words;
			files++;
		}
		SPI_freetuptable(got);
	}
	end_paths(w);
	SPI_cursor_close(portal);
	SPI_finish();
	PG_RETURN_INT64(files);
}

PG_FUNCTION_INFO_V1(vw_write_dead);
/* vw_write_dead(parts int[]) returns int: the rows of vw_dead for some parts, or for all when null. */
Datum
vw_write_dead(PG_FUNCTION_ARGS)
{
	Oid			parts_type[1] = {INT4ARRAYOID};
	Oid			row[4] = {INT4OID, INT4OID, INT8OID, BYTEAOID};
	Datum		arg = PG_ARGISNULL(0) ? (Datum) 0 : PG_GETARG_DATUM(0);
	char		nulls[1] = {PG_ARGISNULL(0) ? 'n' : ' '};
	SPIPlanPtr	source,
				insert;
	Portal		portal;
	uint32	   *docs = palloc((Size) sizeof(uint32) << PART_BITS);
	uint16	   *dls = palloc((Size) sizeof(uint16) << PART_BITS);
	Bitmapset  *asked = NULL;
	int			n = 0,
				part = -1,
				written = 0;
	int64		words = 0;

	if (!PG_ARGISNULL(0))
	{
		ArrayType  *a = PG_GETARG_ARRAYTYPE_P(0);

		for (int i = 0; i < ArrayGetNItems(ARR_NDIM(a), ARR_DIMS(a)); i++)
			asked = bms_add_member(asked, ((int32 *) ARR_DATA_PTR(a))[i]);
	}

	SPI_connect();
	source = prepared("select range_no, held from dead where $1 is null or range_no in (select r from unnest($1) p, generate_series((p << 17) / 16000 - 1, ((p + 1) << 17) / 16000) r) order by 1", 1, parts_type);
	insert = prepared("insert into vw_dead (part, n, words, data) values ($1, $2, $3, $4) on conflict (part) do update set n = excluded.n, words = excluded.words, data = excluded.data", 4, row);
	portal = SPI_cursor_open(NULL, source, &arg, nulls, true);
	for (;;)
	{
		SPITupleTable *got;
		uint64		rows;

		SPI_cursor_fetch(portal, true, BATCH);
		got = SPI_tuptable;
		rows = SPI_processed;
		for (uint64 r = 0; r <= rows; r++)
		{
			bool		isnull;
			int			range = 0;
			Sparse	   *v = NULL;
			float	   *x = NULL;

			if (r == rows && rows > 0)
				break;
			if (rows > 0)
			{
				range = DatumGetInt32(SPI_getbinval(got->vals[r], got->tupdesc, 1, &isnull));
				v = (Sparse *) PG_DETOAST_DATUM(SPI_getbinval(got->vals[r], got->tupdesc, 2, &isnull));
				x = (float *) (v->indices + v->nnz);
			}
			for (int i = 0; i < (v ? v->nnz : 1); i++)
			{
				uint32		doc = v ? (uint32) range * RANGE + v->indices[i] + 1 : 0;
				int			p = v ? (int) (doc >> PART_BITS) : -2;

				if (p != part)
				{
					if (n > 0)
					{
						bytea	   *data = palloc(VARHDRSZ + n * 6);
						Datum		values[4];

						SET_VARSIZE(data, VARHDRSZ + n * 6);
						memcpy(VARDATA(data), docs, n * 4);
						memcpy(VARDATA(data) + n * 4, dls, n * 2);
						values[0] = Int32GetDatum(part);
						values[1] = Int32GetDatum(n);
						values[2] = Int64GetDatum(words);
						values[3] = PointerGetDatum(data);
						SPI_execute_plan(insert, values, NULL, false, 0);
						written++;
						pfree(data);
					}
					n = 0;
					words = 0;
					part = p;
				}
				if (v == NULL)
					break;
				if (!PG_ARGISNULL(0) && !bms_is_member(p, asked))
					continue;
				docs[n] = doc;
				dls[n] = (uint16) (x[i] - 1);
				words += dls[n++];
			}
		}
		SPI_freetuptable(got);
		if (rows == 0)
			break;
	}
	SPI_cursor_close(portal);
	SPI_finish();
	PG_RETURN_INT32(written);
}
