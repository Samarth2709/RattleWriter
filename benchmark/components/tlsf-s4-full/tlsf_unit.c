/* Compiles the unmodified src/tlsf.c for the runner. The one seam: tlsf_check() reports a broken invariant with
 * fprintf(stderr, ...) and abort(). Here both go to the runner, which prints the failure as a result and goes on.
 */
#include <stdio.h>
#include <stdlib.h>

void on_check_message(const char *msg);
_Noreturn void on_check_abort(void);

#undef fprintf
#undef abort
#define fprintf(stream, format, msg, condition) on_check_message(msg)
#define abort() on_check_abort()

#include "src/tlsf.c"
