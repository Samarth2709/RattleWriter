/* Stand-in for valkey's zmalloc.h: the same functions over malloc, with sizes that do not depend on the host's allocator:
 * an allocation is exactly as large as asked for, and the *_usable functions round up the way glibc does:
 * at least 24 bytes, else the next size of the form 16 * k + 8. Running out of memory ends the program. */
#ifndef ZMALLOC_H
#define ZMALLOC_H
#include <stddef.h>

void *zmalloc(size_t size);
void *zcalloc(size_t size);
void *zrealloc(void *ptr, size_t size);
void zfree(void *ptr);
size_t zmalloc_usable_size(const void *ptr); /* as above */
char *zstrdup(const char *s);

void *zmalloc_usable(size_t size, size_t *usable);
void *zrealloc_usable(void *ptr, size_t size, size_t *usable);
#define zmalloc_size(p) zmalloc_usable_size(p)
#define ztrymalloc(size) zmalloc(size)
#define ztrycalloc(size) zcalloc(size)
#define ztryrealloc(ptr, size) zrealloc(ptr, size)
#define ztrymalloc_usable(size, usable) zmalloc_usable(size, usable)
#define ztryrealloc_usable(ptr, size, usable) zrealloc_usable(ptr, size, usable)
#define zfree_with_size(ptr, size) zfree(ptr)
#endif
