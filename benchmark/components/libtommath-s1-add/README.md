# libtommath-s1-add

`s_mp_add()` from [libtommath](https://github.com/libtom/libtommath) at commit `76f6321`: schoolbook addition of the magnitudes of two
big integers, with carry. It ignores the signs of its inputs and leaves the sign of the output register as it was, except that a
zero result becomes positive.

## Code under test

`src/s_mp_add.c` (the function body). It calls `mp_grow`, `mp_clamp` and `s_mp_zero_digs`, which are shipped whole in `src/` with
`tommath.h` and `tommath_private.h`, byte for byte as upstream has them.

Build configuration, fixed in the build line and the same on every platform:

- `-DMP_32BIT`: a digit (`mp_digit`) is a `uint32_t` that holds 28 bits, a double digit (`mp_word`) is a `uint64_t`.
  So `MP_DIGIT_BIT` = 28, `MP_MASK` = 2^28 - 1, `MP_WARRAY` = 512, `MP_MAX_COMBA` = 256, `MP_DEFAULT_DIGIT_COUNT` = 32,
  `MP_MAX_DIGIT_COUNT` = 76,695,844. Numbers have arbitrary precision; no intermediate value needs more than 64 bits.
- `MP_MALLOC`, `MP_REALLOC`, `MP_CALLOC` and `MP_FREE` are upstream's own hooks. The runner points them at an allocator
  that can be told to fail (`fail` below), so that the error paths can be tested.
- `src/tommath_class.h` is not upstream's file. Upstream generates a header that works out which functions to compile; this one
  simply lists them. `MP_HAS(X)` is true exactly for the functions in that list.
- `MP_USE_MEMOPS`, `MP_LOW_MEM`, `MP_SMALL_STACK_SIZE` and `MP_FIXED_CUTOFFS` are not defined.

## Input

A script, one operation per line, fields separated by single spaces. Empty lines are skipped. The last line may lack its newline.
There are 16 registers, `0` to `15`, each an `mp_int`. At the start every register is zero with room for 32 digits.

Field kinds: `a b c d m n x` are registers; a *digit* is a decimal number from 0 to 2^28 - 1; an *int* is a decimal number, possibly
negative; *bytes* are lower-case hex pairs, or `-` for the empty string. Where the text says "or `-`", a `-` passes `NULL`.

Two fields may name the same register (the same `mp_int` is passed twice), also as input and output, except where noted.
It matters: upstream compares the pointers, for example to choose squaring over multiplication.

| Operation | Meaning |
|---|---|
| `set a value [alloc]` | `a` becomes `value`: an optional `-` and hex digits without leading zeros (`0` for zero). Its capacity is the larger of `alloc` (default 32), the digits needed, and 3. Prints nothing |
| `show a` | prints the register |
| `dump` | prints all 16 registers |
| `fail n` | the `n`-th allocation from now on fails (1 is the next one), later ones succeed again; `fail 0` cancels. Prints nothing |
| `add a b c` | `s_mp_add(a, b, c)` |

## Output

Most operations print a result line, then the registers they were given to write to, in the order of the arguments, also after an error:

```
ok                      or   error: MP_VAL   (the name of the error code)
r<i> <used> <alloc> <sign> <tail> <digits>
```

`used`, `alloc` and the sign (`+` or `-`) are the fields of the `mp_int`. `tail` is the number of non-zero digits stored above `used`,
which upstream keeps at zero. `digits` are the `used` digits, most significant first, seven hex characters each (`.` if there are
none), so for a positive number they read as its value in hex. `alloc` follows from upstream's calls to `mp_grow`, `mp_init`,
`mp_init_size` and `mp_exch` and is part of the result. Other values are printed on a line that starts with `= `, only if the
result was `ok` unless the table says otherwise. An operation whose stated condition does not hold prints `refused` and does nothing.

Every call of an allocation hook (`MP_MALLOC`, `MP_CALLOC`, `MP_REALLOC`) counts for `fail`, also the ones for temporaries inside an
operation; allocations by the runner itself (`set`, `clear`) do not. An allocation that fails makes upstream return `MP_MEM`; what the
output register holds then follows from the code. Memory that upstream would leak cannot be seen.

```
set 0 fffffffffffffff 3
set 1 1
add 0 1 2
add 2 2 2
fail 1
set 3 -5 3
set 4 123456789abcdef0123
add 4 0 3
show 4
```

gives

```
ok
r2 3 32 + 0 000001000000000000000
ok
r2 3 32 + 0 000002000000000000000
error: MP_MEM
r3 1 3 - 0 0000005
r4 3 32 + 0 00123456789abcdef0123
```

## Domain

- The operations and field ranges above. Values and results stay below 4,000 digits (112,000 bits), capacities at most 8,000 digits.
- At most 2,000,000 bytes and 20,000 lines, and a bound on the total work of a script, which [domain.py](domain.py) computes from the
  sizes of the operands. `domain.py` is the exact definition.

