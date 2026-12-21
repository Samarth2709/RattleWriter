/* Runner for libyaml-s1-check-utf8. README.md describes the input and the output. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "src/check_utf8.c" /* yaml_check_utf8 is static, so the file is included here */

static void *
xrealloc(void *ptr, size_t size)
{
    ptr = realloc(ptr, size ? size : 1);
    if (!ptr) {
        fprintf(stderr, "out of memory\n");
        exit(2);
    }
    return ptr;
}

static unsigned char *
read_all(size_t *size)
{
    unsigned char *data = NULL;
    size_t length = 0, capacity = 0, got;

    do {
        if (length == capacity) {
            capacity = capacity ? capacity * 2 : 65536;
            data = xrealloc(data, capacity);
        }
        got = fread(data + length, 1, capacity - length, stdin);
        length += got;
    } while (got);

    *size = length;
    return data;
}

static int
digit(unsigned char c)
{
    return c <= '9' ? c - '0' : c - 'a' + 10;
}

int
main(void)
{
    size_t size, line = 0;
    unsigned char *input = read_all(&size);

    while (line < size) {
        unsigned char *newline = memchr(input + line, '\n', size - line);
        size_t end = newline ? (size_t)(newline - input) : size;

        if (end > line) {
            int every_prefix = input[line] == 'p';
            size_t field = line, length, k;
            unsigned char *bytes;

            while (input[field] != ' ') field++;
            field++;
            length = input[field] == '-' ? 0 : (end - field) / 2;

            bytes = xrealloc(NULL, length);
            for (k = 0; k < length; k++)
                bytes[k] = (unsigned char)(digit(input[field + 2*k]) * 16 + digit(input[field + 2*k + 1]));

            if (every_prefix) {
                for (k = 0; k <= length; k++)
                    putchar(yaml_check_utf8(bytes, k) ? '1' : '0');
                putchar('\n');
            }
            else {
                puts(yaml_check_utf8(bytes, length) ? "1" : "0");
            }
            free(bytes);
        }
        line = end + 1;
    }

    free(input);
    return 0;
}
