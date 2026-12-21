/* Runner for libtommath-s3-mul. Reads a script from stdin, one operation per line, and drives a
 * bank of 16 big integers. See README.md for the input and output format. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "src/mp_abs.c"
#include "src/mp_add.c"
#include "src/mp_add_d.c"
#include "src/mp_clamp.c"
#include "src/mp_clear.c"
#include "src/mp_clear_multi.c"
#include "src/mp_cmp.c"
#include "src/mp_cmp_d.c"
#include "src/mp_cmp_mag.c"
#include "src/mp_copy.c"
#include "src/mp_cutoffs.c"
#include "src/mp_exch.c"
#include "src/mp_grow.c"
#include "src/mp_init.c"
#include "src/mp_init_multi.c"
#include "src/mp_init_size.c"
#include "src/mp_lshd.c"
#include "src/mp_mul.c"
#include "src/mp_mul_d.c"
#include "src/mp_neg.c"
#include "src/mp_sub.c"
#include "src/mp_sub_d.c"
#include "src/mp_zero.c"
#include "src/s_mp_add.c"
#include "src/s_mp_copy_digs.c"
#include "src/s_mp_mul.c"
#include "src/s_mp_mul_balance.c"
#include "src/s_mp_mul_comba.c"
#include "src/s_mp_mul_karatsuba.c"
#include "src/s_mp_sqr.c"
#include "src/s_mp_sqr_comba.c"
#include "src/s_mp_sqr_karatsuba.c"
#include "src/s_mp_sub.c"
#include "src/s_mp_zero_digs.c"

_Static_assert(MP_DIGIT_BIT == 28, "this component is defined for 28-bit digits");

#define NREG 16
#define MAXTOK 10

static mp_int reg[NREG];
static char *tok[MAXTOK];
static int ntok;

/* ---- the allocator behind MP_MALLOC, MP_CALLOC, MP_REALLOC and MP_FREE ---- */

static long fail_in = 0; /* 0: never fail; n: the n-th allocation from now fails */

static int out_of_memory(void)
{
    return fail_in > 0 && --fail_in == 0;
}

void *rw_malloc(size_t size) { return out_of_memory() ? NULL : malloc(size); }
void *rw_calloc(size_t n, size_t size) { return out_of_memory() ? NULL : calloc(n, size); }
void rw_free(void *mem, size_t size) { (void)size; free(mem); }
void *rw_realloc(void *mem, size_t oldsize, size_t newsize)
{
    (void)oldsize;
    return out_of_memory() ? NULL : realloc(mem, newsize);
}

static void die(const char *why)
{
    fprintf(stderr, "runner: %s\n", why);
    exit(3);
}

static void *must(void *p)
{
    if (p == NULL) die("out of memory");
    return p;
}

/* Named in a branch of mp_mul that never runs here. An unoptimized build still wants to link it. */
mp_err s_mp_sqr_toom(const mp_int *a, mp_int *c)
{
    (void)a;
    (void)c;
    die("not compiled");
    return MP_ERR;
}

/* ---- registers ---- */

/* An empty number with room for `alloc` digits. Does not count as an allocation. */
static void fresh(mp_int *a, int alloc)
{
    long saved = fail_in;
    fail_in = 0;
    a->used = a->alloc = 0;
    a->sign = MP_ZPOS;
    a->dp = NULL;
    if (mp_grow(a, alloc) != MP_OKAY) die("out of memory");
    fail_in = saved;
}

static int hexval(int c) { return c <= '9' ? c - '0' : c - 'a' + 10; }

/* Value of a register from text: an optional '-' and lower-case hex digits. */
static void load(mp_int *a, const char *s, int alloc)
{
    int neg = *s == '-', len, used, i;
    if (neg) s++;
    len = (int)strlen(s);
    used = (len == 1 && *s == '0') ? 0 : (len + 6) / 7;
    if (alloc < used) alloc = used;
    if (alloc < 3) alloc = 3;
    free(a->dp);
    fresh(a, alloc);
    for (i = 0; i < len && used > 0; i++) {
        int k = len - 1 - i;
        a->dp[k / 7] |= (mp_digit)hexval(s[i]) << (4 * (k % 7));
    }
    a->used = used;
    a->sign = neg ? MP_NEG : MP_ZPOS;
}

/* r<i> <used> <alloc> <sign> <non-zero digits above used> <digits, most significant first> */
static void show(int i)
{
    const mp_int *a = &reg[i];
    int k, tail = 0;
    for (k = a->used; k < a->alloc; k++) tail += a->dp[k] != 0;
    printf("r%d %d %d %c %d ", i, a->used, a->alloc, a->sign == MP_NEG ? '-' : '+', tail);
    if (a->used == 0) printf(".");
    for (k = a->used; k-- > 0;) printf("%07x", (unsigned)a->dp[k]);
    printf("\n");
}

static const char *err_name(mp_err err)
{
    switch (err) {
    case MP_OKAY: return "MP_OKAY";
    case MP_ERR: return "MP_ERR";
    case MP_MEM: return "MP_MEM";
    case MP_VAL: return "MP_VAL";
    case MP_ITER: return "MP_ITER";
    case MP_BUF: return "MP_BUF";
    case MP_OVF: return "MP_OVF";
    }
    return "?";
}

static void status(mp_err err)
{
    if (err == MP_OKAY) printf("ok\n");
    else printf("error: %s\n", err_name(err));
}

/* Prints the result code and then the output registers (-1: none). */
static void done(mp_err err, int r1, int r2, int r3)
{
    status(err);
    if (r1 >= 0) show(r1);
    if (r2 >= 0) show(r2);
    if (r3 >= 0) show(r3);
}

/* ---- arguments ---- */

static long long num(int i) { return strtoll(tok[i], NULL, 10); }
static int in(int i) { return (int)num(i); }
static int ri(int i) { return strcmp(tok[i], "-") == 0 ? -1 : in(i); } /* register index, "-" is none */
static mp_int *R(int i) { return ri(i) < 0 ? NULL : &reg[ri(i)]; }
static int is(const char *name) { return strcmp(tok[0], name) == 0; }
static void refused(void) { printf("refused\n"); }

static void run(void)
{
    if (is("set")) {
        load(R(1), tok[2], ntok > 3 ? in(3) : 32);
    } else if (is("show")) {
        show(in(1));
    } else if (is("dump")) {
        for (int i = 0; i < NREG; i++) show(i);
    } else if (is("fail")) {
        fail_in = (long)num(1);
    } else if (is("cut")) {
        MP_MUL_KARATSUBA_CUTOFF = in(1);
        MP_SQR_KARATSUBA_CUTOFF = in(2);
        MP_MUL_TOOM_CUTOFF = in(3);
        MP_SQR_TOOM_CUTOFF = in(4);
    } else if (is("add")) {
        done(mp_add(R(1), R(2), R(3)), ri(3), -1, -1);
    } else if (is("sub")) {
        done(mp_sub(R(1), R(2), R(3)), ri(3), -1, -1);
    } else if (is("uadd")) {
        done(s_mp_add(R(1), R(2), R(3)), ri(3), -1, -1);
    } else if (is("usub")) {
        if (mp_cmp_mag(R(1), R(2)) == MP_LT) refused();
        else done(s_mp_sub(R(1), R(2), R(3)), ri(3), -1, -1);
    } else if (is("cmp")) {
        printf("= %d %d\n", (int)mp_cmp(R(1), R(2)), (int)mp_cmp_mag(R(1), R(2)));
    } else if (is("cmpd")) {
        printf("= %d\n", (int)mp_cmp_d(R(1), (mp_digit)num(2)));
    } else if (is("copy")) {
        done(mp_copy(R(1), R(2)), ri(2), -1, -1);
    } else if (is("neg")) {
        done(mp_neg(R(1), R(2)), ri(2), -1, -1);
    } else if (is("abs")) {
        done(mp_abs(R(1), R(2)), ri(2), -1, -1);
    } else if (is("mul")) {
        done(mp_mul(R(1), R(2), R(3)), ri(3), -1, -1);
    } else if (is("mullow")) {
        done(s_mp_mul(R(1), R(2), R(3), in(4)), ri(3), -1, -1);
    } else if (is("addd")) {
        done(mp_add_d(R(1), (mp_digit)num(2), R(3)), ri(3), -1, -1);
    } else if (is("subd")) {
        done(mp_sub_d(R(1), (mp_digit)num(2), R(3)), ri(3), -1, -1);
    } else if (is("muld")) {
        done(mp_mul_d(R(1), (mp_digit)num(2), R(3)), ri(3), -1, -1);
    } else if (is("lshd")) {
        done(mp_lshd(R(1), in(2)), ri(1), -1, -1);
    } else {
        die("unknown operation");
    }
}

static char *read_all(void)
{
    size_t size = 0, room = 1 << 16, got;
    char *text = must(malloc(room));
    while ((got = fread(text + size, 1, room - size - 1, stdin)) > 0) {
        size += got;
        if (room - size - 1 == 0) text = must(realloc(text, room *= 2));
    }
    text[size] = '\0';
    return text;
}

int main(void)
{
    char *text = read_all(), *line = text;
    for (int i = 0; i < NREG; i++) fresh(&reg[i], 32);
    while (*line != '\0') {
        char *next = line + strcspn(line, "\n"), *s = line;
        if (*next == '\n') *next++ = '\0';
        for (ntok = 0; ntok < MAXTOK && *s != '\0';) {
            tok[ntok++] = s;
            s += strcspn(s, " ");
            if (*s == ' ') *s++ = '\0';
        }
        if (ntok > 0) run();
        line = next;
    }
    for (int i = 0; i < NREG; i++) free(reg[i].dp);
    free(text);
    return 0;
}
