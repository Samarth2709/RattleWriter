/* Excerpt of jim.c from Jim Tcl (https://github.com/msteveb/jimtcl, commit 6c4d329): JimNumberBase(). */
#include <ctype.h>

/* from jim.h */
#define UCHAR(c) ((unsigned char)(c))

/* Parses the front of a number to determine its sign and base.
 * Returns the index to start parsing according to the given base.
 * Sets *base to zero if *str contains no indicator of its base and
 * to the base (2, 8, 10 or 16) otherwise.
 */
static int JimNumberBase(const char *str, int *base, int *sign)
{
    int i = 0;

    *base = 0;

    while (isspace(UCHAR(str[i]))) {
        i++;
    }

    if (str[i] == '-') {
        *sign = -1;
        i++;
    }
    else {
        if (str[i] == '+') {
            i++;
        }
        *sign = 1;
    }

    if (str[i] != '0') {
        /* no base indicator */
        return 0;
    }

    /* We have 0<x>, so see if we can convert it */
    switch (str[i + 1]) {
        case 'x': case 'X': *base = 16; break;
        case 'o': case 'O': *base = 8; break;
        case 'b': case 'B': *base = 2; break;
        case 'd': case 'D': *base = 10; break;
        default: return 0;
    }
    i += 2;
    /* Ensure that (e.g.) 0x-5 fails to parse */
    if (str[i] != '-' && str[i] != '+' && !isspace(UCHAR(str[i]))) {
        /* Parse according to this base */
        return i;
    }
    /* Parse as default */
    *base = 0;
    return 0;
}
