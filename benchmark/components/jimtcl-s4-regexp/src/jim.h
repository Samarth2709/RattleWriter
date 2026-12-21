/* Minimal shim supplying UCHAR() from jim.h for standalone jimregexp.c. */
#ifndef JIM_H_SHIM
#define JIM_H_SHIM
#define UCHAR(c) ((unsigned char)(c))
#endif
