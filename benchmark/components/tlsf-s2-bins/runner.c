/* Runner for tlsf-s2-bins: drives size rounding, mapping, two-level bitmap search,
 * segregated free-list insertion/removal, and bins_reset() over runner-owned block nodes.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "src/bins.c"

_Static_assert(sizeof(size_t) == 8, "this component is defined for 64-bit sizes");
_Static_assert(FL_COUNT == 32 && SL_COUNT == 32, "expected 32x32 TLSF bins");

#define MAX_NODES 4096

static tlsf_t state;
static tlsf_block_t nodes[MAX_NODES];
static bool live[MAX_NODES];

static void do_dump(void)
{
    printf("dump fl %u\n", state.fl);
    for (uint32_t i = 0; i < FL_COUNT; i++) {
        if (state.sl[i] != 0 || (state.fl & (1U << i)))
            printf("sl %u %u\n", i, state.sl[i]);
    }
    for (uint32_t i = 0; i < FL_COUNT; i++) {
        for (uint32_t j = 0; j < SL_COUNT; j++) {
            tlsf_block_t *cur = state.block[i][j];
            if (cur == &state.block_null)
                continue;
            if (!cur) {
                printf("bin %u %u NULL\n", i, j);
                continue;
            }
            printf("bin %u %u", i, j);
            tlsf_block_t *prev = &state.block_null;
            size_t steps = 0;
            while (cur != &state.block_null && steps <= MAX_NODES) {
                size_t id = (size_t) (cur - nodes);
                int pok = (cur->prev_free == prev) ? 1 : 0;
                printf(" %zu:%zu:%zu:%d", id, block_size(cur),
                       cur->header % ALIGN_SIZE, pok);
                prev = cur;
                cur = cur->next_free;
                steps++;
            }
            if (cur != &state.block_null)
                printf(" CYCLE");
            putchar('\n');
        }
    }
}

int main(void)
{
    memset(&state, 0, sizeof(state));
    bins_reset(&state);

    char line[256];
    while (fgets(line, sizeof(line), stdin)) {
        if (line[0] == '\n')
            continue;
        if (strncmp(line, "reset", 5) == 0) {
            bins_reset(&state);
            memset(live, 0, sizeof(live));
            puts("reset");
        } else if (strncmp(line, "dump", 4) == 0) {
            do_dump();
        } else if (strncmp(line, "ins ", 4) == 0) {
            char *p = line + 4;
            size_t id = (size_t) strtoull(p, &p, 10);
            size_t sz = (size_t) strtoull(p + 1, &p, 10);
            size_t flg = (size_t) strtoull(p + 1, NULL, 10);
            if (live[id]) {
                block_remove(&state, &nodes[id]);
                live[id] = false;
            }
            nodes[id].header = flg;
            block_set_size(&nodes[id], sz);
            block_insert(&state, &nodes[id]);
            live[id] = true;
            printf("ins %zu %zu %zu\n", id, block_size(&nodes[id]),
                   nodes[id].header % ALIGN_SIZE);
        } else if (strncmp(line, "rem ", 4) == 0) {
            size_t id = (size_t) strtoull(line + 4, NULL, 10);
            if (!live[id]) {
                printf("rem %zu empty\n", id);
            } else {
                block_remove(&state, &nodes[id]);
                live[id] = false;
                printf("rem %zu ok\n", id);
            }
        } else if (strncmp(line, "take ", 5) == 0) {
            size_t req = (size_t) strtoull(line + 5, NULL, 10);
            size_t adj = adjust_size(req, ALIGN_SIZE);
            if (adj > TLSF_MAX_SIZE) {
                printf("take oversize %zu\n", adj);
            } else {
                size_t rnd = round_block_size(adj);
                uint32_t fl, sl;
                mapping(rnd, &fl, &sl);
                tlsf_block_t *blk = block_find_suitable(&state, &fl, &sl);
                if (!blk) {
                    printf("take none %zu %zu %u %u\n", adj, rnd, fl, sl);
                } else {
                    size_t id = (size_t) (blk - nodes);
                    remove_free_block(&state, blk, fl, sl);
                    live[id] = false;
                    printf("take %zu %zu %zu %u %u %zu\n", id, adj, rnd, fl, sl,
                           block_size(blk));
                }
            }
        } else if (strncmp(line, "adj ", 4) == 0) {
            char *p = line + 4;
            size_t sz = (size_t) strtoull(p, &p, 10);
            size_t al = (size_t) strtoull(p + 1, NULL, 10);
            printf("adj %zu\n", adjust_size(sz, al));
        } else if (strncmp(line, "rnd ", 4) == 0) {
            size_t sz = (size_t) strtoull(line + 4, NULL, 10);
            uint32_t fl, sl;
            mapping(sz, &fl, &sl);
            printf("rnd %zu %zu %u %u\n", round_block_size(sz),
                   floor_block_size(sz), fl, sl);
        } else if (strncmp(line, "flr ", 4) == 0) {
            size_t sz = (size_t) strtoull(line + 4, NULL, 10);
            printf("flr %zu\n", floor_block_size(sz));
        }
    }
    return 0;
}
