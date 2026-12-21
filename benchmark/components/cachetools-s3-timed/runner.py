"""Runner for cachetools-s3-timed: drives Cache, _TimedCache, TTLCache, and TLRUCache from stdin.

See README.md for the input and output format.
"""
import copy
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from cachetools import Cache, TLRUCache, TTLCache  # noqa: E402


class FakeTimer:
    """Deterministic clock with manual and auto-advancing modes and deepcopy support."""

    def __init__(self, auto=False, start=0):
        self.auto = auto
        self.time = start
        self.calls = 0

    def __call__(self):
        self.calls += 1
        if self.auto:
            self.time += 1
        return self.time

    def tick(self, delta=1):
        self.time += delta

    def jump(self, time):
        self.time = time

    def __deepcopy__(self, memo):
        dup = FakeTimer(auto=self.auto, start=self.time)
        dup.calls = self.calls
        return dup


def parse_val(text):
    p, s, t = text.split("/")
    return (int(p), int(s), int(t))


def fmt_val(v):
    if v is None:
        return "none"
    return "%d/%d/%d" % (v[0], v[1], v[2])


def make_ttu(mode, ttu_counter):
    if mode == "val":
        def ttu(key, value, now):
            ttu_counter[0] += 1
            return now + (0 if value is None else value[2])
        return ttu
    if mode == "key":
        def ttu(key, value, now):
            ttu_counter[0] += 1
            return now + key
        return ttu
    if mode == "abs":
        def ttu(key, value, now):
            ttu_counter[0] += 1
            return 0 if value is None else value[2]
        return ttu
    if mode == "kval":
        def ttu(key, value, now):
            ttu_counter[0] += 1
            return now + key + (0 if value is None else value[2])
        return ttu
    raise SystemExit("bad ttu mode: " + mode)


def make_cache(kind, maxsize, param, timer_mode, size_mode, missing_mode):
    size_counter = [0]
    ttu_counter = [0]
    timer = FakeTimer(auto=(timer_mode == "auto"))

    def measure(value):
        size_counter[0] += 1
        return 1 if value is None else value[1]

    base_cls = TTLCache if kind == "ttl" else TLRUCache
    attrs = {}
    if size_mode in ("subsized", "subdefault"):
        attrs["getsizeof"] = staticmethod(measure)
    if missing_mode == "store":
        def _missing_store(self, key):
            val = (key, key, 5)
            try:
                self[key] = val
            except ValueError:
                pass
            return val
        attrs["__missing__"] = _missing_store
    elif missing_mode == "nostore":
        def _missing_nostore(self, key):
            return (key, 0, 0)
        attrs["__missing__"] = _missing_nostore

    cls = type("Sub" + base_cls.__name__, (base_cls,), attrs) if attrs else base_cls
    kwargs = {"timer": timer}
    if size_mode == "sized":
        kwargs["getsizeof"] = measure
    elif size_mode == "subdefault":
        kwargs["getsizeof"] = Cache.getsizeof

    if kind == "ttl":
        cache = cls(maxsize, int(param), **kwargs)
    else:
        cache = cls(maxsize, make_ttu(param, ttu_counter), **kwargs)
    return {"cache": cache, "scalls": size_counter, "ttucalls": ttu_counter, "fdepth": 0}


def main():
    lines = sys.stdin.buffer.read().decode("ascii").split("\n")
    cur = make_cache("ttl", 0, "1", "manual", "unsized", "raise")
    saved = make_cache("ttl", 0, "1", "manual", "unsized", "raise")
    out = []
    for line in lines:
        if not line:
            continue
        parts = line.split(" ")
        op = parts[0]
        cache = cur["cache"]
        try:
            if op == "new":
                cur = make_cache(parts[1], int(parts[2]), parts[3], parts[4], parts[5], parts[6])
                out.append("ok")
            elif op == "tick":
                cache.timer.tick(int(parts[1]))
                out.append("t=%d" % cache.timer.time)
            elif op == "clock":
                cache.timer.jump(int(parts[1]))
                out.append("t=%d" % cache.timer.time)
            elif op == "now":
                v = cache.timer()
                out.append("now=%d clock=%d calls=%d" % (v, cache.timer.time, cache.timer.calls))
            elif op == "freeze":
                t = cache.timer.__enter__()
                cur["fdepth"] += 1
                out.append("frozen=%d depth=%d" % (t, cur["fdepth"]))
            elif op == "unfreeze":
                if cur["fdepth"] > 0:
                    cache.timer.__exit__(None, None, None)
                    cur["fdepth"] -= 1
                    out.append("unfrozen=%d depth=%d" % (cache.timer(), cur["fdepth"]))
                else:
                    out.append("na")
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
            elif op == "currsize":
                out.append(str(cache.currsize))
            elif op == "clear":
                cache.clear()
                out.append("ok")
            elif op == "sizeof":
                out.append(str(cache.getsizeof(parse_val(parts[1]))))
            elif op == "ttl":
                out.append(str(cache.ttl) if isinstance(cache, TTLCache) else "na")
            elif op == "ttu":
                if isinstance(cache, TLRUCache):
                    out.append(str(cache.ttu(int(parts[1]), parse_val(parts[2]), int(parts[3]))))
                else:
                    out.append("na")
            elif op == "expire":
                items = cache.expire()
                out.append("expired=" + ",".join("%d:%s" % (k, fmt_val(v)) for k, v in items))
            elif op == "expireat":
                items = cache.expire(int(parts[1]))
                out.append("expired=" + ",".join("%d:%s" % (k, fmt_val(v)) for k, v in items))
            elif op == "copy":
                cur = {"cache": copy.copy(cache), "scalls": cur["scalls"], "ttucalls": cur["ttucalls"], "fdepth": 0}
                out.append("ok")
            elif op == "dcopy":
                cur = {"cache": copy.deepcopy(cache), "scalls": cur["scalls"], "ttucalls": cur["ttucalls"], "fdepth": 0}
                out.append("ok")
            elif op == "dup":
                saved = {"cache": copy.copy(cache), "scalls": cur["scalls"], "ttucalls": cur["ttucalls"], "fdepth": 0}
                out.append("ok")
            elif op == "ddup":
                saved = {"cache": copy.deepcopy(cache), "scalls": cur["scalls"], "ttucalls": cur["ttucalls"], "fdepth": 0}
                out.append("ok")
            elif op == "swap":
                cur, saved = saved, cur
                out.append("ok")
            elif op == "walk":
                mode = parts[1]
                visited = []
                if mode == "read":
                    for k in cache:
                        visited.append(str(k))
                elif mode == "add":
                    for k in cache:
                        visited.append(str(k))
                        try:
                            cache[k + 1000] = (k, 1, 5)
                        except ValueError:
                            pass
                elif mode == "clear":
                    for k in cache:
                        visited.append(str(k))
                        cache.clear()
                elif mode == "del":
                    for k in cache:
                        visited.append(str(k))
                        try:
                            del cache[k]
                        except KeyError:
                            pass
                elif mode == "tick":
                    for k in cache:
                        cache.timer.tick(1)
                        try:
                            v = cache[k]
                            visited.append("%d:%s" % (k, fmt_val(v)))
                        except KeyError:
                            visited.append("%d:miss" % k)
                else:
                    raise SystemExit("bad walk mode: " + mode)
                out.append("walk=" + ",".join(visited))
            elif op == "raw":
                out.append("rawlen=%d rawsize=%d clock=%d tcalls=%d scalls=%d ttucalls=%d" % (
                    Cache.__len__(cache), Cache.currsize.fget(cache),
                    cache.timer.time, cache.timer.calls, cur["scalls"][0], cur["ttucalls"][0]))
            elif op == "summary":
                out.append("size=%d max=%d len=%d clock=%d tcalls=%d scalls=%d ttucalls=%d" % (
                    cache.currsize, cache.maxsize, len(cache),
                    cache.timer.time, cache.timer.calls, cur["scalls"][0], cur["ttucalls"][0]))
            elif op == "state":
                cs = cache.currsize
                ln = len(cache)
                items = ",".join("%d:%s" % (k, fmt_val(Cache.__getitem__(cache, k))) for k in cache)
                out.append("size=%d max=%d len=%d clock=%d tcalls=%d scalls=%d ttucalls=%d items=%s" % (
                    cs, cache.maxsize, ln, cache.timer.time, cache.timer.calls,
                    cur["scalls"][0], cur["ttucalls"][0], items))
            elif op == "drain":
                c = copy.copy(cache)
                order = []
                while True:
                    try:
                        k, v = c.popitem()
                    except KeyError:
                        break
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
