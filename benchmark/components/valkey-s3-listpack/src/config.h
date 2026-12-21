/* Stand-in for valkey's config.h: only what the data structures use, the same on every machine.
 * The SIMD switches are off, so that every host runs the portable code. */
#ifndef __CONFIG_H
#define __CONFIG_H
#include <sys/types.h>
#if !defined(BYTE_ORDER) && defined(__BYTE_ORDER__)
#define LITTLE_ENDIAN __ORDER_LITTLE_ENDIAN__
#define BIG_ENDIAN __ORDER_BIG_ENDIAN__
#define BYTE_ORDER __BYTE_ORDER__
#endif
#ifndef likely
#define likely(x) __builtin_expect(!!(x), 1)
#endif
#define unlikely(x) __builtin_expect(!!(x), 0)
#define HAVE_X86_SIMD 0
#define HAVE_ARM_NEON 0
#define ATTRIBUTE_TARGET_SSE2
#define valkey_prefetch(addr) ((void)(addr))
#endif
