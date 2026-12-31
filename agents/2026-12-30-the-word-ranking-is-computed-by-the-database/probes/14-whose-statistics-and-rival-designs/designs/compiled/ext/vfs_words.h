/*
 * vfs_words.h
 *		The stored forms, and the packing of blocks of 128 numbers.
 *
 * A row of vw_posts holds one stretch of one word's postings, in chunk order, in at most one page:
 *		uint16 blocks, uint16 spare, BlockHead[blocks], the chunk numbers of every block, then the counts and lengths of
 *		every block, then, in a row of more than a kilobyte, 16 zero bytes, so that a read of a few bytes too many
 *		stays inside the row.
 * A block is up to 128 postings. Its chunk numbers are the steps between them less one, or, where the word stands in
 * at least one chunk of 16, a map of bits over whole 64-number words. A posting's count less one and its length less the
 * block's least are one number, the count in the low bits: whoever needs one mostly needs the other, and they share a line
 * of the cache. A full block is packed in four lanes, so one instruction unpacks four numbers. A short block,
 * which only the last of a row can be, is one stream of bits.
 */
#ifndef VFS_WORDS_H
#define VFS_WORDS_H

#include "postgres.h"

#define BLOCK 128
#define REF_LENGTH 256.0		/* the average length the stored bounds are taken under */

typedef struct BlockHead
{
	uint32		last;			/* the last chunk number of the block */
	uint16		top;			/* the greatest tf / (tf + norm) at the reference length, in 65535ths, rounded up */
	uint16		dl_min;
	uint16		docs;			/* where its chunk numbers start, in four-byte words from the start of the row's data */
	uint16		numbers;		/* and its counts and lengths */
	uint8		less_one;		/* postings less one */
	uint8		w_doc;			/* the width of a step, or MAPPED */
	uint8		w_tf;
	uint8		w_dl;
} BlockHead;

#define MAPPED 255
#define PADDING 4				/* four-byte words of zeros at the end of a row, or of the copy of a short one */
#define SHORT_ROW 1024			/* a row of so few bytes is copied before it is read, and is stored without the zeros */

StaticAssertDecl(sizeof(BlockHead) == 16, "a block's head is 16 bytes");

/*
 * A row of vw_paths: the files of one stretch of a segment in path order, front coded in groups of 16. PathHead, then
 * for each group the eight bytes of its first path after those that the whole row shares, as one number that sorts as
 * the bytes do, then PathGroup[groups], then the files.
 */
#define GROUP 16
typedef struct PathHead
{
	uint32		files;
	uint32		first_chunk;
	uint32		chunks;
	uint32		words;
	uint32		words_before_lo;	/* words of the segment before this row, as two halves so that four-byte alignment will do */
	uint32		words_before_hi;
	uint32		groups;
	uint32		shared;			/* bytes that all paths of the row begin with */
} PathHead;

typedef struct PathGroup
{
	uint32		chunks;			/* chunks and words of the row before the group */
	uint32		words;
	uint32		at;				/* where its first file starts, in bytes from the start of the data */
} PathGroup;

/* The first eight bytes of a path, as a number that sorts as they do. A shorter path is filled up with zeros. */
static inline uint64
path_key(const char *p, int len)
{
	uint64		key = 0;

	for (int i = 0; i < 8; i++)
		key = key << 8 | (i < len ? (uint8) p[i] : 0);
	return key;
}

/* Dead numbers are kept in parts of 2^17 chunk numbers: uint32 numbers, then uint16 lengths. */
#define PART_BITS 17

static inline uint32
width_mask(int width)
{
	return width == 32 ? ~(uint32) 0 : (((uint32) 1 << width) - 1);
}

/* The four-byte words that n numbers of a width take. */
static inline int
packed_words(int n, int width)
{
	return n == BLOCK ? 4 * width : (n * width + 31) / 32;
}

/* The 64-number words that a map of the numbers after `base` up to `last` takes. */
static inline int
map_words(uint32 base, uint32 last)
{
	return (int) ((last >> 6) - ((base + 1) >> 6) + 1);
}

typedef uint64 Map __attribute__((aligned(4), may_alias));

/* One packed number. It may read the four words after the last, so buffers are padded. */
static inline uint32
pick(const uint32 *in, int n, int i, int width)
{
	int			lanes = n == BLOCK ? 4 : 1;
	int			bit = (n == BLOCK ? i >> 2 : i) * width;
	int			word = (bit >> 5) * lanes + (n == BLOCK ? i & 3 : 0);
	uint64		pair = in[word] | (uint64) in[word + lanes] << 32;

	return (uint32) (pair >> (bit & 31)) & width_mask(width);
}

typedef uint32 Four __attribute__((vector_size(16)));
typedef uint32 FourLoose __attribute__((vector_size(16), aligned(4), may_alias));

static inline __attribute__((always_inline)) Four
unpack_row(const FourLoose *in, int j, const int width)
{
	const int	bit = j * width;
	const int	word = bit >> 5;
	const int	off = bit & 31;
	const uint32 m = width_mask(width);
	const Four	mask = {m, m, m, m};
	Four		v = (Four) in[word] >> off;

	if (off + width > 32)
		v |= (Four) in[word + 1] << (32 - off);
	return v & mask;
}

/* 128 numbers of one width, each with `add` added. */
static inline __attribute__((always_inline)) void
unpack_plain(const uint32 *in, Four *out, uint32 add, const int width)
{
	const Four	more = {add, add, add, add};

#pragma GCC unroll 32
	for (int j = 0; j < 32; j++)
		out[j] = unpack_row((const FourLoose *) in, j, width) + more;
}

/* 128 steps less one, summed into numbers that start after `base`. */
static inline __attribute__((always_inline)) void
unpack_steps(const uint32 *in, Four *out, uint32 base, const int width)
{
	const Four	one = {1, 1, 1, 1};
	const Four	zero = {0, 0, 0, 0};
	Four		before = {base, base, base, base};

#pragma GCC unroll 32
	for (int j = 0; j < 32; j++)
	{
		Four		v = unpack_row((const FourLoose *) in, j, width) + one;

		v += __builtin_shufflevector(v, zero, 4, 0, 1, 2);
		v += __builtin_shufflevector(v, zero, 4, 4, 0, 1);
		v += before;
		before = __builtin_shufflevector(v, v, 3, 3, 3, 3);
		out[j] = v;
	}
}

#define EACH_WIDTH(X) X(1) X(2) X(3) X(4) X(5) X(6) X(7) X(8) X(9) X(10) X(11) X(12) X(13) X(14) X(15) X(16) \
	X(17) X(18) X(19) X(20) X(21) X(22) X(23) X(24) X(25) X(26) X(27) X(28) X(29) X(30) X(31) X(32)

static pg_attribute_unused() void
unpack_numbers(const uint32 *in, uint32 *out, int n, int width, uint32 add)
{
	if (width == 0)
	{
		for (int i = 0; i < n; i++)
			out[i] = add;
		return;
	}
	if (n != BLOCK)
	{
		for (int i = 0; i < n; i++)
			out[i] = pick(in, n, i, width) + add;
		return;
	}
	switch (width)
	{
#define PLAIN(b) case b: unpack_plain(in, (Four *) out, add, b); break;
			EACH_WIDTH(PLAIN)
	}
}

static pg_attribute_unused() void
unpack_docs(const uint32 *in, uint32 *out, int n, int width, uint32 base)
{
	if (width == MAPPED)
	{
		const Map  *map = (const Map *) in;
		uint32		from = (base + 1) & ~(uint32) 63;
		int			i = 0;

		for (int w = 0; i < n && w < BLOCK * 16 / 64 + 1; w++)
			for (uint64 bits = map[w]; bits && i < n; bits &= bits - 1)
				out[i++] = from + w * 64 + __builtin_ctzll(bits);
		return;
	}
	if (width == 0)
	{
		for (int i = 0; i < n; i++)
			out[i] = base + 1 + i;
		return;
	}
	if (n != BLOCK)
	{
		for (int i = 0; i < n; i++)
			out[i] = base = base + 1 + pick(in, n, i, width);
		return;
	}
	switch (width)
	{
#define STEPS(b) case b: unpack_steps(in, (Four *) out, base, b); break;
			EACH_WIDTH(STEPS)
	}
}

/* The other way: `out` holds zeros. */
static inline void
pack_numbers(const uint32 *v, uint32 *out, int n, int width)
{
	if (width == 0)
		return;
	for (int i = 0; i < n; i++)
	{
		int			lanes = n == BLOCK ? 4 : 1;
		int			bit = (i / lanes) * width;
		int			word = (bit >> 5) * lanes + i % lanes;
		int			off = bit & 31;

		out[word] |= v[i] << off;
		if (off + width > 32)
			out[word + lanes] |= v[i] >> (32 - off);
	}
}

static inline int
width_of(uint32 v)
{
	return v == 0 ? 0 : 32 - __builtin_clz(v);
}

#endif
