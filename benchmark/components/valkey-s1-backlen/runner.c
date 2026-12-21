/* Runner for valkey-s1-backlen. One command per input line, one output line per command. See README.md. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "src/backlen.c"

static char *read_input(size_t *len) {
    size_t cap = 65536, n = 0, got;
    char *buf = malloc(cap + 1);
    while (buf && (got = fread(buf + n, 1, cap - n, stdin)) > 0) {
        n += got;
        if (n == cap) buf = realloc(buf, (cap *= 2) + 1);
    }
    if (!buf) {
        fputs("runner: out of memory\n", stderr);
        exit(2);
    }
    buf[n] = '\0';
    *len = n;
    return buf;
}

int main(void) {
    size_t len;
    char *in = read_input(&len), *line = in, *end, *arg;

    while (line < in + len) {
        end = strchr(line, '\n');
        *end = '\0';
        arg = strchr(line, ' ') + 1;
        uint64_t l = strtoull(arg, &arg, 10);
        if (line[0] == 'w') { /* write <l>: the result and the whole 8-byte buffer */
            unsigned char buf[8];
            memset(buf, 0xaa, sizeof(buf));
            printf("%lu ", lpEncodeBacklen(buf, l));
            for (int i = 0; i < 8; i++) printf("%02x", buf[i]);
            printf("\n");
        } else if (line[0] == 's') { /* size <l>: no buffer */
            printf("%lu\n", lpEncodeBacklen(NULL, l));
        } else { /* read <l> <byte> */
            unsigned char first = (unsigned char)strtoull(arg, NULL, 10);
            printf("%lu\n", lpBacklenBytes(l, &first));
        }
        line = end + 1;
    }
    free(in);
    return 0;
}
