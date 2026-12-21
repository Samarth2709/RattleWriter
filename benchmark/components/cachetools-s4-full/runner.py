"""Runner for cachetools-s4-full: drives the whole package from a script on stdin.

See README.md for the input and output format.
"""
import copy
import os
import random
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))


class FakeTimer:
    """A clock the script controls; in auto mode every reading moves it forward by one."""

    def __init__(self, auto=False):
        self.auto = auto
        self.time = 0
        self.calls = 0

    def __call__(self):
        self.calls += 1
        if self.auto:
            self.time += 1
        return self.time

    def tick(self, delta):
        self.time += delta

    def __deepcopy__(self, memo):
        dup = FakeTimer(self.auto)
        dup.time, dup.calls = self.time, self.calls
        return dup


DEFAULT_CLOCK = FakeTimer()


def default_choice(seq):
    return seq[len(seq) // 3]


# cachetools binds time.monotonic and random.choice as default arguments when it is imported.
_real = time.monotonic, random.choice
time.monotonic, random.choice = DEFAULT_CLOCK, default_choice
import cachetools  # noqa: E402
import cachetools.func  # noqa: E402
from cachetools import keys  # noqa: E402
time.monotonic, random.choice = _real

KINDS = {
    "base": cachetools.Cache, "fifo": cachetools.FIFOCache, "lfu": cachetools.LFUCache, "lru": cachetools.LRUCache,
    "rr": cachetools.RRCache, "ttl": cachetools.TTLCache, "tlru": cachetools.TLRUCache,
}
KEYS = {"hashkey": keys.hashkey, "typedkey": keys.typedkey, "methodkey": keys.methodkey, "typedmethodkey": keys.typedmethodkey}
FUNC = {
    "fifo": cachetools.func.fifo_cache, "lfu": cachetools.func.lfu_cache, "lru": cachetools.func.lru_cache,
    "rr": cachetools.func.rr_cache, "ttl": cachetools.func.ttl_cache,
}
ERRORS = {"KeyError": KeyError, "ValueError": ValueError, "TypeError": TypeError, "RuntimeError": RuntimeError}
DICT_OPS = {"set", "fill", "get", "del", "has", "len", "clear", "state"}
TIMED_OPS = {"tick", "clock", "now", "freeze", "unfreeze", "expire", "expireat"}

trace = []      # events of the current line
queue = []      # actions for the wrapped functions, from `do` lines
thread = [0]    # what threading.get_ident() returns
calls = [0]     # calls of wrapped functions so far


class Lock:
    """Records entering and leaving."""

    def __init__(self, name):
        self.name = name

    def __enter__(self):
        trace.append("+" + self.name)

    def __exit__(self, *exc):
        trace.append("-" + self.name)


class Condition(Lock):
    def wait(self):
        trace.append("wait")
        if not queue:
            raise RuntimeError("deadlock")
        act(queue.pop(0))

    def notify_all(self):
        trace.append("notify")


# ---------------------------------------------------------------- literals and values

def parse_lit(text):
    value, end = _lit(text, 0)
    if end != len(text):
        raise SystemExit("bad literal: " + text)
    return value


def _lit(text, i):
    if text[i] == "(":
        items = []
        i += 1
        while text[i] != ")":
            item, i = _lit(text, i)
            items.append(item)
            if text[i] == ",":
                i += 1
        return tuple(items), i + 1
    j = i
    while j < len(text) and text[j] not in ",)":
        j += 1
    word = text[i:j]
    if word[0] == "'":
        return word[1:], j
    if word[0] == "@":
        return machine.objects[int(word[1:])], j
    return {"T": True, "F": False, "N": None}[word] if word in ("T", "F", "N") else int(word), j


def fmt(v):
    if v is None:
        return "N"
    if v is True:
        return "T"
    if v is False:
        return "F"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, str):
        return "'" + v
    if isinstance(v, tuple):
        return "(" + ",".join(map(fmt, v)) + ")"
    if v is keys._HashedTuple:
        return "#"
    if isinstance(v, type):
        return "<%s>" % v.__name__
    return "@%d" % v.serial


def parse_val(text):
    p, s, t = text.split("/")
    return (int(p), int(s), int(t))


def fmt_val(v):
    return "none" if v is None else "%d/%d/%d" % v


def parse_args(parts):
    args, kwargs = [], {}
    for part in parts:
        name, eq, lit = part.partition("=")
        if eq:
            kwargs[name] = parse_lit(lit)
        else:
            args.append(parse_lit(part))
    return args, kwargs


def fmt_args(args, kwargs):
    return "(" + ",".join([fmt(a) for a in args] + ["%s=%s" % (k, fmt(v)) for k, v in kwargs.items()]) + ")"


# ---------------------------------------------------------------- the wrapped functions

def invoke(name, args, kwargs):
    """The body of every wrapped function: run queued actions, then return a value."""
    calls[0] += 1
    trace.append(name + fmt_args(args, kwargs))
    number = calls[0]
    while queue:
        parts = queue.pop(0)
        if parts[0] == "ret":
            return parse_val(parts[1])
        act(parts)
    size = args[0] if args and type(args[0]) is int else 1
    ttl = kwargs["t"] if type(kwargs.get("t")) is int else 10
    return (number, size, ttl)


def act(parts):
    if parts[0] == "ret":
        return
    if parts[0] == "raise":
        raise ERRORS[parts[1]]("from the script")
    if parts[0] == "thread":
        thread[0] = int(parts[1])
        return
    if parts[0] == "try":
        try:
            text = machine.run(parts[1:])
        except tuple(ERRORS.values()) as exc:
            text = "!" + type(exc).__name__
    else:
        text = machine.run(parts)
    trace.append("[%s]" % text)


def make_function(name):
    def function(*args, **kwargs):
        return invoke(name, args, kwargs)
    return function


def make_method(name):
    def method(this, *args, **kwargs):
        return invoke("%s@%d" % (name, this.serial), args, kwargs)
    return method


class Handle:
    """An object with cached methods. Copying a cache keeps the objects in its keys."""

    def __init__(self, serial, slot):
        self.serial = serial
        self.slot = slot
        self.lock = Lock("L@%d" % serial)
        self.cond = Condition("C@%d" % serial)

    def __deepcopy__(self, memo):
        return self


def slot_cache(obj):
    return obj.slot.cache


def lock_options(mode, lock, cond):
    options = {}
    if mode in ("lock", "both"):
        options["lock"] = lock
    if mode in ("cond", "both"):
        options["condition"] = cond
    return options


# ---------------------------------------------------------------- caches

class Slot:
    """A cache with its kind and the counters of the callbacks passed to it."""

    def __init__(self, cache, kind, counts=None):
        self.cache = cache
        self.kind = kind
        self.counts = counts or {"size": 0, "choice": 0, "ttu": 0}
        self.depth = 0  # of `freeze`


def make_choice(name, counts):
    if name == "default":
        return default_choice

    def choice(seq):
        counts["choice"] += 1
        if name == "first":
            return seq[0]
        if name == "last":
            return seq[-1]
        if name == "mid":
            return seq[len(seq) // 2]
        if name == "step":
            return seq[counts["choice"] % len(seq)]
        raise ValueError("bad choice")
    return choice


def make_ttu(name, counts):
    def ttu(key, value, now):
        counts["ttu"] += 1
        own = 5 if value is None else value[2]
        if name == "val":
            return now + own
        if name == "abs":
            return own
        return now + (key if type(key) is int else 3)
    return ttu


def make_cache(kind, maxsize, param, timer, size_mode, missing_mode):
    counts = {"size": 0, "choice": 0, "ttu": 0}

    def measure(value):
        counts["size"] += 1
        return 1 if value is None else value[1]

    def missing(self, key):
        value = (key if type(key) is int else 0, 1, 5)
        if missing_mode == "store":
            try:
                self[key] = value
            except ValueError:
                pass
        return value

    attrs = {}
    if size_mode in ("subsized", "subdefault"):
        attrs["getsizeof"] = staticmethod(measure)
    if missing_mode != "raise":
        attrs["__missing__"] = missing
    options = {}
    if size_mode == "sized":
        options["getsizeof"] = measure
    elif size_mode == "subdefault":
        options["getsizeof"] = cachetools.Cache.getsizeof
    if kind == "rr":
        if param != "default":
            options["choice"] = make_choice(param, counts)
    elif kind == "ttl":
        options["ttl"] = int(param)
    elif kind == "tlru":
        options["ttu"] = make_ttu(param, counts)
    if timer in ("manual", "auto"):
        options["timer"] = FakeTimer(timer == "auto")
    cls = type("Custom", (KINDS[kind],), attrs) if attrs else KINDS[kind]
    return Slot(cls(maxsize, **options), kind, counts)


def fmt_items(items):
    return ",".join("%s:%s" % (fmt(k), fmt_val(v)) for k, v in items)


class Machine:
    def __init__(self):
        self.slots = [Slot(cachetools.LRUCache(0), "lru") for _ in range(4)]
        self.cur = 0
        self.functions = [None] * 4  # [wrapper, slot, has info, made by func.py]
        for i in range(4):
            self.cur = i
            self.op_wrap("f%d" % i, "default", "none", "plain")
        self.cur = 0
        self.serials = 0
        self.op_class("default", "none", "plain")

    def run(self, parts):
        """Run one operation and return its output."""
        op = parts[0]
        kind = self.slots[self.cur].kind
        if op in TIMED_OPS and kind not in ("ttl", "tlru"):
            return "na"
        if kind == "dict" and op not in DICT_OPS and hasattr(self, "c_" + op):
            return "na"
        if hasattr(self, "c_" + op):  # an operation on the current cache
            return getattr(self, "c_" + op)(self.slots[self.cur].cache, *parts[1:])
        return getattr(self, "op_" + op)(*parts[1:])

    # ---- operations on the current cache

    def c_set(self, cache, key, value):
        cache[parse_lit(key)] = parse_val(value)
        return "ok"

    def c_fill(self, cache, start, count, value):
        for i in range(int(count)):
            try:
                cache[int(start) + i] = parse_val(value)
            except (KeyError, ValueError) as exc:
                return "error: %s at=%d" % (type(exc).__name__, i)
        return "ok"

    def c_get(self, cache, key):
        return fmt_val(cache[parse_lit(key)])

    def c_get1(self, cache, key):
        return fmt_val(cache.get(parse_lit(key)))

    def c_getd(self, cache, key, value):
        return fmt_val(cache.get(parse_lit(key), parse_val(value)))

    def c_del(self, cache, key):
        del cache[parse_lit(key)]
        return "ok"

    def c_pop(self, cache, key):
        return fmt_val(cache.pop(parse_lit(key)))

    def c_popn(self, cache, key):
        return fmt_val(cache.pop(parse_lit(key), None))

    def c_popd(self, cache, key, value):
        return fmt_val(cache.pop(parse_lit(key), parse_val(value)))

    def c_popitem(self, cache):
        return fmt_items([cache.popitem()])

    def c_setdefault1(self, cache, key):
        return fmt_val(cache.setdefault(parse_lit(key)))

    def c_setdefault(self, cache, key, value):
        return fmt_val(cache.setdefault(parse_lit(key), parse_val(value)))

    def c_has(self, cache, key):
        return "1" if parse_lit(key) in cache else "0"

    def c_len(self, cache):
        return str(len(cache))

    def c_currsize(self, cache):
        return str(cache.currsize)

    def c_clear(self, cache):
        cache.clear()
        return "ok"

    def c_sizeof(self, cache, value):
        return str(cache.getsizeof(parse_val(value)))

    def c_prop(self, cache):
        """The property that is special to this kind of cache."""
        kind = self.slots[self.cur].kind
        if kind == "ttl":
            return "ttl=%d" % cache.ttl
        if kind == "tlru":
            return "ttu=%d" % cache.ttu(7, (1, 2, 3), 100)
        if kind == "rr":
            return "choice=%d" % cache.choice([10, 20, 30, 40, 50])
        return "na"

    def c_tick(self, cache, delta):
        cache.timer.tick(int(delta))
        return "t=%d" % cache.timer.time

    def c_clock(self, cache, now):
        cache.timer.tick(int(now) - cache.timer.time)
        return "t=%d" % cache.timer.time

    def c_now(self, cache):
        return "now=%d clock=%d" % (cache.timer(), cache.timer.time)

    def c_freeze(self, cache):
        self.slots[self.cur].depth += 1
        return "frozen=%d" % cache.timer.__enter__()

    def c_unfreeze(self, cache):
        if self.slots[self.cur].depth == 0:
            return "na"
        self.slots[self.cur].depth -= 1
        cache.timer.__exit__(None, None, None)
        return "now=%d" % cache.timer()

    def c_expire(self, cache):
        return "expired=" + fmt_items(cache.expire())

    def c_expireat(self, cache, now):
        return "expired=" + fmt_items(cache.expire(int(now)))

    def c_copy(self, cache, slot):
        old = self.slots[self.cur]
        self.slots[int(slot)] = Slot(copy.copy(cache), old.kind, old.counts)
        return "ok"

    def c_dcopy(self, cache, slot):
        old = self.slots[self.cur]
        self.slots[int(slot)] = Slot(copy.deepcopy(cache), old.kind, old.counts)
        return "ok"

    def c_walk(self, cache, mode):
        timed = self.slots[self.cur].kind in ("ttl", "tlru")
        if mode not in ("read", "bump") and not timed:
            return "na"
        seen = []
        iterator = iter(cache)
        for key in iterator:
            seen.append(fmt(key))
            if mode == "bump":
                value = cache[key]
                cache[key] = None if value is None else (value[0] ^ 1, value[1], value[2])
            elif mode == "add":
                try:
                    cache["w%d" % len(seen)] = (len(seen), 1, 5)
                except ValueError:
                    seen.append("full")
            elif mode == "del":
                del cache[key]
            elif mode == "clear":
                cache.clear()
            elif mode == "tick":
                cache.timer.tick(1)
                seen.append("1" if key in cache else "0")
            elif mode == "one":
                iterator.close()
                break
        return "walk=" + ",".join(seen)

    def c_state(self, cache):
        """Everything that can be seen without using the cache through its own lookup."""
        if self.slots[self.cur].kind == "dict":
            return "size=- max=- len=%d items=%s" % (len(cache), fmt_items(cache.items()))
        items = fmt_items([(k, cachetools.Cache.__getitem__(cache, k)) for k in cache])
        maxsize = "none" if cache.maxsize is None else "%d" % cache.maxsize
        return "size=%d max=%s len=%d items=%s" % (cache.currsize, maxsize, len(cache), items)

    def c_raw(self, cache):
        """Sizes without the expiry step of the timed caches, and the callback counters."""
        counts = self.slots[self.cur].counts
        text = "size=%d len=%d calls=%d/%d/%d" % (
            cachetools.Cache.currsize.fget(cache), cachetools.Cache.__len__(cache),
            counts["size"], counts["choice"], counts["ttu"])
        if self.slots[self.cur].kind in ("ttl", "tlru"):
            text += " clock=%d/%d" % (cache.timer.time, cache.timer.calls)
        return text

    def c_drain(self, cache):
        dup = copy.copy(cache)
        items = []
        while True:
            try:
                items.append(dup.popitem())
            except KeyError:
                return "drain=" + fmt_items(items)

    # ---- slots

    def op_use(self, slot):
        self.cur = int(slot)
        return "ok"

    def op_new(self, kind, maxsize="0", param="-", timer="-", size_mode="unsized", missing_mode="raise"):
        if kind == "dict":
            self.slots[self.cur] = Slot({}, "dict")
        else:
            self.slots[self.cur] = make_cache(kind, int(maxsize), param, timer, size_mode, missing_mode)
        return "ok"

    # ---- decorators

    def op_wrap(self, name, key, lock, info, inner=None):
        slot = self.slots[self.cur]
        function = self.functions[int(inner[1])][0] if inner else make_function(name)
        options = lock_options(lock, Lock("L" + name), Condition("C" + name))
        if key != "default":
            options["key"] = KEYS[key]
        if info == "info":
            options["info"] = True
        wrapper = cachetools.cached(slot.cache, **options)(function)
        self.functions[int(name[1])] = (wrapper, slot, info == "info", False)
        return "ok"

    def op_fwrap(self, name, kind, maxsize, typed, param):
        counts = {"size": 0, "choice": 0, "ttu": 0}
        cachetools.func.RLock = lambda: Lock("L" + name)
        cachetools.func.Condition = lambda lock: Condition("C" + lock.name)
        options = {}
        if maxsize == "none":
            options["maxsize"] = None
        elif maxsize not in ("bare", "empty"):
            options["maxsize"] = int(maxsize)
        if typed != "default":
            options["typed"] = typed == "typed"
        if kind == "rr" and param != "-":
            options["choice"] = make_choice(param, counts)
        if kind == "ttl" and param != "-":
            ttl, timer = param.split("/")
            options["ttl"] = int(ttl)
            options["timer"] = FakeTimer(timer == "auto")
        function = make_function(name)
        if maxsize == "bare":
            wrapper = FUNC[kind](function)
        else:
            wrapper = FUNC[kind](**options)(function)
        slot = Slot(wrapper.cache, "dict" if type(wrapper.cache) is dict else kind, counts)
        self.functions[int(name[1])] = (wrapper, slot, True, True)
        return "ok"

    def op_take(self, name):
        wrapper, slot = self.functions[int(name[1])][:2]
        if wrapper.cache is not slot.cache:
            raise SystemExit("the wrapper lost its cache")
        self.slots[self.cur] = slot
        return "ok"

    def op_params(self, name):
        wrapper, _, _, from_func = self.functions[int(name[1])]
        if not from_func:
            return "na"
        p = wrapper.cache_parameters()
        return "maxsize=%s typed=%d" % ("none" if p["maxsize"] is None else p["maxsize"], p["typed"])

    def op_class(self, key, lock, info):
        options = lock_options(lock, lambda obj: obj.lock, lambda obj: obj.cond)
        if key != "default":
            options["key"] = KEYS[key]
        if info == "info":
            options["info"] = True
        cached = cachetools.cachedmethod(slot_cache, **options)
        self.base = type("Base", (Handle,), {"a": cached(make_method("B.a")), "b": cached(make_method("B.b")),
                                                "d": cached(make_method("B.d"))})
        self.derived = type("Derived", (self.base,), {"a": cached(make_method("D.a")), "c": self.base.a, "d": cached(make_method("D.d"))})
        self.method_info = info == "info"
        self.objects = []
        for cls in (self.base, self.base, self.derived, self.derived):
            self.objects.append(cls(self.serials, self.slots[self.cur]))
            self.serials += 1
        return "ok"

    def op_bind(self, obj, slot):
        parse_lit(obj).slot = self.slots[int(slot)]
        return "ok"

    def target(self, name):
        """The callable a target names, and whether it keeps hit and miss counts."""
        if name[0] == "f":
            wrapper, _, info, _ = self.functions[int(name[1])]
            return (wrapper.__get__(parse_lit(name[2:]), object) if len(name) > 2 else wrapper), info
        owner, method = name.split(".")
        if owner[0] == "@":
            return getattr(parse_lit(owner), method), self.method_info
        if owner[0] == "s":
            return getattr(super(self.derived, self.objects[int(owner[1])]), method), self.method_info
        return getattr(self.base if owner == "B" else self.derived, method), False

    def op_call(self, name, *parts):
        args, kwargs = parse_args(parts)
        return fmt_val(self.target(name)[0](*args, **kwargs))

    def op_calls(self, name, start, count):
        function = self.target(name)[0]
        before = len(trace)
        value = None
        for i in range(int(count)):
            value = function(int(start) + i)
        text = "events=%d last=%s" % (len(trace) - before, fmt_val(value))
        del trace[before:]
        return text

    def op_key(self, name, *parts):
        args, kwargs = parse_args(parts)
        return fmt(self.target(name)[0].cache_key(*args, **kwargs))

    def op_info(self, name):
        wrapper, info = self.target(name)
        if not info:
            return "na"
        i = wrapper.cache_info()
        return "hits=%d misses=%d max=%s cur=%d" % (i.hits, i.misses, "none" if i.maxsize is None else i.maxsize, i.currsize)

    def op_cclear(self, name):
        self.target(name)[0].cache_clear()
        return "ok"

    def op_attrs(self, name):
        wrapper = self.target(name)[0]
        lock, cond = wrapper.cache_lock, wrapper.cache_condition
        return "lock=%s cond=%s" % (lock.name if lock else "none", cond.name if cond else "none")

    # ---- wrong uses of the decorators

    def op_misuse(self, what):
        function = make_method("X")
        cached = cachetools.cachedmethod(slot_cache)
        if what == "nocache":
            cachetools.cached(None)
        elif what == "notcallable":
            cachetools.cachedmethod({})
        elif what == "notmethod":
            cached(property(function))
        elif what == "unnamed":
            cached(function).__get__(self.objects[0], self.base)
        elif what == "unnamedclass":  # what @classmethod did before Python 3.13
            cached(function).__get__(self.base, type)
        elif what in ("starparams", "noparams"):  # methods without a parameter that a keyword could name
            function = (lambda *args, **kwargs: None) if what == "starparams" else (lambda: None)
            type("Odd", (Handle,), {"m": cached(function)}).m(this=self.objects[0])
        elif what == "direct":
            self.base.__dict__["a"](self.objects[0])
        elif what in ("slots", "slotsuper"):
            first = type("First", (), {"__slots__": ("slot",), "m": cached(function)})
            second = type("Second", (first,), {"__slots__": (), "m": cached(function)})
            obj = second()
            obj.slot = self.slots[self.cur]
            (obj if what == "slots" else super(second, obj)).m
        return "ok"

    def op_rename(self, first, second):
        descriptor = cachetools.cachedmethod(slot_cache)(make_method("X"))
        descriptor.__set_name__(self.base, first)
        descriptor.__set_name__(self.base, second)
        return "ok"


def run_script(lines):
    global machine
    machine = Machine()
    out = []
    for line in lines:
        if not line:
            continue
        parts = line.split(" ")
        if parts[0] == "do":
            queue.append(parts[1:])
            continue
        try:
            text = machine.run(parts)
        except tuple(ERRORS.values()) as exc:
            text = "error: " + type(exc).__name__
        if trace:
            out.append("trace=" + " ".join(trace))
        out.append(text)
        del trace[:], queue[:]
        thread[0] = 0
    return "\n".join(out) + "\n"


def main():
    lines = sys.stdin.buffer.read().decode("ascii").split("\n")
    real = threading.get_ident
    threading.get_ident = lambda: thread[0]  # the wrappers look it up when they are created
    try:
        text = run_script(lines)
    finally:
        threading.get_ident = real
    sys.stdout.buffer.write(text.encode("ascii"))


if __name__ == "__main__":
    main()
