# cachetools-s4-full

## What it does

All of `tkem/cachetools` (commit `e1d6511a04d61a819c61691965b5bbdc7511418c`): the caches `Cache`, `FIFOCache`,
`LFUCache`, `LRUCache`, `RRCache`, `TTLCache` and `TLRUCache`; the key functions of `keys.py`; the memoizing
decorators `cached` and `cachedmethod` in every combination of `lock`, `condition` and `info`, with the wrappers
and the method descriptor behind them; and the `functools.lru_cache` look-alikes of `func.py`. `src/` holds the
unmodified package.

The runner reads a script. It keeps four cache slots, four decorated functions and four objects with decorated
methods, and it lets the script decide what the decorated functions do while they run: return a value, raise an
error, call a decorated function again, change a cache, or act as another thread.

## Input format

An ASCII script, one operation per line, fields separated by single spaces. Empty lines are ignored.

**Values** are `<payload>/<size>/<ttl>`, three integers. `none` is printed for a missing value (Python's `None`); it
has size 1 and, for `ttu`, ttl 5.

**Keys and arguments** are literals: an integer; `T` and `F` (booleans); `N` (None); `'word` (a string of letters,
digits and `_`, possibly empty); `@0` to `@3` (the objects below); or a tuple `(a,b,...)`, also `()`, nested at most
three deep. As in Python, `T` equals `1` and `F` equals `0`, also inside tuples: they are the same key. Which of
the two forms a cache reports later follows from which key object each data structure keeps, and is part of the
behaviour under test. Nothing else of different type is equal. Objects are equal only to themselves.

### Cache slots

There are slots `0` to `3`; `use <slot>` selects the current one. Slots start with `LRUCache(0)`, and slot 0 is current.

- `new <kind> <maxsize> <param> <timer> <size mode> <missing mode>`: a new cache in the current slot.
  - kind `base` (`Cache`), `fifo`, `lfu`, `lru`: param and timer are `-`.
  - kind `rr`: param is the `choice` function: `first`, `last`, `mid` (`seq[len(seq) // 2]`), `step` (`seq[n % len(seq)]`, where n is
    the number of calls of this function so far, this one included), `bad` (raises `ValueError`), or `default` (the argument is
    omitted; the runner has replaced `random.choice` by `seq[len(seq) // 3]`). Timer is `-`.
  - kind `ttl`: param is the ttl. Kind `tlru`: param is the `ttu` function: `val` (now + the value's ttl), `abs` (the value's ttl), `key`
    (now + the key if it is an integer, else now + 3).
  - timer: `manual` (a clock that starts at 0 and moves only when told), `auto` (every reading first adds 1), `default` (the
    argument is omitted; the runner has replaced `time.monotonic` by one manual clock shared by all such caches).
  - size mode: `unsized`; `sized` (passes a `getsizeof` that returns the value's size); `subsized` (a subclass overrides
    `getsizeof` with the same function); `subdefault` (that subclass, given `Cache.getsizeof` as the argument, so every size is 1).
  - missing mode: `raise`; `store` (a subclass whose `__missing__` makes the value `<key, or 0 if it is not an integer>/1/5`, tries to store it,
    ignores a `ValueError`, and returns it); `nostore` (the same without storing).
- `new dict`: a plain dictionary in insertion order. Only `set fill get del has len clear state` work on it; others print `na`.
- `set k v`, `fill <first key> <count> v`, `get k` (`cache[k]`), `get1 k`, `getd k v` (`cache.get`), `del k`, `pop k`, `popn k` (default
  `None`), `popd k v`, `popitem`, `setdefault1 k`, `setdefault k v`, `has k`, `len`, `currsize`, `clear`, `sizeof v`: the cache's methods.
  `fill` stops at the first error and prints `error: <Kind> at=<i>`.
- `prop`: the property special to the kind: `cache.ttl`; `cache.ttu(7, 1/2/3, 100)`; `cache.choice([10, 20, 30, 40, 50])`; else `na`.
- `copy <slot>`, `dcopy <slot>`: puts `copy.copy` / `copy.deepcopy` of the current cache in a slot. A deep copy of a timed cache gets its own
  clock, with the same time and number of readings. Callback counters are shared with the copy; objects in keys stay the same objects.
- `walk <mode>`: iterates over the cache and prints the keys. For each key, `read` does nothing; `bump` looks the value up and stores it
  again with its payload xor 1; `add` stores `'w<n>` (n = number of entries printed so far) with value `<n>/1/5`, printing `full` on `ValueError`;
  `del` deletes the key; `clear` clears the cache; `tick` moves the clock by 1 and prints `1` or `0` for `key in cache`; `one` closes the iterator
  after the first key. Only `read` and `bump` work on caches that are not timed (others print `na`).
- Timed caches only (else `na`): `tick <delta>`, `clock <time>` (set the clock), `now` (read the cache's timer), `freeze` and `unfreeze` (enter and leave
  the cache's timer as a context manager; `na` if this slot has no open `freeze`), `expire`, `expireat <time>`.
- `state`: current size, maximum, length and all items, in iteration order. `raw`: size and length without the expiry step, the
  number of calls of the size, choice and ttu functions, and for timed caches `clock=<time>/<readings>`. `drain`: copies the cache and
  pops items from the copy until it is empty.

### Decorated functions

`f0` to `f3` start as `cached(cache of slot i)`. Their keys, locks and caches are fixed when they are made.

- `wrap <f> <key> <lock> <info> [<inner f>]`: decorates with `cached(current cache, ...)`. key: `default` (omitted), `hashkey`, `typedkey`,
  `methodkey`, `typedmethodkey`. lock: `none`, `lock`, `cond` (only `condition`), `both`. info: `info` or `plain`. With an inner function,
  the decorated function is that wrapper as it is now.
- `fwrap <f> <kind> <maxsize> <typed> <param>`: decorates with `func.<kind>_cache` (`fifo lfu lru rr ttl`). maxsize: an integer, `none`, `empty` (omitted), or
  `bare` (used without parentheses). typed: `default` (omitted), `typed`, `untyped`. param: `-` (omitted), a choice function for `rr`, `<ttl>/<manual|auto>` for `ttl`.
- `params <f>`: `cache_parameters()` (`na` for `wrap`). `take <f>`: the function's cache becomes the current slot's cache.

### Objects with decorated methods

- `class <key> <lock> <info>`: defines `Base` with `cachedmethod`s `a`, `b` and `d`, and `Derived(Base)`, which overrides `a` and `d` with other `cachedmethod`s and has the class
  attribute `c = Base.a`. Four new objects replace `@0`, `@1` (`Base`) and `@2`, `@3` (`Derived`). All use the cache in the current slot, and each has its own lock
  and condition. The script starts as if after `class default none plain`. Objects are printed with a serial number that counts all objects made.
- `bind <object> <slot>`: from now on the object's cache is the one that is in that slot now.

### Calls

A target is `f0`; `f0@1` (the function bound to an object, as when it is a class attribute); `@2.a`, `@0.b`, `@3.c`; `s2.a` (`super(Derived, @2).a`); or, for `call` only, `B.a`,
`D.c` (`Base.a`, `Derived.c`: called through the class, so the first argument, or the keyword `this`, is the object).

- `call <target> <arguments>`: positional literals, then `name=literal`. Prints the result.
- `calls <target> <first> <count>`: calls with one integer argument, count times; prints the number of events and the last result.
- `key <target> <arguments>` (`cache_key`), `info <target>` (`cache_info()`, `na` without statistics), `cclear <target>` (`cache_clear()`), `attrs <target>` (the names of
  `cache_lock` and `cache_condition`).
- `do <action>`: queues an action for the next line that is not a `do` line; actions that line does not use are dropped. When a decorated function runs, it takes actions from the
  front of the queue until one ends it, or the queue is empty. Then it returns `<n>/<size>/<ttl>`: n counts the calls of all decorated functions, size is the first
  argument if it is an integer (not a boolean), else 1, and ttl is the keyword argument `t` if it is an integer, else 10. Actions:
  - `ret v`: return this value. `raise <KeyError|ValueError|TypeError|RuntimeError>`.
  - `thread <n>`: from now on, until the line ends, the current thread is n (it is 0 at first). The runner supplies `threading.get_ident`.
  - `call info cclear set get del popitem clear tick bind` with their usual fields. An error leaves the function, unless `try` stands before the operation.
- The condition's `wait()` takes one action from the queue and performs it (`ret` does nothing); with an empty queue it raises `RuntimeError`.

### Wrong uses

`misuse <what>` prints `error: TypeError` for each documented wrong use: `nocache` (`cached(None)`), `notcallable` (`cachedmethod({})`), `notmethod` (on a property), `unnamed` (a descriptor that never
got a name), `unnamedclass` (the same, as `@classmethod` uses it), `starparams`, `noparams` (the object is passed by keyword to a method whose signature names no parameter), `direct` (calling the descriptor), `slots`, `slotsuper` (an object without `__dict__`). `rename a b` gives one descriptor the name `a`, then `b`.

## Output format

Every line except `do` lines and empty lines prints its result on one line. An error prints `error: <KeyError|ValueError|TypeError|RuntimeError>`. If anything was recorded while the line ran, a line
`trace=...` comes first, with the events separated by spaces: `+L<owner>`, `-L<owner>` (lock entered, left), `+C<owner>`, `-C<owner>` (condition entered, left), `wait`, `notify`, the start of a decorated
function with the arguments it received (`f0(1,x=2)`, `B.a@2(1)`), and `[result]` of an operation that was queued with `do` (`[!<Kind>]` for an error caught by `try`). In `fwrap`, the lock is
`L<f>` and the condition `CL<f>`.

Keys are printed as literals. In the keys made by `keys.py`, `#` is the mark between positional and keyword arguments and `<int> <bool> <str> <NoneType> <tuple> <Base> <Derived>` are types.

## Input domain

- At most 100,000 bytes of ASCII and 20,000 lines; integers are canonical decimals within [-2^60, 2^60]; sizes within [-2^62, 2^62]; maxsize in [-2^60, 2^62 - 1]; `tick` within [-2^45, 2^45]. So no sum
  leaves signed 64 bits.
- Words and argument names have at most 20 and 21 characters. Argument names are distinct; `this` is only allowed in calls through a class without positional arguments.
- At most 40 `do` lines in a row, 1,000 `freeze` lines, 5 `wrap` lines with an inner function, and 100 `walk` lines before a `walk add` or `walk bump`.
- At most 50,000 possible insertions (`set setdefault setdefault1 get` count 1, `call` 2, `fill` and `calls` their count), and (insertions + 1) times operations on whole caches (`state drain copy walk` count 1,
  `dcopy` 10) at most 500,000.

`domain.py` is the exact definition.

`TLRUCache` keeps its expiry times in a binary heap. Items that expire at the same time come out of `expire` in the order that CPython's `heapq` (`heappush`, `heappop`, `heapify`) gives, which is fixed by its
documented algorithm and the same in its C and Python versions.

## What is left out

Every `__repr__`; pickling (`__reduce__` of the timer, the wrappers and the descriptor; those that `copy.deepcopy` uses are in); copying of wrappers; the abstract `_TimedCache.expire`; the texts of
error messages; metadata copied by `functools.update_wrapper` (names, docstrings); real threads; timers with values other than integers.
