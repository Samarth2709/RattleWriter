/* Excerpt of src/tlsf.c from tlsf-bsd (https://github.com/sysprog21/tlsf-bsd), commit 89d0631.
 * Portable bitmap_ffs() (TLSF_NO_INTRINSICS path) and block_find_suitable() with verbatim include/tlsf.h.
 */
#include "tlsf.h"
#define UNLIKELY(x) (!!(x))
#define ALIGN_SHIFT 3

/* First level (FL) and second level (SL) counts */
#define SL_SHIFT 5
#define SL_COUNT (1U << SL_SHIFT)
#define FL_MAX _TLSF_FL_MAX
#define FL_SHIFT (SL_SHIFT + ALIGN_SHIFT)
#define FL_COUNT (FL_MAX - FL_SHIFT + 1)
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

