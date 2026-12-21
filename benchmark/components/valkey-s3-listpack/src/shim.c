/* Stand-in for valkey's zmalloc.c and for the two functions behind assert() and panic(). */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "zmalloc.h"
#include "serverassert.h"

/* The size is kept in the 16 bytes before the block. New memory is filled with AB, so that nothing depends on old contents,
 * and 16 bytes of CD after the block show writes past its end. */
#define PREFIX 16
#define GUARD 16

static void check_guard(const char *block) {
    size_t size = *(const size_t *)block;
    for (int i = 0; i < GUARD; i++) {
        if ((unsigned char)block[PREFIX + size + i] != 0xCD) {
            fputs("write past the end of a block\n", stderr);
            exit(3);
        }
    }
}

static void *finish(void *block, size_t size) {
    if (!block) {
        fputs("out of memory\n", stderr);
        exit(2);
    }
    *(size_t *)block = size;
    memset((char *)block + PREFIX + size, 0xCD, GUARD);
    return (char *)block + PREFIX;
}

void *zmalloc(size_t size) {
    void *block = malloc(size + PREFIX + GUARD);
    if (block) memset(block, 0xAB, size + PREFIX);
    return finish(block, size);
}

void *zcalloc(size_t size) {
    return finish(calloc(1, size + PREFIX + GUARD), size);
}

void *zrealloc(void *ptr, size_t size) {
    size_t old = ptr ? zmalloc_usable_size(ptr) : 0;
    if (ptr) check_guard((char *)ptr - PREFIX);
    char *block = realloc(ptr ? (char *)ptr - PREFIX : NULL, size + PREFIX + GUARD);
    if (block && size > old) memset(block + PREFIX + old, 0xAB, size - old);
    return finish(block, size);
}

void zfree(void *ptr) {
    if (!ptr) return;
    check_guard((char *)ptr - PREFIX);
    free((char *)ptr - PREFIX);
}

size_t zmalloc_usable_size(const void *ptr) {
    return *(const size_t *)((const char *)ptr - PREFIX);
}

char *zstrdup(const char *s) {
    size_t n = strlen(s) + 1;
    return memcpy(zmalloc(n), s, n);
}

/* As much as glibc's malloc gives for a request of this size. */
static size_t usable_size(size_t size) {
    return size <= 24 ? 24 : (size + 7) / 16 * 16 + 8;
}

void *zmalloc_usable(size_t size, size_t *usable) {
    size = usable_size(size);
    if (usable) *usable = size;
    return zmalloc(size);
}

void *zrealloc_usable(void *ptr, size_t size, size_t *usable) {
    size = usable_size(size);
    if (usable) *usable = size;
    return zrealloc(ptr, size);
}

void _serverAssert(const char *estr, const char *file, int line) {
    fprintf(stderr, "assertion failed: %s (%s:%d)\n", estr, file, line);
    exit(3);
}

void _serverPanic(const char *file, int line, const char *msg, ...) {
    fprintf(stderr, "panic: %s (%s:%d)\n", msg, file, line);
    exit(3);
}
