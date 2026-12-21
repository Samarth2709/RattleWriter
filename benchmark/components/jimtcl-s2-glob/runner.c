/* Runner for jimtcl-s2-glob. Each input line is either:
 *   g <nocase> <pattern-hex> <string-hex>  -> JimGlobMatch result (0 or 1)
 *   c <flags> <codepoint> <pattern-hex>    -> JimCharsetMatch byte offset, or -1 if NULL
 * Empty byte strings are written as "-". See README.md.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "src/glob.c"

static void *grow(void *p, size_t n)
{
    p = realloc(p, n ? n : 1);
    if (p == NULL) {
        fputs("out of memory\n", stderr);
        exit(2);
    }
    return p;
}

static int hexval(char c)
{
    return c <= '9' ? c - '0' : c - 'a' + 10;
}

static char *decode_hex(const char *s, size_t len, int *out_len)
{
    char *buf;
    size_t i, n;

    if (len == 1 && s[0] == '-') {
        buf = grow(NULL, 1);
        buf[0] = '\0';
        *out_len = 0;
        return buf;
    }
    n = len / 2;
    buf = grow(NULL, n + 1);
    for (i = 0; i < n; i++) {
        buf[i] = (char)(hexval(s[2 * i]) * 16 + hexval(s[2 * i + 1]));
    }
    buf[n] = '\0';
    *out_len = (int)n;
    return buf;
}

int main(void)
{
    char *in = NULL, *line, *end;
    size_t len = 0, cap = 0, got;

    do {
        if (cap - len < 65536) {
            cap = cap * 2 + 65536;
            in = grow(in, cap);
        }
        got = fread(in + len, 1, cap - len, stdin);
        len += got;
    } while (got);

    for (line = in; line < in + len; line = end + 1) {
        char *sp1, *sp2, *sp3;
        end = memchr(line, '\n', in + len - line);
        sp1 = memchr(line, ' ', end - line);
        sp2 = memchr(sp1 + 1, ' ', end - (sp1 + 1));
        sp3 = memchr(sp2 + 1, ' ', end - (sp2 + 1));

        if (line[0] == 'g') {
            int nocase = sp1[1] - '0';
            int plen, slen;
            char *pat = decode_hex(sp2 + 1, sp3 - (sp2 + 1), &plen);
            char *str = decode_hex(sp3 + 1, end - (sp3 + 1), &slen);
            printf("%d\n", JimGlobMatch(pat, plen, str, slen, nocase));
            free(pat);
            free(str);
        }
        else {
            int flags = sp1[1] - '0';
            int cp = 0;
            const char *q;
            int plen;
            char *pat;
            const char *res;
            for (q = sp2 + 1; q < sp3; q++) {
                cp = cp * 10 + (*q - '0');
            }
            pat = decode_hex(sp3 + 1, end - (sp3 + 1), &plen);
            res = JimCharsetMatch(pat, plen, cp, flags);
            printf("%d\n", res ? (int)(res - pat) : -1);
            free(pat);
        }
    }
    free(in);
    return 0;
}
