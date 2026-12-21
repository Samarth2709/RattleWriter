/* Excerpt of src/listpack.c from valkey: the writer and the reader of the "backlen" field, the
 * length of a listpack entry stored after the entry in groups of seven bits. Both functions are
 * unchanged. The includes and the macro below come from the files listpack.c includes. */
#include <stddef.h>
#include <stdint.h>
#define unlikely(x) __builtin_expect(!!(x), 0)

/* Store a reverse-encoded variable length field, representing the length
 * of the previous element of size 'l', in the target buffer 'buf'.
 * The function returns the number of bytes used to encode it, from
 * 1 to 5. If 'buf' is NULL the function just returns the number of bytes
 * needed in order to encode the backlen.
 *
 * l equal to 16383, 2097151 or 268435455 is encoded in one byte more than it
 * strictly needs, its leading group of seven bits being zero. That is wasteful
 * but deliberate: it is the only form every version and every external reader
 * of the format accepts, so it is what we keep writing. Readers must handle
 * both widths, see lpBacklenBytes(). */
static inline unsigned long lpEncodeBacklen(unsigned char *buf, uint64_t l) {
    if (l <= 127) {
        if (buf) buf[0] = l;
        return 1;
    } else if (l < 16383) {
        if (buf) {
            buf[0] = l >> 7;
            buf[1] = (l & 127) | 128;
        }
        return 2;
    } else if (l < 2097151) {
        if (buf) {
            buf[0] = l >> 14;
            buf[1] = ((l >> 7) & 127) | 128;
            buf[2] = (l & 127) | 128;
        }
        return 3;
    } else if (l < 268435455) {
        if (buf) {
            buf[0] = l >> 21;
            buf[1] = ((l >> 14) & 127) | 128;
            buf[2] = ((l >> 7) & 127) | 128;
            buf[3] = (l & 127) | 128;
        }
        return 4;
    } else {
        if (buf) {
            buf[0] = l >> 28;
            buf[1] = ((l >> 21) & 127) | 128;
            buf[2] = ((l >> 14) & 127) | 128;
            buf[3] = ((l >> 7) & 127) | 128;
            buf[4] = (l & 127) | 128;
        }
        return 5;
    }
}

/* Return the number of bytes occupied by the backlen field of an entry whose
 * encoded length, header plus data and backlen excluded, is 'l'. 'backlen'
 * must point at the first byte of that field, the byte right after the entry
 * data.
 *
 * The listpack spec describes the backlen bytes ambiguously as
 *
 *     From 0 to 127: 1 byte
 *     From 128 to 16383: 2 bytes
 *     From 16383 to 2097151: 3 bytes
 *     From 2097151 to 268435455: 4 bytes
 *     From 268435455 to 34359738367: 5 bytes
 *
 * This is ambiguous for 16383, 2097151 and 268435455 so if 'l' is one of these,
 * we detect in which of the two ways it's encoded. The first byte tells them
 * apart, since it is zero only in the wider form. (We can't simply read the
 * backlen from start to end, because it can only be read backwards.) */
static inline unsigned long lpBacklenBytes(uint64_t l, const unsigned char *backlen) {
    unsigned long bytes = lpEncodeBacklen(NULL, l);
    if (unlikely(l == 16383 || l == 2097151 || l == 268435455) && backlen[0] != 0) bytes--;
    return bytes;
}
