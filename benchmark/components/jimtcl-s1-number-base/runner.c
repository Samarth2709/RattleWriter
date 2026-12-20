/* Runner for jimtcl-s1-number-base. Each input line is a string in lower-case hex; for each one it prints
 * the three results of JimNumberBase: "<index> <base> <sign>". See README.md. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "src/number_base.c"

static void *grow(void *p, size_t n)
{
    p = realloc(p, n ? n : 1);
    if (p == NULL) {
        fputs("out of memory\n", stderr);
        exit(2);
    }
    return p;
}

static int digit(char c)
{
    return c <= '9' ? c - '0' : c - 'a' + 10;
}

int main(void)
{
    char *in = NULL, *line, *end;
    size_t len = 0, cap = 0, got, i, n;

    do {
        if (cap - len < 65536) {
            cap = cap * 2 + 65536;
            in = grow(in, cap);
        }
        got = fread(in + len, 1, cap - len, stdin);
        len += got;
    } while (got);

    for (line = in; line < in + len; line = end + 1) {
        int base, sign, index;
        char *s;

        end = memchr(line, '\n', in + len - line);
        n = (end - line) / 2;
        s = grow(NULL, n + 1);
        for (i = 0; i < n; i++) {
            s[i] = (char)(digit(line[2 * i]) * 16 + digit(line[2 * i + 1]));
        }
        s[n] = '\0';
        index = JimNumberBase(s, &base, &sign);
        printf("%d %d %d\n", index, base, sign);
        free(s);
    }
    free(in);
    return 0;
}
