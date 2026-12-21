/* Runner for jimtcl-s4-regexp. Each newline-terminated input line is one command:
 *   m <cflags> <eflags> <nmatch> <pat-hex> <str-hex>   compile and match once
 *   a <cflags> <eflags> <pat-hex> <str-hex>            compile and find all non-overlapping matches
 *   e <errcode> <bufsize>                              call jim_regerror(errcode, NULL, buf, bufsize)
 * Empty strings are written as "-". See README.md.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "jimregexp.h"
#include "utf8.h"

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

static int parse_int(const char *s, const char *end)
{
    int neg = 0, v = 0;
    if (s < end && *s == '-') {
        neg = 1;
        s++;
    }
    while (s < end) {
        v = v * 10 + (*s - '0');
        s++;
    }
    return neg ? -v : v;
}

static void do_match(const char *line, const char *end)
{
    const char *p1 = line + 2;
    const char *sp1 = memchr(p1, ' ', (size_t)(end - p1));
    const char *sp2 = memchr(sp1 + 1, ' ', (size_t)(end - (sp1 + 1)));
    const char *sp3 = memchr(sp2 + 1, ' ', (size_t)(end - (sp2 + 1)));
    const char *sp4 = memchr(sp3 + 1, ' ', (size_t)(end - (sp3 + 1)));
    int cflags = parse_int(p1, sp1);
    int eflags = parse_int(sp1 + 1, sp2);
    int nmatch = parse_int(sp2 + 1, sp3);
    int plen, slen, rc, i;
    char *pat = decode_hex(sp3 + 1, (size_t)(sp4 - (sp3 + 1)), &plen);
    char *str = decode_hex(sp4 + 1, (size_t)(end - (sp4 + 1)), &slen);
    regex_t re;

    rc = jim_regcomp(&re, pat, cflags);
    if (rc != REG_NOERROR) {
        char errbuf[128];
        jim_regerror(rc, &re, errbuf, sizeof(errbuf));
        printf("comp %d %s\n", rc, errbuf);
        jim_regfree(&re);
        free(pat);
        free(str);
        return;
    }

    {
        regmatch_t *pm = grow(NULL, (size_t)nmatch * sizeof(regmatch_t));
        rc = jim_regexec(&re, str, (size_t)nmatch, pm, eflags);
        printf("exec %d %d", rc, re.re_nsub);
        if (rc == REG_NOERROR) {
            for (i = 0; i < nmatch; i++) {
                printf(" %d:%d", pm[i].rm_so, pm[i].rm_eo);
            }
        }
        putchar('\n');
        free(pm);
    }
    jim_regfree(&re);
    free(pat);
    free(str);
}

static void do_all(const char *line, const char *end)
{
    const char *p1 = line + 2;
    const char *sp1 = memchr(p1, ' ', (size_t)(end - p1));
    const char *sp2 = memchr(sp1 + 1, ' ', (size_t)(end - (sp1 + 1)));
    const char *sp3 = memchr(sp2 + 1, ' ', (size_t)(end - (sp2 + 1)));
    int cflags = parse_int(p1, sp1);
    int eflags = parse_int(sp1 + 1, sp2);
    int plen, slen, rc, count = 0;
    char *pat = decode_hex(sp2 + 1, (size_t)(sp3 - (sp2 + 1)), &plen);
    char *str = decode_hex(sp3 + 1, (size_t)(end - (sp3 + 1)), &slen);
    regex_t re;
    const char *cur;
    int cur_eflags;

    rc = jim_regcomp(&re, pat, cflags);
    if (rc != REG_NOERROR) {
        char errbuf[128];
        jim_regerror(rc, &re, errbuf, sizeof(errbuf));
        printf("comp %d %s\n", rc, errbuf);
        jim_regfree(&re);
        free(pat);
        free(str);
        return;
    }

    printf("all %d", re.re_nsub);
    cur = str;
    cur_eflags = eflags;
    while (count < 1000) {
        regmatch_t pm[16];
        size_t nm = (size_t)(re.re_nsub + 1);
        size_t i;
        if (nm > 16) nm = 16;
        rc = jim_regexec(&re, cur, nm, pm, cur_eflags);
        if (rc != REG_NOERROR) {
            break;
        }
        {
            int base = (int)(cur - str);
            printf(" [");
            for (i = 0; i < nm; i++) {
                if (i) putchar(',');
                if (pm[i].rm_so < 0) {
                    printf("-1:-1");
                }
                else {
                    printf("%d:%d", base + pm[i].rm_so, base + pm[i].rm_eo);
                }
            }
            putchar(']');
        }
        count++;
        cur_eflags = eflags | REG_NOTBOL;
        if (pm[0].rm_eo > 0) {
            cur += pm[0].rm_eo;
        }
        else if (*cur) {
            int dummy;
            cur += utf8_tounicode(cur, &dummy);
        }
        else {
            break;
        }
    }
    putchar('\n');
    jim_regfree(&re);
    free(pat);
    free(str);
}

static void do_err(const char *line, const char *end)
{
    const char *p1 = line + 2;
    const char *sp1 = memchr(p1, ' ', (size_t)(end - p1));
    int code = parse_int(p1, sp1);
    int bsz = parse_int(sp1 + 1, end);
    char buf[128];
    size_t n;
    memset(buf, 0, sizeof(buf));
    n = jim_regerror(code, NULL, buf, (size_t)bsz);
    printf("err %zu %s\n", n, bsz > 0 ? buf : "");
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
        char cmd = line[0];
        end = memchr(line, '\n', (size_t)(in + len - line));
        if (cmd == 'm') {
            do_match(line, end);
        }
        else if (cmd == 'a') {
            do_all(line, end);
        }
        else if (cmd == 'e') {
            do_err(line, end);
        }
    }
    free(in);
    return 0;
}
