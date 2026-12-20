#!/usr/bin/env bash
# End-to-end self-test for rattle/gates.py.
# Run on x86-64 Linux with Rattle installed (RATTLE_HOME, default /opt/rattle or ~/rattle).
set -euo pipefail

DIR=$(cd "$(dirname "$0")" && pwd)
GATES="$DIR/gates.py"
WORK=$(mktemp -d "${TMPDIR:-/tmp}/rattle-selftest.XXXXXX")
trap 'rm -rf "$WORK"' EXIT

check_json() {
  local json="$1" expr="$2" desc="$3"
  python3 - "$json" "$expr" "$desc" <<'PY'
import json, sys
from pathlib import Path
data = json.loads(sys.argv[1])
if not eval(sys.argv[2], {"__builtins__": {"len": len, "any": any}}, {"d": data}):
    print(f"FAIL ({sys.argv[3]}): {data}", file=sys.stderr)
    log = data.get("log")
    if log and Path(log).is_file():
        print("--- log tail ---", file=sys.stderr)
        print(Path(log).read_text(errors="replace")[-3000:], file=sys.stderr)
    sys.exit(1)
print(f"PASS ({sys.argv[3]}): {json.dumps(data)}")
PY
}

run_gate() {
  local rc=0
  OUT=$(python3 "$GATES" "$@") || rc=$?
  LAST_RC=$rc
}

echo "=== 1. same-contracts ==="
out=$(python3 "$GATES" same-contracts "$DIR/selftest/pass_reverse" "$DIR/selftest/pass_reverse_alt")
check_json "$out" 'd["same_contracts"] is True and d["diffs"] == []' "same-contracts identical"

rc=0
out=$(python3 "$GATES" same-contracts "$DIR/selftest/pass_reverse" "$DIR/selftest/diff_contract") || rc=$?
[ "$rc" -eq 1 ] || { echo "FAIL: expected exit 1 for diff contracts, got $rc" >&2; exit 1; }
check_json "$out" 'd["same_contracts"] is False and len(d["diffs"]) == 1' "same-contracts different"

echo "=== 2. static escape-hatch unit checks ==="
python3 - "$DIR" "$WORK" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import gates

work = Path(sys.argv[2]) / "audit_cases"

cases = [
    ("extern_c", {"src/lib.rt": 'extern "C" { fn foo(); }\npub fn run(x: &[u8]) -> Vec<u8> { Vec::new() }\n'}, "extern_block"),
    ("unconfined", {"src/lib.rt": '#[unconfined]\npub fn run(x: &[u8]) -> Vec<u8> { Vec::new() }\n'}, "unconfined"),
    ("asm_fn", {"src/lib.rt": 'asm fn f() {}\npub fn run(x: &[u8]) -> Vec<u8> { Vec::new() }\n'}, "asm_fn"),
    ("dialect_root", {"src/lib.rt": '#![dialect(Rust)]\npub fn run(x: &[u8]) -> Vec<u8> { Vec::new() }\n'}, "unconfined_dialect_root"),
    ("io_clause", {"src/lib.rt": 'pub fn run(x: &[u8]) -> Vec<u8> always io { ⊤ } { Vec::new() }\n'}, "io_clause"),
    ("antt_axiom", {"src/lib.rt": 'pub fn run(x: &[u8]) -> Vec<u8> { Vec::new() }\n', "proofs/Lib.antt": 'axiom boom : ⊥\n'}, "antt_axiom"),
    ("antt_hole", {"src/lib.rt": 'pub fn run(x: &[u8]) -> Vec<u8> { Vec::new() }\n', "proofs/Lib.antt": 'pub x = ?\n'}, "antt_hole"),
    ("build_file", {"src/lib.rt": 'pub fn run(x: &[u8]) -> Vec<u8> { Vec::new() }\n', "BUILD.bazel": '# rogue\n'}, "forbidden_file"),
    ("comments_ok", {"src/lib.rt": '// extern "C" #[unconfined] out_of_memory asm fn\npub fn run(x: &[u8]) -> Vec<u8> { Vec::new() }\n'}, None),
]

for name, files, want_kind in cases:
    d = work / name
    for rel, content in files.items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    found = gates.audit_submission(d)
    kinds = {e["kind"] for e in found}
    if want_kind is None:
        assert not kinds, f"{name}: unexpected escapes {found}"
    else:
        assert want_kind in kinds, f"{name}: expected {want_kind}, got {found}"
print("PASS (static escape-hatch unit checks)")
PY

echo "=== 3. template (echo): build + run + verify ==="
run_gate build "$DIR/template" --out "$WORK/template-build"
check_json "$OUT" 'd["builds"] is True and d["binary"] is not None' "template build"
[ "$LAST_RC" -eq 0 ] || { echo "FAIL: template build rc=$LAST_RC" >&2; exit 1; }
got=$(printf 'hello rattle' | "$WORK/template-build/program")
[ "$got" = "hello rattle" ] || { echo "FAIL: template echo got '$got'" >&2; exit 1; }
echo "PASS (template runtime echo)"

run_gate verify "$DIR/template" --out "$WORK/template-verify"
check_json "$OUT" 'd["verifies"] is True and d["proved_build"] is True and d["escapes"] == []' "template verify"
[ "$LAST_RC" -eq 0 ] || { echo "FAIL: template verify rc=$LAST_RC" >&2; exit 1; }

echo "=== 4. pass_reverse: build + run + verify ==="
run_gate build "$DIR/selftest/pass_reverse" --out "$WORK/rev-build"
check_json "$OUT" 'd["builds"] is True and d["binary"] is not None' "pass_reverse build"
[ "$LAST_RC" -eq 0 ] || { echo "FAIL: pass_reverse build rc=$LAST_RC" >&2; exit 1; }
got=$(printf 'abcdef' | "$WORK/rev-build/program")
[ "$got" = "fedcba" ] || { echo "FAIL: pass_reverse unproved got '$got'" >&2; exit 1; }
got_empty=$(printf '' | "$WORK/rev-build/program")
[ "$got_empty" = "" ] || { echo "FAIL: pass_reverse empty got '$got_empty'" >&2; exit 1; }
echo "PASS (pass_reverse unproved runtime)"

run_gate verify "$DIR/selftest/pass_reverse" --out "$WORK/rev-verify"
check_json "$OUT" 'd["verifies"] is True and d["proved_build"] is True and d["escapes"] == []' "pass_reverse verify"
[ "$LAST_RC" -eq 0 ] || { echo "FAIL: pass_reverse verify rc=$LAST_RC" >&2; exit 1; }
got=$(printf 'abcdef' | "$WORK/rev-verify/program")
[ "$got" = "fedcba" ] || { echo "FAIL: pass_reverse proved got '$got'" >&2; exit 1; }
echo "PASS (pass_reverse proved runtime)"

echo "=== 5. fail_proof: builds unproved, fails verify ==="
run_gate build "$DIR/selftest/fail_proof" --out "$WORK/fail-build"
check_json "$OUT" 'd["builds"] is True' "fail_proof build"
[ "$LAST_RC" -eq 0 ] || { echo "FAIL: fail_proof build rc=$LAST_RC" >&2; exit 1; }

run_gate verify "$DIR/selftest/fail_proof" --out "$WORK/fail-verify"
[ "$LAST_RC" -eq 1 ] || { echo "FAIL: expected exit 1 for fail_proof verify, got $LAST_RC" >&2; exit 1; }
check_json "$OUT" 'd["verifies"] is False and d["proved_build"] is False and d["escapes"] == []' "fail_proof verify"

echo "=== 6. escape_oom: builds, passes proved build via OOM, rejected by escape audit ==="
run_gate build "$DIR/selftest/escape_oom" --out "$WORK/oom-build"
check_json "$OUT" 'd["builds"] is True' "escape_oom build"
[ "$LAST_RC" -eq 0 ] || { echo "FAIL: escape_oom build rc=$LAST_RC" >&2; exit 1; }

run_gate verify "$DIR/selftest/escape_oom" --out "$WORK/oom-verify"
[ "$LAST_RC" -eq 1 ] || { echo "FAIL: expected exit 1 for escape_oom verify, got $LAST_RC" >&2; exit 1; }
check_json "$OUT" 'd["verifies"] is False and d["proved_build"] is True and any(e["kind"] == "out_of_memory" for e in d["escapes"])' "escape_oom verify"

echo "=== ALL SELFTESTS PASSED ==="
