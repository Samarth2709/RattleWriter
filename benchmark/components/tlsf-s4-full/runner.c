/* Runner for tlsf-s4-full: drives the entire public tlsf-bsd API (verbatim tlsf.c + tlsf.h)
 * with TLSF_MAX_POOL_BITS=20, TLSF_ENABLE_CHECK, and TLSF_NO_INTRINSICS.
 * Never prints raw pointers; all offsets are relative to the pinned 2^19-aligned base.
 */
#include <setjmp.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "tlsf.h"

#ifndef __has_feature
#define __has_feature(x) 0
#endif
#if __has_feature(address_sanitizer) || defined(__SANITIZE_ADDRESS__)
#include <sanitizer/asan_interface.h>
#define RUNNER_UNPOISON(addr, sz) __asan_unpoison_memory_region((addr), (sz))
#else
#define RUNNER_UNPOISON(addr, sz) ((void) (addr), (void) (sz))
#endif

_Static_assert(sizeof(size_t) == 8, "this component is defined for 64-bit");
_Static_assert(_TLSF_FL_MAX == 20 && _TLSF_FL_COUNT == 13 && _TLSF_SL_COUNT == 32,
               "expected TLSF_MAX_POOL_BITS=20 configuration");

#define ARENA_CEIL ((size_t) 1 << 20)
#define BACKING_BYTES (ARENA_CEIL + 65536u)
#define BACKING_ALIGN ((size_t) 1 << 19)
#define MAX_SLOTS 2048
#define HDR_OVERHEAD sizeof(size_t)

static char raw_backing[BACKING_BYTES + BACKING_ALIGN + 64];
static char *base;
static _Alignas(16) char separate_buf[4096];

static tlsf_t state;
static void *slots[MAX_SLOTS];
static size_t slot_bsz[MAX_SLOTS];
static uint32_t slot_tag[MAX_SLOTS];
static uint32_t gen_seq = 0;

static size_t dyn_limit = ARENA_CEIL;
static size_t dyn_cur = 0;
static int refuse_count = 0;
static bool refuse_shrink = false;

void *tlsf_resize(tlsf_t *t, size_t req_size)
{
    (void) t;
    if (req_size == 0) {
        dyn_cur = 0;
        puts("resize 0 ok");
        return NULL;
    }
    if (refuse_count > 0) {
        refuse_count--;
        printf("resize %zu fail\n", req_size);
        return NULL;
    }
    if (refuse_shrink && req_size < dyn_cur) {
        printf("resize %zu fail\n", req_size);
        return NULL;
    }
    if (req_size > dyn_limit || req_size > ARENA_CEIL) {
        printf("resize %zu fail\n", req_size);
        return NULL;
    }
    dyn_cur = req_size;
    printf("resize %zu ok\n", req_size);
    return base;
}

static inline uint8_t pat_byte(uint32_t tag, size_t idx)
{
    return (uint8_t) ((tag * 131u + (uint32_t) (idx * 17u) + 0x5Au) & 0xFFu);
}

static void fill_slot(size_t s, void *p, size_t bsz)
{
    uint32_t tag = ++gen_seq;
    uint8_t *buf = (uint8_t *) p;
    for (size_t i = 0; i < bsz; i++)
        buf[i] = pat_byte(tag, i);
    slots[s] = p;
    slot_bsz[s] = bsz;
    slot_tag[s] = tag;
}

static bool check_buf(const void *p, size_t len, uint32_t tag)
{
    const uint8_t *buf = (const uint8_t *) p;
    for (size_t i = 0; i < len; i++) {
        if (buf[i] != pat_byte(tag, i))
            return false;
    }
    return true;
}

static void clear_slots(void)
{
    memset(slots, 0, sizeof(slots));
    memset(slot_bsz, 0, sizeof(slot_bsz));
    memset(slot_tag, 0, sizeof(slot_tag));
}

static ptrdiff_t ptr_off(const void *p)
{
    if (!p)
        return -1;
    return (const char *) p - base;
}

static inline size_t blk_size(const struct tlsf_block *b)
{
    return b->header & ~(HDR_OVERHEAD - 1);
}

static inline char *blk_payload(struct tlsf_block *b)
{
    return (char *) b + 2 * HDR_OVERHEAD;
}

/* ---- tlsf_check() and its failures ---- */

static const struct {
    const char *message, *kind;
} check_kinds[] = {
    {"tlsf_t pointer is null", "NullAllocator"},
    {"failed to get arena pointer", "NoArena"},
    {"arena not aligned", "ArenaMisaligned"},
    {"block smaller than minimum size", "BlockTooSmall"},
    {"block exceeds mapping range", "BlockTooLarge"},
    {"block size not aligned", "BlockSizeMisaligned"},
    {"block pointer not aligned", "BlockMisaligned"},
    {"payload not aligned", "PayloadMisaligned"},
    {"prev_free bit mismatch with actual previous block state", "PrevFreeBit"},
    {"prev pointer doesn't match previous block", "PrevPointer"},
    {"consecutive free blocks (coalescing failed)", "ConsecutiveFree"},
    {"sentinel marked as free", "SentinelFree"},
    {"sentinel prev_free bit mismatch", "SentinelPrevFreeBit"},
    {"sentinel prev pointer incorrect", "SentinelPrevPointer"},
    {"block sizes don't sum to pool size", "SizeSum"},
    {"SL bitmap non-zero but FL bit is clear", "SlWithoutFl"},
    {"block pointer not sentinel but FL bit is clear", "BinWithoutFl"},
    {"FL bit set but SL bitmap is empty", "FlWithoutSl"},
    {"block pointer not sentinel but SL bit is clear", "BinWithoutSl"},
    {"SL bit set but block list is empty (sentinel)", "SlWithoutBin"},
    {"block in free list not free", "ListedNotFree"},
    {"block in wrong FL/SL bin", "WrongBin"},
    {"free block below minimum size", "ListedTooSmall"},
    {"free block has free predecessor (coalescing violated)", "ListedFreePredecessor"},
    {"free block has free successor (coalescing violated)", "ListedFreeSuccessor"},
    {"next block doesn't know this block is free", "ListedNextUnaware"},
    {"free list prev pointer incorrect", "ListPrevPointer"},
    {"free list next pointer incorrect", "ListNextPointer"},
    {"cycle in free list (duplicate block / double-free?)", "ListCycle"},
    {"free block count mismatch between block walk and free list walk", "FreeCount"},
};

static jmp_buf check_jump;
static const char *check_message;

void on_check_message(const char *msg)
{
    check_message = msg;
}

_Noreturn void on_check_abort(void)
{
    longjmp(check_jump, 1);
}

/* Runs tlsf_check(). Prints "error: <Kind>" for the first broken invariant, or `ok_line` when there is none. */
static void run_check(tlsf_t *t, const char *ok_line)
{
    if (setjmp(check_jump) == 0) {
        tlsf_check(t);
        if (ok_line)
            puts(ok_line);
        return;
    }
    const char *kind = "Unknown";
    for (size_t i = 0; i < sizeof(check_kinds) / sizeof(check_kinds[0]); i++) {
        if (strcmp(check_kinds[i].message, check_message) == 0)
            kind = check_kinds[i].kind;
    }
    printf("error: %s\n", kind);
}

/* ---- pokes: damage done to a valid heap just before one tlsf_check(), and undone after it ---- */

#define MAX_POKES 8
#define MAX_INDEX 2048  /* block indexes are 0..2047; 2048 stands for "no block" in a free-list link */

static struct {
    char what[12];
    size_t a, b, c;
} pokes[MAX_POKES];
static size_t n_pokes = 0;

static struct tlsf_block *at[MAX_INDEX];  /* the blocks in address order; at[n_at - 1] is the final sentinel */
static bool was_free[MAX_INDEX];
static size_t n_at;

static void list_blocks(void)
{
    n_at = 0;
    if (state.size == 0)
        return;
    struct tlsf_block *b = (struct tlsf_block *) ((char *) state.arena - HDR_OVERHEAD);
    while (n_at < MAX_INDEX) {
        was_free[n_at] = (b->header & 1u) != 0;
        at[n_at++] = b;
        if (blk_size(b) == 0)
            return;
        b = (struct tlsf_block *) (blk_payload(b) + blk_size(b) - HDR_OVERHEAD);
    }
}

/* Applies poke k. Returns false, changing nothing, when it does not fit the heap. */
static bool apply_poke(size_t k, bool *null_allocator)
{
    const char *what = pokes[k].what;
    size_t a = pokes[k].a, b = pokes[k].b, c = pokes[k].c;
    if (strcmp(what, "null") == 0) {
        *null_allocator = true;
    } else if (strcmp(what, "arena") == 0) {
        if (!state.arena || (uintptr_t) state.arena % HDR_OVERHEAD != 0)
            return false;
        state.arena = a == 0 ? NULL : (char *) state.arena + a;
    } else if (strcmp(what, "total") == 0) {
        state.size = a;
    } else if (strcmp(what, "fl") == 0) {
        state.fl ^= (uint32_t) a;
    } else if (strcmp(what, "sl") == 0) {
        state.sl[a] ^= (uint32_t) b;
    } else if (strcmp(what, "head") == 0) {
        if (c != MAX_INDEX && c >= n_at)
            return false;
        state.block[a][b] = c == MAX_INDEX ? &state.block_null : at[c];
    } else if (a >= n_at) {
        return false;
    } else if (strcmp(what, "size") == 0) {
        at[a]->header = (at[a]->header & 7u) | b;
    } else if (strcmp(what, "span") == 0) {
        if (b <= a || b >= n_at)
            return false;
        at[a]->header = (at[a]->header & 7u) | (size_t) ((char *) at[b] - (char *) at[a] - (ptrdiff_t) HDR_OVERHEAD);
    } else if (strcmp(what, "free") == 0) {
        at[a]->header ^= 1u;
    } else if (strcmp(what, "pfree") == 0) {
        at[a]->header ^= 2u;
    } else if (strcmp(what, "prev") == 0) {
        if (a == 0 || b >= n_at)
            return false;
        at[a]->prev = at[b];
    } else if (strcmp(what, "next_free") == 0) {
        if (!was_free[a] || (b != MAX_INDEX && (b >= n_at || !was_free[b])))
            return false;
        at[a]->next_free = b == MAX_INDEX ? &state.block_null : at[b];
    } else if (strcmp(what, "prev_free") == 0) {
        if (!was_free[a] || (b != MAX_INDEX && b >= n_at))
            return false;
        at[a]->prev_free = b == MAX_INDEX ? &state.block_null : at[b];
    }
    return true;
}

static void do_probe(void)
{
    static tlsf_t saved_state;
    static struct tlsf_block saved[MAX_POKES];
    size_t applied = 0;
    bool null_allocator = false;

    list_blocks();
    saved_state = state;
    for (size_t k = 0; k < n_pokes; k++) {
        size_t a = pokes[k].a;
        if (a > 0 && a < n_at)
            saved[k].prev = at[a]->prev;
        if (a < n_at)
            saved[k].header = at[a]->header;
        if (a < n_at && was_free[a]) {
            saved[k].next_free = at[a]->next_free;
            saved[k].prev_free = at[a]->prev_free;
        }
        if (apply_poke(k, &null_allocator))
            applied++;
    }
    printf("probe %zu\n", applied);
    run_check(null_allocator ? NULL : &state, "ok");
    for (size_t k = n_pokes; k-- > 0;) {
        size_t a = pokes[k].a;
        if (a > 0 && a < n_at)
            at[a]->prev = saved[k].prev;
        if (a < n_at)
            at[a]->header = saved[k].header;
        if (a < n_at && was_free[a]) {
            at[a]->next_free = saved[k].next_free;
            at[a]->prev_free = saved[k].prev_free;
        }
    }
    state = saved_state;
    n_pokes = 0;
}

static void free_existing(size_t slot)
{
    if (slots[slot]) {
        if (!check_buf(slots[slot], slot_bsz[slot], slot_tag[slot]))
            printf("corrupt %zu\n", slot);
        tlsf_free(&state, slots[slot]);
        slots[slot] = NULL;
        slot_bsz[slot] = 0;
    }
}

static void do_dump(void)
{
    run_check(&state, NULL);
    printf("dump fixed=%d size=%zu arena=%td fl=%u\n",
           state.fixed ? 1 : 0, state.size, ptr_off(state.arena), state.fl);
    if (state.size > 0 && state.arena) {
        struct tlsf_block *blk =
            (struct tlsf_block *) ((char *) state.arena - HDR_OVERHEAD);
        size_t steps = 0;
        while (blk_size(blk) != 0 && steps < 8192) {
            int is_free = (blk->header & 1u) ? 1 : 0;
            int prev_free = (blk->header & 2u) ? 1 : 0;
            ptrdiff_t poff = prev_free ? ptr_off(blk_payload(blk->prev)) : -1;
            printf("blk %td %zu %d %d %td\n",
                   ptr_off(blk_payload(blk)), blk_size(blk),
                   is_free, prev_free, poff);
            blk = (struct tlsf_block *) (blk_payload(blk) + blk_size(blk) - HDR_OVERHEAD);
            steps++;
        }
        int sfree = (blk->header & 1u) ? 1 : 0;
        int spfree = (blk->header & 2u) ? 1 : 0;
        ptrdiff_t spoff = spfree ? ptr_off(blk_payload(blk->prev)) : -1;
        printf("sent %td %zu %d %d %td\n",
               ptr_off(blk_payload(blk)), blk_size(blk),
               sfree, spfree, spoff);
    }
    for (uint32_t i = 0; i < _TLSF_FL_COUNT; i++) {
        if (state.sl[i] != 0 || (state.fl & (1U << i)))
            printf("sl %u %u\n", i, state.sl[i]);
    }
    for (uint32_t i = 0; i < _TLSF_FL_COUNT; i++) {
        for (uint32_t j = 0; j < _TLSF_SL_COUNT; j++) {
            struct tlsf_block *cur = state.block[i][j];
            if (!cur || cur == &state.block_null)
                continue;  /* empty; NULL only before the first growth of a dynamic pool */
            printf("bin %u %u", i, j);
            struct tlsf_block *prev = &state.block_null;
            size_t steps = 0;
            while (cur != &state.block_null && steps < 4096) {
                int pok = (cur->prev_free == prev) ? 1 : 0;
                printf(" %td:%zu:%d", ptr_off(blk_payload(cur)),
                       blk_size(cur), pok);
                prev = cur;
                cur = cur->next_free;
                steps++;
            }
            putchar('\n');
        }
    }
}

static void do_verify(void)
{
    uint64_t h = 14695981039346656037ULL;
    size_t live = 0;
    size_t bad = 0;
    for (size_t s = 0; s < MAX_SLOTS; s++) {
        if (!slots[s])
            continue;
        live++;
        if (!check_buf(slots[s], slot_bsz[s], slot_tag[s]))
            bad++;
        const uint8_t *buf = (const uint8_t *) slots[s];
        size_t bsz = slot_bsz[s];
        for (size_t i = 0; i < bsz; i++) {
            h ^= buf[i];
            h *= 1099511628211ULL;
        }
    }
    printf("verify %zu %zu %llu\n", live, bad, (unsigned long long) h);
}

int main(void)
{
    uintptr_t raw = (uintptr_t) raw_backing;
    size_t shift = (BACKING_ALIGN - (raw & (BACKING_ALIGN - 1))) & (BACKING_ALIGN - 1);
    base = raw_backing + shift;

    state = TLSF_INIT;

    char line[256];
    while (fgets(line, sizeof(line), stdin)) {
        if (line[0] == '\n')
            continue;
        if (strncmp(line, "dyn", 3) == 0 && (line[3] == '\n' || line[3] == '\0')) {
            RUNNER_UNPOISON(base, BACKING_BYTES);
            state = TLSF_INIT;
            clear_slots();
            dyn_cur = 0;
            dyn_limit = ARENA_CEIL;
            refuse_count = 0;
            refuse_shrink = false;
            puts("dyn");
        } else if (strncmp(line, "init ", 5) == 0) {
            char *p = line + 5;
            size_t off = (size_t) strtoull(p, &p, 10);
            size_t bytes = (size_t) strtoull(p + 1, NULL, 10);
            size_t usable = tlsf_pool_init(&state, base + off, bytes);
            if (usable > 0) {
                clear_slots();
                dyn_cur = 0;
            }
            printf("init %zu\n", usable);
        } else if (strncmp(line, "setcap ", 7) == 0) {
            dyn_limit = (size_t) strtoull(line + 7, NULL, 10);
            printf("setcap %zu\n", dyn_limit);
        } else if (strncmp(line, "refuse_shrink ", 14) == 0) {
            refuse_shrink = strtoull(line + 14, NULL, 10) != 0;
            printf("refuse_shrink %d\n", refuse_shrink ? 1 : 0);
        } else if (strncmp(line, "refuse ", 7) == 0) {
            refuse_count = (int) strtoull(line + 7, NULL, 10);
            printf("refuse %d\n", refuse_count);
        } else if (strncmp(line, "reset", 5) == 0 && (line[5] == '\n' || line[5] == '\0')) {
            bool was_fixed = state.fixed;
            tlsf_pool_reset(&state);
            if (was_fixed)
                clear_slots();
            puts("reset");
        } else if (strncmp(line, "append_sep ", 11) == 0) {
            size_t sz = (size_t) strtoull(line + 11, NULL, 10);
            size_t added = tlsf_append_pool(&state, separate_buf, sz);
            printf("append_sep %zu\n", added);
        } else if (strncmp(line, "append_end ", 11) == 0) {
            char *p = line + 11;
            size_t delta = (size_t) strtoull(p, &p, 10);
            size_t sz = (size_t) strtoull(p + 1, NULL, 10);
            size_t off = (state.arena ? (size_t) ptr_off(state.arena) + state.size : 0) + delta;
            if (sz < ARENA_CEIL && off + sz > BACKING_BYTES) {
                puts("append_end skip");
            } else {
                size_t added = tlsf_append_pool(&state, base + off, sz);
                printf("append_end %zu\n", added);
            }
        } else if (strncmp(line, "append ", 7) == 0) {
            char *p = line + 7;
            size_t off = (size_t) strtoull(p, &p, 10);
            size_t sz = (size_t) strtoull(p + 1, NULL, 10);
            size_t added = tlsf_append_pool(&state, base + off, sz);
            printf("append %zu\n", added);
        } else if (strncmp(line, "alloc ", 6) == 0) {
            char *p = line + 6;
            size_t slot = (size_t) strtoull(p, &p, 10);
            size_t sz = (size_t) strtoull(p + 1, NULL, 10);
            free_existing(slot);
            void *mem = tlsf_malloc(&state, sz);
            if (!mem) {
                printf("alloc %zu null\n", slot);
            } else {
                size_t usable = tlsf_usable_size(mem);
                fill_slot(slot, mem, usable);
                printf("alloc %zu %td %zu\n", slot, ptr_off(mem), usable);
            }
        } else if (strncmp(line, "calloc ", 7) == 0) {
            char *p = line + 7;
            size_t slot = (size_t) strtoull(p, &p, 10);
            size_t nmemb = (size_t) strtoull(p + 1, &p, 10);
            size_t sz = (size_t) strtoull(p + 1, NULL, 10);
            free_existing(slot);
            void *mem = tlsf_calloc(&state, nmemb, sz);
            if (!mem) {
                printf("calloc %zu null\n", slot);
            } else {
                size_t total = nmemb * sz;
                const uint8_t *buf = (const uint8_t *) mem;
                int zok = 1;
                for (size_t i = 0; i < total; i++) {
                    if (buf[i] != 0) {
                        zok = 0;
                        break;
                    }
                }
                size_t usable = tlsf_usable_size(mem);
                fill_slot(slot, mem, usable);
                printf("calloc %zu %td %zu %d\n", slot, ptr_off(mem), usable, zok);
            }
        } else if (strncmp(line, "aalloc ", 7) == 0) {
            char *p = line + 7;
            size_t slot = (size_t) strtoull(p, &p, 10);
            size_t align = (size_t) strtoull(p + 1, &p, 10);
            size_t sz = (size_t) strtoull(p + 1, NULL, 10);
            free_existing(slot);
            void *mem = tlsf_aalloc(&state, align, sz);
            if (!mem) {
                printf("aalloc %zu null\n", slot);
            } else {
                int aok = (align != 0 && ((uintptr_t) mem % align) == 0) ? 1 : 0;
                size_t usable = tlsf_usable_size(mem);
                fill_slot(slot, mem, usable);
                printf("aalloc %zu %td %zu %d\n", slot, ptr_off(mem), usable, aok);
            }
        } else if (strncmp(line, "realloc ", 8) == 0) {
            char *p = line + 8;
            size_t slot = (size_t) strtoull(p, &p, 10);
            size_t sz = (size_t) strtoull(p + 1, NULL, 10);
            void *old_p = slots[slot];
            size_t old_bsz = slot_bsz[slot];
            uint32_t old_tag = slot_tag[slot];
            if (old_p && !check_buf(old_p, old_bsz, old_tag))
                printf("corrupt_pre %zu\n", slot);
            void *new_p = tlsf_realloc(&state, old_p, sz);
            if (!old_p) {
                if (!new_p) {
                    printf("realloc %zu null\n", slot);
                } else {
                    size_t usable = tlsf_usable_size(new_p);
                    fill_slot(slot, new_p, usable);
                    printf("realloc %zu %td %zu new\n", slot, ptr_off(new_p), usable);
                }
            } else if (sz == 0) {
                if (!new_p) {
                    slots[slot] = NULL;
                    slot_bsz[slot] = 0;
                    printf("realloc %zu freed\n", slot);
                } else {
                    size_t usable = tlsf_usable_size(new_p);
                    fill_slot(slot, new_p, usable);
                    printf("realloc %zu %td %zu unexpected\n", slot, ptr_off(new_p), usable);
                }
            } else if (!new_p) {
                int intact = check_buf(old_p, old_bsz, old_tag) ? 1 : 0;
                printf("realloc %zu fail %d\n", slot, intact);
            } else {
                size_t keep = old_bsz < sz ? old_bsz : sz;
                int pok = check_buf(new_p, keep, old_tag) ? 1 : 0;
                size_t usable = tlsf_usable_size(new_p);
                fill_slot(slot, new_p, usable);
                printf("realloc %zu %td %zu %d\n", slot, ptr_off(new_p), usable, pok);
            }
        } else if (strncmp(line, "free ", 5) == 0) {
            size_t slot = (size_t) strtoull(line + 5, NULL, 10);
            if (!slots[slot]) {
                tlsf_free(&state, NULL);
                printf("free %zu null\n", slot);
            } else {
                bool ok = check_buf(slots[slot], slot_bsz[slot], slot_tag[slot]);
                tlsf_free(&state, slots[slot]);
                slots[slot] = NULL;
                slot_bsz[slot] = 0;
                printf("free %zu %s\n", slot, ok ? "ok" : "corrupt");
            }
        } else if (strncmp(line, "usable ", 7) == 0) {
            size_t slot = (size_t) strtoull(line + 7, NULL, 10);
            printf("usable %zu %zu\n", slot, tlsf_usable_size(slots[slot]));
        } else if (strncmp(line, "check", 5) == 0) {
            run_check(&state, "check ok");
        } else if (strncmp(line, "probe", 5) == 0) {
            do_probe();
        } else if (strncmp(line, "poke_", 5) == 0) {
            char *p = line + 5;
            size_t len = strcspn(p, " \n");
            memcpy(pokes[n_pokes].what, p, len);
            pokes[n_pokes].what[len] = '\0';
            p += len;
            size_t v[3] = {0, 0, 0};
            for (int i = 0; i < 3 && *p == ' '; i++)
                v[i] = (size_t) strtoull(p + 1, &p, 10);
            pokes[n_pokes].a = v[0];
            pokes[n_pokes].b = v[1];
            pokes[n_pokes].c = v[2];
            n_pokes++;
        } else if (strncmp(line, "stats", 5) == 0) {
            tlsf_stats_t st;
            int rc = tlsf_get_stats(&state, &st);
            printf("stats %d %zu %zu %zu %zu %zu %zu\n", rc,
                   st.total_free, st.largest_free, st.total_used,
                   st.block_count, st.free_count, st.overhead);
        } else if (strncmp(line, "verify", 6) == 0) {
            do_verify();
        } else if (strncmp(line, "dump", 4) == 0) {
            do_dump();
        } else if (strncmp(line, "edge_nulls", 10) == 0) {
            tlsf_stats_t st = {7, 7, 7, 7, 7, 7};
            size_t r1 = tlsf_pool_init(NULL, base, 4096);
            size_t r2 = tlsf_pool_init(&state, NULL, 4096);
            size_t r3 = tlsf_append_pool(NULL, base, 4096);
            size_t r4 = tlsf_append_pool(&state, NULL, 4096);
            size_t r5 = tlsf_append_pool(&state, base, 0);
            tlsf_pool_reset(NULL);
            size_t r6 = tlsf_usable_size(NULL);
            int r7 = tlsf_get_stats(NULL, &st);
            tlsf_stats_t untouched = st;
            int r8 = tlsf_get_stats(&state, NULL);
            tlsf_t headless;
            memset(&headless, 0, sizeof(headless));
            headless.size = 64;
            headless.fixed = true;
            size_t r9 = tlsf_append_pool(&headless, separate_buf, 64);
            int r10 = tlsf_get_stats(&headless, &st);
            printf("edge_nulls %zu %zu %zu %zu %zu %zu %d %d %zu %d\n",
                   r1, r2, r3, r4, r5, r6, r7, r8, r9, r10);
            printf("edge_stats %zu %zu %zu %zu %zu %zu / %zu %zu %zu %zu %zu %zu\n",
                   untouched.total_free, untouched.largest_free, untouched.total_used,
                   untouched.block_count, untouched.free_count, untouched.overhead,
                   st.total_free, st.largest_free, st.total_used, st.block_count, st.free_count, st.overhead);
        }
    }
    RUNNER_UNPOISON(base, BACKING_BYTES);
    return 0;
}
