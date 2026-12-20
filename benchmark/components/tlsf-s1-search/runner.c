/* Runner for tlsf-s1-search: drives portable bitmap_ffs() and block_find_suitable()
 * over a two-level TLSF bitmap state. See README.md for input/output format.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "src/search.c"

_Static_assert(sizeof(size_t) == 8, "this component is defined for 64-bit");
_Static_assert(FL_COUNT == 32 && SL_COUNT == 32, "expected 32x32 TLSF bitmaps");

static tlsf_block_t slots[FL_COUNT][SL_COUNT];
static tlsf_t state;

static void init_state(void)
{
    memset(&state, 0, sizeof(state));
    for (uint32_t i = 0; i < FL_COUNT; i++) {
        for (uint32_t j = 0; j < SL_COUNT; j++)
            state.block[i][j] = &slots[i][j];
    }
}

int main(void)
{
    init_state();

    char line[128];
    while (fgets(line, sizeof(line), stdin)) {
        if (line[0] == '\n')
            continue;
        if (strncmp(line, "clear", 5) == 0) {
            state.fl = 0;
            memset(state.sl, 0, sizeof(state.sl));
        } else if (strncmp(line, "set ", 4) == 0) {
            char *p = line + 4;
            uint32_t fl = (uint32_t) strtoul(p, &p, 10);
            uint32_t mask = (uint32_t) strtoul(p + 1, NULL, 10);
            state.sl[fl] = mask;
            if (mask)
                state.fl |= (1U << fl);
            else
                state.fl &= ~(1U << fl);
        } else if (strncmp(line, "find ", 5) == 0) {
            char *p = line + 5;
            uint32_t fl = (uint32_t) strtoul(p, &p, 10);
            uint32_t sl = (uint32_t) strtoul(p + 1, NULL, 10);
            tlsf_block_t *blk = block_find_suitable(&state, &fl, &sl);
            if (!blk) {
                printf("none %u %u\n", fl, sl);
            } else {
                size_t idx = (size_t) (blk - &slots[0][0]);
                printf("found %u %u %zu %zu\n", fl, sl, idx / SL_COUNT, idx % SL_COUNT);
            }
        } else if (strncmp(line, "ffs ", 4) == 0) {
            uint32_t x = (uint32_t) strtoul(line + 4, NULL, 10);
            printf("ffs %u\n", bitmap_ffs(x));
        }
    }
    return 0;
}
