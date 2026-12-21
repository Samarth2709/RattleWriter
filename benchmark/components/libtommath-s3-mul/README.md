# libtommath-s3-mul

Signed arithmetic from [libtommath](https://github.com/libtom/libtommath) at commit `76f6321`: addition, subtraction, comparison,
single-digit operations, and multiplication and squaring with their choice of kernels: by columns ("comba"), schoolbook, Karatsuba, and cutting
the longer operand into pieces ("balance"). The results of all kernels agree, but their capacities and allocations differ, and both are visible.

## Code under test

`mp_add`, `mp_sub`, `s_mp_add`, `s_mp_sub`, `mp_cmp`, `mp_cmp_mag`, `mp_add_d`, `mp_sub_d`, `mp_mul_d`, `mp_lshd`, `mp_mul`, `s_mp_mul`, `s_mp_mul_comba`, `s_mp_mul_karatsuba`, `s_mp_mul_balance`, `s_mp_sqr`, `s_mp_sqr_comba` and
`s_mp_sqr_karatsuba`, one file each in `src/`. The other files in `src/` are small helpers (`mp_grow`, `mp_clamp`, `mp_copy`, `mp_neg`, `mp_abs`, `mp_cmp_d`, `mp_init*`, `mp_clear*`, `mp_exch`, `mp_zero`,
digit loops, the cutoff variables). All are byte for byte upstream's.

Toom-Cook multiplication and the shortcuts of `mp_mul_d` for powers of two are not compiled in this component, so `MP_HAS(...)` is false for
them and their branches in `mp_mul` and `mp_mul_d` are dead; the larger components have them. The two Toom-Cook fields of `cut` have no effect here.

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
| `cut kmul ksqr tmul tsqr` | sets `MP_MUL_KARATSUBA_CUTOFF`, `MP_SQR_KARATSUBA_CUTOFF`, `MP_MUL_TOOM_CUTOFF`, `MP_SQR_TOOM_CUTOFF` (at the start 80, 120, 350, 400). Prints nothing |
| `add a b c`, `sub a b c` | `mp_add`, `mp_sub` |
| `uadd a b c`, `usub a b c` | `s_mp_add`, `s_mp_sub` (`usub` refuses \|a\| < \|b\|) |
| `cmp a b` | prints the results of `mp_cmp` and `mp_cmp_mag` (-1, 0, 1) |
| `copy a c` | `mp_copy(a, c)` |
| `neg a c`, `abs a c` | `mp_neg`, `mp_abs` |
| `cmpd a digit` | prints the result of `mp_cmp_d` |
| `mul a b c` | `mp_mul(a, b, c)`; `mul a a c` is `mp_sqr` |
| `mullow a b c int` | `s_mp_mul(a, b, c, digs)`: the low `digs` digits of the product |
| `addd a digit c`, `subd a digit c` | `mp_add_d`, `mp_sub_d` |
| `muld a digit c` | `mp_mul_d` |
| `lshd a int` | `mp_lshd`, in place |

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
set 0 123456789abcdef0123
set 1 -fffffff
add 0 1 2
mul 0 1 3
mul 0 0 0
cut 4 4 350 400
set 4 123456701234567012345670123456701234567 5
mul 4 4 5
fail 2
mul 4 4 6
```

gives

```
ok
r2 3 32 + 0 00123456789abbdef0124
ok
r3 4 32 - 0 001234567777777766666210fedd
ok
r0 6 32 + 0 0000014b66dc33f6acdca878385a55a1b72d5b4ac9
ok
r5 11 32 + 0 14b66dafd463eb5f9411690f53bee6bf136c646ea9ad06bee9ff890f2a520b5f6aa48dafaaf71
error: MP_MEM
r6 0 32 + 0 .
```

## Domain

- The operations and field ranges above. Values and results stay below 4,000 digits (112,000 bits), capacities at most 8,000 digits.
- Shift counts are either small enough for that or so large (2,147,483,800 bits, 76,695,850 digits) that upstream returns `MP_OVF`.
- At most 2,000,000 bytes and 20,000 lines, and a bound on the total work of a script, which [domain.py](domain.py) computes from the
  sizes of the operands. `domain.py` is the exact definition.
- Cutoffs of `cut`: at least 4 for Karatsuba, at least 6 for Toom-Cook.
