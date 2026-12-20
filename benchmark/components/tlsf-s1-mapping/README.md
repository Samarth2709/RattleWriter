# tlsf-s1-mapping

`mapping()` from [tlsf-bsd](https://github.com/sysprog21/tlsf-bsd) at commit `89d0631`, a two-level
segregated-fit (TLSF) memory allocator. The allocator keeps its free blocks in 32 x 32 bins. `mapping()`
turns a block size into the two indices of its bin: the first level `fl` is a power-of-two class, the
second level `sl` divides that class into 32 equal parts. Sizes below 256 all share `fl` 0 and are divided
linearly, 8 bytes per bin.

## Code under test

`src/mapping.c` is an excerpt of upstream's `src/tlsf.c`: `log2floor()` in its portable form (what upstream
compiles with `TLSF_NO_INTRINSICS`), `mapping()`, and the constants they use. The first lines of the file
are glue that fixes the default 64-bit configuration. The `/*@ ... */` comments are upstream's own Frama-C
contracts, kept as they are. `ASSERT` is compiled out, as in a normal upstream build.

## Input

One block size per line, in decimal. Empty lines are skipped. The last line may lack its newline.

## Output

One line per size: `<log2floor(size)> <fl> <sl>`, in decimal.

```
256
1000
```

gives

```
8 1 0
9 2 30
```

## Domain

Every size is a canonical decimal integer (no sign, no leading zero) from 1 to 549755813887 (2^39 - 1).
That is the range upstream's contract for `mapping()` allows in the default 64-bit build: sizes are 64-bit
(`size_t`), and `FL_MAX` is 39. The input is at most 100,000 bytes. [domain.py](domain.py) is the exact
definition; anything it rejects is never tested.

Two subtractions in `mapping()` wrap below zero for small sizes. Upstream's comments explain why that is
harmless; the wrapped values are 32-bit unsigned.
