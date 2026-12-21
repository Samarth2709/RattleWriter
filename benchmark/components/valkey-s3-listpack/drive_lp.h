/* Commands `lp ...`: four listpacks, each with a cursor. */
#include "src/listpack.h"

#define LISTPACKS 4
static unsigned char *lists[LISTPACKS]; /* NULL until first used */
static long cursors[LISTPACKS];         /* offset of the entry the cursor is on, 0 for none */
static int slot;                        /* the current listpack */

static unsigned char *lp_slot(int k) {
    if (!lists[k]) lists[k] = lpNew(0);
    return lists[k];
}

/* Print an entry as lpGetValue() and as lpGet() with a buffer give it. */
static void show_entry(unsigned char *p) {
    unsigned int len = 0;
    long long number = 0;
    int64_t n;
    unsigned char text[LP_INTBUF_SIZE], *s = lpGetValue(p, &len, &number);
    if (s) {
        printf("s:");
        show(s, len);
    } else {
        s = lpGet(p, &n, text);
        printf("i:%lld:", number);
        show(s, n);
    }
}

static void show_pair(listpackEntry *e) {
    if (e->sval) {
        printf(" s:");
        show(e->sval, e->slen);
    } else {
        printf(" i:%lld", e->lval);
    }
}

/* Put the cursor on p (or nowhere) and print where it is. */
static void at(unsigned char *p) {
    cursors[slot] = p ? p - lists[slot] : 0;
    if (!p) {
        printf("nil");
    } else {
        printf("@%ld ", cursors[slot]);
        if (*p == 0xff) printf("end");
        else if (lpIsMetadata(p)) printf("meta:%lld", lpGetMetadataValue(p));
        else show_entry(p);
    }
}

static void lp_state(void) {
    printf(" = ");
    show(lists[slot], lpBytes(lists[slot]));
    printf("\n");
}

/* The callback of lpValidateIntegrity: prints what it is given, accepts the first *left entries. */
static int lp_callback(unsigned char *p, unsigned int count, void *left) {
    printf(" %02x/%u", *p, count);
    return (*(long long *)left)-- > 0;
}

static int parse_where(const char *s) {
    return is(s, "before") ? LP_BEFORE : is(s, "after") ? LP_AFTER : LP_REPLACE;
}

static void lp_command(void) {
    const char *op = word[1];
    size_t len = 0;
    unsigned char *lp = lp_slot(slot), *p = cursors[slot] ? lp + cursors[slot] : NULL, *s = NULL;
    /* Commands that change the listpack print `<result> = <bytes>`; the others return before that. */

    if (is(op, "use")) { /* use <k> */
        slot = number(word[2]);
        lp_slot(slot);
        return;
    } else if (is(op, "new")) { /* new <capacity> */
        lpFree(lp);
        lists[slot] = lpNew(number(word[2]));
        at(NULL);
    } else if (is(op, "append") || is(op, "prepend")) { /* append <s> <times> */
        s = bytes(word[2], &len);
        for (long long i = number(word[3]); i > 0; i--)
            lists[slot] = is(op, "append") ? lpAppend(lists[slot], s, len) : lpPrepend(lists[slot], s, len);
        at(NULL);
    } else if (is(op, "appendint") || is(op, "prependint")) { /* appendint <n> <times>: n, n+1, ... */
        for (long long i = 0, n = number(word[2]); i < number(word[3]); i++)
            lists[slot] = is(op, "appendint") ? lpAppendInteger(lists[slot], n + i) : lpPrependInteger(lists[slot], n + i);
        at(NULL);

        /* Moving the cursor. */
    } else if (is(op, "first") || is(op, "last") || is(op, "start")) {
        at(is(op, "first") ? lpFirst(lp) : is(op, "last") ? lpLast(lp) : lpStart(lp));
        printf("\n");
        return;
    } else if (is(op, "next") || is(op, "prev")) { /* from the end marker only backwards */
        if (is(op, "next")) at(p && *p != 0xff ? lpNext(lp, p) : NULL);
        else at(p ? lpPrev(lp, p) : NULL);
        printf("\n");
        return;
    } else if (is(op, "seek")) { /* seek <index> */
        at(lpSeek(lp, number(word[2])));
        printf("\n");
        return;
    } else if (is(op, "meta")) { /* the cursor to the metadata of its entry */
        at(p && *p != 0xff ? lpGetMetadata(lp, p) : NULL);
        printf("\n");
        return;
    } else if (is(op, "find")) { /* find <s> <skip>, from the cursor */
        s = bytes(word[2], &len);
        at(p && *p != 0xff ? lpFind(lp, p, s, len, number(word[3])) : NULL);
        printf("\n");
        zfree(s);
        return;

        /* Changes at the cursor. */
    } else if (is(op, "insert") || is(op, "insertint") || is(op, "insertmeta")) { /* insert <where> <s> */
        int where = parse_where(word[2]), meta = is(op, "insertmeta");
        if (!p || (*p == 0xff && where != LP_BEFORE) || (where == LP_REPLACE && lpIsMetadata(p) != meta)) {
            printf("no\n");
            return;
        }
        if (is(op, "insert")) {
            s = bytes(word[3], &len);
            lists[slot] = where == LP_REPLACE ? lpReplace(lp, &p, s, len) : lpInsertString(lp, s, len, p, where, &p);
        } else if (meta) {
            unsigned char enc[LP_MAX_INT_ENCODING_LEN];
            uint64_t enclen;
            lpEncodeIntegerGetType(number(word[3]), enc, &enclen);
            lists[slot] = lpInsertMetadata(lp, enc, enclen, p, where, &p);
        } else {
            lists[slot] = where == LP_REPLACE ? lpReplaceInteger(lp, &p, number(word[3]))
                                              : lpInsertInteger(lp, number(word[3]), p, where, &p);
        }
        at(p);
    } else if (is(op, "delete") || is(op, "deletefrom")) { /* deletefrom <n>: n entries from the cursor on */
        if (!p || *p == 0xff || (lpIsMetadata(p) && is(op, "deletefrom"))) {
            printf("no\n");
            return;
        }
        if (is(op, "delete") && lpIsMetadata(p)) {
            lists[slot] = lpRemoveMetadata(lp, p);
            p = NULL;
        } else if (is(op, "delete")) {
            lists[slot] = lpDelete(lp, p, &p);
        } else {
            lists[slot] = lpDeleteRangeWithEntry(lp, &p, number(word[2]));
        }
        at(p);

        /* Changes by index and of whole listpacks. */
    } else if (is(op, "deleterange")) { /* deleterange <index> <n> */
        lists[slot] = lpDeleteRange(lp, number(word[2]), strtoull(word[3], NULL, 10));
        at(NULL);
    } else if (is(op, "deletebatch")) { /* deletebatch <first> <step> <n>: the entries at first, first + step, ... */
        unsigned char *ps[1000];
        long long count = 0, i = number(word[2]);
        for (int back = i < 0; count < number(word[4]) && (i < 0) == back && (ps[count] = lpSeek(lp, i)); i += number(word[3])) count++;
        lists[slot] = lpBatchDelete(lp, ps, count);
        at(NULL);
    } else if (is(op, "merge")) { /* merge <i> <j>: both end up in the one lpMerge() keeps */
        int a = number(word[2]), b = number(word[3]);
        lp_slot(a);
        lp_slot(b);
        unsigned char *got = lpMerge(&lists[a], &lists[b]);
        if (!got) {
            printf("no\n");
            return;
        }
        slot = got == lists[a] ? a : b;
        printf("in %d ", slot);
        cursors[a] = cursors[b] = 0;
        at(NULL);
    } else if (is(op, "copy")) { /* copy <i>: into the current one */
        s = lpDup(lp_slot(number(word[2])));
        lpFree(lists[slot]);
        lists[slot] = s;
        s = NULL;
        at(NULL);
    } else if (is(op, "load")) { /* load <metadata allowed> <bytes>: replace the listpack if the bytes are valid */
        s = bytes(word[3], &len);
        int ok = lpValidateIntegrity(s, len, NULL, NULL, number(word[2]));
        if (ok) {
            lpFree(lp);
            lists[slot] = s;
            cursors[slot] = 0;
            s = NULL;
        }
        printf("%d", ok);
    } else {
        /* Questions. */
        if (is(op, "check")) { /* check <metadata allowed> <entries accepted, -1 = no callback> <bytes> */
            long long left = number(word[3]);
            s = bytes(word[4], &len);
            int ok = lpValidateIntegrity(s, len, left < 0 ? NULL : lp_callback, &left, number(word[2]));
            printf("%s%d", left < 0 && number(word[3]) < 0 ? "" : " ", ok);
        } else if (is(op, "scan")) { /* scan <bytes>: lpValidateFirst(), then lpValidateNext() until it stops */
            s = bytes(word[2], &len);
            unsigned char *q = lpValidateFirst(s);
            printf("%ld", q ? (long)(q - s) : -1L);
            while (q) {
                int ok = lpValidateNext(s, &q, len);
                printf(" %d:%ld", ok, q ? (long)(q - s) : -1L);
                if (!ok) break;
            }
        } else if (is(op, "decode")) { /* decode <bytes>: one entry, right or wrong, padded with zeros */
            unsigned char entry[16] = {0};
            int64_t n;
            s = bytes(word[2], &len);
            memcpy(entry, s, len);
            unsigned char *q = lpGet(entry, &n, NULL);
            if (q) printf("s:%ld:%lld", (long)(q - entry), (long long)n);
            else printf("i:%lld", (long long)n);
        } else if (is(op, "info")) {
            printf("length %lu bytes %zu", lpLength(lp), lpBytes(lp));
        } else if (is(op, "estimate")) { /* estimate <n> <times> */
            printf("%zu", lpEstimateBytesRepeatedInteger(number(word[2]), strtoull(word[3], NULL, 10)));
        } else if (is(op, "safe")) { /* safe <bytes to add>, with and without a listpack */
            printf("%d %d", lpSafeToAdd(lp, strtoull(word[2], NULL, 10)), lpSafeToAdd(NULL, strtoull(word[2], NULL, 10)));
        } else if (is(op, "compare")) { /* compare <s> with the entry at the cursor */
            s = bytes(word[2], &len);
            if (p) printf("%u", lpCompare(p, s, len));
            else printf("no");
        } else if (is(op, "dump")) { /* every entry from both ends */
            for (unsigned char *q = lpFirst(lp); q; q = lpNext(lp, q)) {
                show_entry(q);
                unsigned char *m = lpGetMetadata(lp, q);
                if (m) printf("(%lld)", lpGetMetadataValue(m));
                printf(" ");
            }
            printf("|");
            for (unsigned char *q = lpLast(lp); q; q = lpPrev(lp, q)) printf(" %ld", (long)(q - lp));
        } else { /* randompair, randomentries, randompairs, randomunique, randomnext <n> <0 or 1> */
            unsigned int n = number(word[2]), got = n, flag = number(word[3]);
            unsigned long entries = lpLength(lp);
            listpackEntry *a = zcalloc((n + 1) * sizeof(*a)), *b = zcalloc((n + 1) * sizeof(*b));
            if (entries < (is(op, "randomentries") ? 1 : 2)) {
                printf("no");
                got = 0;
            } else if (is(op, "randompair")) {
                got = 1;
                lpRandomPair(lp, entries / 2, a, flag ? b : NULL);
            } else if (is(op, "randomentries")) {
                lpRandomEntries(lp, n, a);
                flag = 0;
            } else if (is(op, "randompairs")) {
                lpRandomPairs(lp, n, a, flag ? b : NULL);
            } else if (is(op, "randomunique")) {
                got = lpRandomPairsUnique(lp, n, a, flag ? b : NULL);
            } else { /* randomnext: the loop the comment above lpNextRandom() gives; flag = even entries only */
                unsigned int index = 0;
                got = 0;
                for (unsigned char *q = lpFirst(lp); (q = lpNextRandom(lp, q, &index, n, flag)); index++) {
                    printf(" %u:", index);
                    show_entry(q);
                    n--;
                    if (!(q = lpNext(lp, q))) break;
                }
            }
            for (unsigned int i = 0; i < got; i++) {
                show_pair(&a[i]);
                if (flag) show_pair(&b[i]);
            }
            zfree(a);
            zfree(b);
        }
        printf("\n");
        zfree(s);
        return;
    }
    zfree(s);
    lp_state();
}

static void lp_end(void) {
    for (int k = 0; k < LISTPACKS; k++)
        if (lists[k]) lpFree(lists[k]);
}
