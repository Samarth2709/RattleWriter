/* rand() for the library (the build line renames it). `srand <x>` in the script sets the number returned next;
 * after each call x becomes x * 48271 mod 2147483647. */
static uint64_t random_next = 1;

int rw_rand(void) {
    int r = (int)random_next;
    random_next = random_next * 48271 % 2147483647;
    return r;
}
