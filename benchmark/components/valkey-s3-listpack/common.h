/* Shared by the runner's parts: input, byte strings, and the "random" numbers the library draws. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

#include "src/zmalloc.h"

/* The words of the current line. */
static char *word[64];
static int words;

static int is(const char *s, const char *t) {
    return strcmp(s, t) == 0;
}

static long long number(const char *s) {
    return strtoll(s, NULL, 10);
}

static int nibble(char c) {
    return c <= '9' ? c - '0' : c - 'a' + 10;
}

/* A byte string from the script: `-` is empty, else hex parts joined by `+`; `<hex>*<n>` repeats the part n times.
 * The result holds exactly *len bytes and is freed by the caller. */
static unsigned char *bytes(const char *s, size_t *len) {
    size_t n = 0;
    unsigned char *out = zmalloc(1);
    while (*s && *s != '-') {
        size_t unit = strspn(s, "0123456789abcdef") / 2, times = 1;
        const char *hex = s;
        s += unit * 2;
        if (*s == '*') times = strtoull(s + 1, (char **)&s, 10);
        out = zrealloc(out, n + unit * times);
        for (size_t i = 0; i < unit; i++) out[n + i] = (unsigned char)(nibble(hex[2 * i]) * 16 + nibble(hex[2 * i + 1]));
        for (size_t done = unit, k; done < unit * times; done += k) {
            k = done < unit * times - done ? done : unit * times - done;
            memcpy(out + n + done, out + n, k);
        }
        n += unit * times;
        if (*s == '+') s++;
    }
    *len = n;
    return out;
}

/* Continue the checksum h with more bytes. */
static uint64_t checksum(uint64_t h, const void *p, size_t len) {
    const unsigned char *b = p;
    for (size_t i = 0; i < len; i++) h = (h * 257 + b[i] + 1) % 4294967291u;
    return h;
}

/* Print a byte string: `-` if empty, hex up to 256 bytes, else `#<length>:<checksum>`. */
static void show(const void *p, size_t len) {
    const unsigned char *b = p;
    if (len == 0) printf("-");
    if (len > 256) {
        printf("#%zu:%llu", len, (unsigned long long)checksum(0, p, len));
        return;
    }
    for (size_t i = 0; i < len; i++) printf("%02x", b[i]);
}
