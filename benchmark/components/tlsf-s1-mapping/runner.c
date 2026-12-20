/* Runner for tlsf-s1-mapping: prints the bin of every block size given on stdin.
 * See README.md for the input and output format.
 */
#include <stdio.h>
#include <stdlib.h>

#include "src/mapping.c"

_Static_assert(sizeof(size_t) == 8, "this component is defined for 64-bit sizes");

int main(void)
{
    char line[64];
    while (fgets(line, sizeof(line), stdin)) {
        if (line[0] == '\n')
            continue;
        size_t size = (size_t) strtoull(line, NULL, 10);
        uint32_t fl, sl;
        mapping(size, &fl, &sl);
        printf("%u %u %u\n", log2floor(size), fl, sl);
    }
    return 0;
}
