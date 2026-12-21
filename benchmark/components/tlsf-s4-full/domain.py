"""The input domain of tlsf-s4-full, as code. in_domain(data) is True for every input the benchmark may use."""
import re

UINT = re.compile(rb"0|[1-9][0-9]*")
U64 = (1 << 64) - 1
ARENA = 1 << 20                  # the largest dynamic pool
BACKING = ARENA + 65536          # the runner's buffer
MAX_SIZE = (1 << 19) - 8         # TLSF_MAX_SIZE
MAX_POOL = (1 << 19) + 16        # TLSF_MAX_POOL_BYTES
SLOT = (0, 2047)
ANY = (0, U64)

# Every command with the range of each argument.
COMMANDS = {
    b"dyn": (),
    b"init": ((0, ARENA), (0, BACKING)),
    b"setcap": ((0, ARENA),),
    b"refuse": ((0, 100),),
    b"refuse_shrink": ((0, 1),),
    b"alloc": (SLOT, ANY),
    b"free": (SLOT,),
    b"dump": (),
    b"verify": (),
    b"reset": (),
    b"append": ((0, ARENA), ANY),
    b"append_sep": ((0, 4096),),
    b"append_end": ((0, 64), ANY),
    b"stats": (),
    b"edge_nulls": (),
    b"calloc": (SLOT, ANY, ANY),
    b"aalloc": (SLOT, ANY, ANY),
    b"realloc": (SLOT, ANY),
    b"usable": (SLOT,),
    b"check": (),
    b"probe": (),
    b"poke_null": (),
    b"poke_arena": ((0, 7),),
    b"poke_total": (ANY,),
    b"poke_size": ((0, 2047), ANY),
    b"poke_span": ((0, 2047), (0, 2047)),
    b"poke_free": ((0, 2047),),
    b"poke_pfree": ((0, 2047),),
    b"poke_prev": ((0, 2047), (0, 2047)),
    b"poke_next_free": ((0, 2047), (0, 2048)),
    b"poke_prev_free": ((0, 2047), (0, 2048)),
    b"poke_head": ((0, 12), (0, 31), (0, 2048)),
    b"poke_fl": ((0, (1 << 32) - 1),),
    b"poke_sl": ((0, 12), (0, (1 << 32) - 1)),
}


def in_domain(data):
    if len(data) > 100_000:
        return False
    ops = dumps = verifies = 0
    work = 0            # bytes filled and checked, at most
    volume = 0          # blocks printed by dump, at most
    blocks = 2          # blocks the pool can hold now, at most
    largest = {}        # slot -> largest size asked for so far
    checks = probes = pokes = resized = 0   # the last two since the last probe
    for line in data.split(b"\n"):
        if not line:
            continue
        ops += 1
        parts = line.split(b" ")
        ranges = COMMANDS.get(parts[0])
        if ranges is None or len(parts) != len(ranges) + 1:
            return False
        args = []
        for tok, (lo, hi) in zip(parts[1:], ranges):
            if len(tok) > 20 or UINT.fullmatch(tok) is None or not lo <= int(tok) <= hi:
                return False
            args.append(int(tok))
        cmd = parts[0].decode()
        if cmd == "dyn":
            blocks = 2
        elif cmd == "init":
            if args[0] + args[1] > BACKING:
                return False
            if 40 <= (args[1] - -args[0] % 8) // 8 * 8 <= MAX_POOL:   # tlsf_pool_init succeeds
                blocks = 2
        elif cmd == "append":
            if args[1] < ARENA and args[0] + args[1] > BACKING:
                return False
            blocks += 2
        elif cmd == "append_end":
            blocks += 2
        elif cmd in ("alloc", "calloc", "aalloc", "realloc", "free"):
            size = args[1] * args[2] if cmd == "calloc" else args[-1] if len(args) > 1 else 0
            if size > MAX_SIZE:
                size = 0
            largest[args[0]] = max(size, largest.get(args[0], 0))
            work += size + largest[args[0]]
            blocks += 2
        elif cmd == "dump":
            dumps += 1
            volume += blocks
        elif cmd == "verify":
            verifies += 1
        elif cmd.startswith("poke_"):
            pokes += 1
            resized += cmd in ("poke_size", "poke_span")
            if pokes > 8 or resized > 1:
                return False
            if cmd == "poke_size" and (args[1] % 8 or 24 <= args[1] < ARENA or args[1] >= 1 << 62):
                return False
        elif cmd == "probe":
            pokes = resized = 0
            probes += 1
        elif cmd == "check":
            checks += 1
    return ops <= 5000 and dumps <= 500 and verifies <= 100 and volume <= 100_000 and work <= 1 << 25 \
        and checks <= 500 and probes <= 500
