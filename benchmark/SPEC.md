# Component specification

This is the contract every benchmark component follows. `bench.py validate` enforces the parts that
a machine can check. The benchmark does not depend on any translation engine.

## What a component is

A component is a complete program: code taken from an open-source repository at a pinned commit,
plus a small runner. The runner reads one input from stdin and writes the result to stdout. A
translation is correct on an input when its stdout is byte-for-byte the same as the original's and
it exits with status 0.

Sizes, by non-blank lines of code under test:

| Size | Lines | Typical content |
|---|---|---|
| S1 | 20–50 | one function |
| S2 | 100–300 | a function and its helpers |
| S3 | 300–1,000 | a stateful module |
| S4 | 1,000–3,000 | a subsystem |
| S5 | 3,000–20,000 | a whole codebase, or as much of it as the repository has |

Types: `stateful-engine`, `format-processor`, `rule-engine`, `bit-exact-kernel`.

## Public files

Everything under `components/<id>/` is public and is what an engine receives.

```
components/<id>/
  component.json   metadata (below)
  README.md        what the code does, input and output format, the input domain, what is left out
  domain.py        the input domain as code: in_domain(data: bytes) -> bool
  LICENSE          the upstream license
  src/             the original code
  runner.py | runner.c | runner.rs
  examples/        NNN.in and NNN.out, written by `bench.py record`; never edit by hand
```

The id is `<repo>-s<size>-<short-name>`, lower case, for example `cachetools-s2-lfu`.

### component.json

```json
{
 "id": "cachetools-s2-lfu",
 "repo": "tkem/cachetools",
 "commit": "<full 40-character hash>",
 "upstream_dir": "cachetools",
 "license": "MIT",
 "language": "python",
 "type": "stateful-engine",
 "size": "S2",
 "summary": "One sentence.",
 "domain": "One paragraph: exactly which inputs are in the domain.",
 "scope": [{"path": "src/cachetools/__init__.py", "lines": [[28, 45], [54, 185]]}],
 "provenance": [{"path": "src/cachetools", "upstream": "src/cachetools"}],
 "build": [],
 "run": ["{python}", "runner.py"],
 "timeout_s": 5
}
```

- `scope` lists the code under test. Leave out `lines` for a whole file. Coverage and planted bugs
  are measured on these lines only. Keep code the runner cannot reach out of scope and say so in
  the README.
- `provenance` has one entry for every file or directory under `src/`.
  - `{"path", "upstream"}`: byte-identical to that upstream file or directory.
  - `{"path", "upstream", "excerpt": true, "glue_lines": [[1, 9]], "dedent": 4}`: an excerpt. Every
    non-blank line outside `glue_lines` is an upstream line, in upstream order, with `dedent` leading
    spaces removed. Glue is limited to a header comment, imports or includes, and the least needed to
    make the excerpt stand alone. Never edit a line of upstream logic.
  - `{"path", "upstream": null, "reason": "..."}`: not from upstream (a shim header, a vendored
    dependency). Shims must be as thin as possible.
- `build` is a list of commands run in a copy of the component directory. `run` is the command that
  runs the built program in that copy. Placeholders:
  - `{python}`: the Python interpreter. Python components have `"build": []` and `"run"` starting with `{python}`.
  - `{cc}` and `{cflags}`: the C compiler and the flags for the build variant. Put them first, for
    example `["{cc}", "{cflags}", "-std=c99", "-o", "runner", "runner.c", "src/a.c"]`.
  - `{cargo_flags}` and `{profile}`: for Rust, `["cargo", "build", "{cargo_flags}", "--offline", "--quiet"]`
    and `"run": ["target/{profile}/runner"]`. No dependencies outside the component directory.
- `timeout_s` is the limit for one input. Set it to at least ten times the slowest recorded case
  and never below 5.

## The runner protocol

1. One process handles one input. The input is all of stdin, as bytes. The result is all of stdout.
2. No command-line arguments, environment variables, files, network, clock, randomness or threads.
   Where upstream takes a clock or a random source as a parameter, the runner passes a
   deterministic one that the input controls.
3. Every in-domain input ends with exit status 0. An error the original reports is a result: the
   runner prints it as `error: <Kind>` on its own line, where `<Kind>` is the exception class or
   error code, plus position fields when upstream defines them. A fixed message string in the
   code under test may be printed when it is what tells error causes apart. Never print text from the
   platform or the language runtime, addresses, timings or anything else that is not a function of the input.
4. Output must make state visible. After operations that change state, print enough to tell a
   correct port from a subtly wrong one: sizes, order, contents, internal counters that upstream
   exposes. Prefer a `dump` operation that prints the whole observable state, and call it often.
5. Text formats are simple: one operation per line, fields separated by single spaces, integers in
   decimal, byte strings in hex when they are not plain printable text. The runner should be trivial
   to port; the difficulty belongs in `src/`.
6. Python runners read `sys.stdin.buffer` and write `sys.stdout.buffer`. They never print a `dict`
   or `set` whose order depends on hashing, a float without a fixed format, an object `repr` with an
   address, or `repr` of a type whose format is a Python detail.
7. Python runners put the work in a function `main()`, called under `if __name__ == "__main__":`, with every
   import at the top of the file. The tool loads a runner once and forks it per input when it needs
   thousands of runs; the official recording starts a new process for every input.
8. C runners check every allocation and never read uninitialised memory. Rust runners do not catch
   panics; a panic is out of domain.

## The input domain

`domain.py` defines exactly which inputs are in the domain; the README says the same in words. It is
public, uses only the standard library, does not import the original, and has one entry point,
`in_domain(data: bytes) -> bool`. Hidden cases come only from the domain: `record` refuses anything
`domain.py` rejects. The other direction holds too: the original must handle every input
`domain.py` accepts, cleanly and identically under every build. `bench.py fuzz` tests that with
random variations of the hidden cases, and an input that breaks the original means `domain.py` is wrong.

A score must reflect translation errors and nothing else, so the domain avoids anything a faithful
port could fail on for reasons that are not about the code under test:

- Integers stay within signed 64 bits, in inputs and in every intermediate value, unless
  arbitrary-precision arithmetic is the point of the component. Say so in the README.
- No floating point unless the component is about it. Where it is, print with a fixed, documented format.
- No dependence on the host: recursion limits, memory exhaustion, pointer values, hash order,
  word size, endianness, locale, time zone.
- For C, an input on which the original has undefined behaviour is out of domain, and `domain.py` has
  the rule that excludes it (for example a length limit). `bench.py record` runs every input under
  AddressSanitizer and UndefinedBehaviorSanitizer and drops the ones that fail; a dropped input is a
  hole in `domain.py`. Only when no reasonable rule can describe the bad inputs may up to 2% be
  dropped, with the reason under `"dropped"` in `waivers.json`.
- Sizes have stated limits, and the limits are generous. Large inputs are in the domain on purpose: a
  port with a fixed capacity, a fixed buffer or a shallow nesting limit is a wrong port.
- Where upstream's behaviour on malformed input is defined (a parser returning an error), malformed
  inputs are in the domain and are tested heavily. Where the runner's own script format is
  malformed, the input is out of domain.

## Hidden files

These live outside the public repository, one directory per component, and are never shown to an engine.

```
<private>/<id>/
  gen.py            the generator
  cases.jsonl       hidden cases (written by `bench.py record`)
  lock.json         hashes of the cases, the generator and the public files
  dropped.jsonl     generated inputs the original rejected, with the reason
  unreachable.json  in-scope lines no in-domain input can execute: [{"path", "lines": [[a, b]], "reason"}]
  equivalent.json   planted bugs that cannot change behaviour: [{"path", "line", "col", "old", "new", "reason"}]
  faults.json       translation mistakes written by hand: [{"name", "why", "edits": [{"path", "old", "new"}]}]
  found.jsonl       inputs `bench.py fuzz --survivors` found; they are added to the generated ones
  waivers.json      optional: {"cases": "reason"} or {"dropped": "reason"}
  invariants.md     what the original guarantees (for the invariant audit)
  notes.md          the edge-case checklist and anything a maintainer needs to know
  coverage.json, mutation.json, faults_result.json, validation.json, *_cache.json   written by the tool
```

### gen.py

```python
def generate():
    yield "edge:empty-input", b""
    yield "example", "set 1 2\n"
    yield "random:long", make_script(rng)
```

- `generate()` yields `(tags, data)`. `tags` is a comma-separated string or a list. `data` is
  `bytes` or `str`.
- It is deterministic: fixed seeds, no clock, no reliance on hash order. `COMPONENT_DIR` and
  `PRIVATE_DIR` are set as module globals before it runs, so it can read fixture files.
- Tags name the reason a case exists: `edge:<what>` for hand-written boundary cases, `upstream:<file>`
  for cases taken from upstream's own tests, `random:<family>` for generated ones, `malformed:<how>`
  for invalid input the original must reject, `scale:<what>` for large inputs, `mutant:<what>` for a
  case added to catch a planted bug. Scores count the share of tags with no failing case, so one tag
  stands for one kind of behaviour.
- 10 to 40 cases carry the tag `example`. They become the public `examples/` and are excluded from
  the hidden set. Choose ones that show the format and the common behaviour, not the hard edges.

### What "thorough" means here

The hidden set must show how well a translation was done. It is finished when all of these hold.
`bench.py validate` checks each one that a machine can check.

1. **Enough cases.** At least 2,000 (S1), 3,000 (S2), 4,000 (S3), 5,000 (S4, S5).
2. **Every line.** Every in-scope line is executed by some hidden case, or is listed in
   `unreachable.json` with a reason that explains why no in-domain input can reach it.
   Drive branch coverage to 100% as well, and list any branch you cannot take in `notes.md`.
3. **Planted bugs.** `bench.py mutate` makes one small change at a time to the original: an operator, a
   constant off by one in either direction, a character, a string, a condition negated, a statement or an
   early exit removed. It uses 300 places chosen at random, or all of them if there are fewer, and at least
   95% must make some hidden case fail. A change that only makes cases run out of time counts as missed: after the first timeout, every other case gets a quick run, for up to two minutes, to look for a wrong output.
   Changes listed in `equivalent.json`, with an argument that they cannot change any output, do not count.
   Components finished under the first version of this rule keep their result: 100% of every possible
   place, with timeouts counted as caught.
4. **Translation mistakes.** `faults.json` holds realistic mistakes a translator could make, written
   by hand from a close reading of the code: at least 10 (S1), 20 (S2), 30 (S3), 40 (S4), 50 (S5).
   `bench.py faults` applies each one to the original. All must be caught, except at most two that are
   listed in `known_misses.json` (`name` and `reason`).
5. **Every edge.** `notes.md` has a checklist built by reading the code, not by guessing: every
   branch, every boundary value (0, 1, maximum, one past, negative, empty, single element, full),
   every error path, every state transition, every interaction between features. Each item names the
   tag that covers it.
6. **Scale.** `scale:*` cases push every size the domain allows: many elements, long values, deep
   nesting, long operation sequences.
7. **Upstream's own tests.** Every upstream test and fixture that fits the runner is converted into a case.
8. **A sound domain.** Random in-domain variations of the cases never break the original.
9. **Deterministic.** The original reproduces every recorded output under every build variant: C at
   `-O2`, `-O0` and with sanitizers, and on Linux also with a second compiler and with the
   uninitialised-memory checker; Python under three hash seeds; Rust in release and debug. Outputs are
   recorded again on x86-64 Linux, in separate processes, and must match.
10. **Faithful source.** `src/` matches the pinned upstream commit, checked file by file.

## Commands

```
bench.py list                       components and their state
bench.py run <id> < input           run the original on one input
bench.py record <id> --tags         generate inputs, record outputs, write examples and the lock
bench.py coverage <id> --branches   lines and branches the hidden cases do not reach
bench.py mutate <id> --minutes 8    planted bugs the hidden cases do not catch; run again to continue
bench.py fuzz <id> --survivors      test domain.py with random variations, and hunt for inputs that
                                    catch surviving planted bugs (saved to found.jsonl)
bench.py faults <id>                translation mistakes the hidden cases do not catch
bench.py validate <id> -v           every acceptance check
bench.py score <id> --cmd '<prog>'  run a candidate on the hidden cases
bench.py report <score files>       components that pass every hidden test, by repository and size
bench.py witness <id> --input f --cmd '<prog>'   confirm a claimed divergence on one input
bench.py export <id> --dest <dir>   copy the public files
bench.py manifest                   write manifest.json, the public hashes of everything frozen
```

`RW_PRIVATE` names the hidden directory, `RW_UPSTREAM` the directory of pinned upstream clones and
`RW_WORK` the scratch build area. `RW_FRESH=1` starts a new process for every run and ignores all
caches; the official recording and validation use it.
