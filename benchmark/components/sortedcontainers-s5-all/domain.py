"""The input domain of sortedcontainers-s5-all, as code. in_domain(data) is True for every input the benchmark may use."""
import re

NUMBER = re.compile(r"0|-?[1-9][0-9]{0,18}")
INTLIST = re.compile(r"\[(?:-?[0-9]+(?:,-?[0-9]+)*)?\]")
PAIRLIST = re.compile(r"\[(?:-?[0-9]+:(?:-?[0-9]+|-)(?:,-?[0-9]+:(?:-?[0-9]+|-))*)?\]")
VALUE = (-(1 << 63) + 1, (1 << 63) - 1)
POS = (-(1 << 62), 1 << 62)
LOAD = (4, (1 << 62) - 1)
SLOTS = {"0", "1", "2"}
L_KEYS = {"none", "default", "id", "neg", "abs", "mod5", "mod10", "div4"}
D_KEYS = {"none", "explicit_none", "id", "neg", "abs", "mod5", "mod10", "div4"}
S_KEYS = {"none", "id", "neg", "abs", "mod5", "mod10", "div4"}
BOOLS = {"0", "1"}
CMP_OPS = {"eq", "ne", "lt", "le", "gt", "ge"}
NOTIMPL = {"setitem", "reverse", "append", "extend", "insert"}
VIEWS = {"keys", "items", "values", "iloc"}
MAX_BYTES = 600_000
MAX_SLOT = 70_000
MAX_WORK = 2_500_000


def num(text, limits):
    return NUMBER.fullmatch(text) is not None and limits[0] <= int(text) <= limits[1]


def opt_num(text, limits):
    return text == "-" or num(text, limits)


def intlist_len(text):
    if INTLIST.fullmatch(text) is None:
        return None
    if text == "[]":
        return 0
    parts = text[1:-1].split(",")
    if not all(num(p, VALUE) for p in parts):
        return None
    return len(parts)


def pairlist_len(text):
    if PAIRLIST.fullmatch(text) is None:
        return None
    if text == "[]":
        return 0
    parts = text[1:-1].split(",")
    for item in parts:
        k, v = item.split(":")
        if not num(k, VALUE) or not opt_num(v, VALUE):
            return None
    return len(parts)


TIES = {"mod5", "mod10"}  # keys that a large share of the values can have in common


def scan_work(size, load, key):
    """Finding one element of a set or dict by value: a scan over all elements with the same key."""
    return 1 + (size if key in TIES else size // (load // 2))


def delslice_work(size, load, step):
    """Upper bound on the work of `del sl[a:b:step]`: a run is at most an eighth of the list unless the list is
    rebuilt, and each single deletion may rebuild the positional index."""
    stride = 1 if step == "-" else abs(int(step))
    if step in ("-", "1"):
        count = size // 8 + 1
    else:
        count = size // max(stride, 1) + 1
    return 1 + 2 * size + count * (1 + size // (load // 2)) // 3


def at_end(position):
    """Positions that always exist in a container that is not empty."""
    return position in ("0", "-1")


def in_domain(data):
    if len(data) > MAX_BYTES:
        return False
    try:
        lines = data.decode("ascii").split("\n")
    except UnicodeDecodeError:
        return False

    lsz = {"0": 0, "1": 0, "2": 0}
    lld = {"0": 1000, "1": 1000, "2": 1000}
    dsz = {"0": 0, "1": 0, "2": 0}
    dld = {"0": 1000, "1": 1000, "2": 1000}
    ssz = {"0": 0, "1": 0, "2": 0}
    sld = {"0": 1000, "1": 1000, "2": 1000}
    dkey = {"0": "none", "1": "none", "2": "none"}
    skey = {"0": "none", "1": "none", "2": "none"}
    work = 0

    for line in lines:
        if not line:
            continue
        parts = line.split(" ")
        op, args = parts[0], parts[1:]

        # --- SortedList / SortedKeyList (l_*) ---
        if op == "l_new":
            if len(args) != 3 or args[0] not in SLOTS or args[1] not in L_KEYS:
                return False
            n = 0 if args[2] == "-" else intlist_len(args[2])
            if n is None or n > MAX_SLOT:
                return False
            lsz[args[0]], lld[args[0]] = n, 1000
            work += 1 + n
        elif op == "l_subnew":
            if len(args) != 1 or args[0] not in S_KEYS:
                return False
            work += 1
        elif op == "l_reset":
            if len(args) != 2 or args[0] not in SLOTS or not num(args[1], LOAD):
                return False
            lld[args[0]] = int(args[1])
            work += 1 + lsz[args[0]]
        elif op in ("l_clear", "l_key", "l_len", "l_dump", "l_iter", "l_rev", "l_repr"):
            if len(args) != 1 or args[0] not in SLOTS:
                return False
            s = args[0]
            if op == "l_clear":
                lsz[s] = 0
                work += 1
            elif op in ("l_key", "l_len"):
                work += 1
            else:
                work += 1 + lsz[s] * (2 if op == "l_dump" else 1)
        elif op == "l_add":
            if len(args) != 2 or args[0] not in SLOTS or not num(args[1], VALUE):
                return False
            s = args[0]
            if lsz[s] + 1 > MAX_SLOT:
                return False
            lsz[s] += 1
            work += 1
        elif op == "l_update":
            if len(args) != 2 or args[0] not in SLOTS:
                return False
            n = intlist_len(args[1])
            if n is None or lsz[args[0]] + n > MAX_SLOT:
                return False
            lsz[args[0]] += n
            work += 1 + lsz[args[0]] + n
        elif op in ("l_discard", "l_remove", "l_in", "l_count"):
            if len(args) != 2 or args[0] not in SLOTS or not num(args[1], VALUE):
                return False
            work += 1 + lsz[args[0]]
        elif op in ("l_bl", "l_br", "l_bkl", "l_bkr"):
            if len(args) != 2 or args[0] not in SLOTS or not num(args[1], VALUE):
                return False
            work += 1 + lsz[args[0]] // (lld[args[0]] // 2)
        elif op in ("l_get", "l_del"):
            if len(args) != 2 or args[0] not in SLOTS or not num(args[1], POS):
                return False
            work += 1 + lsz[args[0]] // (lld[args[0]] // 2)
            if op == "l_del" and at_end(args[1]):
                lsz[args[0]] = max(lsz[args[0]] - 1, 0)
        elif op == "l_pop":
            if len(args) not in (1, 2) or args[0] not in SLOTS:
                return False
            if len(args) == 2 and not num(args[1], POS):
                return False
            work += 1 + lsz[args[0]] // (lld[args[0]] // 2)
            if len(args) == 1 or at_end(args[1]):
                lsz[args[0]] = max(lsz[args[0]] - 1, 0)
        elif op in ("l_slice", "l_delslice"):
            if len(args) != 4 or args[0] not in SLOTS:
                return False
            if not (opt_num(args[1], POS) and opt_num(args[2], POS) and opt_num(args[3], POS)):
                return False
            work += delslice_work(lsz[args[0]], lld[args[0]], args[3]) if op == "l_delslice" else 1 + lsz[args[0]]
        elif op == "l_islice":
            if len(args) != 4 or args[0] not in SLOTS:
                return False
            if not (opt_num(args[1], POS) and opt_num(args[2], POS) and args[3] in BOOLS):
                return False
            work += 1 + lsz[args[0]]
        elif op in ("l_irange", "l_irk"):
            if len(args) != 6 or args[0] not in SLOTS:
                return False
            if not (opt_num(args[1], VALUE) and opt_num(args[2], VALUE)):
                return False
            if args[3] not in BOOLS or args[4] not in BOOLS or args[5] not in BOOLS:
                return False
            work += 1 + lsz[args[0]]
        elif op == "l_index":
            if len(args) != 4 or args[0] not in SLOTS or not num(args[1], VALUE):
                return False
            if not (opt_num(args[2], POS) and opt_num(args[3], POS)):
                return False
            work += 1 + lsz[args[0]]
        elif op == "l_copy":
            if len(args) != 2 or args[0] not in SLOTS or args[1] not in SLOTS:
                return False
            lsz[args[0]], lld[args[0]] = lsz[args[1]], 1000
            work += 1 + lsz[args[1]]
        elif op == "l_concat":
            if len(args) != 3 or args[0] not in SLOTS or args[1] not in SLOTS:
                return False
            other_len = lsz[args[2]] if args[2] in SLOTS else intlist_len(args[2])
            if other_len is None or lsz[args[1]] + other_len > MAX_SLOT:
                return False
            lsz[args[0]], lld[args[0]] = lsz[args[1]] + other_len, 1000
            work += 1 + lsz[args[0]]
        elif op == "l_rconcat":
            if len(args) != 3 or args[0] not in SLOTS or args[2] not in SLOTS:
                return False
            other_len = intlist_len(args[1])
            if other_len is None or lsz[args[2]] + other_len > MAX_SLOT:
                return False
            lsz[args[0]], lld[args[0]] = lsz[args[2]] + other_len, 1000
            work += 1 + lsz[args[0]]
        elif op == "l_iadd":
            if len(args) != 2 or args[0] not in SLOTS:
                return False
            other_len = lsz[args[1]] if args[1] in SLOTS else intlist_len(args[1])
            if other_len is None or lsz[args[0]] + other_len > MAX_SLOT:
                return False
            lsz[args[0]] += other_len
            work += 1 + lsz[args[0]]
        elif op in ("l_mul", "l_rmul"):
            if len(args) != 3:
                return False
            dst = args[0]
            src, n_str = (args[1], args[2]) if op == "l_mul" else (args[2], args[1])
            if dst not in SLOTS or src not in SLOTS or not num(n_str, POS):
                return False
            n = int(n_str)
            new_size = lsz[src] * n if n > 0 else 0
            if new_size > MAX_SLOT:
                return False
            lsz[dst], lld[dst] = new_size, 1000
            work += 1 + lsz[src] + new_size
        elif op == "l_imul":
            if len(args) != 2 or args[0] not in SLOTS or not num(args[1], POS):
                return False
            s, n = args[0], int(args[1])
            new_size = lsz[s] * n if n > 0 else 0
            if new_size > MAX_SLOT:
                return False
            work += 1 + lsz[s] + new_size
            lsz[s] = new_size
        elif op == "l_cmp":
            if len(args) not in (3, 4) or args[0] not in SLOTS or args[1] not in CMP_OPS:
                return False
            kind = args[2]
            if kind == "nonseq":
                if len(args) != 3:
                    return False
                work += 1
            elif kind == "slot":
                if len(args) != 4 or args[3] not in SLOTS:
                    return False
                work += 1 + min(lsz[args[0]], lsz[args[3]])
            elif kind in ("list", "tuple"):
                if len(args) != 4:
                    return False
                n = intlist_len(args[3])
                if n is None:
                    return False
                work += 1 + min(lsz[args[0]], n)
            else:
                return False
        elif op == "l_notimpl":
            if len(args) != 2 or args[0] not in SLOTS or args[1] not in NOTIMPL:
                return False
            work += 1

        # --- SortedDict (d_*) ---
        elif op == "d_new":
            if len(args) != 4 or args[0] not in SLOTS or args[1] not in D_KEYS or args[2] not in ("none", "pairs", "dict"):
                return False
            if args[2] == "none":
                if args[3] != "-":
                    return False
                n = 0
            else:
                n = pairlist_len(args[3])
                if n is None or n > MAX_SLOT:
                    return False
            dsz[args[0]], dld[args[0]], dkey[args[0]] = n, 1000, args[1]
            work += 1 + n
        elif op == "d_fromkeys":
            if len(args) != 3 or args[0] not in SLOTS or not opt_num(args[2], VALUE):
                return False
            n = intlist_len(args[1])
            if n is None or n > MAX_SLOT:
                return False
            dsz[args[0]], dld[args[0]], dkey[args[0]] = n, 1000, "none"
            work += 1 + n
        elif op == "d_reset":
            if len(args) != 2 or args[0] not in SLOTS or not num(args[1], LOAD):
                return False
            dld[args[0]] = int(args[1])
            work += 1 + dsz[args[0]]
        elif op in ("d_clear", "d_key", "d_len", "d_dump", "d_iter", "d_rev", "d_repr"):
            if len(args) != 1 or args[0] not in SLOTS:
                return False
            s = args[0]
            if op == "d_clear":
                dsz[s] = 0
                work += 1
            elif op in ("d_key", "d_len"):
                work += 1
            else:
                work += 1 + dsz[s] * (4 if op == "d_dump" else 1)
        elif op == "d_set":
            if len(args) != 3 or args[0] not in SLOTS or not num(args[1], VALUE) or not opt_num(args[2], VALUE):
                return False
            if dsz[args[0]] + 1 > MAX_SLOT:
                return False
            dsz[args[0]] += 1
            work += 1
        elif op in ("d_get", "d_del", "d_in"):
            if len(args) != 2 or args[0] not in SLOTS or not num(args[1], VALUE):
                return False
            work += scan_work(dsz[args[0]], dld[args[0]], dkey[args[0]]) if op == "d_del" else 1
        elif op == "d_getdef":
            if len(args) != 3 or args[0] not in SLOTS or not num(args[1], VALUE) or not opt_num(args[2], VALUE):
                return False
            work += 1
        elif op == "d_pop":
            if len(args) not in (2, 3) or args[0] not in SLOTS or not num(args[1], VALUE):
                return False
            if len(args) == 3 and not opt_num(args[2], VALUE):
                return False
            work += scan_work(dsz[args[0]], dld[args[0]], dkey[args[0]])
        elif op in ("d_popitem", "d_peekitem"):
            if len(args) not in (1, 2) or args[0] not in SLOTS:
                return False
            if len(args) == 2 and not num(args[1], POS):
                return False
            work += 1 + dsz[args[0]] // (dld[args[0]] // 2)
            if op == "d_popitem" and (len(args) == 1 or at_end(args[1])):
                dsz[args[0]] = max(dsz[args[0]] - 1, 0)
        elif op == "d_setdefault":
            if len(args) not in (2, 3) or args[0] not in SLOTS or not num(args[1], VALUE):
                return False
            if len(args) == 3 and not opt_num(args[2], VALUE):
                return False
            if dsz[args[0]] + 1 > MAX_SLOT:
                return False
            dsz[args[0]] += 1
            work += 1
        elif op == "d_update":
            if len(args) != 3 or args[0] not in SLOTS or args[1] not in ("dict", "pairs", "slot"):
                return False
            if args[1] == "slot":
                if args[2] not in SLOTS:
                    return False
                n = dsz[args[2]]
            else:
                n = pairlist_len(args[2])
                if n is None:
                    return False
            if dsz[args[0]] + n > MAX_SLOT:
                return False
            dsz[args[0]] += n
            work += 1 + dsz[args[0]] + n
        elif op == "d_copy":
            if len(args) != 2 or args[0] not in SLOTS or args[1] not in SLOTS:
                return False
            dsz[args[0]], dld[args[0]], dkey[args[0]] = dsz[args[1]], 1000, dkey[args[1]]
            work += 1 + dsz[args[1]]
        elif op == "d_or":
            if len(args) not in (3, 4) or args[0] not in SLOTS or args[1] not in SLOTS:
                return False
            kind = args[2]
            if kind == "bad":
                if len(args) != 3:
                    return False
                work += 1
            elif kind == "slot":
                if len(args) != 4 or args[3] not in SLOTS:
                    return False
                n = dsz[args[1]] + dsz[args[3]]
                if n > MAX_SLOT:
                    return False
                dsz[args[0]], dld[args[0]], dkey[args[0]] = n, 1000, dkey[args[1]]
                work += 1 + n
            elif kind == "dict":
                if len(args) != 4:
                    return False
                m = pairlist_len(args[3])
                if m is None or dsz[args[1]] + m > MAX_SLOT:
                    return False
                dsz[args[0]], dld[args[0]], dkey[args[0]] = dsz[args[1]] + m, 1000, dkey[args[1]]
                work += 1 + dsz[args[0]]
            else:
                return False
        elif op == "d_ror":
            if len(args) not in (3, 4) or args[0] not in SLOTS:
                return False
            kind = args[1]
            if kind == "bad":
                if len(args) != 3 or args[2] not in SLOTS:
                    return False
                work += 1
            elif kind == "proxy":
                if len(args) != 4 or args[3] not in SLOTS:
                    return False
                m = pairlist_len(args[2])
                if m is None or dsz[args[3]] + m > MAX_SLOT:
                    return False
                dsz[args[0]], dld[args[0]], dkey[args[0]] = dsz[args[3]] + m, 1000, dkey[args[3]]
                work += 1 + dsz[args[0]]
            else:
                return False
        elif op == "d_ior":
            if len(args) != 3 or args[0] not in SLOTS or args[1] not in ("slot", "dict", "pairs"):
                return False
            if args[1] == "slot":
                if args[2] not in SLOTS:
                    return False
                m = dsz[args[2]]
            else:
                m = pairlist_len(args[2])
                if m is None:
                    return False
            if dsz[args[0]] + m > MAX_SLOT:
                return False
            dsz[args[0]] += m
            work += 1 + dsz[args[0]] + m
        elif op == "d_cmp":
            if len(args) != 4 or args[0] not in SLOTS or args[1] not in ("eq", "ne") or args[2] not in ("slot", "dict"):
                return False
            if args[2] == "slot":
                if args[3] not in SLOTS:
                    return False
                work += 1 + min(dsz[args[0]], dsz[args[3]])
            else:
                m = pairlist_len(args[3])
                if m is None:
                    return False
                work += 1 + min(dsz[args[0]], m)
        elif op in ("d_bl", "d_br", "d_bkl", "d_bkr"):
            if len(args) != 2 or args[0] not in SLOTS or not num(args[1], VALUE):
                return False
            work += 1 + dsz[args[0]] // (dld[args[0]] // 2)
        elif op == "d_index":
            if len(args) != 4 or args[0] not in SLOTS or not num(args[1], VALUE):
                return False
            if not (opt_num(args[2], POS) and opt_num(args[3], POS)):
                return False
            work += 1 + dsz[args[0]]
        elif op == "d_islice":
            if len(args) != 4 or args[0] not in SLOTS:
                return False
            if not (opt_num(args[1], POS) and opt_num(args[2], POS) and args[3] in BOOLS):
                return False
            work += 1 + dsz[args[0]]
        elif op in ("d_irange", "d_irk"):
            if len(args) != 6 or args[0] not in SLOTS:
                return False
            if not (opt_num(args[1], VALUE) and opt_num(args[2], VALUE)):
                return False
            if args[3] not in BOOLS or args[4] not in BOOLS or args[5] not in BOOLS:
                return False
            work += 1 + dsz[args[0]]
        elif op in ("d_vget", "d_vdel"):
            if len(args) != 3 or args[0] not in SLOTS or args[1] not in VIEWS or not num(args[2], POS):
                return False
            work += 1 + dsz[args[0]] // (dld[args[0]] // 2)
            if op == "d_vdel" and at_end(args[2]):
                dsz[args[0]] = max(dsz[args[0]] - 1, 0)
        elif op in ("d_vslice", "d_vdelslice"):
            if len(args) != 5 or args[0] not in SLOTS or args[1] not in VIEWS:
                return False
            if not (opt_num(args[2], POS) and opt_num(args[3], POS) and opt_num(args[4], POS)):
                return False
            work += delslice_work(dsz[args[0]], dld[args[0]], args[4]) if op == "d_vdelslice" else 1 + dsz[args[0]]
        elif op == "d_vsetop":
            if len(args) != 4 or args[0] not in SLOTS or args[1] not in ("keys", "items") or args[2] not in ("and", "or", "sub", "xor") or args[3] not in SLOTS:
                return False
            work += 1 + dsz[args[0]] + dsz[args[3]]

        # --- SortedSet (s_*) ---
        elif op == "s_new":
            if len(args) != 3 or args[0] not in SLOTS or args[1] not in S_KEYS:
                return False
            n = 0 if args[2] == "-" else intlist_len(args[2])
            if n is None or n > MAX_SLOT:
                return False
            ssz[args[0]], sld[args[0]], skey[args[0]] = n, 1000, args[1]
            work += 1 + n
        elif op == "s_reset":
            if len(args) != 2 or args[0] not in SLOTS or not num(args[1], LOAD):
                return False
            sld[args[0]] = int(args[1])
            work += 1 + ssz[args[0]]
        elif op in ("s_clear", "s_key", "s_len", "s_dump", "s_iter", "s_rev", "s_repr"):
            if len(args) != 1 or args[0] not in SLOTS:
                return False
            s = args[0]
            if op == "s_clear":
                ssz[s] = 0
                work += 1
            elif op in ("s_key", "s_len"):
                work += 1
            else:
                work += 1 + ssz[s] * (3 if op == "s_dump" else 1)
        elif op == "s_add":
            if len(args) != 2 or args[0] not in SLOTS or not num(args[1], VALUE):
                return False
            if ssz[args[0]] + 1 > MAX_SLOT:
                return False
            ssz[args[0]] += 1
            work += 1
        elif op in ("s_discard", "s_remove", "s_in", "s_count"):
            if len(args) != 2 or args[0] not in SLOTS or not num(args[1], VALUE):
                return False
            work += scan_work(ssz[args[0]], sld[args[0]], skey[args[0]]) if op in ("s_discard", "s_remove") else 1
        elif op in ("s_get", "s_del"):
            if len(args) != 2 or args[0] not in SLOTS or not num(args[1], POS):
                return False
            work += 1 + ssz[args[0]] // (sld[args[0]] // 2)
            if op == "s_del" and at_end(args[1]):
                ssz[args[0]] = max(ssz[args[0]] - 1, 0)
        elif op == "s_pop":
            if len(args) not in (1, 2) or args[0] not in SLOTS:
                return False
            if len(args) == 2 and not num(args[1], POS):
                return False
            work += 1 + ssz[args[0]] // (sld[args[0]] // 2)
            if len(args) == 1 or at_end(args[1]):
                ssz[args[0]] = max(ssz[args[0]] - 1, 0)
        elif op in ("s_slice", "s_delslice"):
            if len(args) != 4 or args[0] not in SLOTS:
                return False
            if not (opt_num(args[1], POS) and opt_num(args[2], POS) and opt_num(args[3], POS)):
                return False
            work += delslice_work(ssz[args[0]], sld[args[0]], args[3]) if op == "s_delslice" else 1 + ssz[args[0]]
        elif op == "s_copy":
            if len(args) != 2 or args[0] not in SLOTS or args[1] not in SLOTS:
                return False
            ssz[args[0]], sld[args[0]], skey[args[0]] = ssz[args[1]], 1000, skey[args[1]]
            work += 1 + ssz[args[1]]
        elif op == "s_cmp":
            if len(args) != 4 or args[0] not in SLOTS or args[1] not in CMP_OPS or args[2] not in ("slot", "set", "frozenset", "list"):
                return False
            if args[2] == "slot":
                if args[3] not in SLOTS:
                    return False
                work += 1 + ssz[args[0]] + ssz[args[3]]
            else:
                m = intlist_len(args[3])
                if m is None:
                    return False
                work += 1 + ssz[args[0]] + m
        elif op == "s_pred":
            if len(args) != 3 or args[0] not in SLOTS or args[1] not in ("isdisjoint", "issubset", "issuperset"):
                return False
            m = ssz[args[2]] if args[2] in SLOTS else intlist_len(args[2])
            if m is None:
                return False
            work += 1 + ssz[args[0]] + m
        elif op == "s_bin":
            if len(args) != 4 or args[0] not in SLOTS or args[1] not in SLOTS or args[2] not in ("sub", "and", "xor", "or", "rand", "rxor", "ror"):
                return False
            m = ssz[args[3]] if args[3] in SLOTS else intlist_len(args[3])
            if m is None:
                return False
            out_n = ssz[args[1]] + m if args[2] in ("or", "ror", "xor", "rxor") else ssz[args[1]]
            if out_n > MAX_SLOT:
                return False
            ssz[args[0]], sld[args[0]], skey[args[0]] = out_n, 1000, skey[args[1]]
            work += 1 + ssz[args[1]] + m + out_n
        elif op == "s_multi":
            if len(args) != 5 or args[0] not in SLOTS or args[1] not in SLOTS or args[2] not in ("diff", "inter", "union"):
                return False
            m1, m2 = intlist_len(args[3]), intlist_len(args[4])
            if m1 is None or m2 is None:
                return False
            out_n = ssz[args[1]] + m1 + m2 if args[2] == "union" else ssz[args[1]]
            if out_n > MAX_SLOT:
                return False
            ssz[args[0]], sld[args[0]], skey[args[0]] = out_n, 1000, skey[args[1]]
            work += 1 + ssz[args[1]] + m1 + m2 + out_n
        elif op == "s_upd":
            if len(args) not in (3, 4) or args[0] not in SLOTS or args[1] not in ("diff", "inter", "symdiff", "union"):
                return False
            if args[1] == "symdiff" and len(args) != 3:
                return False
            m1 = ssz[args[2]] if args[2] in SLOTS else intlist_len(args[2])
            m2 = 0 if len(args) == 3 else (ssz[args[3]] if args[3] in SLOTS else intlist_len(args[3]))
            if m1 is None or m2 is None:
                return False
            out_n = ssz[args[0]] + m1 + m2 if args[1] in ("union", "symdiff") else ssz[args[0]]
            if out_n > MAX_SLOT:
                return False
            ssz[args[0]] = out_n
            work += 1 + out_n + m1 + m2
            if args[1] == "diff":  # up to a quarter of the set is removed one element at a time
                work += min(m1 + m2, out_n // 4) * scan_work(out_n, sld[args[0]], skey[args[0]])
        elif op in ("s_bl", "s_br", "s_bkl", "s_bkr"):
            if len(args) != 2 or args[0] not in SLOTS or not num(args[1], VALUE):
                return False
            work += 1 + ssz[args[0]] // (sld[args[0]] // 2)
        elif op == "s_index":
            if len(args) != 4 or args[0] not in SLOTS or not num(args[1], VALUE):
                return False
            if not (opt_num(args[2], POS) and opt_num(args[3], POS)):
                return False
            work += 1 + ssz[args[0]]
        elif op == "s_islice":
            if len(args) != 4 or args[0] not in SLOTS:
                return False
            if not (opt_num(args[1], POS) and opt_num(args[2], POS) and args[3] in BOOLS):
                return False
            work += 1 + ssz[args[0]]
        elif op in ("s_irange", "s_irk"):
            if len(args) != 6 or args[0] not in SLOTS:
                return False
            if not (opt_num(args[1], VALUE) and opt_num(args[2], VALUE)):
                return False
            if args[3] not in BOOLS or args[4] not in BOOLS or args[5] not in BOOLS:
                return False
            work += 1 + ssz[args[0]]
        else:
            return False

        if work > MAX_WORK:
            return False

    return True
