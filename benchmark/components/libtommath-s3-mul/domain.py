"""The input domain of libtommath-s3-mul, as code. in_domain(data) is True for every input the benchmark may use.

Every line is checked against a table of operations. A running upper bound on the size of each register
(in 28-bit digits) keeps numbers below MAX_DIGITS and the total work of a script below MAX_WORK."""
import re

MAX_BYTES = 2_000_000
MAX_LINES = 20_000
MAX_DIGITS = 4000
MAX_WORK = 100_000_000
INT_MAX = 2_147_000_000     # leaves room for the additions upstream does on an int
TOO_MANY = 28 * 76_695_850  # a shift by this many bits or more always fails with MP_OVF

UINT = re.compile(rb"0|[1-9][0-9]{0,19}")
INT = re.compile(rb"0|-?[1-9][0-9]{0,18}")
VALUE = re.compile(rb"0|-?[1-9a-f][0-9a-f]*")
HEX = re.compile(rb"-|(?:[0-9a-f]{2})+")


class Bad(Exception):
    pass


def check(ok):
    if not ok:
        raise Bad


def integer(tok, lo, hi):
    check(INT.fullmatch(tok) is not None)
    n = int(tok)
    check(lo <= n <= hi)
    return n


def unsigned(tok, lo, hi):
    check(UINT.fullmatch(tok) is not None)
    n = int(tok)
    check(lo <= n <= hi)
    return n


def register(tok):
    return unsigned(tok, 0, 15)


def maybe(tok):
    """An output register or "-" for none."""
    return None if tok == b"-" else register(tok)


def digit(tok):
    return unsigned(tok, 0, (1 << 28) - 1)


def choice(tok, *allowed):
    check(tok in allowed)
    return tok


def distinct(*regs):
    regs = [r for r in regs if r is not None]
    check(len(set(regs)) == len(regs))


class Script:
    def __init__(self):
        self.n = [0] * 16        # upper bound on the digits of each register
        self.set = [False] * 16  # known not to be zero: straight from `set`
        self.armed = False       # an allocation may fail from now on
        self.work = 0

    def out(self, reg, digits, sure=False):
        """`reg` receives a result of at most this many digits; unless `sure`, it may also keep its old value."""
        if reg is not None:
            check(digits <= MAX_DIGITS)
            self.n[reg] = max(digits, 0 if sure and not self.armed else self.n[reg])
            self.set[reg] = False

    def cost(self, steps):
        self.work += 200 + steps
        check(self.work <= MAX_WORK)

    # Each method checks the arguments of one operation, bounds its result and adds its cost.

    def op_set(self, r, value, alloc=b"0"):
        r, _ = register(r), check(VALUE.fullmatch(value) is not None)
        unsigned(alloc, 0, 2 * MAX_DIGITS)
        n = (len(value.lstrip(b"-")) + 6) // 7
        check(n <= MAX_DIGITS)
        self.n[r], self.set[r] = n, value != b"0"
        self.cost(8 * n)

    def op_show(self, r):
        self.cost(40 * self.n[register(r)])

    def op_dump(self):
        self.cost(40 * sum(self.n))

    def op_fail(self, n):
        self.armed |= unsigned(n, 0, 1_000_000) > 0

    def op_add(self, a, b, c):
        a, b, c = register(a), register(b), register(c)
        n = max(self.n[a], self.n[b]) + 1
        self.out(c, n, True)
        self.cost(40 * n)

    def op_cut(self, kmul, ksqr, tmul, tsqr):
        self.cutoff = unsigned(kmul, 4, INT_MAX)
        unsigned(ksqr, 4, INT_MAX)
        unsigned(tmul, 6, INT_MAX)
        unsigned(tsqr, 6, INT_MAX)

    op_sub = op_uadd = op_usub = op_add

    def op_cmp(self, a, b):
        self.cost(self.n[register(a)] + self.n[register(b)])

    def op_cmpd(self, a, d):
        register(a), digit(d)

    def unary(self, a, c, extra=0):
        a, c = register(a), register(c)
        n = self.n[a] + extra
        self.out(c, n, True)
        self.cost(40 * n)

    op_copy = op_neg = op_abs = unary

    def op_mul(self, a, b, c):
        a, b, c = register(a), register(b), register(c)
        n = self.n[a] + self.n[b] + 1
        self.cost(40 * n + 2 * self.n[a] * self.n[b])
        self.out(c, n, True)

    def op_mullow(self, a, b, c, digs):
        digs = integer(digs, -INT_MAX, MAX_DIGITS)
        self.op_mul(a, b, c)
        self.out(register(c), max(digs, self.n[register(c)], 0))
        self.cost(40 * max(digs, 0))

    def with_digit(self, a, d, c):
        a, _, c = register(a), digit(d), register(c)
        n = self.n[a] + 1
        self.out(c, n, True)
        self.cost(40 * n)

    op_addd = op_subd = with_digit

    op_muld = with_digit

    def op_lshd(self, a, n):
        a, n = register(a), integer(n, -INT_MAX, INT_MAX)
        if n <= MAX_DIGITS:
            if n > 0:
                self.out(a, self.n[a] + n if self.n[a] else 0)
        else:
            check(n >= TOO_MANY // 28)
        self.cost(40 * self.n[a])


def in_domain(data):
    if len(data) > MAX_BYTES or data.count(b"\n") > MAX_LINES:
        return False
    script = Script()
    try:
        for line in data.split(b"\n"):
            if not line:
                continue
            name, *args = line.split(b" ")
            method = getattr(script, "op_" + name.decode("ascii"), None)
            check(method is not None)
            method(*args)
    except (Bad, TypeError, UnicodeDecodeError):
        return False
    return True
