/* Excerpt of src/tlsf.c from tlsf-bsd (https://github.com/sysprog21/tlsf-bsd), commit 89d0631.
 * The lines up to the two macros below are glue; everything after them is verbatim upstream text.
 * The two macros restate what include/tlsf.h selects for the default 64-bit build.
 */
#include <stddef.h>
#include <stdint.h>

#define _TLSF_SIZE_WIDTH 64
#define _TLSF_FL_MAX 39
#define ALIGN_SHIFT 3

/* First level (FL) and second level (SL) counts */
#define SL_SHIFT 5
#define SL_COUNT (1U << SL_SHIFT)
#define FL_MAX _TLSF_FL_MAX
#define FL_SHIFT (SL_SHIFT + ALIGN_SHIFT)
#define FL_COUNT (FL_MAX - FL_SHIFT + 1)
#define ASSERT(cond, msg)
#define INLINE static inline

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
