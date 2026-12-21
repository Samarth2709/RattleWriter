"""The input domain of jimtcl-s2-glob, as code. in_domain(data) is True for every input the benchmark may use."""
import math
import re

LIMIT = 2_000_000
MAX_LINE_WORK = 5_000_000
MAX_TOTAL_WORK = 20_000_000
MAX_STAR_RUNS = 20

HEX = re.compile(rb"-|(?:[0-9a-f]{2})+")
GLOB_LINE = re.compile(rb"g ([01]) (-|(?:[0-9a-f]{2})+) (-|(?:[0-9a-f]{2})+)")
CHARSET_LINE = re.compile(rb"c ([0-3]) (0|[1-9][0-9]{0,6}) (-|(?:[0-9a-f]{2})+)")


def _decode(tok):
    return b"" if tok == b"-" else bytes.fromhex(tok.decode("ascii"))


def _star_runs(pat):
    runs = 0
    stars = 0
    in_star = False
    for b in pat:
        if b == 42:  # '*'
            stars += 1
            if not in_star:
                runs += 1
                in_star = True
        else:
            in_star = False
    return runs, len(pat) - (stars - runs)


def in_domain(data):
    if len(data) > LIMIT:
        return False
    if not data:
        return True
    if not data.endswith(b"\n"):
        return False
    total_work = 0
    for line in data[:-1].split(b"\n"):
        m = GLOB_LINE.fullmatch(line)
        if m is not None:
            pat = _decode(m.group(2))
            s = _decode(m.group(3))
            slen = len(s)
            if slen == 0:
                if b"\x00" in pat:
                    return False
                if len(pat) > 1 and pat[0] == 63:  # '?'
                    return False
            runs, plen_eff = _star_runs(pat)
            if runs > MAX_STAR_RUNS:
                return False
            if runs == 0:
                work = max(1, len(pat))
            elif runs == 1:
                work = (slen + 1) * max(1, plen_eff)
            else:
                if slen > 4000:
                    return False
                work = math.comb(slen + runs, runs) * max(1, plen_eff)
            if work > MAX_LINE_WORK:
                return False
            total_work += work
            if total_work > MAX_TOTAL_WORK:
                return False
            continue
        m = CHARSET_LINE.fullmatch(line)
        if m is not None:
            cp = int(m.group(2))
            if cp > 0x1FFFFF:
                return False
            pat_tok = m.group(3)
            plen = 0 if pat_tok == b"-" else len(pat_tok) // 2
            total_work += max(1, plen)
            if total_work > MAX_TOTAL_WORK:
                return False
            continue
        return False
    return True
