# Rattle Submission Format & Verification Gates

This document defines the submission format for RattleWriter translations targeting **Rattle** (pinned revision `3237c1496bb7566637d2bacf51c67d8c984d4e56`), how stdin/stdout I/O works, how the scorer builds and verifies submissions, and how every verification escape hatch is handled.

All statements below are grounded in the pinned Rattle repository (paths cited relative to the Rattle repo root).

---

## 1. Directory Layout

A submission is a directory containing **library source, specifications, proofs, and optional lemmas only**. Do not include `BUILD.bazel`, `MODULE.bazel`, `WORKSPACE`, `.bazelrc`, `src/main.rt`, or foreign source/object files — the scorer supplies all build files and the `main` crate (`rattle/bazel/rules.bzl`).

### Single-crate submission (standard)

```text
<submission>/
  src/
    lib.rt          # Required. Plain Rattle crate root exporting `pub fn run(input: &[u8]) -> Vec<u8>`.
    *.rt | *.rs     # Optional submodules (e.g., `mod helper;`).
  specs/            # Optional. AnTT specification files (`*.antt`, entry `specs/Lib.antt`).
  proofs/           # Optional. AnTT proof files (`*.antt`, e.g., `Lib.antt`, `Invariants.antt`).
  lemmas/           # Optional. AnTT lemmas shared with other crates (`*.antt`).
```

See `rattle/docs/REFERENCE.md` ("A crate") and `rattle/bazel/rules.bzl` (`_defaults`, `_check_proofs_folder`):
- `src/` holds `.rt` (plain Rattle, with contracts) and optional `.rs` submodules (Rust dialect, no contracts).
- `specs/`, `proofs/`, and `lemmas/` may contain **only** `.antt` files and no nested Bazel packages.
- Crate root `src/lib.rt` should start with `#![targets("x86_64-linux")]` so proof obligations do not also have to hold for a 32-bit `usize` (`rattle/docs/REFERENCE.md`, `skills/rattle/SKILL.md`).

### Multi-crate submission (optional, for large components)

Because Rattle re-proves an entire crate on edit and AnTT has a per-declaration step limit, `skills/rattle/references/large.md` recommends splitting crates around ~1,000 lines. A submission may place helper library crates under `crates/<name>/`, each with its own `src/lib.rt` and optional `specs/`, `proofs/`, `lemmas/`:

```text
<submission>/
  crates.json             # Optional dependency DAG between helper crates and `submission`
  crates/
    <name>/
      src/lib.rt
      specs/*.antt
      proofs/*.antt
      lemmas/*.antt
  src/lib.rt
  specs/ proofs/ lemmas/
```

Optional `crates.json`:

```json
{
  "crates": {
    "parser": [],
    "engine": ["parser"]
  },
  "submission_deps": ["parser", "engine"]
}
```

If `crates.json` is omitted, each helper crate depends only on `@rattle//library/std`, and `submission` depends on all helper crates plus `@rattle//library/std`. Helper crate names must be valid identifiers and not collide with reserved names (`app`, `submission`, `core`, `std`, `alloc`, `os`, `heap`, `global`, `bump`, `arena`, `access`).

---

## 2. Entry Point & Stdin/Stdout I/O

Every submission exports one pure entry point in `src/lib.rt` (crate name `submission`):

```rattle
pub fn run(input: &[u8]) -> Vec<u8>
```

- `run` may carry `ensures { ... }` clauses and `#[never_panics]` or `#[total]`.
- `run` must accept any `&[u8]` (no unsatisfied `requires` clause), since the scorer's shim passes arbitrary bytes read from stdin.
- `run` must be **confined** (no `#[unconfined]`, no `io` clauses, and not in an unconfined crate).

### How stdin and stdout work (scorer-supplied fixed I/O shim)

Rattle's standard I/O streams (`std::io::stdin()`, `std::io::stdout()`, `println!`) require `#[unconfined]`, while low-level `std::io::read` / `std::io::write` require `io` clauses (`rattle/library/std/src/io.rt`, `rattle/tests/programs/cat/src/main.rt`, `rattle/examples/zlib/cli/src/lib.rt`).

Instead of allowing submissions to use `#[unconfined]` or arbitrary syscalls, **the scorer supplies a fixed, proved `main` crate** (`app`) that:
1. Reads file descriptor 0 (stdin) to EOF into a `Vec<u8>` via `std::io::read(0, ...)`.
2. Calls `submission::run(&input)` through a plain confined wrapper `fn call_submission(input: &[u8]) -> Vec<u8>` that has **no `#[unconfined]` and no `io` clauses**.
3. Writes the returned `Vec<u8>` to file descriptor 1 (stdout) via `std::io::write(1, ...)` and exits with status `0` (or `1` on I/O error).

Because `call_submission` is confined with no `io` clauses, the Rattle prover itself (`rattle/compiler/proving/proof-terms/src/resources/io.rt`) rejects any submission whose `run` calls `#[unconfined]` code, belongs to an unconfined crate, or performs any system call (`io` clauses).

> **Note on `#![dialect(Rust)]` and `.rs` files:** Placing `#![dialect(Rust)]` at the crate root `src/lib.rt` or using `src/lib.rs` makes the entire crate unconfined (`rattle/docs/REFERENCE.md`, `rattle/compiler/resolve/src/collect/options.rt`), so the scorer forbids both. However, placing `#![dialect(Rust)]` in a **non-root submodule** (or a `.rs` submodule imported from a plain `src/lib.rt`) keeps the crate confined while still verifying memory safety (`rattle/docs/REFERENCE.md`, "Starting with no proofs").

> **Note on `rattlewriter/engines/001`:** Engine 001 currently prompts for a standalone `src/main.rt` binary. The scorer format here uses a `src/lib.rt` library with `pub fn run(input: &[u8]) -> Vec<u8>` so I/O confinement is enforced structurally by the fixed shim and the Rattle prover.

---

## 3. How the Scorer Builds & Verifies Submissions

The scorer stages only the submission's `src/*.{rt,rs}` and `{specs,proofs,lemmas}/*.antt` files into a clean outside Bazel module (following `rattle/tests/outside/MODULE.bazel`, using `local_path_override` pointing to `$RATTLE_HOME/rattle`), together with the scorer's own `BUILD.bazel` files and fixed `main` crate.

- **Gate 1 (`gates.py build <sub_dir> --out <dir>`):** Builds `//:app.unproved` (`rattle_binary(..., proved = False)` depending on `submission.unproved` with `proved = False`) and copies the resulting executable to `<dir>/program` for gate 2 (`bench.py score`). No proofs are checked (`rattle/bazel/rules.bzl`).
- **Gate 3 (`gates.py verify <sub_dir> --out <dir>`):** Runs both the static escape-hatch audit and the proved Bazel build `//:app` (`rattle_binary` with default `proved = True`, no `axioms`, no `unproved`, no `cc_deps`/`rust_deps`, default `@rattle//bazel:checked_logic`), then verifies that the toolchain produced no `*.verdict.axioms` file and no `"this verdict is conditional"` output (`rattle/compiler/cli/rattle/src/axioms.rt`). `verifies` is `true` only if `proved_build` succeeds **and** `escapes` is empty.
- **No network & sandboxing:** Bazel runs with `--sandbox_default_allow_network=false` and `--incompatible_strict_action_env` (`rattle/.bazelrc`). Each proof action receives a fresh empty `.cache` directory declared by Bazel (`rattle/bazel/proofs.bzl`), avoiding stale AnTT cache issues (`rattle/docs/THREAT_MODEL_DETAILS.md`).
- **`RATTLE_HOME`:** Defaults to `/opt/rattle` if that directory exists, otherwise `~/rattle`.

---

## 4. Escape-Hatch Policy

Every known way to weaken or bypass Rattle/AnTT verification and how the scorer handles it:

| Mechanism | Source / Citation | Policy | Enforcement |
|---|---|---|---|
| `proved = False` in Bazel | `rattle/bazel/rules.bzl`, `THREAT_MODEL.md` | **Forbidden** | Scorer supplies all `BUILD.bazel`; submission build files rejected by audit |
| `unproved = [...]` / `unproved_tests = [...]` | `rattle/bazel/proofs.bzl`, `THREAT_MODEL_DETAILS.md` | **Forbidden** | Scorer omits `unproved` on all generated rules |
| `axioms = [...]` (`Prim.Axiom.lem`, `Prim.Axiom.ac`, custom) | `rattle/bazel/proofs.bzl`, `REFERENCE.md` | **Forbidden** | Scorer passes no `axioms`; scanner flags `axiom` / `Prim.Axiom`; verdict checked for `*.verdict.axioms` and conditional verdict text |
| `cc_deps` / `rust_deps` / `rattle_join` / `rattle_exports` | `rattle/bazel/rules.bzl`, `THREAT_MODEL_DETAILS.md` | **Forbidden** | Scorer supplies `BUILD.bazel` with no foreign deps; scanner rejects `.c`/`.o`/`.so`/etc. |
| Custom `rattle_logic` / `logic = ...` | `rattle/bazel/proofs.bzl` | **Forbidden** | Scorer uses default `@rattle//bazel:checked_logic` |
| `--define checked=take` (prechecked proofs) | `rattle/bazel/checked.bzl`, `THREAT_MODEL.md` | **Forbidden** | Scorer never passes `checked=take` |
| `extern "C"\|"Rattle"\|"Rust"` blocks & `extern "..." fn` | `rattle/compiler/resolve/src/collect/foreign.rt`, `THREAT_MODEL.md` | **Forbidden** | Verdict refuses without `cc_deps`/`--axiom`; scanner flags `extern` blocks (while allowing `extern crate`) |
| `#[unsafe(no_mangle)]`, `#[unsafe(export_name)]`, `#[unsafe(defines(..))]`, `#[no_mangle]`, `#[export_name]`, `#[link_name]`, `#[rust_name]`, `#[rust_path]`, `#[global_allocator]`, `#[link]` | `rattle/compiler/resolve/src/attributes.rt` | **Forbidden** | Scanner flags all FFI/allocator attributes |
| `asm fn` (inline x86 assembly) | `rattle/docs/THREAT_MODEL_DETAILS.md`, `rattle/logic/assembly/` | **Forbidden** | Proved build runs assembly bytes while unproved build runs reference body (gates 2 and 3 would test different code); scanner flags `asm fn` |
| `#[unconfined]` and `io` clauses (`requires io`, `always io`, `ensures io`) | `rattle/docs/REFERENCE.md`, `rattle/compiler/proving/proof-terms/src/resources/io.rt` | **Allowed only in scorer's fixed `main` shim**; **Forbidden in submission** | Confined `call_submission` wrapper in shim causes prover to reject; scanner also flags `#[unconfined]` and `io` clauses |
| Unconfined crate root (`src/lib.rs` or `#![dialect(Rust)]` in `src/lib.rt`) | `rattle/docs/REFERENCE.md`, `rattle/compiler/resolve/src/collect/options.rt` | **Forbidden** | Prover rejects from confined `call_submission`; scanner flags `src/lib.rs` and root `#![dialect(Rust)]`. `#![dialect(Rust)]` / `.rs` in non-root submodules is **allowed** (remains confined and verified memory-safe) |
| `#[intrinsic]`, `#[system_call]`, `#[lang]` | `rattle/compiler/resolve/src/attributes.rt`, `rattle/library/core/src/intrinsics.rt` | **Forbidden** | Compiler refuses outside `--library-crates`; scanner also flags |
| `std::alloc::out_of_memory`, `handle_alloc_error`, `heap_overflow` | `rattle/docs/THREAT_MODEL_DETAILS.md`, `rattle/library/third_party/rust/alloc/src/alloc.rt` | **Forbidden** | Has `ensures { ⊥ }` and satisfies any contract even under `#[total]`; scanner flags by name |
| `std::process::exit`, `std::os::linux::exit_group`, `std::os::linux` | `rattle/library/third_party/rust/std/src/process.rt`, `rattle/library/std/src/os/linux.rt` | **Forbidden** | `#[unconfined]` / `io` refused by prover; scanner also flags |
| `builtin # ...` macro escape | `rattle/docs/THREAT_MODEL_DETAILS.md` | **Forbidden** | Scanner flags `builtin #` |
| `#[path = "..."]` module attribute / symlinks | `rattle/compiler/resolve/src/collect/checks.rt` | **Forbidden** | Scanner flags `#[path]` and rejects all symlinks |
| AnTT `axiom` declarations, `?` / `?name` holes, `{! ... !}` probes | `antt/docs/surface-syntax.md`, `antt/docs/what-accepted-says.md`, `rattle/docs/THREAT_MODEL.md` | **Forbidden** | Proved build (`theorem`/`verdict`) refuses holes and undeclared axioms; scanner also flags |
| Non-`.antt` files in `specs/`, `proofs/`, `lemmas/` | `rattle/bazel/rules.bzl` (`_check_proofs_folder`) | **Forbidden** | Rejected by both Bazel rules and scanner |
| `unsafe { ... }` blocks and `unsafe fn` | `rattle/docs/THREAT_MODEL.md`, `rattle/docs/BY_HAND.md` | **Allowed** | Verified in separation logic by AnTT; no unchecked bypass in proved build |
| `core::hint::unreachable_unchecked` / `assert_unchecked` | `rattle/library/core/src/hint.rt` | **Allowed** | Require `requires { ⊥ }` / `requires { condition ≡ true }`, which the prover enforces |
| `core::process::abort` / `panic!` | `rattle/library/core/src/process.rt` | **Allowed (subject to contract)** | Counts as panic (`panics_only_if { ⊤ }`), forbidden under `#[never_panics]`/`#[total]`, and fails gate 2 if reached |
| Resource exhaustion (OOM via huge allocation, stack overflow) | `rattle/docs/THREAT_MODEL_DETAILS.md` | **Checked by gate 2** | Rattle's backend theorem permits stack/heap abort at any call; running gate 2 on hidden inputs confirms the program actually makes progress and matches outputs |

---

## 5. `gates.py` CLI Reference & `same-contracts` Limits

```sh
# Gate 1: fast unproved build -> {"builds": true|false, "binary": "...", "log": "...", "seconds": n}
python3 rattle/gates.py build <submission_dir> --out <out_dir> [--timeout 300] [--cache-dir <dir>]

# Gate 3: proved build + escape-hatch audit -> {"verifies": true|false, "proved_build": true|false, "escapes": [...], "log": "...", "seconds": n}
python3 rattle/gates.py verify <submission_dir> --out <out_dir> [--timeout 1800] [--cache-dir <dir>]

# Contract comparison -> {"same_contracts": true|false, "diffs": [...]}
python3 rattle/gates.py same-contracts <submission_a> <submission_b>
```

Exit codes: `0` when the gate passes (`builds`, `verifies`, or `same_contracts` is `true`), `1` when it fails.

### `same-contracts` behavior and limits

`same-contracts` compares:
1. All `.antt` files under `specs/` and `lemmas/` (ignoring `proofs/`), after stripping `--` and `{- ... -}` comments and normalizing whitespace.
2. `crates.json` (if present), normalized as sorted JSON.
3. For every `.rt`/`.rs` file under `src/`: attributes (`#[...]`, `#![...]`), imports (`use`, `ghost { ... }`), `struct`/`enum`/`type` definitions (including `ghost` invariant fields), `const`/`static` definitions (since clauses can reference `types.CONST`), `trait`/`impl` headers and `ghost` members, and every `fn` signature with all Rattle contract clauses (`requires`, `requires*`, `ensures`, `ensures*`, `always`, `canceled`, `total_if`, `panics_only_if`, `spec`, `ghost`, `logic`), normalizing AnTT comments inside clause braces and replacing every `fn` body `{ ... }` with `{}`.

**Documented limits of `same-contracts`:**
- **Syntactic, not semantic:** Renaming a parameter or reordering two independent `ensures` clauses or reordering two `fn` items in a file reports a diff even if logically equivalent.
- **Function-local items & closures:** Everything inside a function body `{ ... }` is dropped, including local helper `fn`s, local `struct`s, closure contracts, and `prove!` hints.
- **Macros:** `macro_rules!` definitions are compared verbatim (not expanded), so a body calling a macro that expands to items is not inspected.
- **File paths:** Moving a spec or function to a different relative filename reports a diff.

---

## 6. Measured Timings & Caching Notes (VM)

Measured on `rattle-builder` (Ubuntu 24.04 x86-64, 16 vCPUs, 64 GiB RAM) against read-only `/opt/rattle` (revision `3237c1496bb7566637d2bacf51c67d8c984d4e56`):

| Test case | Gate 1 (`build`, unproved) | Gate 3 (`verify`, proved) | Result |
|---|---:|---:|---|
| `template` (cold cache, first run) | 27.38 s | 196.51 s | `builds=true`, `verifies=true` |
| `template` (warm cache) | 0.30 s | 2.50 s | `builds=true`, `verifies=true` |
| `selftest/pass_reverse` (warm) | 0.27 s | 4.84 s | `builds=true`, `verifies=true` |
| `selftest/fail_proof` (warm) | 0.25 s | 2.24 s | `builds=true`, `proved_build=false`, `verifies=false` |
| `selftest/escape_oom` (warm) | 0.27 s | 4.59 s | `builds=true`, `proved_build=true`, `escapes=[out_of_memory]`, `verifies=false` |
| Multi-crate (`helper` + `submission`, warm) | 0.80 s | 4.26 s | `builds=true`, `verifies=true` |
| `template` as `rwengine` (cold unproved) | 30.38 s | — | `builds=true`, reads `/opt/rattle` read-only |

### Caching & sandboxing observations

- **First-run warmup cost:** Each Bazel `--output_base` checks `@rattle//bazel:checked_logic` and `@rattle//library/*` once (~197 s on 16 vCPUs). Reusing `--output_base` via a fixed staging workspace (`<cache_dir>/ws`, serialized by `fcntl.flock`, default `~/.cache/rattle-gates`) keeps the Bazel server alive and cuts subsequent tiny-crate builds to ~0.3 s (unproved) and ~2.5–4.8 s (proved).
- **Avoid staging in per-run directories with a shared `--output_base`:** Changing `--workspace_directory` across invocations forces Bazel to kill and restart its server (~5 s penalty per run).
- **Outside-module `.bazelrc`:** Do not include `build --@rules_rust//rust/toolchain/channel=nightly` in an outside module's `.bazelrc`; `@rules_rust` is a `dev_dependency` of `@rattle` and is not visible from outside modules.
- **Read-only `/opt/rattle`:** Copying files with `shutil.copyfile` (rather than `shutil.copy2`) prevents read-only permission bits (`0444` on `.bazelversion` or submitted files) from blocking cleanup on subsequent re-stages.
- **No-network sandboxing:** Bazel enforces `--sandbox_default_allow_network=false` and `--incompatible_strict_action_env` on every build/proof action. Each AnTT step runs inside a Bazel sandbox with a freshly declared empty `.cache` directory (`rattle/bazel/proofs.bzl`). Note that a brand-new user's very first Bazel run still fetches bzlmod dependencies into its `--repository_cache` unless pre-populated.

