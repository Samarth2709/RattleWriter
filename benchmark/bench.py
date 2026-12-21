#!/usr/bin/env python3
"""bench: build, record, validate and score RattleWriter benchmark components.

Python 3.10+, standard library only. Python coverage needs the `coverage`
package in the interpreter that runs this file. See SPEC.md for the layout.
"""
import argparse
import base64
import collections
import concurrent.futures as cf
import errno
import fcntl
import hashlib
import importlib.util
import json
import os
import platform
import random
import re
import selectors
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from select import select as wait_readable
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mutants  # noqa: E402

VERSION = "0.3.0"
ROOT = Path(__file__).resolve().parent
COMPONENTS = ROOT / "components"

SIZES = ("S1", "S2", "S3", "S4", "S5")
TYPES = ("stateful-engine", "format-processor", "rule-engine", "bit-exact-kernel")
# Every in-scope line must be executed by a hidden case or be listed, with a reason, in the private
# unreachable.json. Planted bugs listed, with a reason, in equivalent.json do not count.
KILL_RATE_TARGET = 95      # percent of the planted bugs
MUTANT_SAMPLE = 300        # planted bugs per component, chosen at random; all of them if there are fewer
SCAN_SECONDS = 120         # after a timeout, how long to keep looking for a case where a planted bug prints a wrong output
MAX_KNOWN_MISSES = 2       # translation mistakes that may stay uncaught if known_misses.json says why
MIN_CASES = {"S1": 2000, "S2": 3000, "S3": 4000, "S4": 5000, "S5": 5000}
MIN_FAULTS = {"S1": 10, "S2": 20, "S3": 30, "S4": 40, "S5": 50}
MAX_EXAMPLES = 40
MAX_OUTPUT = 64 << 20      # bytes one run may print
MAX_MEMORY_MB = 2048       # resident memory one run may use

SAN = "-O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all -fno-omit-frame-pointer"
MSAN = "-O1 -g -fsanitize=memory -fno-sanitize-recover=all -fno-omit-frame-pointer"
VARIANTS = {
    "c": {
        "ref": {"cflags": "-O2"},
        "O0": {"cflags": "-O0"},
        "san": {"cflags": SAN},
        "clang": {"cflags": "-O2", "cc": "clang"},
        "msan": {"cflags": MSAN, "cc": "clang"},
        "cov": {"cflags": "-O0 -g --coverage"},
    },
    "python": {
        "ref": {},
        "hash1": {"env": {"PYTHONHASHSEED": "1"}},
        "hash2": {"env": {"PYTHONHASHSEED": "987654321"}},
        "cov": {},
    },
    "rust": {
        "ref": {"cargo_flags": "--release", "profile": "release"},
        "debug": {"cargo_flags": "", "profile": "debug"},
        "cov": {"cargo_flags": "--release", "profile": "release",
                "build_env": {"RUSTFLAGS": "-C instrument-coverage"}},
    },
}
# A case is recorded only if all of these accept it and agree on the output.
RECORD_VARIANTS = {"c": ["ref", "san"], "python": ["ref"], "rust": ["ref", "debug"]}
# Planted bugs are compiled with this variant (the fastest to build).
MUTANT_VARIANT = {"c": "O0", "python": "ref", "rust": "ref"}


def check_variants(lang):
    """Every variant that must reproduce the recorded outputs exactly."""
    v = {"c": ["ref", "O0", "san"], "python": ["ref", "hash1", "hash2"], "rust": ["ref", "debug"]}[lang]
    if lang == "c" and sys.platform == "linux" and shutil.which("clang"):
        v = v + ["clang", "msan"]  # a second compiler, and reads of uninitialised memory
    return v


def die(msg):
    print(f"bench: {msg}", file=sys.stderr)
    sys.exit(2)


def private_root():
    p = os.environ.get("RW_PRIVATE")
    if p:
        return Path(p)
    for c in (ROOT.parent.parent / "private", Path("/opt/rattlewriter-private")):
        if c.is_dir():
            return c
    die("hidden-data directory not found; set RW_PRIVATE")


def work_root():
    return Path(os.environ.get("RW_WORK") or ROOT / ".work")


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256_file(p):
    return sha256_bytes(Path(p).read_bytes())


def write_atomic(path, text):
    tmp = Path(f"{path}.tmp")
    tmp.write_text(text)
    tmp.replace(path)


def write_json(path, obj):
    write_atomic(path, json.dumps(obj, indent=1) + "\n")


def read_source(path):
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as f:
        return f.read()


def write_source(path, text):
    with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
        f.write(text)


IGNORED = {"__pycache__", "target", ".DS_Store", ".work"}


def tree_files(d):
    out = []
    for p in sorted(Path(d).rglob("*")):
        if p.is_file() and not (set(p.relative_to(d).parts) & IGNORED):
            out.append(p)
    return out


def tree_hash(d):
    h = hashlib.sha256()
    for p in tree_files(d):
        h.update(str(p.relative_to(d)).encode() + b"\0" + sha256_file(p).encode() + b"\n")
    return h.hexdigest()


class Component:
    def __init__(self, cid):
        self.id = cid
        self.dir = COMPONENTS / cid
        if not (self.dir / "component.json").is_file():
            die(f"no such component: {cid}")
        self.meta = json.loads((self.dir / "component.json").read_text())
        self.lang = self.meta["language"]
        self.size = self.meta["size"]
        self.timeout = self.meta.get("timeout_s", 10)

    @property
    def private(self):
        return private_root() / self.id

    def scope(self):
        """[(relative path, set of 1-based line numbers)] for the code under test."""
        out = []
        for s in self.meta["scope"]:
            n = len((self.dir / s["path"]).read_text(errors="replace").splitlines())
            lines = set()
            for a, b in s.get("lines") or [[1, n]]:
                lines.update(range(a, b + 1))
            out.append((s["path"], lines))
        return out

    def scope_loc(self):
        total = 0
        for path, lines in self.scope():
            src = (self.dir / path).read_text(errors="replace").splitlines()
            total += sum(1 for i in lines if i <= len(src) and src[i - 1].strip())
        return total


def load_module(path, name, **attrs):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    for k, v in attrs.items():
        setattr(mod, k, v)
    spec.loader.exec_module(mod)
    return mod


def load_domain(comp):
    path = comp.dir / "domain.py"
    if not path.is_file():
        die(f"{comp.id}: no domain.py")
    return load_module(path, f"domain_{comp.id.replace('-', '_')}").in_domain


def all_ids():
    return sorted(p.parent.name for p in COMPONENTS.glob("*/component.json"))


def select(args):
    ids = all_ids() if getattr(args, "all", False) else args.ids
    if not ids:
        die("give a component id or --all")
    return [Component(i) for i in ids]


# ---------------------------------------------------------------- build and run

class BuildError(Exception):
    pass


def expand(tokens, subs):
    out = []
    for t in tokens:
        if t in ("{cflags}", "{cargo_flags}"):
            out.extend(shlex.split(subs.get(t[1:-1], "")))
            continue
        for k, v in subs.items():
            t = t.replace("{" + k + "}", v)
        out.append(t)
    return out


def base_env(extra=None):
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", "/"),
        "LC_ALL": "C", "LANG": "C", "TZ": "UTC",
        "ASAN_OPTIONS": "detect_leaks=0",
        "UBSAN_OPTIONS": "halt_on_error=1",
    }
    for k in ("CARGO_HOME", "RUSTUP_HOME", "TMPDIR"):
        if k in os.environ:
            env[k] = os.environ[k]
    env.update(extra or {})
    return env


def subs_for(comp, variant):
    v = VARIANTS[comp.lang][variant]
    return {
        "cc": v.get("cc") or os.environ.get("CC", "cc"),
        "python": sys.executable,
        "cflags": v.get("cflags", ""),
        "cargo_flags": v.get("cargo_flags", ""),
        "profile": v.get("profile", ""),
    }


def apply_edits(dest, edits):
    """Each edit replaces `old` with `new` in `path`, at `line` and `col` or, without them, where `old` occurs once."""
    for e in edits:
        p = Path(dest) / e["path"]
        src = read_source(p)
        if "col" in e:
            pos = mutants.offset_of(src, e["line"], e["col"])
        elif "line" in e:
            pos = src.find(e["old"], mutants.offset_of(src, e["line"], 0))
        else:
            if src.count(e["old"]) != 1:
                raise BuildError(f"{e['path']}: text occurs {src.count(e['old'])} times, not once: {e['old'][:80]!r}")
            pos = src.index(e["old"])
        if pos < 0 or not src.startswith(e["old"], pos):
            raise BuildError(f"{e['path']}: text not found: {e['old'][:80]!r}")
        out = src[:pos] + e["new"] + src[pos + len(e["old"]):]
        if p.suffix == ".py":
            try:
                compile(out.encode("utf-8", "surrogateescape"), str(p), "exec")
            except (SyntaxError, ValueError) as err:
                raise BuildError(f"{e['path']}: {err}")
        write_source(p, out)


def build(comp, variant, dest=None, edits=None, force=False):
    """Copy the component into the work area and build it there. Returns the directory."""
    v = VARIANTS[comp.lang][variant]
    dest = Path(dest or work_root() / comp.id / variant)
    stamp = dest / ".rw-stamp"
    want = f"{tree_hash(comp.dir)} {variant} {platform.machine()}"
    if not edits and not force and stamp.is_file() and stamp.read_text() == want:
        return dest
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(comp.dir, dest, ignore=shutil.ignore_patterns("examples", *IGNORED))
    if edits:
        apply_edits(dest, edits)
    subs = subs_for(comp, variant)
    for cmd in comp.meta.get("build", []):
        r = subprocess.run(expand(cmd, subs), cwd=dest, capture_output=True,
                           env=base_env(v.get("build_env")))
        if r.returncode:
            raise BuildError(f"{comp.id} [{variant}]: {' '.join(cmd)}\n"
                             + r.stderr.decode(errors="replace")[-3000:])
    if not edits:
        stamp.write_text(want)
    return dest


def run_argv(comp, variant):
    return expand(comp.meta["run"], subs_for(comp, variant))


SLOTS = int(os.environ.get("RW_SLOTS") or max(1, (os.cpu_count() or 4) // 4))
LOAD_SUSPECT = ("timeout", "exit:-9")  # ways to fail that a busy machine can cause by itself: no proof of a catch


def take_slot():
    """Commands that run many programs share the machine: at most SLOTS at a time, the rest wait their turn."""
    d = Path(tempfile.gettempdir()) / f"rattlewriter-slots-{os.getuid()}"
    d.mkdir(exist_ok=True)
    files = [open(d / str(i), "w") for i in range(SLOTS)]
    told = False
    while True:
        for f in files:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return f
            except BlockingIOError:
                pass
        if not told:
            print(f"bench: waiting for one of {SLOTS} slots on this machine", file=sys.stderr, flush=True)
            told = True
        time.sleep(1)


class Run(NamedTuple):
    status: str  # "ok", "exit:<n>", "timeout", "output-limit", "memory" or "spawn:<errno>"
    out: bytes
    err: bytes
    secs: float


def resident_mb(pid):
    try:
        if sys.platform == "linux":
            return int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE") >> 20
        return int(subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True).stdout or 0) >> 10
    except (OSError, ValueError):
        return 0


def run_one(argv, cwd, data, timeout, env, max_out=MAX_OUTPUT):
    """Run one program on one input, with limits on time, output and memory."""
    for wait in (0.1, 0.5, 2, 5, 15, 30, 60, None):
        t0 = time.monotonic()
        try:
            p = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE)
            break
        except OSError as e:
            if e.errno not in (errno.EAGAIN, errno.ENOMEM, errno.EMFILE, errno.ENFILE, errno.ETXTBSY):
                return Run(f"spawn:{e.errno}", b"", str(e).encode(), 0.0)
            if wait is None:  # says nothing about the program, so it must not become a result
                die(f"this machine cannot start more programs: {e}")
            time.sleep(wait)
    out, err, sent, limit, look = bytearray(), bytearray(), 0, None, 0.2
    with selectors.DefaultSelector() as sel:
        os.set_blocking(p.stdin.fileno(), False)
        if data:
            sel.register(p.stdin, selectors.EVENT_WRITE)
        else:
            p.stdin.close()
        sel.register(p.stdout, selectors.EVENT_READ)
        sel.register(p.stderr, selectors.EVENT_READ)
        while sel.get_map() and not limit:
            now = time.monotonic() - t0
            if now >= timeout:
                limit = "timeout"
                break
            if now >= look:
                look *= 2
                if resident_mb(p.pid) > MAX_MEMORY_MB:
                    limit = "memory"
                    break
            for key, _ in sel.select(min(timeout, look) - now):
                if key.fileobj is p.stdin:
                    try:
                        sent += os.write(p.stdin.fileno(), data[sent:sent + 65536])
                    except BlockingIOError:
                        continue
                    except OSError:  # the program closed stdin early
                        sent = len(data)
                    if sent >= len(data):
                        sel.unregister(p.stdin)
                        p.stdin.close()
                    continue
                chunk = os.read(key.fileobj.fileno(), 65536)
                if not chunk:
                    sel.unregister(key.fileobj)
                elif key.fileobj is p.stdout:
                    out += chunk
                    if len(out) > max_out:
                        limit = "output-limit"
                elif len(err) < 65536:
                    err += chunk
    if not limit:
        try:
            p.wait(max(0.01, timeout - (time.monotonic() - t0)))
        except subprocess.TimeoutExpired:
            limit = "timeout"
    if limit:
        p.kill()
    p.wait()
    for f in (p.stdin, p.stdout, p.stderr):
        try:
            f.close()
        except OSError:
            pass
    secs = time.monotonic() - t0
    if limit:
        return Run(limit, b"", bytes(err), secs)
    return Run("ok" if p.returncode == 0 else f"exit:{p.returncode}", bytes(out), bytes(err), secs)


def run_patiently(argv, cwd, data, timeout, env):
    """A timeout counts only if the input also fails with four times the limit, so a busy machine cannot fake one."""
    r = run_one(argv, cwd, data, timeout, env)
    return run_one(argv, cwd, data, timeout * 4, env) if r.status == "timeout" else r


class Server:
    """A Python runner loaded once (pyserver.py); each input runs in a forked copy."""
    STATUS = ("ok", "exit:1", "timeout", "output-limit", "memory")

    def __init__(self, argv, cwd, env, extra=()):
        self.argv, self.cwd, self.env, self.extra = argv, cwd, env, list(extra)
        self.start()

    def start(self):
        self.p = subprocess.Popen([self.argv[0], str(ROOT / "pyserver.py"), *self.argv[1:], *self.extra], cwd=self.cwd,
                                  env=self.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.broken = self.reply(60)
        if self.broken.status == "ok":
            self.broken = None

    def reply(self, timeout):
        deadline, got, need = time.monotonic() + timeout, bytearray(), 17
        while len(got) < need:
            left = deadline - time.monotonic()
            if left <= 0 or not wait_readable([self.p.stdout], [], [], left)[0]:
                self.p.kill()
                return Run("timeout", b"", b"no answer", timeout)
            chunk = os.read(self.p.stdout.fileno(), 1 << 16)
            if not chunk:
                return Run("exit:1", b"", b"the runner could not be loaded", 0.0)
            got += chunk
            if len(got) >= 17:
                need = 17 + struct.unpack("<Q", got[9:17])[0]
        status, secs, _ = struct.unpack("<BdQ", got[:17])
        body = bytes(got[17:need])
        return Run(self.STATUS[status], body if status == 0 else b"", b"" if status == 0 else body, secs)

    def run(self, data, timeout, max_out=MAX_OUTPUT):
        """One input. A server that dies (killed from outside, or no process slot for its fork) says nothing about the
        code under test, so it is started again; taking its death for a result would count planted bugs as caught."""
        for wait in (0, 0.5, 2, 5, 15, 30, 60):
            r = self.broken or self.attempt(data, timeout, max_out)
            if r.err not in (b"the runner could not be loaded", b"the runner died"):
                break
            self.close()
            time.sleep(wait)
            self.start()
        else:
            die("the process that runs the Python runner keeps dying; is the machine out of processes or memory?")
        return r

    def attempt(self, data, timeout, max_out):
        try:
            self.p.stdin.write(struct.pack("<dQQ", timeout, max_out, len(data)) + data)
            self.p.stdin.flush()
        except OSError:
            return Run("exit:1", b"", b"the runner died", 0.0)
        return self.reply(timeout + 30)

    def close(self, wait=0.0):
        try:
            self.p.stdin.close()
        except OSError:
            pass
        try:
            self.p.wait(wait or 5)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()
        self.p.stdout.close()


def shares_startup(comp):
    """Python components run through Server unless RW_FRESH=1, as in the official recording."""
    return comp.lang == "python" and os.environ.get("RW_FRESH") != "1" and hasattr(os, "fork")


def map_server(make, inputs, jobs, fn):
    """fn(server, input) for every input, each worker with its own server. Returns the results in order."""
    out, todo, lock = [None] * len(inputs), iter(range(len(inputs))), threading.Lock()

    def work(_):
        server = make()
        try:
            while True:
                with lock:
                    i = next(todo, None)
                if i is None:
                    return
                out[i] = fn(server, inputs[i])
        finally:
            server.close(120)
    with cf.ThreadPoolExecutor(jobs) as ex:
        list(ex.map(work, range(min(jobs, max(1, len(inputs))))))
    return out


def run_original(comp, variant, inputs, jobs):
    d = build(comp, variant)
    argv = run_argv(comp, variant)
    env = base_env(VARIANTS[comp.lang][variant].get("env"))
    if shares_startup(comp):
        def one(server, data):
            r = server.run(data, comp.timeout)
            return server.run(data, comp.timeout * 4) if r.status == "timeout" else r
        return map_server(lambda: Server(argv, d, env), inputs, jobs, one)
    with cf.ThreadPoolExecutor(jobs) as ex:
        return list(ex.map(lambda data: run_patiently(argv, d, data, comp.timeout, env), inputs))


def fingerprints(comp, variant, inputs, jobs):
    """[(status, hash of the output, stderr)] for the original built as `variant`.

    Clean results are remembered per input until the code, the build or the toolchain changes, so a
    repeated recording only runs new inputs. RW_FRESH=1 ignores what is remembered.
    """
    path = comp.private / "variant_cache.json"
    fresh, behaviour = os.environ.get("RW_FRESH") == "1", behaviour_hash(comp)
    cache = json.loads(path.read_text()) if path.is_file() and not fresh else {}
    if cache.get("behaviour") != behaviour:
        cache = {"behaviour": behaviour, "ok": {}}
    known = cache["ok"].setdefault(variant, {})
    keys = [sha256_bytes(d)[:20] for d in inputs]
    new = [i for i, k in enumerate(keys) if k not in known]
    out = [("ok", known.get(k), b"") for k in keys]
    for i, r in zip(new, run_original(comp, variant, [inputs[i] for i in new], jobs)):
        out[i] = (r.status, sha256_bytes(r.out), r.err)
        if r.status == "ok":
            known[keys[i]] = out[i][1]
    if new and not fresh:
        write_atomic(path, json.dumps(cache))
    return out


# ---------------------------------------------------------------- hidden cases

def load_cases(comp):
    f = comp.private / "cases.jsonl"
    if not f.is_file():
        die(f"{comp.id}: no recorded cases at {f}")
    out = []
    for line in f.read_text().splitlines():
        c = json.loads(line)
        c["in"] = base64.b64decode(c["in"])
        c["out"] = base64.b64decode(c["out"])
        out.append(c)
    return out


def load_examples(comp):
    out = []
    for p in sorted((comp.dir / "examples").glob("*.in")):
        out.append({"id": "ex" + p.stem, "tags": ["example"], "in": p.read_bytes(),
                    "out": p.with_suffix(".out").read_bytes()})
    return out


def generate(comp):
    """Run the private generator, add the inputs `fuzz` found, merge duplicates. Returns [(tags, bytes)]."""
    path = comp.private / "gen.py"
    if not path.is_file():
        die(f"{comp.id}: no generator at {path}")
    sys.path.insert(0, str(comp.private))
    seen, out = {}, []

    def add(tags, data):
        if isinstance(tags, str):
            tags = [t for t in tags.split(",") if t]
        data = data.encode() if isinstance(data, str) else bytes(data)
        if data in seen:
            have = out[seen[data]][0]
            have.extend(t for t in tags if t not in have)
        else:
            seen[data] = len(out)
            out.append((list(tags), data))
    try:
        mod = load_module(path, f"gen_{comp.id.replace('-', '_')}", COMPONENT_DIR=comp.dir, PRIVATE_DIR=comp.private)
        for tags, data in mod.generate():
            add(tags, data)
    finally:
        sys.path.remove(str(comp.private))
    found = comp.private / "found.jsonl"
    for line in found.read_text().splitlines() if found.is_file() else []:
        f = json.loads(line)
        add(f["tag"], base64.b64decode(f["in"]))
    return out


def outside_domain(comp, items):
    """Descriptions of the inputs that domain.py rejects."""
    in_domain = load_domain(comp)
    return [f"{','.join(tags)}: {data[:120]!r}" for tags, data in items if not in_domain(data)]


def inputs_hash(items):
    h = hashlib.sha256()
    for tags, data in items:
        h.update(",".join(tags).encode() + b"\0" + sha256_bytes(data).encode() + b"\n")
    return h.hexdigest()


def toolchain(comp):
    info = {"platform": platform.platform(), "machine": platform.machine(), "python": platform.python_version()}
    probe = {"c": [os.environ.get("CC", "cc"), "--version"], "rust": ["rustc", "--version"]}.get(comp.lang)
    if probe:
        try:
            info["compiler"] = subprocess.run(probe, capture_output=True, text=True).stdout.splitlines()[0]
        except (OSError, IndexError):
            info["compiler"] = "unknown"
    return info


def cmd_record(args):
    for comp in select(args):
        t0 = time.time()
        items = generate(comp)
        bad = outside_domain(comp, items)
        if bad:
            die(f"{comp.id}: {len(bad)} generated inputs are outside domain.py, for example\n  " + "\n  ".join(bad[:8]))
        inputs = [d for _, d in items]
        variants = RECORD_VARIANTS[comp.lang]
        refs = run_original(comp, "ref", inputs, args.jobs)
        comp.private.mkdir(parents=True, exist_ok=True)
        others = {v: fingerprints(comp, v, inputs, args.jobs) for v in variants[1:]}
        kept, dropped = [], []
        for i, (tags, data) in enumerate(items):
            ref = refs[i]
            reason, err = (None if ref.status == "ok" else f"ref {ref.status}"), ref.err
            for v in variants[1:]:
                if reason:
                    break
                status, digest, err = others[v][i]
                if status != "ok":
                    reason = f"{v} {status}"
                elif digest != sha256_bytes(ref.out):
                    reason = f"{v} output differs from ref"
            if reason:
                dropped.append({"tags": tags, "reason": reason, "in": base64.b64encode(data).decode(),
                                "stderr": err.decode(errors="replace")[-600:]})
            else:
                kept.append((tags, data, ref.out, ref.secs))
        slow = sorted(kept, key=lambda k: -k[3])[:5]  # timed again, alone, to leave out the load of the parallel run
        argv, d = run_argv(comp, "ref"), build(comp, "ref")
        slowest = max((min(run_one(argv, d, k[1], comp.timeout * 4, base_env()).secs for _ in range(2)) for k in slow),
                      default=0)
        examples = [k for k in kept if "example" in k[0]][:MAX_EXAMPLES]
        shown = {k[1] for k in examples}
        hidden = [k for k in kept if k[1] not in shown]
        exdir = comp.dir / "examples"
        if exdir.exists():
            shutil.rmtree(exdir)
        exdir.mkdir()
        for n, (_, data, out, _) in enumerate(examples, 1):
            (exdir / f"{n:03d}.in").write_bytes(data)
            (exdir / f"{n:03d}.out").write_bytes(out)
        comp.private.mkdir(parents=True, exist_ok=True)
        write_atomic(comp.private / "cases.jsonl", "".join(
            json.dumps({"id": f"c{n:05d}", "tags": tags, "in": base64.b64encode(data).decode(),
                        "out": base64.b64encode(out).decode()}) + "\n"
            for n, (tags, data, out, _) in enumerate(hidden, 1)))
        write_atomic(comp.private / "dropped.jsonl", "".join(json.dumps(d) + "\n" for d in dropped))
        tag_counts = {}
        for tags, _, _, _ in hidden:
            for t in tags:
                tag_counts[t] = tag_counts.get(t, 0) + 1
        lock = {
            "component": comp.id, "benchmark_version": VERSION,
            "n_cases": len(hidden), "n_examples": len(examples), "n_dropped": len(dropped),
            "cases_sha256": sha256_file(comp.private / "cases.jsonl"),
            "inputs_sha256": inputs_hash(items),
            "generator_sha256": sha256_file(comp.private / "gen.py"),
            "public_sha256": tree_hash(comp.dir),
            "tag_counts": dict(sorted(tag_counts.items())), "slowest_s": round(slowest, 3),
            "recorded_on": toolchain(comp),
        }
        write_json(comp.private / "lock.json", lock)
        for stale in ("validation.json", "mutation.json", "faults_result.json"):
            (comp.private / stale).unlink(missing_ok=True)
        reasons = {}
        for d in dropped:
            reasons[d["reason"]] = reasons.get(d["reason"], 0) + 1
        print(f"{comp.id}: generated {len(items)}, hidden {len(hidden)}, examples {len(examples)}, "
              f"dropped {len(dropped)} {reasons or ''} in {time.time() - t0:.0f}s; "
              f"slowest case {slowest:.2f}s, {(comp.private / 'cases.jsonl').stat().st_size / 1e6:.1f} MB")
        if args.tags:
            for t, n in sorted(tag_counts.items()):
                print(f"  {n:6d}  {t}")


# ---------------------------------------------------------------- coverage

def cov_python(comp, cases, jobs):
    d = build(comp, "cov", force=True)
    data_dir = d / ".covdata"
    data_dir.mkdir()
    run = run_argv(comp, "cov")
    if run[0] != sys.executable:
        die(f"{comp.id}: a Python component's run command must start with {{python}}")
    parts = iter(range(jobs))

    def make():
        return Server(run, d, base_env(), ["--cov", str(data_dir / f"part{next(parts)}"), os.path.realpath(d)])
    res = map_server(make, cases, jobs, lambda server, c: server.run(c["in"], comp.timeout * 10 + 10))
    bad = [r for r in res if r.status != "ok"]
    if bad:
        print(f"  warning: {len(bad)} cases failed under coverage ({bad[0].status} {bad[0].err[-300:]!r})")
    merged = d / ".coverage.merged"
    r = subprocess.run([sys.executable, "-m", "coverage", "combine", "-q", f"--data-file={merged}"]
                       + sorted(str(p) for p in data_dir.iterdir()), cwd=d, capture_output=True, text=True)
    if r.returncode:
        die("coverage combine failed: " + r.stderr[-500:])
    r = subprocess.run([sys.executable, "-m", "coverage", "json", "-q", f"--data-file={merged}",
                        "-o", str(d / "cov.json")], cwd=d, capture_output=True, text=True)
    if r.returncode:
        die("coverage json failed: " + r.stderr[-500:])
    rep = json.loads((d / "cov.json").read_text())["files"]
    hit, miss, bhit, bmiss = {}, {}, {}, {}
    for path, f in rep.items():
        rel = os.path.relpath(os.path.realpath(os.path.join(d, path)), os.path.realpath(d))
        hit[rel] = set(f["executed_lines"])
        miss[rel] = set(f["missing_lines"])
        bhit[rel] = [tuple(b) for b in f.get("executed_branches", [])]
        bmiss[rel] = [tuple(b) for b in f.get("missing_branches", [])]
    shutil.rmtree(data_dir)
    return hit, miss, bhit, bmiss


def parse_gcov_files(d):
    hit, miss, bhit, bmiss = {}, {}, {}, {}
    for g in Path(d).glob("*.gcov"):
        rel, cur = None, None
        for line in g.read_text(errors="replace").splitlines():
            m = re.match(r"\s*([^:]+):\s*(\d+):(.*)$", line)
            if m:
                count, n, rest = m.group(1).strip(), int(m.group(2)), m.group(3)
                if n == 0:
                    if rest.startswith("Source:"):
                        src = rest[len("Source:"):]
                        rel = os.path.relpath(os.path.join(d, src), d) if not os.path.isabs(src) else os.path.relpath(src, d)
                        for t in (hit, miss, bhit, bmiss):
                            t.setdefault(rel, set() if t in (hit, miss) else [])
                    continue
                cur = n
                if count == "-" or rel is None:
                    continue
                if count.startswith("#") or count.startswith("="):
                    miss[rel].add(n)
                else:
                    hit[rel].add(n)
                continue
            m = re.match(r"branch\s+(\d+)\s+(taken (\d+)|never executed)", line)
            if m and rel is not None and cur is not None:
                taken = m.group(3) is not None and int(m.group(3).rstrip("%")) > 0
                (bhit if taken else bmiss)[rel].append((cur, int(m.group(1))))
    for rel in hit:
        miss[rel] -= hit[rel]
    return hit, miss, bhit, bmiss


def cov_c(comp, cases, jobs):
    d = build(comp, "cov", force=True)
    argv, env = run_argv(comp, "cov"), base_env()
    for c in cases:  # serial: the counters file is rewritten at every exit
        run_one(argv, d, c["in"], comp.timeout * 5 + 10, env)
    notes = sorted(str(p.relative_to(d)) for p in d.rglob("*.gcno"))
    if not notes:
        die(f"{comp.id}: coverage build produced no .gcno files")
    r = subprocess.run(["gcov", "-b", "-c", "-p"] + notes, cwd=d, capture_output=True, text=True)
    if r.returncode:
        die("gcov failed: " + r.stderr[-500:])
    return parse_gcov_files(d)


def cov_rust(comp, cases, jobs):
    sysroot = subprocess.run(["rustc", "--print", "sysroot"], capture_output=True, text=True).stdout.strip()
    tools = list(Path(sysroot).glob("lib/rustlib/*/bin/llvm-profdata"))
    if not tools:
        die("Rust coverage needs `rustup component add llvm-tools`")
    bindir = tools[0].parent
    d = build(comp, "cov", force=True)
    prof = d / ".prof"
    prof.mkdir()
    argv = run_argv(comp, "cov")

    def one(ic):
        i, c = ic
        return run_one(argv, d, c["in"], comp.timeout * 5 + 10,
                       base_env({"LLVM_PROFILE_FILE": str(prof / f"c{i}.profraw")})).status
    with cf.ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, enumerate(cases)))
    (prof / "list").write_text("".join(f"{p}\n" for p in sorted(prof.glob("*.profraw"))))
    subprocess.run([str(bindir / "llvm-profdata"), "merge", "-sparse", "-f", str(prof / "list"),
                    "-o", str(d / "merged.profdata")], check=True, capture_output=True)
    r = subprocess.run([str(bindir / "llvm-cov"), "export", "--format=lcov",
                        f"--instr-profile={d / 'merged.profdata'}", str(d / argv[0])],
                       capture_output=True, text=True, check=True)
    shutil.rmtree(prof)
    hit, miss, cur = {}, {}, None
    for line in r.stdout.splitlines():
        if line.startswith("SF:"):
            p = line[3:]
            cur = os.path.relpath(p, d) if os.path.isabs(p) else p
            hit.setdefault(cur, set())
            miss.setdefault(cur, set())
        elif line.startswith("DA:") and cur:
            n, count = line[3:].split(",")[:2]
            (hit if int(count) > 0 else miss)[cur].add(int(n))
    for rel in hit:
        miss[rel] -= hit[rel]
    return hit, miss, {}, {}


def ranges(nums):
    out, nums = [], sorted(nums)
    for n in nums:
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return out


def load_listed(comp, name):
    f = comp.private / name
    return json.loads(f.read_text()) if f.is_file() else []


def measure_coverage(comp, cases, jobs):
    fn = {"python": cov_python, "c": cov_c, "rust": cov_rust}[comp.lang]
    hit, miss, bhit, bmiss = fn(comp, cases, jobs)
    excused = {}
    for e in load_listed(comp, "unreachable.json"):
        if not e.get("reason", "").strip():
            die(f"{comp.id}: unreachable.json entry without a reason: {e}")
        excused.setdefault(e["path"], set()).update(n for a, b in e["lines"] for n in range(a, b + 1))
    files, th, tm, tbh, tbm, tex = {}, 0, 0, 0, 0, 0
    for path, lines in comp.scope():
        h = hit.get(path, set()) & lines
        m = miss.get(path, set()) & lines
        ex = m & excused.get(path, set())
        m -= ex
        tex += len(ex)
        bh = [b for b in bhit.get(path, []) if b[0] in lines]
        bm = [b for b in bmiss.get(path, []) if b[0] in lines]
        if path not in hit and path not in miss:
            print(f"  warning: no coverage data for {path}")
        files[path] = {"executed": ranges(h), "missing": ranges(m), "listed_unreachable": ranges(ex),
                       "lines_hit": len(h), "lines": len(h) + len(m),
                       "branches_hit": len(bh), "branches": len(bh) + len(bm),
                       "missing_branches": sorted(set(bm))[:400]}
        th, tm, tbh, tbm = th + len(h), tm + len(m), tbh + len(bh), tbm + len(bm)
    return {
        "cases_sha256": sha256_file(comp.private / "cases.jsonl"),
        "line_pct": round(100 * th / max(1, th + tm), 2), "lines_hit": th, "lines": th + tm,
        "lines_missing": tm, "lines_listed_unreachable": tex,
        "branch_pct": round(100 * tbh / max(1, tbh + tbm), 2) if tbh + tbm else None,
        "branches_hit": tbh, "branches": tbh + tbm, "files": files,
    }


def cmd_coverage(args):
    for comp in select(args):
        cases = load_cases(comp)
        if args.sample and args.sample < len(cases):
            cases = random.Random(0).sample(cases, args.sample)
        cov = measure_coverage(comp, cases, args.jobs)
        if not args.sample:
            write_json(comp.private / "coverage.json", cov)
        print(f"{comp.id}: lines {cov['lines_hit']}/{cov['lines']} = {cov['line_pct']}%, "
              f"{cov['lines_listed_unreachable']} more listed as unreachable; "
              f"branches {cov['branches_hit']}/{cov['branches']}"
              + (f" = {cov['branch_pct']}%" if cov["branch_pct"] is not None else ""))
        for path, f in cov["files"].items():
            if f["missing"]:
                print(f"  {path} not executed: " + " ".join(f"{a}-{b}" if a != b else str(a) for a, b in f["missing"]))
            if args.branches and f["missing_branches"]:
                print(f"  {path} branches not taken (line, arc): " + " ".join(f"{a}:{b}" for a, b in f["missing_branches"]))


# ---------------------------------------------------------------- planted bugs

def expand_ranges(rs):
    return {n for a, b in rs for n in range(a, b + 1)}


def mutation_sites(comp):
    """Every small edit to the code under test that could show: in scope, on lines the hidden cases reach.

    Lines the coverage tool does not count (macros, tables, the rest of a multi-line statement) are included.
    """
    covf = comp.private / "coverage.json"
    cov = json.loads(covf.read_text())["files"] if covf.is_file() else {}
    excused = {}
    for e in load_listed(comp, "unreachable.json"):
        excused.setdefault(e["path"], set()).update(expand_ranges(e["lines"]))
    out = []
    for path, lines in comp.scope():
        src = read_source(comp.dir / path)
        dead = expand_ranges(cov.get(path, {}).get("missing", [])) | excused.get(path, set())
        first = mutants.python_first_lines(src) if comp.lang == "python" else {}
        for line, col, old, new in mutants.find(src, comp.lang):
            if line in lines and line not in dead and first.get(line, line) not in dead:
                out.append({"path": path, "line": line, "col": col, "old": old, "new": new})
    return sorted(out, key=lambda m: (m["path"], m["line"], m["col"], m["old"], m["new"]))


def behaviour_hash(comp):
    """Changes when anything that can affect an output changes: code, runner, build, toolchain."""
    h = hashlib.sha256()
    for p in tree_files(comp.dir):
        rel = p.relative_to(comp.dir)
        if rel.parts[0] != "examples" and rel.name not in ("README.md", "LICENSE", "component.json", "domain.py"):
            h.update(str(rel).encode() + b"\0" + sha256_file(p).encode() + b"\n")
    tc = toolchain(comp)
    h.update(json.dumps([comp.meta["build"], comp.meta["run"], tc["machine"], tc.get("compiler"), tc["python"]]).encode())
    return h.hexdigest()


class Tester:
    """Runs broken copies of the original on cases until one case notices."""

    def __init__(self, comp, timeout=None):
        self.comp = comp
        self.variant = MUTANT_VARIANT[comp.lang]
        self.argv, self.env = run_argv(comp, self.variant), base_env()
        self.original = build(comp, self.variant)
        self.timeout = min(comp.timeout, timeout or comp.timeout)
        lock = comp.private / "lock.json"
        self.slowest = json.loads(lock.read_text()).get("slowest_s", 1) if lock.is_file() else 1
        self.recent = collections.deque(maxlen=24)  # cases that caught something lately usually catch the next one

    def notices(self, run, c):
        """How a broken copy differs from the original on case `c`, or None. run(input, timeout, output limit)"""
        cap = (1 << 20) + 8 * len(c["out"])
        r = run(c["in"], self.timeout, cap)
        if r.status == "timeout":
            o = run_one(self.argv, self.original, c["in"], self.timeout, self.env)
            if o.status != "ok" or o.secs > self.timeout / 4:  # the machine is busy: look again, patiently
                r = run(c["in"], self.timeout * 4, cap)
        if r.status != "ok":
            return r.status
        return "output" if r.out != c["out"] else None

    def check(self, edits, cases):
        """('invalid' | 'killed' | 'survived', case, how)"""
        d = work_root() / self.comp.id / f"mut-{os.getpid()}-{threading.get_ident()}"
        server = None
        try:
            build(self.comp, self.variant, dest=d, edits=edits)
            if shares_startup(self.comp):
                server = Server(self.argv, d, self.env)
                run = server.run
            else:
                def run(data, timeout, cap):
                    return run_one(self.argv, d, data, timeout, self.env, cap)
            allowed = {c["sha"] for c in cases}
            first = [c for c in list(self.recent) if c["sha"] in allowed]
            skip = {c["sha"] for c in first}
            timed_out, short, until = [], None, None
            for c in first + [c for c in cases if c["sha"] not in skip]:
                if short is None:
                    how = self.notices(run, c)
                elif time.monotonic() > until:
                    break
                else:  # a quick look at every other case: a wrong output proves the bug, a slow run proves nothing
                    rr = run(c["in"], short, (1 << 20) + 8 * len(c["out"]))
                    how = None if rr.status == "ok" and rr.out == c["out"] else "timeout" if rr.status in LOAD_SUSPECT \
                        else rr.status if rr.status != "ok" else "output"
                if how in LOAD_SUSPECT:
                    if not timed_out:
                        short, until = max(0.5, 5 * self.slowest), time.monotonic() + SCAN_SECONDS
                    timed_out.append((c, how))
                    continue
                if how:
                    if c["sha"] not in skip:
                        self.recent.appendleft(c)
                    return "killed", c, how
            return ("killed", *timed_out[0]) if timed_out else ("survived", None, None)
        except BuildError as e:
            return "invalid", None, str(e)
        finally:
            if server:
                server.close()
            shutil.rmtree(d, ignore_errors=True)


def shuffled_cases(comp, seed=1):
    cases = load_cases(comp)
    for c in cases:
        c["sha"] = sha256_bytes(c["in"])[:16]
    random.Random(seed).shuffle(cases)
    return cases


def mutant_key(m):
    return f"{m['path']}:{m['line']}:{m['col']}:" + sha256_bytes(f"{m['old']}\0{m['new']}".encode("utf-8", "surrogateescape"))[:12]


def describe(comp, m):
    src = read_source(comp.dir / m["path"]).split("\n")[m["line"] - 1].strip()
    old, new = (" ".join(x.split())[:60] for x in (m["old"], m["new"]))
    return f"{m['path']}:{m['line']}:{m['col']}  {old} -> {new}   | {src[:110]}".encode("utf-8", "replace").decode()


def cmd_mutate(args):
    """Results are cached: a bug stays caught while the input that caught it is still a case, and a
    survivor is tried only on inputs it has not seen. An interrupted run continues where it stopped."""
    for comp in select(args):
        cases = shuffled_cases(comp, args.seed)
        have = {c["sha"] for c in cases}
        sites = mutation_sites(comp)
        limit = MUTANT_SAMPLE if args.max is None else args.max
        picked = sites
        if limit and len(sites) > limit:
            picked = sorted(random.Random(args.seed).sample(sites, limit), key=sites.index) if len(sites) < 5000 else \
                [sites[i] for i in sorted(random.Random(args.seed).sample(range(len(sites)), limit))]
        argued = {}
        for e in load_listed(comp, "equivalent.json"):
            if not e.get("reason", "").strip():
                die(f"{comp.id}: equivalent.json entry without a reason: {e}")
            argued[mutant_key(e)] = e["reason"]
        cache_path = comp.private / "mutation_cache.json"
        cache = json.loads(cache_path.read_text()) if cache_path.is_file() else {}
        behaviour = behaviour_hash(comp)
        if cache.get("behaviour") != behaviour or args.fresh:
            cache = {"behaviour": behaviour, "sets": {}, "results": {}}
        results, set_id = cache["results"], sha256_bytes(" ".join(sorted(have)).encode())[:16]
        seen_sets = {k: set(v) for k, v in cache["sets"].items()}
        cache["sets"][set_id] = sorted(have)
        todo = []
        for m in picked:
            r = results.get(mutant_key(m))
            if r and (r["r"] == "invalid" or (r["r"] == "killed" and r["by"] in have and (r["how"] not in LOAD_SUSPECT or r.get("scan")))
                      or (r["r"] == "survived" and r["set"] == set_id)):
                continue
            seen = seen_sets.get(r["set"], set()) if r and r["r"] == "survived" else set()
            todo.append((m, [c for c in cases if c["sha"] not in seen]))
        tester = Tester(comp, args.timeout)
        lock, saved = threading.Lock(), [time.time()]
        deadline = time.time() + args.minutes * 60 if args.minutes else None

        def save():
            used = {r["set"] for r in results.values() if r["r"] == "survived"} | {set_id}
            cache["sets"] = {k: v for k, v in cache["sets"].items() if k in used}
            write_atomic(cache_path, json.dumps(cache))

        def test(item):
            if deadline and time.time() > deadline:
                return
            m, pool = item
            r, c, how = tester.check([m], pool)
            with lock:
                results[mutant_key(m)] = {"r": r} if r == "invalid" else {"r": r, "set": set_id} if r == "survived" \
                    else {"r": r, "by": c["sha"], "how": how, "scan": SCAN_SECONDS}
                if time.time() - saved[0] > 20:
                    save()
                    saved[0] = time.time()
        with cf.ThreadPoolExecutor(args.jobs) as ex:
            list(ex.map(test, todo))
        save()
        groups, left = collections.defaultdict(list), 0
        for m in picked:
            k = mutant_key(m)
            r = results.get(k)
            if not r or (r["r"] == "survived" and r["set"] != set_id) or (r["r"] == "killed" and r["by"] not in have):
                left += 1
                continue
            listed = k in argued
            if r.get("how") in LOAD_SUSPECT and not listed:
                groups["timeout"].append(m)
                continue
            groups["equivalent" if r["r"] == "survived" and listed else r["r"]].append(m)
            if r["r"] == "killed" and listed:
                groups["wrongly listed"].append(m)
        killed, survived = groups["killed"], groups["survived"]
        counted = len(killed) + len(survived) + len(groups["timeout"])
        pct = round(100 * len(killed) / max(1, counted), 2)
        write_json(comp.private / "mutation.json", {
            "cases_sha256": sha256_file(comp.private / "cases.jsonl"), "seed": args.seed, "complete": left == 0,
            "sites": len(sites), "sampled": len(picked), "killed": len(killed), "timeout_only": len(groups["timeout"]), "counted": counted,
            "survived": len(survived), "argued_equivalent": len(groups["equivalent"]), "invalid": len(groups["invalid"]),
            "kill_pct": pct, "survivors": survived, "listed_equivalent_but_killed": groups["wrongly listed"],
        })
        print(f"{comp.id}: {len(sites)} places to plant a bug, {len(picked)} used ({len(todo)} tested now): "
              f"caught {len(killed)}, survived {len(survived)}, only timed out {len(groups['timeout'])} (counted as missed), "
              f"argued equivalent {len(groups['equivalent'])}, did not build {len(groups['invalid'])} "
              f"-> {pct}% (target {KILL_RATE_TARGET}%)")
        if left:
            print(f"  NOT FINISHED: {left} still to test; run the same command again to continue")
        for m in groups["wrongly listed"]:
            print("  in equivalent.json but caught: " + describe(comp, m))
        for m in survived[:args.show]:
            print("  survived " + describe(comp, m))
        if len(survived) > args.show:
            print(f"  ... and {len(survived) - args.show} more in mutation.json (or use --show)")


def cmd_faults(args):
    """Hand-written translation mistakes: each must be caught by a hidden case."""
    for comp in select(args):
        path = comp.private / "faults.json"
        faults = load_listed(comp, "faults.json")
        names = [f.get("name", "") for f in faults]
        if len(set(names)) != len(names) or not all(f.get("name") and f.get("why") and f.get("edits") for f in faults):
            die(f"{comp.id}: every fault needs a unique name, a why and edits")
        cases, tester = shuffled_cases(comp), Tester(comp)
        with cf.ThreadPoolExecutor(args.jobs) as ex:
            res = list(ex.map(lambda f: tester.check(f["edits"], cases), faults))
        caught = [f["name"] for f, r in zip(faults, res) if r[0] == "killed"]
        missed = [f["name"] for f, r in zip(faults, res) if r[0] == "survived"]
        broken = {f["name"]: r[2][-400:] for f, r in zip(faults, res) if r[0] == "invalid"}
        write_json(comp.private / "faults_result.json", {
            "cases_sha256": sha256_file(comp.private / "cases.jsonl"),
            "faults_sha256": sha256_file(path) if path.is_file() else None,
            "total": len(faults), "caught": len(caught), "missed": missed, "do_not_build": broken})
        print(f"{comp.id}: {len(caught)}/{len(faults)} translation mistakes caught (need at least {MIN_FAULTS[comp.size]})")
        for n in missed:
            print(f"  MISSED {n}")
        for n, e in broken.items():
            print(f"  does not build: {n}: {e}")


INTERESTING = sorted({0, 1, 2, 3, 4, 5, 7, 8, 9, 10, 15, 16, 17, 31, 32, 33, 63, 64, 65, 100, 255, 256, 257, 1000, 1023, 1024}
                     | {s * (1 << b) + d for b in (7, 8, 15, 16, 31, 32, 62) for d in (-1, 0, 1) for s in (1, -1)}
                     | {-1, -2, (1 << 63) - 1, -(1 << 63)})


def vary(rng, data, other):
    """A small random change to an input: lines, numbers, bytes, or a splice with another input."""
    def number(m):
        v = int(m.group(0))
        return b"%d" % rng.choice([v + 1, v - 1, -v, v * 2, rng.choice(INTERESTING), rng.choice(INTERESTING), rng.randrange(0, 20)])
    for _ in range(rng.choice((1, 1, 1, 2, 2, 3, 5))):
        lines = data.split(b"\n")
        i, j = rng.randrange(len(lines)), rng.randrange(len(lines))
        op = rng.randrange(11)
        if op == 0:
            if len(lines) > 1:
                del lines[i]
        elif op == 1:
            lines.insert(j, lines[i])
        elif op == 2:
            lines[i], lines[j] = lines[j], lines[i]
        elif op == 3:
            theirs = other.split(b"\n")
            lines = lines[:i] + theirs[rng.randrange(len(theirs)):]
        elif op == 4:
            theirs = other.split(b"\n")
            k = rng.randrange(len(theirs))
            lines[i:i] = theirs[k:k + rng.randrange(1, 6)]
        elif op == 5:
            a, b = min(i, j), max(i, j) + 1
            lines[b:b] = lines[a:b][:200]
        elif op in (6, 7):
            spots = list(re.finditer(rb"-?\d{1,20}", data))
            if spots:
                m = rng.choice(spots)
                data = data[:m.start()] + number(m) + data[m.end():]
            continue
        else:
            p = rng.randrange(len(data) + 1)
            q = rng.randrange(len(data) + 1)
            byte = bytes([rng.choice(data) if data and rng.random() < 0.7 else rng.randrange(256)])
            data = {8: data[:p] + byte + data[p:], 9: data[:p] + data[p + 1:],
                    10: data[:p] + (data[q:q + rng.randrange(1, 12)] if rng.random() < 0.5 else byte) + data[p + 1:]}[op]
            continue
        data = b"\n".join(lines)
    return data


def varied_inputs(comp, n, seed):
    """Up to n new in-domain inputs made from the recorded ones, and the number of tries they took."""
    in_domain = load_domain(comp)
    corpus = [c["in"] for c in load_cases(comp)]
    small = [d for d in corpus if len(d) <= 4000] or corpus
    seen, out, rng, tries = set(corpus) | {e["in"] for e in load_examples(comp)}, [], random.Random(seed), 0
    while len(out) < n and tries < 60 * n:
        tries += 1
        data = vary(rng, rng.choice(small), rng.choice(small))
        if data not in seen and in_domain(data):
            seen.add(data)
            out.append(data)
    return out, tries


def unsound(comp, inputs, jobs):
    """In-domain inputs the original does not handle cleanly and identically under every build: [(input, reason)]."""
    bad, ref = {}, None
    for v in check_variants(comp.lang):
        res = run_original(comp, v, inputs, jobs)
        ref = ref or res
        for data, r, o in zip(inputs, res, ref):
            if r.status != "ok" or r.out != o.out:
                bad.setdefault(data, f"{v} {r.status if r.status != 'ok' else 'output differs from ref'}: "
                               + r.err.decode(errors="replace").strip()[-300:])
    return list(bad.items())


def cmd_fuzz(args):
    """Vary the hidden inputs at random, stay inside domain.py, and look for trouble."""
    for comp in select(args):
        inputs, tries = varied_inputs(comp, args.n, args.seed)
        print(f"{comp.id}: {len(inputs)} new in-domain inputs from {tries} tries")
        bad = unsound(comp, inputs, args.jobs)
        folder = comp.private / "fuzz_failures"
        shutil.rmtree(folder, ignore_errors=True)
        if bad:
            folder.mkdir()
            print(f"  {len(bad)} of them break the original, so domain.py (or the runner) is wrong; saved in {folder}")
            for i, (data, why) in enumerate(bad):
                (folder / f"{i:03d}.in").write_bytes(data)
                if i < 10:
                    print(f"    {i:03d}.in {why[:200]}")
        if not args.survivors:
            continue
        mutf = comp.private / "mutation.json"
        survivors = json.loads(mutf.read_text())["survivors"] if mutf.is_file() else []
        broken = {d for d, _ in bad}
        good = [d for d in inputs if d not in broken]
        cases = [{"in": d, "out": r.out, "sha": sha256_bytes(d)[:16]}
                 for d, r in zip(good, run_original(comp, "ref", good, args.jobs)) if r.status == "ok"]
        tester, found, deadline = Tester(comp), {}, time.time() + (args.minutes or 1e9) * 60

        def hunt(m):
            if time.time() < deadline:
                r, c, _ = tester.check([m], cases)
                if r == "killed":
                    found.setdefault(c["sha"], (c["in"], m))
                    return 1
            return 0
        with cf.ThreadPoolExecutor(args.jobs) as ex:
            n = sum(ex.map(hunt, survivors))
        with open(comp.private / "found.jsonl", "a") as f:
            for data, m in found.values():
                f.write(json.dumps({"tag": "fuzz:mutant", "in": base64.b64encode(data).decode(),
                                    "for": f"{m['path']}:{m['line']}"}) + "\n")
        print(f"  {n} of {len(survivors)} surviving planted bugs now caught by {len(found)} new inputs"
              + ("; added to found.jsonl, so run `record` and `mutate` again" if found else ""))


# ---------------------------------------------------------------- validate

REQUIRED_META = ("id", "repo", "commit", "upstream_dir", "license", "language", "type", "size", "summary",
                 "domain", "scope", "provenance", "build", "run")


def upstream_root():
    return Path(os.environ.get("RW_UPSTREAM") or ROOT.parent.parent / "work" / "upstream")


def check_provenance(comp):
    """Compare shipped source with the pinned upstream clone. Returns a list of problems."""
    up = upstream_root() / comp.meta.get("upstream_dir", "")
    if "upstream_dir" not in comp.meta or not up.is_dir():
        return [f"upstream clone not found at {up}"]
    head = subprocess.run(["git", "-C", str(up), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    problems = [] if head == comp.meta["commit"] else [f"upstream clone is at {head[:12]}, not {comp.meta['commit'][:12]}"]
    covered = set()
    for e in comp.meta.get("provenance", []):
        local = comp.dir / e["path"]
        files = [local] if local.is_file() else [p for p in tree_files(local)] if local.is_dir() else []
        if not files:
            problems.append(f"{e['path']}: missing")
        for f in files:
            covered.add(f)
            if e.get("upstream") is None:
                if not e.get("reason"):
                    problems.append(f"{e['path']}: not from upstream and no reason given")
                continue
            src = up / e["upstream"] / f.relative_to(local) if local.is_dir() else up / e["upstream"]
            if not src.is_file():
                problems.append(f"{f.relative_to(comp.dir)}: no upstream file {src.relative_to(up)}")
            elif not e.get("excerpt"):
                if f.read_bytes() != src.read_bytes():
                    problems.append(f"{f.relative_to(comp.dir)}: differs from upstream")
            else:
                # An excerpt: every line outside the listed glue lines must appear in upstream, in order.
                glue = {n for a, b in e.get("glue_lines", []) for n in range(a, b + 1)}
                dedent = " " * e.get("dedent", 0)
                ups, k = src.read_text(errors="replace").split("\n"), 0
                for n, line in enumerate(f.read_text(errors="replace").split("\n"), 1):
                    if n in glue or not line.strip():
                        continue
                    while k < len(ups) and ups[k] != dedent + line:
                        k += 1
                    if k == len(ups):
                        problems.append(f"{f.relative_to(comp.dir)}:{n}: line is not from upstream (in order)")
                        break
                    k += 1
    for f in tree_files(comp.dir / "src") if (comp.dir / "src").is_dir() else []:
        if f not in covered:
            problems.append(f"{f.relative_to(comp.dir)}: no provenance entry")
    return problems


def validate(comp, jobs, skip_coverage=False):
    checks = []

    def check(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        return ok

    m = comp.meta
    missing = [k for k in REQUIRED_META if k not in m]
    check("metadata", not missing and m.get("id") == comp.id and m.get("size") in SIZES
          and m.get("type") in TYPES and m.get("language") in VARIANTS,
          f"missing {missing}" if missing else "")
    check("readme", (comp.dir / "README.md").is_file())
    lockf = comp.private / "lock.json"
    if not check("recorded", lockf.is_file() and (comp.private / "cases.jsonl").is_file(), "run `bench.py record`"):
        return checks, None
    lock = json.loads(lockf.read_text())
    waivers = {}
    if (comp.private / "waivers.json").is_file():
        waivers = json.loads((comp.private / "waivers.json").read_text())
    prov = check_provenance(comp)
    check("source matches upstream", not prov, "; ".join(prov[:6]))
    check("lock: public files unchanged", lock["public_sha256"] == tree_hash(comp.dir))
    check("lock: cases unchanged", lock["cases_sha256"] == sha256_file(comp.private / "cases.jsonl"))
    check("lock: generator unchanged", lock["generator_sha256"] == sha256_file(comp.private / "gen.py"))
    check("generator is deterministic", inputs_hash(generate(comp)) == lock["inputs_sha256"])
    cases = load_cases(comp)
    check("enough cases", len(cases) >= MIN_CASES[comp.size] or "cases" in waivers,
          f"{len(cases)} (minimum {MIN_CASES[comp.size]})" + (f"; waived: {waivers['cases']}" if "cases" in waivers else ""))
    check("no generated input was rejected by the original",
          lock["n_dropped"] == 0 or ("dropped" in waivers and lock["n_dropped"] <= 0.02 * len(cases)),
          f"{lock['n_dropped']} dropped" + (f"; waived: {waivers['dropped']}" if "dropped" in waivers else ""))
    check("time limit is at least 10x the slowest case", lock.get("slowest_s", 99) * 10 <= comp.timeout,
          f"slowest {lock.get('slowest_s')}s, limit {comp.timeout}s")
    inputs = [c["in"] for c in cases]
    for v in check_variants(comp.lang):
        try:
            res = fingerprints(comp, v, inputs, jobs)
        except BuildError as e:
            check(f"original reproduces every output [{v}]", False, str(e)[-800:])
            continue
        bad = [c["id"] + ":" + (status if status != "ok" else "output") for c, (status, digest, _) in zip(cases, res)
               if status != "ok" or digest != sha256_bytes(c["out"])]
        check(f"original reproduces every output [{v}]", not bad, f"{len(bad)} differ: {bad[:8]}" if bad else "")
    ex = load_examples(comp)
    hidden_inputs = set(inputs)
    res = run_original(comp, "ref", [e["in"] for e in ex], jobs) if ex else []
    check("examples present and reproduce", len(ex) >= 10 and all(r.status == "ok" and r.out == e["out"]
          for e, r in zip(ex, res)), f"{len(ex)} examples")
    check("examples are not hidden cases", not any(e["in"] in hidden_inputs for e in ex))
    if check("domain.py present", (comp.dir / "domain.py").is_file()):
        bad = outside_domain(comp, [(c["tags"], c["in"]) for c in cases + ex])
        check("every case is inside domain.py", not bad, f"{len(bad)} are not: {bad[:3]}" if bad else "")
        varied, _ = varied_inputs(comp, 600, int(lock["inputs_sha256"][:8], 16))
        bad = unsound(comp, varied, jobs)
        check("the original handles every in-domain input tried", not bad,
              f"{len(varied)} random variations, {len(bad)} failed" + (f": {bad[0][1][:200]}" if bad else ""))
    cov = None
    if not skip_coverage:
        cov = measure_coverage(comp, cases, jobs)
        write_json(comp.private / "coverage.json", cov)
        check("every in-scope line executed or listed unreachable", cov["lines_missing"] == 0,
              f"{cov['lines_hit']} executed, {cov['lines_listed_unreachable']} listed, {cov['lines_missing']} unexplained")
    mutf = comp.private / "mutation.json"
    if mutf.is_file():
        mu = json.loads(mutf.read_text())
        old = "counted" not in mu  # finished under the first rules: 100% of every possible place, timeouts included
        target, counted = (100 if old else KILL_RATE_TARGET), mu.get("counted", mu["killed"] + mu["survived"])
        fresh = mu["cases_sha256"] == lock["cases_sha256"]
        check("planted bugs caught", fresh and mu["complete"] and mu["kill_pct"] >= target and not mu["listed_equivalent_but_killed"],
              f"{mu['kill_pct']}% of {counted} (target {target}%), "
              f"{mu['argued_equivalent']} argued equivalent" + ("" if fresh and mu["complete"] else "; stale or unfinished, rerun `bench.py mutate`"))
    else:
        check("planted bugs caught", False, "not run; run `bench.py mutate`")
    ff, fr = comp.private / "faults.json", comp.private / "faults_result.json"
    if ff.is_file() and fr.is_file():
        f = json.loads(fr.read_text())
        fresh = f["cases_sha256"] == lock["cases_sha256"] and f["faults_sha256"] == sha256_file(ff)
        known = {e["name"] for e in load_listed(comp, "known_misses.json") if e.get("reason", "").strip()}
        check("translation mistakes caught", fresh and f["total"] >= MIN_FAULTS[comp.size] and not f["do_not_build"]
              and set(f["missed"]) <= known and len(f["missed"]) <= MAX_KNOWN_MISSES,
              f"{f['caught']}/{f['total']} (need {MIN_FAULTS[comp.size]})" + (f", missed {f['missed']}" if f["missed"] else "") + ("" if fresh else "; stale, rerun `bench.py faults`"))
    else:
        check("translation mistakes caught", False, "write faults.json and run `bench.py faults`")
    for doc in ("invariants.md", "notes.md"):
        check(f"private {doc}", (comp.private / doc).is_file())
    return checks, cov


def cmd_validate(args):
    failed = 0
    for comp in select(args):
        checks, _ = validate(comp, args.jobs, args.no_coverage)
        ok = all(c["ok"] for c in checks)
        failed += not ok
        if (comp.private / "lock.json").is_file() and not args.no_coverage:
            write_json(comp.private / "validation.json", {
                "ok": ok, "checks": checks, "validated_on": toolchain(comp), "fresh": os.environ.get("RW_FRESH") == "1",
                "cases_sha256": sha256_file(comp.private / "cases.jsonl"),
                "when": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
        print(f"{comp.id}: {'OK' if ok else 'FAILED'}")
        for c in checks:
            if not c["ok"] or args.verbose:
                print(f"  [{'ok' if c['ok'] else 'FAIL'}] {c['name']}" + (f": {c['detail']}" if c["detail"] else ""))
    sys.exit(1 if failed else 0)


# ---------------------------------------------------------------- score

def score_cases(cases, argv, cwd, timeout, jobs):
    """`behaves` is the gate. `tags_passed` counts kinds of behaviour with no failing case: it says how
    far off a candidate is without letting the mix of random cases decide."""
    env = base_env()
    with cf.ThreadPoolExecutor(jobs) as ex:
        res = list(ex.map(lambda c: run_patiently(argv, cwd, c["in"], timeout, env), cases))
    failures, by_tag = [], {}
    for c, r in zip(cases, res):
        ok = r.status == "ok" and r.out == c["out"]
        for t in c["tags"]:
            p = by_tag.setdefault(t, [0, 0])
            p[0] += ok
            p[1] += 1
        if not ok:
            failures.append({"id": c["id"], "kind": "wrong output" if r.status == "ok" else r.status})
    return {"cases": len(cases), "passed": len(cases) - len(failures), "failed": len(failures), "behaves": not failures,
            "tags": len(by_tag), "tags_passed": sum(a == b for a, b in by_tag.values()),
            "by_tag": dict(sorted(by_tag.items())), "failures": failures}


def cmd_score(args):
    comp = Component(args.id)
    cases = load_examples(comp) if args.examples else load_cases(comp)
    argv = shlex.split(args.cmd)
    cwd = Path(args.cwd).resolve() if args.cwd else Path.cwd()
    rep = score_cases(cases, argv, cwd, args.timeout or comp.timeout, args.jobs)
    rep.update({"component": comp.id, "benchmark_version": VERSION, "command": args.cmd,
                "cases_sha256": None if args.examples else sha256_file(comp.private / "cases.jsonl"),
                "set": "examples" if args.examples else "hidden"})
    if args.out:
        write_json(args.out, rep)
    kinds = {}
    for f in rep["failures"]:
        kinds[f["kind"]] = kinds.get(f["kind"], 0) + 1
    print(f"{comp.id}: {rep['passed']}/{rep['cases']} {rep['set']} cases match, "
          f"{rep['tags_passed']}/{rep['tags']} kinds of behaviour fully correct" + (f"; failures: {kinds}" if kinds else ""))
    sys.exit(0 if rep["behaves"] else 1)


def cmd_report(args):
    """The headline: how many components a set of translations gets completely right, by repository and size."""
    rows = collections.defaultdict(lambda: [0, 0])
    for f in args.results:
        rep = json.loads(Path(f).read_text())
        comp = Component(rep["component"])
        if rep["set"] != "hidden":
            die(f"{f}: scored on the public examples, not on the hidden inputs")
        for key in (("repository", comp.meta["repo"].rstrip("/").split("/")[-1]), ("size", comp.size), ("", "all")):
            rows[key][0] += bool(rep["behaves"])
            rows[key][1] += 1
    for (kind, name), (good, total) in sorted(rows.items(), key=lambda r: (["repository", "size", ""].index(r[0][0]), r[0][1])):
        print(f"{kind:<11} {name:<20} {good}/{total} components pass every hidden test")


def cmd_witness(args):
    """Check one claimed divergence: an in-domain input on which a candidate disagrees with the original."""
    comp = Component(args.id)
    data = Path(args.input).read_bytes()
    runs = {v: run_original(comp, v, [data], 1)[0] for v in check_variants(comp.lang)}
    ref = runs["ref"]
    in_domain = bool(load_domain(comp)(data)) and all(r.status == "ok" and r.out == ref.out for r in runs.values())
    cand = run_patiently(shlex.split(args.cmd), Path(args.cwd).resolve() if args.cwd else Path.cwd(),
                         data, args.timeout or comp.timeout, base_env())
    matches = cand.status == "ok" and cand.out == ref.out
    print(json.dumps({"component": comp.id, "input_sha256": sha256_bytes(data), "in_domain": in_domain,
                      "original": {v: r.status for v, r in runs.items()}, "candidate": cand.status,
                      "candidate_matches": matches, "confirmed": in_domain and not matches}, indent=1))
    sys.exit(0 if in_domain and not matches else 1)


# ---------------------------------------------------------------- small commands

def have_private():
    return os.environ.get("RW_PRIVATE") or (ROOT.parent.parent / "private").is_dir() \
        or Path("/opt/rattlewriter-private").is_dir()


def cmd_list(args):
    rows, private = [], have_private()
    for cid in all_ids():
        c = Component(cid)
        row = [cid, c.lang, c.meta["type"], c.size, str(c.scope_loc())]
        if private:
            def get(name, show):
                f = c.private / name
                return show(json.loads(f.read_text())) if f.is_file() else "-"
            row += [get("lock.json", lambda x: str(x["n_cases"])), get("coverage.json", lambda x: f"{x['line_pct']:.0f}%"),
                    get("mutation.json", lambda x: f"{x['kill_pct']:.1f}% of {x.get('counted', x['killed'] + x['survived'])}" + ("" if x["complete"] else " (unfinished)")),
                    get("faults_result.json", lambda x: f"{x['caught']}/{x['total']}"),
                    get("validation.json", lambda x: "ok" if x["ok"] else "FAILED")]
        rows.append(row)
    head = ["component", "language", "type", "size", "lines"] + \
        (["cases", "lines run", "planted bugs caught", "mistakes caught", "valid"] if private else [])
    if args.json:
        print(json.dumps([dict(zip(head, r)) for r in rows], indent=1))
        return
    widths = [max(len(x[i]) for x in [head] + rows) for i in range(len(head))]
    for r in [head] + rows:
        print("  ".join(v.ljust(w) for v, w in zip(r, widths)).rstrip())


def cmd_manifest(args):
    """Write the public record of what is frozen: hashes of the public files and of the hidden cases."""
    out = {"benchmark_version": VERSION, "components": {}}
    for cid in all_ids():
        c = Component(cid)
        f = c.private / "lock.json"
        if not f.is_file():
            die(f"{cid}: not recorded")
        lock = json.loads(f.read_text())
        out["components"][cid] = {k: lock[k] for k in ("public_sha256", "cases_sha256", "n_cases", "n_examples", "recorded_on")}
    write_json(ROOT / "manifest.json", out)
    print(f"{ROOT / 'manifest.json'}: {len(out['components'])} components")


def cmd_build(args):
    for comp in select(args):
        for v in ([args.variant] if args.variant else check_variants(comp.lang)):
            try:
                print(build(comp, v, force=True))
            except BuildError as e:
                die(str(e))


def cmd_run(args):
    comp = Component(args.id)
    try:
        d = build(comp, args.variant)
    except BuildError as e:
        die(str(e))
    data = Path(args.input).read_bytes() if args.input else sys.stdin.buffer.read()
    r = run_one(run_argv(comp, args.variant), d, data, comp.timeout,
                base_env(VARIANTS[comp.lang][args.variant].get("env")))
    sys.stdout.buffer.write(r.out)
    sys.stderr.buffer.write(r.err)
    if r.status != "ok":
        print(f"bench: {r.status}", file=sys.stderr)
        sys.exit(1)


def cmd_export(args):
    dest = Path(args.dest)
    for comp in select(args):
        out = dest / comp.id
        if out.exists():
            die(f"{out} already exists")
        shutil.copytree(comp.dir, out, ignore=shutil.ignore_patterns(*IGNORED))
        print(out)


def main():
    ap = argparse.ArgumentParser(prog="bench.py", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="command", required=True)

    def add(name, fn, help_, ids=True, jobs=True):
        p = sub.add_parser(name, help=help_)
        p.set_defaults(fn=fn)
        if ids:
            p.add_argument("ids", nargs="*", metavar="component")
            p.add_argument("--all", action="store_true")
        if jobs:
            p.add_argument("-j", "--jobs", type=int, default=min(4, os.cpu_count() or 1))
        return p

    p = add("list", cmd_list, "list components and their state", ids=False, jobs=False)
    p.add_argument("--json", action="store_true")
    p = add("build", cmd_build, "build the original", jobs=False)
    p.add_argument("--variant")
    p = add("run", cmd_run, "run the original on one input from stdin or a file", ids=False, jobs=False)
    p.add_argument("id")
    p.add_argument("input", nargs="?")
    p.add_argument("--variant", default="ref")
    p = add("record", cmd_record, "generate hidden inputs and record the original's outputs")
    p.add_argument("--tags", action="store_true", help="print the number of cases per tag")
    p = add("coverage", cmd_coverage, "measure how much of the code under test the hidden inputs execute")
    p.add_argument("--sample", type=int, help="use a random sample of cases (result is not saved)")
    p.add_argument("--branches", action="store_true", help="also list branches not taken")
    p = add("mutate", cmd_mutate, "plant small bugs in the original and list those no hidden case notices")
    p.add_argument("--max", type=int, help=f"use at most this many places (0 = all; default {MUTANT_SAMPLE})")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--minutes", type=float, help="stop after this long; run again to continue")
    p.add_argument("--timeout", type=float, help="per-case limit for broken copies, in seconds")
    p.add_argument("--show", type=int, default=120, help="print at most this many survivors")
    p.add_argument("--fresh", action="store_true", help="ignore cached results")
    add("faults", cmd_faults, "check that the hand-written translation mistakes in faults.json are caught")
    p = add("fuzz", cmd_fuzz, "vary the hidden inputs at random to test domain.py and to catch surviving planted bugs")
    p.add_argument("-n", type=int, default=2000, help="number of new inputs")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--survivors", action="store_true", help="try them on the planted bugs that survived `mutate`")
    p.add_argument("--minutes", type=float, help="limit for --survivors")
    p = add("validate", cmd_validate, "run every acceptance check")
    p.add_argument("--no-coverage", action="store_true", help="quick pass; result is not saved")
    p.add_argument("-v", "--verbose", action="store_true")
    p = add("score", cmd_score, "run a candidate program on the hidden inputs and compare outputs", ids=False)
    p.add_argument("id")
    p.add_argument("--cmd", required=True, help="candidate command line; reads stdin, writes stdout")
    p.add_argument("--cwd")
    p.add_argument("--timeout", type=float)
    p.add_argument("--examples", action="store_true", help="use the public examples instead of the hidden inputs")
    p.add_argument("--out", help="write the result as JSON")
    p = add("report", cmd_report, "count the components that pass every hidden test, by repository and size", ids=False, jobs=False)
    p.add_argument("results", nargs="+", help="files written by `score --out`")
    p = add("witness", cmd_witness, "check a claimed divergence on one input", ids=False, jobs=False)
    p.add_argument("id")
    p.add_argument("--input", required=True)
    p.add_argument("--cmd", required=True)
    p.add_argument("--cwd")
    p.add_argument("--timeout", type=float)
    add("manifest", cmd_manifest, "write manifest.json, the public hashes of everything frozen", ids=False, jobs=False)
    p = add("export", cmd_export, "copy the public files of components to a directory", jobs=False)
    p.add_argument("--dest", required=True)
    args = ap.parse_args()
    slot = take_slot() if hasattr(args, "jobs") else None  # held until exit
    args.fn(args)
    del slot


if __name__ == "__main__":
    main()
