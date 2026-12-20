"""Runner for cachetools-s1-setitem: drives Cache.__init__ and Cache.__setitem__ from stdin.

See README.md for the input and output format.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from cache import Cache  # noqa: E402


class EvictCache(Cache):
    """Minimal Cache subclass with deterministic oldest-first popitem and eviction logging."""

    def __init__(self, maxsize, getsizeof=None):
        self.evicted = []
        super().__init__(maxsize, getsizeof=getsizeof)

    def popitem(self):
        try:
            key = next(iter(self))
        except StopIteration:
            raise KeyError("cache is empty") from None
        value = self[key]
        del self[key]
        self.evicted.append((key, value))
        return (key, value)


def parse_val(text):
    p, s = text.split("/")
    return (int(p), int(s))


def fmt_val(v):
    return "%d/%d" % (v[0], v[1])


def make_cache(maxsize, mode, counter):
    def measure(value):
        counter[0] += 1
        return value[1]

    class SizedEvictCache(EvictCache):
        @staticmethod
        def getsizeof(value):
            counter[0] += 1
            return value[1]

    if mode == "unsized":
        return EvictCache(maxsize)
    if mode == "sized":
        return EvictCache(maxsize, getsizeof=measure)
    if mode == "subsized":
        return SizedEvictCache(maxsize)
    if mode == "subdefault":
        return SizedEvictCache(maxsize, getsizeof=Cache.getsizeof)
    raise SystemExit("bad mode: " + mode)


def main():
    lines = sys.stdin.buffer.read().decode("ascii").split("\n")
    counter = [0]
    cache = EvictCache(0)
    out = []
    for line in lines:
        if not line:
            continue
        parts = line.split(" ")
        op = parts[0]
        try:
            if op == "new":
                maxsize = int(parts[1])
                mode = parts[2] if len(parts) == 3 else "unsized"
                new_counter = [0]
                cache = make_cache(maxsize, mode, new_counter)
                counter = new_counter
                out.append("ok")
            elif op == "set":
                key = int(parts[1])
                val = parse_val(parts[2])
                cache.evicted.clear()
                cache[key] = val
                if cache.evicted:
                    ev = ",".join("%d:%s" % (k, fmt_val(v)) for k, v in cache.evicted)
                    out.append("ok evicted=" + ev)
                else:
                    out.append("ok")
            elif op == "fill":
                start = int(parts[1])
                count = int(parts[2])
                val = parse_val(parts[3])
                ev_total = 0
                for i in range(count):
                    cache.evicted.clear()
                    try:
                        cache[start + i] = val
                    except (ValueError, KeyError) as exc:
                        out.append("error: %s at=%d" % (type(exc).__name__, i))
                        break
                    ev_total += len(cache.evicted)
                else:
                    out.append("ok evicted=%d" % ev_total)
            elif op == "get":
                out.append(fmt_val(cache[int(parts[1])]))
            elif op == "del":
                del cache[int(parts[1])]
                out.append("ok")
            elif op == "has":
                out.append("1" if int(parts[1]) in cache else "0")
            elif op == "len":
                out.append(str(len(cache)))
            elif op == "sizeof":
                out.append(str(cache.getsizeof(parse_val(parts[1]))))
            elif op == "summary":
                out.append("size=%d max=%d len=%d calls=%d" % (
                    cache.currsize, cache.maxsize, len(cache), counter[0]))
            elif op == "state":
                items = ",".join("%d:%s" % (k, fmt_val(cache[k])) for k in cache)
                out.append("size=%d max=%d len=%d calls=%d items=%s" % (
                    cache.currsize, cache.maxsize, len(cache), counter[0], items))
            else:
                raise SystemExit("bad op: " + op)
        except KeyError:
            out.append("error: KeyError")
        except ValueError:
            out.append("error: ValueError")
    sys.stdout.buffer.write(("\n".join(out) + "\n").encode("ascii"))


if __name__ == "__main__":
    main()
