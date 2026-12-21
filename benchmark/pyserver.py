"""Loads a Python runner once and runs each input in a forked copy of the process.

    python pyserver.py <runner.py> [--cov <data file> <directory>]

bench.py uses it where thousands of runs are needed (planted bugs, coverage, local recording). Every
input still gets its own process with the freshly imported state; only start-up is shared. The official
recording and every candidate run in separate processes started from scratch.

Protocol on stdin/stdout: the server first sends one reply with an empty payload (or an import error).
Request: timeout (double), output limit (u64), length (u64), input. Reply: status (u8), seconds
(double), length (u64), payload. With --cov the payload is empty and one data file is written at the end.
"""
import importlib.util
import io
import marshal
import os
import select
import signal
import struct
import subprocess
import sys
import time
import traceback

OK, FAILED, TIMEOUT, OUTPUT, MEMORY = range(5)
MAX_MEMORY_MB = 2048


def resident_mb(pid):
    try:
        if sys.platform == "linux":
            with open(f"/proc/{pid}/statm") as f:
                return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") >> 20
        return int(subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True).stdout or 0) >> 10
    except (OSError, ValueError):
        return 0


def load(path):
    path = os.path.abspath(path)
    sys.argv = [path]
    sys.path[0] = os.path.dirname(path)
    spec = importlib.util.spec_from_file_location("runner", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["runner"] = mod
    spec.loader.exec_module(mod)
    return mod.main


def child(main, data, w, cov):
    sys.stdin = io.TextIOWrapper(io.BytesIO(data), encoding="utf-8")
    buf = io.BytesIO()
    sys.stdout = io.TextIOWrapper(buf, encoding="utf-8")
    status = OK
    try:
        main()
        sys.stdout.flush()
        payload = buf.getvalue()
    except SystemExit as e:
        sys.stdout.flush()
        payload = buf.getvalue()
        if e.code not in (None, 0):
            status, payload = FAILED, str(e.code).encode("utf-8", "replace")
    except BaseException:
        status, payload = FAILED, traceback.format_exc()[-3000:].encode("utf-8", "replace")
    if cov:
        cov.stop()
        got = cov.get_data()
        payload = marshal.dumps({f: list(got.arcs(f) or []) for f in got.measured_files()})
    view = memoryview(bytes([status]) + payload)
    while view:
        view = view[os.write(w, view[:1 << 16]):]


def collect(pid, r, timeout, limit):
    t0, look, got = time.monotonic(), 0.2, bytearray()
    while True:
        now = time.monotonic() - t0
        if now >= timeout:
            status = TIMEOUT
            break
        if now >= look:
            look *= 2
            if resident_mb(pid) > MAX_MEMORY_MB:
                status = MEMORY
                break
        if not select.select([r], [], [], max(0.0, min(timeout, look) - now))[0]:
            continue
        chunk = os.read(r, 1 << 16)
        if not chunk:
            status = got[0] if got else FAILED
            break
        got += chunk
        if len(got) > limit:
            status = OUTPUT
            break
    if status in (TIMEOUT, OUTPUT, MEMORY):
        os.kill(pid, signal.SIGKILL)
        got = b""
    os.close(r)
    os.waitpid(pid, 0)
    return status, bytes(got[1:]), time.monotonic() - t0


def main():
    requests, replies = sys.stdin.buffer, os.fdopen(os.dup(1), "wb")
    os.dup2(os.open(os.devnull, os.O_WRONLY), 1)

    def reply(status, secs, payload=b""):
        replies.write(struct.pack("<BdQ", status, secs, len(payload)) + payload)
        replies.flush()
    cov = data_file = None
    runner = sys.argv[1]
    if "--cov" in sys.argv:
        import coverage
        data_file, where = sys.argv[3], sys.argv[4]
        cov = coverage.Coverage(data_file=None, branch=True, include=[where + "/*"])
        cov.start()
    try:
        run = load(runner)
    except BaseException:
        reply(FAILED, 0, traceback.format_exc()[-3000:].encode("utf-8", "replace"))
        return
    reply(OK, 0)
    arcs = {}
    while True:
        head = requests.read(24)
        if len(head) < 24:
            break
        timeout, limit, n = struct.unpack("<dQQ", head)
        data = requests.read(n)
        r, w = os.pipe()
        pid = os.fork()
        if pid == 0:
            os.close(r)
            try:
                child(run, data, w, cov)
            finally:
                os._exit(0)
        os.close(w)
        status, payload, secs = collect(pid, r, timeout, 1 << 30 if cov else limit)
        if cov:
            for f, pairs in (marshal.loads(payload) if payload else {}).items():
                arcs.setdefault(f, set()).update(pairs)
            payload = b""
        reply(status, secs, payload)
    if cov:
        cov.stop()
        out = coverage.CoverageData(basename=data_file)
        out.add_arcs({f: sorted(p) for f, p in arcs.items()})
        out.write()


if __name__ == "__main__":
    main()
