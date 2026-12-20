"""Runner for cachetools-s2-policies: drives Cache, FIFOCache, LRUCache, and RRCache from stdin.

See README.md for the input and output format.
"""
import copy
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from cachetools import Cache, FIFOCache, LRUCache, RRCache  # noqa: E402

KINDS = {"base": Cache, "fifo": FIFOCache, "lru": LRUCache, "rr": RRCache}


def _choice_first(seq):
    return seq[0]


def _choice_last(seq):
    return seq[-1]


def _choice_mid(seq):
    return seq[len(seq) // 2]


def _choice_bad(seq):
    raise ValueError("bad choice")


CHOICES = {
    "first": _choice_first,
    "last": _choice_last,
    "mid": _choice_mid,
    "min": min,
    "max": max,
    "bad": _choice_bad,
    "default": random.choice,
}
CHOICE_NAMES = {fn: name for name, fn in CHOICES.items()}


def parse_val(text):
    p, s = text.split("/")
    return (int(p), int(s))


def fmt_val(v):
    if v is None:
        return "none"
    return "%d/%d" % (v[0], v[1])


def make_cache(kind, maxsize, size_mode, missing_mode, choice_mode, counter):
    base_cls = KINDS[kind]

    def measure(value):
        counter[0] += 1
        return 1 if value is None else value[1]

    attrs = {}
    if size_mode in ("subsized", "subdefault"):
        attrs["getsizeof"] = staticmethod(measure)
    if missing_mode == "store":
        def _missing_store(self, key):
            val = (key, key)
            try:
                self[key] = val
            except ValueError:
                pass
            return val
        attrs["__missing__"] = _missing_store
    elif missing_mode == "nostore":
        def _missing_nostore(self, key):
            return (key, 0)
        attrs["__missing__"] = _missing_nostore

    cls = type("Sub" + base_cls.__name__, (base_cls,), attrs) if attrs else base_cls

    kwargs = {}
    if size_mode == "sized":
        kwargs["getsizeof"] = measure
    elif size_mode == "subdefault":
        kwargs["getsizeof"] = Cache.getsizeof

    if kind == "rr":
        if choice_mode != "default":
            kwargs["choice"] = CHOICES[choice_mode]
    return cls(maxsize, **kwargs)


def main():
    lines = sys.stdin.buffer.read().decode("ascii").split("\n")
    counter = [0]
    saved_counter = [0]
    cache = FIFOCache(0)
    saved = FIFOCache(0)
    out = []
    for line in lines:
        if not line:
            continue
        parts = line.split(" ")
        op = parts[0]
        try:
            if op == "new":
                kind = parts[1]
                maxsize = int(parts[2])
                size_mode = parts[3]
                missing_mode = parts[4]
                choice_mode = parts[5] if kind == "rr" else None
                new_counter = [0]
                cache = make_cache(kind, maxsize, size_mode, missing_mode, choice_mode, new_counter)
                counter = new_counter
                out.append("ok")
            elif op == "set":
                cache[int(parts[1])] = parse_val(parts[2])
                out.append("ok")
            elif op == "fill":
                start = int(parts[1])
                count = int(parts[2])
                val = parse_val(parts[3])
                for i in range(count):
                    try:
                        cache[start + i] = val
                    except (ValueError, KeyError) as exc:
                        out.append("error: %s at=%d" % (type(exc).__name__, i))
                        break
                else:
                    out.append("ok")
            elif op == "get":
                out.append(fmt_val(cache[int(parts[1])]))
            elif op == "get1":
                out.append(fmt_val(cache.get(int(parts[1]))))
            elif op == "getd":
                out.append(fmt_val(cache.get(int(parts[1]), parse_val(parts[2]))))
            elif op == "del":
                del cache[int(parts[1])]
                out.append("ok")
            elif op == "pop":
                out.append(fmt_val(cache.pop(int(parts[1]))))
            elif op == "popn":
                out.append(fmt_val(cache.pop(int(parts[1]), None)))
            elif op == "popd":
                out.append(fmt_val(cache.pop(int(parts[1]), parse_val(parts[2]))))
            elif op == "popitem":
                k, v = cache.popitem()
                out.append("%d %s" % (k, fmt_val(v)))
            elif op == "setdefault1":
                out.append(fmt_val(cache.setdefault(int(parts[1]))))
            elif op == "setdefault":
                out.append(fmt_val(cache.setdefault(int(parts[1]), parse_val(parts[2]))))
            elif op == "has":
                out.append("1" if int(parts[1]) in cache else "0")
            elif op == "len":
                out.append(str(len(cache)))
            elif op == "clear":
                cache.clear()
                out.append("ok")
            elif op == "sizeof":
                out.append(str(cache.getsizeof(parse_val(parts[1]))))
            elif op == "choice":
                if isinstance(cache, RRCache):
                    out.append(CHOICE_NAMES[cache.choice])
                else:
                    out.append("na")
            elif op == "copy":
                cache = copy.copy(cache)
                out.append("ok")
            elif op == "dup":
                saved = copy.copy(cache)
                saved_counter = counter
                out.append("ok")
            elif op == "swap":
                cache, saved = saved, cache
                counter, saved_counter = saved_counter, counter
                out.append("ok")
            elif op == "walk":
                delta = int(parts[1])
                visited = []
                for k in cache:
                    visited.append(str(k))
                    v = cache[k]
                    cache[k] = None if v is None else (v[0] ^ delta, v[1])
                out.append("walk=" + ",".join(visited))
            elif op == "summary":
                out.append("size=%d max=%d len=%d calls=%d" % (
                    cache.currsize, cache.maxsize, len(cache), counter[0]))
            elif op == "state":
                items = ",".join("%d:%s" % (k, fmt_val(Cache.__getitem__(cache, k))) for k in cache)
                out.append("size=%d max=%d len=%d calls=%d items=%s" % (
                    cache.currsize, cache.maxsize, len(cache), counter[0], items))
            elif op == "drain":
                c = copy.copy(cache)
                order = []
                while len(c):
                    k, v = c.popitem()
                    order.append("%d:%s" % (k, fmt_val(v)))
                out.append("drain=" + ",".join(order))
            else:
                raise SystemExit("bad op: " + op)
        except KeyError:
            out.append("error: KeyError")
        except ValueError:
            out.append("error: ValueError")
    sys.stdout.buffer.write(("\n".join(out) + "\n").encode("ascii"))


if __name__ == "__main__":
    main()
