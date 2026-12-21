/* Excerpt of src/tlsf.c from tlsf-bsd (https://github.com/sysprog21/tlsf-bsd), commit 89d0631.
 * Size adjustment/rounding, mapping, two-level bitmap search, doubly-linked free-list maintenance,
 * and bins_reset(), using portable bit-scans (TLSF_NO_INTRINSICS path) and verbatim include/tlsf.h.
 */
#include "tlsf.h"
#define UNLIKELY(x) (!!(x))
#define ALIGN_SIZE ((size_t) 1 << ALIGN_SHIFT)
#define ALIGN_SHIFT 3

/* First level (FL) and second level (SL) counts */
#define SL_SHIFT 5
#define SL_COUNT (1U << SL_SHIFT)
#define FL_MAX _TLSF_FL_MAX
#define FL_SHIFT (SL_SHIFT + ALIGN_SHIFT)
#define FL_COUNT (FL_MAX - FL_SHIFT + 1)
#define BLOCK_SIZE_MIN (sizeof(tlsf_block_t) - sizeof(tlsf_block_t *))
#define ASSERT(cond, msg)
#define INLINE static inline
typedef struct tlsf_block tlsf_block_t;
/*@
  requires x != 0;
  assigns \nothing;
  ensures \result < 32;
*/
INLINE uint32_t bitmap_ffs(uint32_t x)
{
    ASSERT(x, "no set bit found");
    /* Isolate the lowest set bit, then accumulate its index with five mask
     * tests. Each mask covers the positions whose index has that bit set.
     */
    uint32_t lsb = x & (~x + 1U);
    uint32_t n = 0;
    if (lsb & 0xFFFF0000U)
        n += 16;
    if (lsb & 0xFF00FF00U)
        n += 8;
    if (lsb & 0xF0F0F0F0U)
        n += 4;
    if (lsb & 0xCCCCCCCCU)
        n += 2;
    if (lsb & 0xAAAAAAAAU)
        n += 1;
    return n;
}
/*@
  requires x > 0;
  assigns \nothing;
  ensures \result < _TLSF_SIZE_WIDTH;
*/
INLINE uint32_t log2floor(size_t x)
{
    ASSERT(x > 0, "log2 of zero");
    /* Fixed-step binary search over the word. */
    uint32_t n = 0;
    if (x >> 32) {
        x >>= 32;
        n += 32;
    }
    if (x >> 16) {
        x >>= 16;
        n += 16;
    }
    if (x >> 8) {
        x >>= 8;
        n += 8;
    }
    if (x >> 4) {
        x >>= 4;
        n += 4;
    }
    if (x >> 2) {
        x >>= 2;
        n += 2;
    }
    if (x >> 1)
        n += 1;
    return n;
}
/*@
  requires tlsf_aligned_header(block);
  assigns \nothing;
  ensures \result == block->header - block->header % ALIGN_SIZE;
  ensures \result % ALIGN_SIZE == 0;
  ensures \result <= block->header;
  ensures block->header - \result <= BLOCK_BITS;
*/
INLINE size_t block_size(const tlsf_block_t *block)
{
    return block->header - block->header % ALIGN_SIZE;
}

/*@
  requires \valid(block);
  requires tlsf_aligned_header(block);
  requires size % ALIGN_SIZE == 0;
  requires size <= SIZE_MAX - BLOCK_BITS;
  assigns block->header;
  ensures block->header == size + \old(block->header) % ALIGN_SIZE;
  ensures block->header - block->header % ALIGN_SIZE == size;
  ensures tlsf_aligned_header(block);
*/
INLINE void block_set_size(tlsf_block_t *block, size_t size)
{
    ASSERT(!(size % ALIGN_SIZE), "invalid size");
    block->header = size + block->header % ALIGN_SIZE;
}
/*@
  requires align > 0;
  requires (align & (align - 1)) == 0;
  assigns \nothing;
*/
INLINE size_t align_up(size_t x, size_t align)
{
    ASSERT(align, "alignment must be non-zero");
    ASSERT(!(align & (align - 1)), "must align to a power of two");
    return (((x - 1) | (align - 1)) + 1);
}
/* Adjust allocation size to be aligned, and no smaller than internal minimum.
 * Check bounds BEFORE alignment to prevent integer overflow. align_up()
 * computes (((x-1) | (align-1)) + 1), which wraps to 0 when x is near SIZE_MAX,
 * bypassing subsequent TLSF_MAX_SIZE checks.
 */
/*@
  requires align > 0;
  requires (align & (align - 1)) == 0;
  assigns \nothing;
  ensures size > TLSF_MAX_SIZE ==> \result == size;
*/
INLINE size_t adjust_size(size_t size, size_t align)
{
    if (UNLIKELY(size > TLSF_MAX_SIZE))
        return size; /* Preserve huge value to fail caller's bounds check */
    size = align_up(size, align);
    return size < BLOCK_SIZE_MIN ? BLOCK_SIZE_MIN : size;
}

/* Second-level bin mask: all-zero below BLOCK_SIZE_SMALL, where bins are
 * linear, and (1 << shift) - 1 above it. Both rounding directions need it, so
 * it lives here rather than twice.
 *
 * The shift clamp is load-bearing, not defensive: an aligned size still only
 * gives lg >= ALIGN_SHIFT, so lg - SL_SHIFT wraps for the smallest sizes and
 * would be undefined without it. The wrapped value is harmless because is_large
 * is zero there and zero shifted by anything is zero.
 */
/*@
  requires size > 0;
  requires size < ((size_t) 1 << FL_MAX);
  assigns \nothing;
*/
INLINE size_t block_size_mask(size_t size)
{
    uint32_t lg = log2floor(size);
    size_t is_large = (size_t) (lg >= (uint32_t) FL_SHIFT);
    uint32_t shift =
        (lg - (uint32_t) SL_SHIFT) & ((uint32_t) (_TLSF_SIZE_WIDTH - 1));
    return (is_large << shift) - is_large;
}

/* Round up to the next block size. Branch-free: for small sizes (<
 * BLOCK_SIZE_SMALL), the rounding mask is zero, producing an identity. For
 * large sizes, it rounds up to the next second-level bin boundary.
 */
/*@
  requires size > 0;
  requires size <= TLSF_MAX_SIZE;
  requires size % ALIGN_SIZE == 0;
  assigns \nothing;
*/
INLINE size_t round_block_size(size_t size)
{
    size_t t = block_size_mask(size);
    return (size + t) & ~t;
}

/* The inverse direction: the largest request this block size can serve, since a
 * request is rounded up and must still fit. Takes any mappable block size,
 * including one above TLSF_MAX_SIZE, which coalescing and pool appends do
 * build; capping belongs to the caller and cannot be done first without
 * under-reporting.
 *
 * No postcondition, so WP proves only the absence of runtime errors here.
 * Alt-Ergo timed out at 240s on each of '\result <= size', '\result > 0' and
 * '\result % ALIGN_SIZE == 0'; bit reasoning over a computed shift is beyond
 * it. round_block_size() is unannotated for the same reason.
 */
/*@
  requires size > 0;
  requires size < ((size_t) 1 << FL_MAX);
  assigns \nothing;
*/
INLINE size_t floor_block_size(size_t size)
{
    return size & ~block_size_mask(size);
}

/* Map size to first-level (fl) and second-level (sl) bin indices. Branch-free:
 * bitmask selection handles small sizes (linear binning in fl=0) and large
 * sizes (logarithmic binning) without a conditional branch. Beneficial on
 * in-order cores (e.g., Cortex-M) where branch misprediction stalls the
 * pipeline.
 */
/*@
  requires size > 0;
  requires size < ((size_t) 1 << FL_MAX);
  requires \valid(fl);
  requires \valid(sl);
  requires \separated(fl, sl);
  assigns *fl, *sl;
*/
INLINE void mapping(size_t size, uint32_t *fl, uint32_t *sl)
{
    uint32_t t = log2floor(size);

    /* All-ones mask when size is in the linear range (< BLOCK_SIZE_SMALL),
     * all-zeros when in the logarithmic range. Subtracting from zero rather
     * than negating keeps unary minus off an unsigned operand, which MSVC
     * reports as C4146.
     */
    uint32_t small = 0u - (uint32_t) (t < (uint32_t) FL_SHIFT);

    /* FL: 0 for small sizes, (t - FL_SHIFT + 1) for large sizes. The wrapping
     * subtraction when t < FL_SHIFT is harmless because ~small masks it to
     * zero.
     */
    *fl = ~small & (t - (uint32_t) FL_SHIFT + 1);

    /* SL: linear index for small, logarithmic for large. Clamp the shift to
     * avoid undefined behavior when t < SL_SHIFT; the garbage result is masked
     * out by 'small'.
     */
    uint32_t shift =
        (t - (uint32_t) SL_SHIFT) & ((uint32_t) (_TLSF_SIZE_WIDTH - 1));
    uint32_t sl_large = (uint32_t) (size >> shift) ^ SL_COUNT;
    uint32_t sl_small = (uint32_t) (size >> ALIGN_SHIFT);
    *sl = (~small & sl_large) | (small & sl_small);

    ASSERT(*fl < FL_COUNT, "wrong first level");
    ASSERT(*sl < SL_COUNT, "wrong second level");
}

/* The preconditions below mirror the runtime asserts and are what discharge the
 * shift and array-index obligations on 't->sl[*fl]' and '~0U << *sl'.
 *
 * Deliberately kept out of WP_FUNCTIONS: every goal but one proves, and the
 * holdout is the bitmap_ffs precondition on 'sl_map = t->sl[*fl]'. Proving it
 * needs the coherence invariant "a set bit in t->fl implies a nonzero
 * t->sl[i]", which in turn needs a postcondition relating bitmap_ffs to the bit
 * it found. bitmap_ffs is __builtin_ctz here, and Alt-Ergo does not discharge
 * that bit-level link. Add this function to WP_FUNCTIONS only together with
 * that invariant.
 */
/*@
  requires \valid(t);
  requires \valid(fl) && \valid(sl);
  requires \separated(fl, sl);
  requires *fl < FL_COUNT;
  requires *sl < SL_COUNT;
  assigns *fl, *sl;
*/
INLINE tlsf_block_t *block_find_suitable(tlsf_t *t, uint32_t *fl, uint32_t *sl)
{
    ASSERT(*fl < FL_COUNT, "wrong first level");
    ASSERT(*sl < SL_COUNT, "wrong second level");

    /* Search for a block in the list associated with the given fl/sl index. */
    uint32_t sl_map = t->sl[*fl] & (~0U << *sl);
    if (!sl_map) {
        /* No block exists. Search in the next largest first-level list.
         *
         * Shifting twice rather than by '*fl + 1' is what keeps every shift
         * count below the width of the type: '*fl' can be 31, and a single
         * shift by 32 is undefined. Both steps are constant-folded into one
         * instruction, and the form has no width literal to keep in step with
         * the type.
         */
        uint32_t fl_map = t->fl & (~0U << 1 << *fl);

        /* No free blocks available, memory has been exhausted. */
        if (UNLIKELY(!fl_map))
            return NULL;

        *fl = bitmap_ffs(fl_map);
        ASSERT(*fl < FL_COUNT, "wrong first level");

        sl_map = t->sl[*fl];
        ASSERT(sl_map, "second level bitmap is null");
    }

    *sl = bitmap_ffs(sl_map);
    ASSERT(*sl < SL_COUNT, "wrong second level");

    return t->block[*fl][*sl];
}

/*@
  requires \valid(t);
  requires fl < FL_COUNT;
  requires sl < SL_COUNT;
  assigns t->block[fl][sl] \from block;
  ensures t->block[fl][sl] == block;
*/
INLINE void bin_set_head(tlsf_t *t,
                         uint32_t fl,
                         uint32_t sl,
                         tlsf_block_t *block)
{
    t->block[fl][sl] = block;
}

/* prev and next may be the same block (a bin holding one entry, or the sentinel
 * absorbing writes). prev_free and next_free are distinct fields, so the two
 * stores never alias and the aliased case needs no special handling: it writes
 * the block's own two links back to itself, which is what an empty list means
 * here.
 */
/*@
  requires \valid(prev);
  requires \valid(next);
  requires prev == next || \separated(prev, next);
  assigns next->prev_free \from prev;
  assigns prev->next_free \from next;
  ensures next->prev_free == prev;
  ensures prev->next_free == next;
*/
INLINE void free_list_unlink(tlsf_block_t *prev, tlsf_block_t *next)
{
    next->prev_free = prev;
    prev->next_free = next;
}

/* Remove a free block from the free list. Unconditional writes: prev/next may
 * be &t->block_null (sentinel), in which case the writes are harmless.
 */
/*@
  requires \valid(t);
  requires \valid(block);
  requires fl < FL_COUNT;
  requires sl < SL_COUNT;
  requires \valid(block->prev_free);
  requires \valid(block->next_free);
  requires block->prev_free == block->next_free ||
          \separated(block->prev_free, block->next_free);
  assigns block->prev_free->next_free, block->next_free->prev_free;
  assigns t->block[fl][sl], t->sl[fl], t->fl;
*/
INLINE void remove_free_block(tlsf_t *t,
                              tlsf_block_t *block,
                              uint32_t fl,
                              uint32_t sl)
{
    ASSERT(fl < FL_COUNT, "wrong first level");
    ASSERT(sl < SL_COUNT, "wrong second level");

    tlsf_block_t *prev = block->prev_free;
    tlsf_block_t *next = block->next_free;
    free_list_unlink(prev, next);

    /* If this block is the head of the free list, set new head. */
    if (t->block[fl][sl] == block) {
        bin_set_head(t, fl, sl, next);

        /* If the new head is the sentinel, the bin is empty. */
        if (next == &t->block_null) {
            t->sl[fl] &= ~(1U << sl);

            /* If the second bitmap is now empty, clear the fl bitmap. */
            if (!t->sl[fl])
                t->fl &= ~(1U << fl);
        }
    }
}

/*@
  requires \valid(block);
  requires \valid(current);
  requires \valid(sentinel);
  requires \separated(block, current);
  requires \separated(block, sentinel);
  assigns block->next_free \from current;
  assigns block->prev_free \from sentinel;
  assigns current->prev_free \from block;
  ensures block->next_free == current;
  ensures block->prev_free == sentinel;
  ensures current->prev_free == block;
*/
INLINE void free_list_link(tlsf_block_t *block,
                           tlsf_block_t *current,
                           tlsf_block_t *sentinel)
{
    block->next_free = current;
    block->prev_free = sentinel;
    current->prev_free = block;
}

/* Insert a free block into the free block list and mark the bitmaps.
 * Unconditional write: current may be &t->block_null (sentinel), in which case
 * the write to current->prev_free is harmless.
 */
/*@
  requires \valid(t);
  requires \valid(block);
  requires fl < FL_COUNT;
  requires sl < SL_COUNT;
  requires \valid(t->block[fl][sl]);
  requires \separated(block, t->block[fl][sl]);
  requires \separated(block, &t->block_null);
  assigns block->next_free, block->prev_free;
  assigns t->block[fl][sl]->prev_free;
  assigns t->block[fl][sl], t->fl, t->sl[fl];
*/
INLINE void insert_free_block(tlsf_t *t,
                              tlsf_block_t *block,
                              uint32_t fl,
                              uint32_t sl)
{
    tlsf_block_t *current = t->block[fl][sl];
    ASSERT(block, "cannot insert a null entry into the free list");
    free_list_link(block, current, &t->block_null);
    bin_set_head(t, fl, sl, block);
    t->fl |= 1U << fl;
    t->sl[fl] |= 1U << sl;
}

/* Remove a given block from the free list. */
INLINE void block_remove(tlsf_t *t, tlsf_block_t *block)
{
    uint32_t fl, sl;
    mapping(block_size(block), &fl, &sl);
    remove_free_block(t, block, fl, sl);
}

/* Insert a given block into the free list. */
INLINE void block_insert(tlsf_t *t, tlsf_block_t *block)
{
    uint32_t fl, sl;
    mapping(block_size(block), &fl, &sl);
    insert_free_block(t, block, fl, sl);
}
/* Point every bin at the free-list sentinel and clear the bitmaps, so that
 * insert/remove can write unconditionally without a NULL check. Cost is a fixed
 * O(FL_COUNT * SL_COUNT) regardless of how much is allocated.
 */
/*@
  requires \valid(t);
  assigns t->fl, t->sl[0 .. FL_COUNT - 1];
  assigns t->block[0 .. FL_COUNT - 1][0 .. SL_COUNT - 1] \from t;
  ensures tlsf_empty_bins(t);
  ensures t->fl == 0;
  ensures \forall integer i; 0 <= i < FL_COUNT ==> t->sl[i] == 0;
  ensures \forall integer i, j;
            0 <= i < FL_COUNT && 0 <= j < SL_COUNT ==>
              t->block[i][j] == &t->block_null;
*/
static void bins_reset(tlsf_t *t)
{
    t->fl = 0;
    /*@
      loop invariant 0 <= i <= FL_COUNT;
      loop invariant \forall integer k; 0 <= k < i ==> t->sl[k] == 0;
      loop assigns i, t->sl[0 .. FL_COUNT - 1];
      loop variant FL_COUNT - i;
    */
    for (uint32_t i = 0; i < FL_COUNT; i++)
        t->sl[i] = 0;
    /*@
      loop invariant 0 <= i <= FL_COUNT;
      loop invariant t->fl == 0;
      loop invariant \forall integer k; 0 <= k < FL_COUNT ==> t->sl[k] == 0;
      loop invariant \forall integer k, j;
        0 <= k < i && 0 <= j < SL_COUNT ==>
          t->block[k][j] == &t->block_null;
      loop assigns i, t->block[0 .. FL_COUNT - 1][0 .. SL_COUNT - 1];
      loop variant FL_COUNT - i;
    */
    for (uint32_t i = 0; i < FL_COUNT; i++)
        /*@
          loop invariant 0 <= j <= SL_COUNT;
          loop invariant \forall integer k; 0 <= k < j ==>
            t->block[i][k] == &t->block_null;
          loop assigns j, t->block[i][0 .. SL_COUNT - 1];
          loop variant SL_COUNT - j;
        */
        for (uint32_t j = 0; j < SL_COUNT; j++)
            t->block[i][j] = &t->block_null;
}
