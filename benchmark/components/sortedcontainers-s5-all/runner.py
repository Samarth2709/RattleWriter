"""Runner for sortedcontainers-s5-all: drives SortedList, SortedKeyList, SortedDict (+ views), and SortedSet.

See README.md for the input and output format.
"""
import operator
import os
import sys
import types
import warnings

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

import sortedcontainers.sortedset as _sortedset_mod  # noqa: E402
from sortedcontainers import SortedDict, SortedKeyList, SortedList, SortedSet  # noqa: E402
from sortedcontainers.sortedlist import identity  # noqa: E402


class OrderedSet(set):
    """Set subclass that iterates in ascending order so SortedSet never depends on hash order."""

    def __iter__(self):
        return iter(sorted(super().__iter__()))

    def difference(self, *others):
        return OrderedSet(super().difference(*others))

    def intersection(self, *others):
        return OrderedSet(super().intersection(*others))

    def symmetric_difference(self, other):
        return OrderedSet(super().symmetric_difference(other))

    def copy(self):
        return OrderedSet(super().copy())


_sortedset_mod.set = OrderedSet
warnings.simplefilter("ignore", DeprecationWarning)


class Key:
    def __init__(self, name, fn):
        self.name = name
        self.fn = fn

    def __call__(self, value):
        return self.fn(value)

    def __repr__(self):
        return f"key:{self.name}"


class SubList(SortedList):
    pass


KEYS = {
    "id": Key("id", lambda x: x),
    "neg": Key("neg", lambda x: -x),
    "abs": Key("abs", abs),
    "mod5": Key("mod5", lambda x: x % 5),
    "mod10": Key("mod10", lambda x: x % 10),
    "div4": Key("div4", lambda x: x >> 2),
}

CMP_OPS = {
    "eq": operator.eq,
    "ne": operator.ne,
    "lt": operator.lt,
    "le": operator.le,
    "gt": operator.gt,
    "ge": operator.ge,
}


def key_name(fn):
    if fn is None:
        return "none"
    if fn is identity:
        return "key:identity"
    return repr(fn)


def parse_list(text):
    if text == "[]":
        return []
    return [int(x) for x in text[1:-1].split(",")]


def parse_pairs(text):
    if text == "[]":
        return []
    out = []
    for item in text[1:-1].split(","):
        k, v = item.split(":")
        out.append((int(k), None if v == "-" else int(v)))
    return out


def opt_int(text):
    return None if text == "-" else int(text)


def fmt_val(v):
    return "-" if v is None else str(v)


def fmt_nums(values):
    return ",".join(map(str, values))


def fmt_list(values):
    return "[" + fmt_nums(values) + "]"


def fmt_pair(p):
    return f"{p[0]}:{fmt_val(p[1])}"


def fmt_pairs(pairs):
    return "[" + ",".join(fmt_pair(p) for p in pairs) + "]"


def dump_sl(sl):
    lists_s = "|".join(fmt_nums(sub) for sub in sl._lists)
    if isinstance(sl, SortedKeyList):
        keys_s = "|".join(fmt_nums(sub) for sub in sl._keys)
        return "type=SKL key=%s len=%d load=%d offset=%d index=[%s] maxes=[%s] keys=[%s] lists=[%s]" % (
            key_name(sl._key), sl._len, sl._load, sl._offset, fmt_nums(sl._index),
            fmt_nums(sl._maxes), keys_s, lists_s)
    return "type=SL len=%d load=%d offset=%d index=[%s] maxes=[%s] lists=[%s]" % (
        sl._len, sl._load, sl._offset, fmt_nums(sl._index), fmt_nums(sl._maxes), lists_s)


def get_view(sd, name):
    if name == "keys":
        return sd.keys()
    if name == "items":
        return sd.items()
    if name == "values":
        return sd.values()
    return sd.iloc


def step_l(slots, op, args):
    if op == "l_new":
        s, k = int(args[0]), args[1]
        vals = None if args[2] == "-" else parse_list(args[2])
        if k == "none":
            slots[s] = SortedList() if vals is None else SortedList(vals)
        elif k == "default":
            slots[s] = SortedKeyList() if vals is None else SortedKeyList(vals)
        else:
            slots[s] = SortedList(key=KEYS[k]) if vals is None else SortedList(vals, key=KEYS[k])
        return "ok"
    if op == "l_subnew":
        k = args[0]
        SubList(key=None if k == "none" else KEYS[k])
        return "ok"
    if op == "l_reset":
        slots[int(args[0])]._reset(int(args[1]))
        return "ok"
    if op == "l_clear":
        slots[int(args[0])].clear()
        return "ok"
    if op == "l_key":
        return key_name(slots[int(args[0])].key)
    if op == "l_add":
        slots[int(args[0])].add(int(args[1]))
        return "ok"
    if op == "l_update":
        slots[int(args[0])].update(parse_list(args[1]))
        return "ok"
    if op == "l_discard":
        slots[int(args[0])].discard(int(args[1]))
        return "ok"
    if op == "l_remove":
        slots[int(args[0])].remove(int(args[1]))
        return "ok"
    if op == "l_in":
        return "1" if int(args[1]) in slots[int(args[0])] else "0"
    if op == "l_len":
        return str(len(slots[int(args[0])]))
    if op == "l_get":
        return str(slots[int(args[0])][int(args[1])])
    if op == "l_slice":
        return fmt_list(slots[int(args[0])][slice(opt_int(args[1]), opt_int(args[2]), opt_int(args[3]))])
    if op == "l_del":
        del slots[int(args[0])][int(args[1])]
        return "ok"
    if op == "l_delslice":
        del slots[int(args[0])][slice(opt_int(args[1]), opt_int(args[2]), opt_int(args[3]))]
        return "ok"
    if op == "l_iter":
        return fmt_list(slots[int(args[0])])
    if op == "l_rev":
        return fmt_list(reversed(slots[int(args[0])]))
    if op == "l_islice":
        return fmt_list(slots[int(args[0])].islice(opt_int(args[1]), opt_int(args[2]), args[3] == "1"))
    if op == "l_irange":
        return fmt_list(slots[int(args[0])].irange(opt_int(args[1]), opt_int(args[2]), (args[3] == "1", args[4] == "1"), args[5] == "1"))
    if op == "l_irk":
        return fmt_list(slots[int(args[0])].irange_key(opt_int(args[1]), opt_int(args[2]), (args[3] == "1", args[4] == "1"), args[5] == "1"))
    if op == "l_bl":
        return str(slots[int(args[0])].bisect_left(int(args[1])))
    if op == "l_br":
        return str(slots[int(args[0])].bisect_right(int(args[1])))
    if op == "l_bkl":
        return str(slots[int(args[0])].bisect_key_left(int(args[1])))
    if op == "l_bkr":
        return str(slots[int(args[0])].bisect_key_right(int(args[1])))
    if op == "l_count":
        return str(slots[int(args[0])].count(int(args[1])))
    if op == "l_pop":
        sl = slots[int(args[0])]
        return str(sl.pop() if len(args) == 1 else sl.pop(int(args[1])))
    if op == "l_index":
        return str(slots[int(args[0])].index(int(args[1]), opt_int(args[2]), opt_int(args[3])))
    if op == "l_copy":
        slots[int(args[0])] = slots[int(args[1])].copy()
        return "ok"
    if op == "l_concat":
        other = slots[int(args[2])] if args[2] in ("0", "1", "2") else parse_list(args[2])
        slots[int(args[0])] = slots[int(args[1])] + other
        return "ok"
    if op == "l_rconcat":
        slots[int(args[0])] = iter(parse_list(args[1])) + slots[int(args[2])]
        return "ok"
    if op == "l_iadd":
        other = slots[int(args[1])] if args[1] in ("0", "1", "2") else parse_list(args[1])
        slots[int(args[0])] += other
        return "ok"
    if op == "l_mul":
        slots[int(args[0])] = slots[int(args[1])] * int(args[2])
        return "ok"
    if op == "l_rmul":
        slots[int(args[0])] = int(args[1]) * slots[int(args[2])]
        return "ok"
    if op == "l_imul":
        slots[int(args[0])] *= int(args[1])
        return "ok"
    if op == "l_cmp":
        sl, fn, kind = slots[int(args[0])], CMP_OPS[args[1]], args[2]
        if kind == "slot":
            other = slots[int(args[3])]
        elif kind == "list":
            other = parse_list(args[3])
        elif kind == "tuple":
            other = tuple(parse_list(args[3]))
        else:
            other = set()
        return "1" if fn(sl, other) else "0"
    if op == "l_repr":
        return repr(slots[int(args[0])]).replace(repr(identity), "key:identity")
    if op == "l_notimpl":
        sl, which = slots[int(args[0])], args[1]
        if which == "setitem":
            sl[0] = 0
        elif which == "reverse":
            sl.reverse()
        elif which == "append":
            sl.append(0)
        elif which == "extend":
            sl.extend([0])
        elif which == "insert":
            sl.insert(0, 0)
        return "ok"
    if op == "l_dump":
        return dump_sl(slots[int(args[0])])
    raise SystemExit("bad op: " + op)


def step_d(slots, op, args):
    if op == "d_new":
        s, k, mode = int(args[0]), args[1], args[2]
        data = None if mode == "none" else (parse_pairs(args[3]) if mode == "pairs" else dict(parse_pairs(args[3])))
        if k == "none":
            slots[s] = SortedDict() if data is None else SortedDict(data)
        elif k == "explicit_none":
            slots[s] = SortedDict(None) if data is None else SortedDict(None, data)
        else:
            slots[s] = SortedDict(KEYS[k]) if data is None else SortedDict(KEYS[k], data)
        return "ok"
    if op == "d_fromkeys":
        s, vals = int(args[0]), parse_list(args[1])
        slots[s] = SortedDict.fromkeys(vals) if args[2] == "-" else SortedDict.fromkeys(vals, int(args[2]))
        return "ok"
    if op == "d_reset":
        slots[int(args[0])]._reset(int(args[1]))
        return "ok"
    if op == "d_clear":
        slots[int(args[0])].clear()
        return "ok"
    if op == "d_key":
        return key_name(slots[int(args[0])].key)
    if op == "d_len":
        return str(len(slots[int(args[0])]))
    if op == "d_iter":
        return fmt_list(slots[int(args[0])])
    if op == "d_rev":
        return fmt_list(reversed(slots[int(args[0])]))
    if op == "d_repr":
        return repr(slots[int(args[0])])
    if op == "d_set":
        slots[int(args[0])][int(args[1])] = opt_int(args[2])
        return "ok"
    if op == "d_get":
        return fmt_val(slots[int(args[0])][int(args[1])])
    if op == "d_getdef":
        return fmt_val(slots[int(args[0])].get(int(args[1]), opt_int(args[2])))
    if op == "d_del":
        del slots[int(args[0])][int(args[1])]
        return "ok"
    if op == "d_in":
        return "1" if int(args[1]) in slots[int(args[0])] else "0"
    if op == "d_pop":
        sd = slots[int(args[0])]
        res = sd.pop(int(args[1])) if len(args) == 2 else sd.pop(int(args[1]), opt_int(args[2]))
        return fmt_val(res)
    if op == "d_popitem":
        sd = slots[int(args[0])]
        return fmt_pair(sd.popitem() if len(args) == 1 else sd.popitem(int(args[1])))
    if op == "d_peekitem":
        sd = slots[int(args[0])]
        return fmt_pair(sd.peekitem() if len(args) == 1 else sd.peekitem(int(args[1])))
    if op == "d_setdefault":
        sd = slots[int(args[0])]
        res = sd.setdefault(int(args[1])) if len(args) == 2 else sd.setdefault(int(args[1]), opt_int(args[2]))
        return fmt_val(res)
    if op == "d_update":
        sd, mode = slots[int(args[0])], args[1]
        if mode == "slot":
            sd.update(slots[int(args[2])])
        elif mode == "dict":
            sd.update(dict(parse_pairs(args[2])))
        else:
            sd.update(parse_pairs(args[2]))
        return "ok"
    if op == "d_copy":
        slots[int(args[0])] = slots[int(args[1])].copy()
        return "ok"
    if op == "d_or":
        dst, src, kind = int(args[0]), int(args[1]), args[2]
        if kind == "bad":
            slots[dst] = slots[src] | [1]
        elif kind == "slot":
            slots[dst] = slots[src] | slots[int(args[3])]
        else:
            slots[dst] = slots[src] | dict(parse_pairs(args[3]))
        return "ok"
    if op == "d_ror":
        dst, kind = int(args[0]), args[1]
        if kind == "bad":
            slots[dst] = [1] | slots[int(args[2])]
        else:
            slots[dst] = types.MappingProxyType(dict(parse_pairs(args[2]))) | slots[int(args[3])]
        return "ok"
    if op == "d_ior":
        sd, kind = slots[int(args[0])], args[1]
        if kind == "slot":
            sd |= slots[int(args[2])]
        elif kind == "dict":
            sd |= dict(parse_pairs(args[2]))
        else:
            sd |= parse_pairs(args[2])
        return "ok"
    if op == "d_cmp":
        sd, fn = slots[int(args[0])], CMP_OPS[args[1]]
        other = slots[int(args[3])] if args[2] == "slot" else dict(parse_pairs(args[3]))
        return "1" if fn(sd, other) else "0"
    if op == "d_bl":
        return str(slots[int(args[0])].bisect_left(int(args[1])))
    if op == "d_br":
        return str(slots[int(args[0])].bisect_right(int(args[1])))
    if op == "d_bkl":
        return str(slots[int(args[0])].bisect_key_left(int(args[1])))
    if op == "d_bkr":
        return str(slots[int(args[0])].bisect_key_right(int(args[1])))
    if op == "d_index":
        return str(slots[int(args[0])].index(int(args[1]), opt_int(args[2]), opt_int(args[3])))
    if op == "d_islice":
        return fmt_list(slots[int(args[0])].islice(opt_int(args[1]), opt_int(args[2]), args[3] == "1"))
    if op == "d_irange":
        return fmt_list(slots[int(args[0])].irange(opt_int(args[1]), opt_int(args[2]), (args[3] == "1", args[4] == "1"), args[5] == "1"))
    if op == "d_irk":
        return fmt_list(slots[int(args[0])].irange_key(opt_int(args[1]), opt_int(args[2]), (args[3] == "1", args[4] == "1"), args[5] == "1"))
    if op == "d_vget":
        v = get_view(slots[int(args[0])], args[1])[int(args[2])]
        return fmt_pair(v) if args[1] == "items" else fmt_val(v)
    if op == "d_vslice":
        res = get_view(slots[int(args[0])], args[1])[slice(opt_int(args[2]), opt_int(args[3]), opt_int(args[4]))]
        if args[1] == "items":
            return fmt_pairs(res)
        return "[" + ",".join(fmt_val(x) for x in res) + "]"
    if op == "d_vdel":
        del get_view(slots[int(args[0])], args[1])[int(args[2])]
        return "ok"
    if op == "d_vdelslice":
        del get_view(slots[int(args[0])], args[1])[slice(opt_int(args[2]), opt_int(args[3]), opt_int(args[4]))]
        return "ok"
    if op == "d_vsetop":
        v1 = get_view(slots[int(args[0])], args[1])
        v2 = get_view(slots[int(args[3])], args[1])
        sop = args[2]
        res = (v1 & v2) if sop == "and" else ((v1 | v2) if sop == "or" else ((v1 - v2) if sop == "sub" else (v1 ^ v2)))
        return fmt_pairs(res) if args[1] == "items" else fmt_list(res)
    if op == "d_dump":
        sd = slots[int(args[0])]
        items_s = fmt_pairs((k, sd[k]) for k in sd._list)
        order_s = fmt_list(dict.__iter__(sd))
        return "key=%s order=%s items=%s list={%s}" % (key_name(sd._key), order_s, items_s, dump_sl(sd._list))
    raise SystemExit("bad op: " + op)


def step_s(slots, op, args):
    if op == "s_new":
        s, k = int(args[0]), args[1]
        vals = None if args[2] == "-" else parse_list(args[2])
        key_fn = None if k == "none" else KEYS[k]
        slots[s] = SortedSet(key=key_fn) if vals is None else SortedSet(vals, key=key_fn)
        return "ok"
    if op == "s_reset":
        slots[int(args[0])]._reset(int(args[1]))
        return "ok"
    if op == "s_clear":
        slots[int(args[0])].clear()
        return "ok"
    if op == "s_key":
        return key_name(slots[int(args[0])].key)
    if op == "s_len":
        return str(len(slots[int(args[0])]))
    if op == "s_iter":
        return fmt_list(slots[int(args[0])])
    if op == "s_rev":
        return fmt_list(reversed(slots[int(args[0])]))
    if op == "s_repr":
        return repr(slots[int(args[0])])
    if op == "s_add":
        slots[int(args[0])].add(int(args[1]))
        return "ok"
    if op == "s_discard":
        slots[int(args[0])].discard(int(args[1]))
        return "ok"
    if op == "s_remove":
        slots[int(args[0])].remove(int(args[1]))
        return "ok"
    if op == "s_in":
        return "1" if int(args[1]) in slots[int(args[0])] else "0"
    if op == "s_count":
        return str(slots[int(args[0])].count(int(args[1])))
    if op == "s_get":
        return str(slots[int(args[0])][int(args[1])])
    if op == "s_slice":
        return fmt_list(slots[int(args[0])][slice(opt_int(args[1]), opt_int(args[2]), opt_int(args[3]))])
    if op == "s_del":
        del slots[int(args[0])][int(args[1])]
        return "ok"
    if op == "s_delslice":
        del slots[int(args[0])][slice(opt_int(args[1]), opt_int(args[2]), opt_int(args[3]))]
        return "ok"
    if op == "s_pop":
        ss = slots[int(args[0])]
        return str(ss.pop() if len(args) == 1 else ss.pop(int(args[1])))
    if op == "s_copy":
        slots[int(args[0])] = slots[int(args[1])].copy()
        return "ok"
    if op == "s_cmp":
        ss, fn, kind = slots[int(args[0])], CMP_OPS[args[1]], args[2]
        if kind == "slot":
            other = slots[int(args[3])]
        elif kind == "set":
            other = set(parse_list(args[3]))
        elif kind == "frozenset":
            other = frozenset(parse_list(args[3]))
        else:
            other = parse_list(args[3])
        return "1" if fn(ss, other) else "0"
    if op == "s_pred":
        ss, pred = slots[int(args[0])], args[1]
        other = slots[int(args[2])] if args[2] in ("0", "1", "2") else parse_list(args[2])
        return "1" if getattr(ss, pred)(other) else "0"
    if op == "s_bin":
        dst, src, bop = int(args[0]), int(args[1]), args[2]
        other = slots[int(args[3])] if args[3] in ("0", "1", "2") else parse_list(args[3])
        ss = slots[src]
        if bop == "sub":
            slots[dst] = ss - other
        elif bop == "and":
            slots[dst] = ss & other
        elif bop == "xor":
            slots[dst] = ss ^ other
        elif bop == "or":
            slots[dst] = ss | other
        elif bop == "rand":
            slots[dst] = other & ss
        elif bop == "rxor":
            slots[dst] = other ^ ss
        elif bop == "ror":
            slots[dst] = other | ss
        return "ok"
    if op == "s_multi":
        dst, src, mop = int(args[0]), int(args[1]), args[2]
        a, b = parse_list(args[3]), parse_list(args[4])
        ss = slots[src]
        if mop == "diff":
            slots[dst] = ss.difference(a, b)
        elif mop == "inter":
            slots[dst] = ss.intersection(a, b)
        else:
            slots[dst] = ss.union(a, b)
        return "ok"
    if op == "s_upd":
        ss, uop = slots[int(args[0])], args[1]
        its = [slots[int(x)] if x in ("0", "1", "2") else parse_list(x) for x in args[2:]]
        if uop == "diff":
            ss.difference_update(*its)
        elif uop == "inter":
            ss.intersection_update(*its)
        elif uop == "symdiff":
            ss.symmetric_difference_update(its[0])
        else:
            ss.update(*its)
        return "ok"
    if op == "s_bl":
        return str(slots[int(args[0])].bisect_left(int(args[1])))
    if op == "s_br":
        return str(slots[int(args[0])].bisect_right(int(args[1])))
    if op == "s_bkl":
        return str(slots[int(args[0])].bisect_key_left(int(args[1])))
    if op == "s_bkr":
        return str(slots[int(args[0])].bisect_key_right(int(args[1])))
    if op == "s_index":
        return str(slots[int(args[0])].index(int(args[1]), opt_int(args[2]), opt_int(args[3])))
    if op == "s_islice":
        return fmt_list(slots[int(args[0])].islice(opt_int(args[1]), opt_int(args[2]), args[3] == "1"))
    if op == "s_irange":
        return fmt_list(slots[int(args[0])].irange(opt_int(args[1]), opt_int(args[2]), (args[3] == "1", args[4] == "1"), args[5] == "1"))
    if op == "s_irk":
        return fmt_list(slots[int(args[0])].irange_key(opt_int(args[1]), opt_int(args[2]), (args[3] == "1", args[4] == "1"), args[5] == "1"))
    if op == "s_dump":
        ss = slots[int(args[0])]
        return "key=%s set=%s list={%s}" % (key_name(ss._key), fmt_list(ss._set), dump_sl(ss._list))
    raise SystemExit("bad op: " + op)


def main():
    l_slots = [SortedList(), SortedList(), SortedList()]
    d_slots = [SortedDict(), SortedDict(), SortedDict()]
    s_slots = [SortedSet(), SortedSet(), SortedSet()]
    out = []
    for line in sys.stdin.buffer.read().decode("ascii").split("\n"):
        if not line:
            continue
        parts = line.split(" ")
        op, args = parts[0], parts[1:]
        try:
            if op.startswith("l_"):
                out.append(step_l(l_slots, op, args) + "\n")
            elif op.startswith("d_"):
                out.append(step_d(d_slots, op, args) + "\n")
            else:
                out.append(step_s(s_slots, op, args) + "\n")
        except (IndexError, KeyError, ValueError, TypeError, NotImplementedError, AttributeError) as exc:
            out.append(f"error: {type(exc).__name__}\n")
    sys.stdout.buffer.write("".join(out).encode("ascii"))


if __name__ == "__main__":
    main()
