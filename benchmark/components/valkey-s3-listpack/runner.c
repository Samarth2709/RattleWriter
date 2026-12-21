/* Runner for valkey-s3-listpack: one command per line, see README.md. The first word picks the data structure. */
#include "common.h"
#include "random.h"
#include "drive_lp.h"

int main(void) {
    size_t cap = 1 << 16, n = 0, got;
    char *in = zmalloc(cap + 1);
    while ((got = fread(in + n, 1, cap - n, stdin)) > 0) {
        n += got;
        if (n == cap) in = zrealloc(in, (cap *= 2) + 1);
    }
    in[n] = '\0';

    for (char *line = in; line < in + n;) {
        char *end = strchr(line, '\n');
        *end = '\0';
        words = 0;
        for (char *s = strtok(line, " "); s; s = strtok(NULL, " ")) word[words++] = s;
        if (is(word[0], "srand")) random_next = (uint64_t)number(word[1]);
        else if (is(word[0], "lp")) lp_command();
        line = end + 1;
    }
    lp_end();
    zfree(in);
    return 0;
}
