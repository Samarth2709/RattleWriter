#!/usr/bin/env python3
"""Rattle benchmark gates: build (gate 1), verify (gate 3), and same-contracts.

Python 3.10+, standard library only.
Everything about the Rattle installation comes from RATTLE_HOME
(defaults to /opt/rattle if present, else ~/rattle).
"""
from __future__ import annotations
import argparse
import difflib
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_TIMEOUT_BUILD = 300
DEFAULT_TIMEOUT_VERIFY = 1800

IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
RESERVED_CRATES = {
    "app", "submission", "core", "std", "alloc", "os",
    "heap", "global", "bump", "arena", "access",
}

FORBIDDEN_FILENAMES = {
    "BUILD", "BUILD.bazel", "MODULE.bazel", "WORKSPACE", "WORKSPACE.bazel",
    ".bazelrc", ".bazelversion",
}
FORBIDDEN_SUFFIXES = {
    ".bzl", ".c", ".cc", ".cpp", ".cxx", ".h", ".hpp",
    ".s", ".S", ".o", ".a", ".so", ".sh",
}

# Fixed, proved stdin->stdout shim supplied by the scorer.
# `call_submission` is plain confined Rattle with no `io` clauses, so the prover
# rejects any submission `run` that is #[unconfined], uses an unconfined crate root,
# or performs system calls / IO.
SHIM_MAIN_RT = """\
#![targets("x86_64-linux")]

use std::io;

fn read_all() -> Option<Vec<u8>>
    always io { ⊤ }
{
    let mut input = Vec::new();
    let mut buf = [0u8; 4096];
    'read: loop {
        match io::read(0, &mut buf) {
            Ok(0) => return Some(input),
            Ok(n) => input.extend_from_slice(&buf[..n]),
            Err(_) => return None,
        }
    }
}

fn write_all(mut bytes: &[u8]) -> u8
    always io { ⊤ }
{
    while bytes.len() > 0 {
        match io::write(1, bytes) {
            Ok(n) => bytes = &bytes[n..],
            Err(_) => return 1,
        }
    }
    0
}

fn call_submission(input: &[u8]) -> Vec<u8> {
    submission::run(input)
}

fn main() -> u8
    always io { ⊤ }
{
    let Some(input) = read_all() else {
        return 1;
    };
    let output = call_submission(&input);
    write_all(&output)
}
"""

SHIM_INVARIANTS_ANTT = """\
from RattleGenerated.Prelude use ThisTarget
mod invariants ⦃this_target : ThisTarget⦄ where

from Rattle.app.crate.given use read_all-given
from native.List use length
from std.Path use ◌≡◌

abbrev pub read_all {𝓁} : read_all-given {𝓁, _}
read_all = record {
  read = λ now. length now.buf ≡ 4096;
}
"""

SHIM_PROOFS_LIB_ANTT = """\
from RattleGenerated.Prelude use ThisTarget
mod proofs ⦃this_target : ThisTarget⦄ where

pub from Rattle.core.specs.Lemmas.Auto use auto as default_tactic
"""


def rattle_home() -> Path:
    env = os.environ.get("RATTLE_HOME")
    if env:
        return Path(env).expanduser().resolve()
    opt = Path("/opt/rattle")
    if opt.is_dir():
        return opt
    return (Path.home() / "rattle").resolve()


def default_cache_dir() -> Path:
    env = os.environ.get("RATTLE_GATES_CACHE")
    if env:
        return Path(env).expanduser().resolve()
    xdg = os.environ.get("XDG_CACHE_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".cache")
    return (base / "rattle-gates").resolve()


# -------------------------------------------------------------------- tokenizers

def tokenize_rattle(text: str) -> list[tuple[str, str, int]]:
    """Tokenize Rattle/Rust source into (kind, value, 1-based line), skipping comments.

    Kinds: 'ident', 'str', 'char', 'lifetime', 'num', 'punct'.
    """
    tokens: list[tuple[str, str, int]] = []
    i, n, line = 0, len(text), 1
    while i < n:
        c = text[i]
        if c in " \t\r\n":
            if c == "\n":
                line += 1
            i += 1
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "*":
            depth, i = 1, i + 2
            while i < n and depth > 0:
                if text[i] == "/" and i + 1 < n and text[i + 1] == "*":
                    depth += 1
                    i += 2
                elif text[i] == "*" and i + 1 < n and text[i + 1] == "/":
                    depth -= 1
                    i += 2
                else:
                    if text[i] == "\n":
                        line += 1
                    i += 1
            continue
        # Raw strings: r"...", r#"..."#, br"...", br#"..."#, cr"..."
        m = re.match(r'(?:b|c)?r(#*)"', text[i:])
        if m:
            start_line = line
            hashes = m.group(1)
            end_delim = '"' + hashes
            j = i + len(m.group(0))
            end = text.find(end_delim, j)
            if end == -1:
                end = n
            else:
                end += len(end_delim)
            lit = text[i:end]
            line += lit.count("\n")
            tokens.append(("str", lit, start_line))
            i = end
            continue
        # Normal / byte / c strings
        if c == '"' or (c in "bc" and i + 1 < n and text[i + 1] == '"'):
            start_line = line
            j = i + (2 if c != '"' else 1)
            while j < n:
                if text[j] == "\\" and j + 1 < n:
                    if text[j + 1] == "\n":
                        line += 1
                    j += 2
                elif text[j] == '"':
                    j += 1
                    break
                else:
                    if text[j] == "\n":
                        line += 1
                    j += 1
            tokens.append(("str", text[i:j], start_line))
            i = j
            continue
        # Byte char literal b'...'
        if c == "b" and i + 1 < n and text[i + 1] == "'":
            start_line = line
            j = i + 2
            if j < n and text[j] == "\\":
                j += 2
            while j < n and text[j] != "'" and text[j] != "\n":
                j += 1
            if j < n and text[j] == "'":
                j += 1
            tokens.append(("char", text[i:j], start_line))
            i = j
            continue
        # Char literal vs lifetime/label
        if c == "'":
            start_line = line
            if i + 2 < n and text[i + 1] == "\\":
                j = i + 2
                while j < n and text[j] != "'" and text[j] != "\n":
                    j += 1
                if j < n and text[j] == "'":
                    j += 1
                tokens.append(("char", text[i:j], start_line))
                i = j
                continue
            if i + 2 < n and text[i + 2] == "'" and text[i + 1] != "\n":
                tokens.append(("char", text[i:i + 3], start_line))
                i += 3
                continue
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] == "_"):
                j += 1
            tokens.append(("lifetime", text[i:j], start_line))
            i = j
            continue
        # Raw identifier r#ident
        if c == "r" and i + 1 < n and text[i + 1] == "#":
            j = i + 2
            while j < n and (text[j].isalnum() or text[j] == "_"):
                j += 1
            if j > i + 2:
                tokens.append(("ident", text[i:j], line))
                i = j
                continue
        if c.isalpha() or c == "_":
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] == "_"):
                j += 1
            tokens.append(("ident", text[i:j], line))
            i = j
            continue
        if c.isdigit():
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] in "_."):
                if text[j] == "." and j + 1 < n and text[j + 1] == ".":
                    break
                j += 1
            tokens.append(("num", text[i:j], line))
            i = j
            continue
        # Multi-character punctuation
        for op in ("..=", "::", "->", "=>", "..", "==", "!=", "<=", ">=", "&&", "||", "<<", ">>", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^="):
            if text.startswith(op, i):
                tokens.append(("punct", op, line))
                i += len(op)
                break
        else:
            tokens.append(("punct", c, line))
            i += 1
    return tokens


ANTT_DELIMS = set("(){}⦃⦄.;,@\"«»")


def tokenize_antt(text: str) -> list[tuple[str, str, int]]:
    """Tokenize AnTT source into (kind, value, 1-based line), stripping -- and {- -} comments.

    Kinds: 'word', 'str', 'delim'.
    """
    tokens: list[tuple[str, str, int]] = []
    i, n, line = 0, len(text), 1
    while i < n:
        c = text[i]
        if c in " \t\r\n":
            if c == "\n":
                line += 1
            i += 1
            continue
        # Line comment: -- (only when preceded by start/space/newline or standalone)
        if c == "-" and i + 1 < n and text[i + 1] == "-":
            # In AnTT, -- starts a comment unless embedded inside a name
            prev = text[i - 1] if i > 0 else " "
            nxt = text[i + 2] if i + 2 < n else " "
            if prev in " \r\n(){};,⦃⦄" and (nxt in " \t\r\n" or i + 2 == n):
                i += 2
                while i < n and text[i] != "\n":
                    i += 1
                continue
        # Nested block comment: {- ... -}
        if c == "{" and i + 1 < n and text[i + 1] == "-":
            depth, i = 1, i + 2
            while i < n and depth > 0:
                if text[i] == "{" and i + 1 < n and text[i + 1] == "-":
                    depth += 1
                    i += 2
                elif text[i] == "-" and i + 1 < n and text[i + 1] == "}":
                    depth -= 1
                    i += 2
                else:
                    if text[i] == "\n":
                        line += 1
                    i += 1
            continue
        # Probe delimiter {! ... !}
        if c == "{" and i + 1 < n and text[i + 1] == "!":
            tokens.append(("delim", "{!", line))
            i += 2
            continue
        if c == "!" and i + 1 < n and text[i + 1] == "}":
            tokens.append(("delim", "!}", line))
            i += 2
            continue
        if c == '"':
            start_line = line
            j = i + 1
            while j < n:
                if text[j] == "\\" and j + 1 < n:
                    if text[j + 1] == "\n":
                        line += 1
                    j += 2
                elif text[j] == '"':
                    j += 1
                    break
                else:
                    if text[j] == "\n":
                        line += 1
                    j += 1
            tokens.append(("str", text[i:j], start_line))
            i = j
            continue
        if c == "«":
            start_line = line
            j = text.find("»", i + 1)
            j = n if j == -1 else j + 1
            tokens.append(("word", text[i:j], start_line))
            i = j
            continue
        if c in ANTT_DELIMS:
            tokens.append(("delim", c, line))
            i += 1
            continue
        j = i + 1
        while j < n and text[j] not in " \t\r\n" and text[j] not in ANTT_DELIMS:
            if text[j] == "!" and j + 1 < n and text[j + 1] == "}":
                break
            j += 1
        tokens.append(("word", text[i:j], line))
        i = j
    return tokens


# -------------------------------------------------------------------- submission layout

def discover_crates(sub_dir: Path) -> tuple[dict[str, list[str]], list[str]]:
    """Return (helper_crates_deps, submission_deps).

    helper_crates_deps maps each helper crate name under crates/<name> to its internal deps.
    """
    crates_root = sub_dir / "crates"
    manifest = sub_dir / "crates.json"
    if not crates_root.is_dir():
        return {}, []
    dirs = sorted(p.name for p in crates_root.iterdir() if p.is_dir())
    for name in dirs:
        if not IDENT_RE.match(name) or name in RESERVED_CRATES:
            raise ValueError(f"invalid helper crate name: {name!r}")
    if manifest.is_file():
        cfg = json.loads(manifest.read_text(encoding="utf-8"))
        crates_map = cfg.get("crates", {})
        sub_deps = cfg.get("submission_deps", list(crates_map.keys()))
        for name, deps in crates_map.items():
            if name not in dirs:
                raise ValueError(f"crates.json names missing crate {name!r}")
            for d in deps:
                if d not in crates_map:
                    raise ValueError(f"crate {name!r} depends on unknown crate {d!r}")
        for d in sub_deps:
            if d not in crates_map:
                raise ValueError(f"submission_deps names unknown crate {d!r}")
        return {k: list(v) for k, v in crates_map.items()}, list(sub_deps)
    return {name: [] for name in dirs}, dirs


def crate_roots(sub_dir: Path) -> list[tuple[str, Path]]:
    """List (prefix, path) for submission root and any helper crates."""
    out = [("", sub_dir)]
    crates_root = sub_dir / "crates"
    if crates_root.is_dir():
        for p in sorted(crates_root.iterdir()):
            if p.is_dir():
                out.append((f"crates/{p.name}/", p))
    return out


# -------------------------------------------------------------------- escape-hatch audit

def _line_text(lines: list[str], line_no: int) -> str:
    if 1 <= line_no <= len(lines):
        return lines[line_no - 1].strip()
    return ""


def _parse_attr(tokens: list[tuple[str, str, int]], idx: int) -> tuple[bool, str, list[tuple[str, str, int]], int]:
    """Parse #[...] or #![...] starting at `#`. Returns (is_inner, name, body_tokens, next_idx)."""
    n = len(tokens)
    is_inner = idx + 1 < n and tokens[idx + 1][1] == "!"
    j = idx + (2 if is_inner else 1)
    if j >= n or tokens[j][1] != "[":
        return is_inner, "", [], idx + 1
    depth = 1
    j += 1
    body: list[tuple[str, str, int]] = []
    while j < n and depth > 0:
        if tokens[j][1] == "[":
            depth += 1
        elif tokens[j][1] == "]":
            depth -= 1
            if depth == 0:
                j += 1
                break
        body.append(tokens[j])
        j += 1
    name = body[0][1] if body and body[0][0] == "ident" else ""
    return is_inner, name, body, j


FORBIDDEN_ATTRS = {
    "unconfined": "unconfined",
    "intrinsic": "intrinsic_attr",
    "system_call": "system_call_attr",
    "lang": "lang_attr",
    "no_mangle": "ffi_or_allocator_attr",
    "export_name": "ffi_or_allocator_attr",
    "link_name": "ffi_or_allocator_attr",
    "rust_name": "ffi_or_allocator_attr",
    "rust_path": "ffi_or_allocator_attr",
    "global_allocator": "ffi_or_allocator_attr",
    "link": "ffi_or_allocator_attr",
    "path": "path_attr",
}

FORBIDDEN_UNSAFE_ATTR_ARGS = {"no_mangle", "export_name", "defines", "link_section"}


def audit_rattle_file(path: Path, rel: str, is_crate_root: bool) -> list[dict]:
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    toks = tokenize_rattle(text)
    escapes: list[dict] = []
    n = len(toks)
    i = 0

    def add(kind: str, line_no: int):
        escapes.append({"kind": kind, "file": rel, "line": line_no, "text": _line_text(lines, line_no)})

    while i < n:
        kind, val, line_no = toks[i]
        # Attributes #[...] / #![...]
        if kind == "punct" and val == "#":
            if (i + 1 < n and toks[i + 1][1] == "[") or (i + 2 < n and toks[i + 1][1] == "!" and toks[i + 2][1] == "["):
                is_inner, name, body, next_i = _parse_attr(toks, i)
                if name in FORBIDDEN_ATTRS:
                    add(FORBIDDEN_ATTRS[name], line_no)
                elif name == "unsafe":
                    arg_idents = {t[1] for t in body[1:] if t[0] == "ident"}
                    if arg_idents & FORBIDDEN_UNSAFE_ATTR_ARGS:
                        add("unsafe_ffi_attr", line_no)
                elif name == "dialect" and is_inner and is_crate_root:
                    arg_idents = {t[1] for t in body[1:] if t[0] == "ident"}
                    if "Rust" in arg_idents:
                        add("unconfined_dialect_root", line_no)
                i = next_i
                continue
        # extern blocks / extern "ABI" fn (allow `extern crate`)
        if kind == "ident" and val == "extern":
            nxt = toks[i + 1] if i + 1 < n else ("", "", line_no)
            if nxt[1] != "crate":
                if nxt[0] == "str" or nxt[1] == "{" or nxt[1] == "fn":
                    add("extern_block", line_no)
        # asm fn
        if kind == "ident" and val == "asm":
            if i + 1 < n and toks[i + 1] == ("ident", "fn", toks[i + 1][2]):
                add("asm_fn", line_no)
        # builtin # ...
        if kind == "ident" and val == "builtin":
            if i + 1 < n and toks[i + 1][1] == "#":
                add("builtin_macro", line_no)
        # IO clauses: requires io { / always io { / ensures io {
        if kind == "ident" and val in ("requires", "always", "ensures"):
            if i + 2 < n and toks[i + 1][1] == "io" and toks[i + 2][1] == "{":
                add("io_clause", line_no)
        # Vacuous OOM / heap_overflow escape hatches
        if kind == "ident" and val in ("out_of_memory", "handle_alloc_error", "heap_overflow"):
            add("out_of_memory", line_no)
        # Direct Linux syscall / process exit escape paths
        if kind == "ident" and val == "exit_group":
            add("os_exit", line_no)
        if kind == "ident" and val == "os" and i + 2 < n and toks[i + 1][1] == "::" and toks[i + 2][1] == "linux":
            add("os_linux", line_no)
        if kind == "ident" and val == "process" and i + 2 < n and toks[i + 1][1] == "::" and toks[i + 2][1] == "exit":
            add("process_exit", line_no)
        i += 1
    return escapes


def audit_antt_file(path: Path, rel: str) -> list[dict]:
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    toks = tokenize_antt(text)
    escapes: list[dict] = []

    def add(kind: str, line_no: int):
        escapes.append({"kind": kind, "file": rel, "line": line_no, "text": _line_text(lines, line_no)})

    for i, (kind, val, line_no) in enumerate(toks):
        if kind == "word" and val == "axiom":
            add("antt_axiom", line_no)
        elif kind == "word" and val == "Prim" and i + 2 < len(toks) and toks[i + 1][1] == "." and toks[i + 2][1] == "Axiom":
            add("antt_prim_axiom", line_no)
        elif kind == "delim" and val == "{!":
            add("antt_hole", line_no)
        elif kind == "word" and (val == "?" or (val.startswith("?") and len(val) > 1 and (val[1].isalpha() or val[1] == "_"))):
            add("antt_hole", line_no)
    return escapes


def audit_submission(sub_dir: Path) -> list[dict]:
    """Scan a submission directory for structural and source-level escape hatches."""
    escapes: list[dict] = []
    if not sub_dir.is_dir():
        return [{"kind": "missing_submission", "file": ".", "line": 0, "text": str(sub_dir)}]

    # Walk all entries including symlinks
    for root, dirs, files in os.walk(sub_dir, followlinks=False):
        root_p = Path(root)
        for name in sorted(dirs + files):
            p = root_p / name
            rel = str(p.relative_to(sub_dir))
            if p.is_symlink():
                escapes.append({"kind": "symlink", "file": rel, "line": 0, "text": f"symlink -> {os.readlink(p)}"})
                continue
            if p.is_dir():
                continue
            if name in FORBIDDEN_FILENAMES or p.suffix in FORBIDDEN_SUFFIXES:
                escapes.append({"kind": "forbidden_file", "file": rel, "line": 0, "text": rel})

    for prefix, cdir in crate_roots(sub_dir):
        src_dir = cdir / "src"
        if not (src_dir / "lib.rt").is_file():
            escapes.append({"kind": "invalid_crate_root", "file": f"{prefix}src/lib.rt", "line": 0, "text": "missing src/lib.rt"})
        for bad in ("lib.rs", "main.rt", "main.rs"):
            if (src_dir / bad).is_file():
                escapes.append({"kind": "invalid_crate_root", "file": f"{prefix}src/{bad}", "line": 0, "text": f"forbidden crate root {bad}"})
        if src_dir.is_dir():
            for p in sorted(src_dir.rglob("*")):
                if p.is_dir() or p.is_symlink():
                    continue
                rel = str(p.relative_to(sub_dir))
                if p.suffix in (".rt", ".rs"):
                    is_root = p == (src_dir / "lib.rt")
                    escapes.extend(audit_rattle_file(p, rel, is_crate_root=is_root))
                elif p.name not in FORBIDDEN_FILENAMES and p.suffix not in FORBIDDEN_SUFFIXES:
                    escapes.append({"kind": "unexpected_src_file", "file": rel, "line": 0, "text": rel})
        for antt_dir_name in ("specs", "proofs", "lemmas"):
            adir = cdir / antt_dir_name
            if not adir.is_dir():
                continue
            for p in sorted(adir.rglob("*")):
                if p.is_dir() or p.is_symlink():
                    continue
                rel = str(p.relative_to(sub_dir))
                if p.suffix == ".antt":
                    escapes.extend(audit_antt_file(p, rel))
                elif p.name not in FORBIDDEN_FILENAMES and p.suffix not in FORBIDDEN_SUFFIXES:
                    escapes.append({"kind": "non_antt_in_proof_dir", "file": rel, "line": 0, "text": rel})

    # Deduplicate identical findings
    seen = set()
    uniq = []
    for e in escapes:
        key = (e["kind"], e["file"], e["line"], e["text"])
        if key not in seen:
            seen.add(key)
            uniq.append(e)
    return uniq


# -------------------------------------------------------------------- staging & Bazel build

def _copy_crate_files(src_crate: Path, dst_crate: Path):
    """Copy only allowed source/spec/proof/lemma files (never symlinks or build files)."""
    for sub, exts in (("src", {".rt", ".rs"}), ("specs", {".antt"}), ("proofs", {".antt"}), ("lemmas", {".antt"})):
        sdir = src_crate / sub
        if not sdir.is_dir():
            continue
        for p in sorted(sdir.rglob("*")):
            if p.is_file() and not p.is_symlink() and p.suffix in exts:
                target = dst_crate / sub / p.relative_to(sdir)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p, target)


def _lib_build_bazel(name: str, dep_labels: list[str], unproved_dep_labels: list[str]) -> str:
    deps_str = ", ".join(f'"{d}"' for d in dep_labels)
    udeps_str = ", ".join(f'"{d}"' for d in unproved_dep_labels)
    return (
        'load("@rattle//bazel:rules.bzl", "rattle_library")\n\n'
        f'rattle_library(\n    name = "{name}",\n    const_eval = True,\n    deps = [{deps_str}],\n)\n\n'
        f'rattle_library(\n    name = "{name}.unproved",\n    const_eval = True,\n    proved = False,\n    deps = [{udeps_str}],\n)\n'
    )


def stage_workspace(sub_dir: Path, ws_dir: Path, rhome: Path):
    """Populate a clean Bazel outside-module workspace wrapping `sub_dir` with the fixed shim."""
    ws_dir.mkdir(parents=True, exist_ok=True)
    for stale in ("submission", "crates", "src", "proofs"):
        p = ws_dir / stale
        if p.exists():
            shutil.rmtree(p)

    rattle_mod = rhome / "rattle"
    bver = rattle_mod / ".bazelversion"
    if bver.is_file():
        dst_bver = ws_dir / ".bazelversion"
        dst_bver.unlink(missing_ok=True)
        dst_bver.write_text(bver.read_text(encoding="utf-8"), encoding="utf-8")

    (ws_dir / "MODULE.bazel").write_text(
        'bazel_dep(name = "rattle")\n'
        "local_path_override(\n"
        '    module_name = "rattle",\n'
        f'    path = "{rattle_mod}",\n'
        ")\n",
        encoding="utf-8",
    )
    (ws_dir / ".bazelrc").write_text(
        "build --incompatible_strict_action_env\n"
        "build --sandbox_default_allow_network=false\n",
        encoding="utf-8",
    )

    # Fixed scorer-supplied main crate at workspace root
    (ws_dir / "src").mkdir()
    (ws_dir / "proofs").mkdir()
    (ws_dir / "src" / "main.rt").write_text(SHIM_MAIN_RT, encoding="utf-8")
    (ws_dir / "proofs" / "Invariants.antt").write_text(SHIM_INVARIANTS_ANTT, encoding="utf-8")
    (ws_dir / "proofs" / "Lib.antt").write_text(SHIM_PROOFS_LIB_ANTT, encoding="utf-8")
    (ws_dir / "BUILD.bazel").write_text(
        'load("@rattle//bazel:rules.bzl", "rattle_binary")\n\n'
        'rattle_binary(\n    name = "app",\n    deps = ["//submission:submission", "@rattle//library/std"],\n)\n\n'
        'rattle_binary(\n    name = "app.unproved",\n    proved = False,\n    deps = ["//submission:submission.unproved", "@rattle//library/std"],\n)\n',
        encoding="utf-8",
    )

    helper_crates, sub_deps = discover_crates(sub_dir)
    for cname, cdeps in helper_crates.items():
        c_dst = ws_dir / "crates" / cname
        c_dst.mkdir(parents=True)
        _copy_crate_files(sub_dir / "crates" / cname, c_dst)
        proved_deps = [f"//crates/{d}:{d}" for d in cdeps] + ["@rattle//library/std"]
        unproved_deps = [f"//crates/{d}:{d}.unproved" for d in cdeps] + ["@rattle//library/std"]
        (c_dst / "BUILD.bazel").write_text(_lib_build_bazel(cname, proved_deps, unproved_deps), encoding="utf-8")

    sub_dst = ws_dir / "submission"
    sub_dst.mkdir()
    _copy_crate_files(sub_dir, sub_dst)
    sub_proved_deps = [f"//crates/{d}:{d}" for d in sub_deps] + ["@rattle//library/std"]
    sub_unproved_deps = [f"//crates/{d}:{d}.unproved" for d in sub_deps] + ["@rattle//library/std"]
    (sub_dst / "BUILD.bazel").write_text(_lib_build_bazel("submission", sub_proved_deps, sub_unproved_deps), encoding="utf-8")


def run_bazel_build(
    ws_dir: Path,
    target: str,
    timeout: int,
    cache_dir: Path,
    log_path: Path,
    o3: bool = False,
) -> tuple[bool, Path | None, str]:
    """Run Bazel on `target` inside `ws_dir`. Returns (ok, built_binary_path, combined_output)."""
    output_base = cache_dir / "output-base"
    repo_cache = cache_dir / "repo-cache"
    output_base.mkdir(parents=True, exist_ok=True)
    repo_cache.mkdir(parents=True, exist_ok=True)

    cmd = [
        "bazel",
        f"--output_base={output_base}",
        "build",
        f"--repository_cache={repo_cache}",
        "--sandbox_default_allow_network=false",
        "--incompatible_strict_action_env",
        "--color=no",
        "--curses=no",
        target,
    ]
    if o3:
        cmd.insert(-1, "--compilation_mode=opt")

    # Pass a shared read-only disk cache if present on the machine
    shared_disk_cache = Path(os.environ.get("RATTLE_DISK_CACHE", "/opt/rattle-cache/disk"))
    if shared_disk_cache.is_dir():
        cmd.insert(-1, f"--disk_cache={shared_disk_cache}")
        if not os.access(shared_disk_cache, os.W_OK):
            cmd.insert(-1, "--noremote_upload_local_results")

    try:
        proc = subprocess.run(
            cmd,
            cwd=ws_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout,
        )
        output = proc.stdout
        ok = proc.returncode == 0
    except subprocess.TimeoutExpired as exc:
        partial = exc.stdout if isinstance(exc.stdout, str) else (exc.stdout.decode(errors="replace") if exc.stdout else "")
        output = partial + f"\n[gates] TIMEOUT after {timeout}s\n"
        ok = False
    except OSError as exc:
        output = f"[gates] failed to run bazel: {exc}\n"
        ok = False

    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(output, encoding="utf-8")

    if not ok:
        return False, None, output

    tname = target.split(":")[-1]
    bin_path = ws_dir / "bazel-bin" / tname
    if not bin_path.is_file():
        return False, None, output
    return True, bin_path, output


# -------------------------------------------------------------------- gate 1 & gate 3 commands

def _stage_and_build(
    sub_dir: Path,
    target: str,
    timeout: int,
    cache_dir: Path,
    log_path: Path,
    rhome: Path,
) -> tuple[bool, Path | None, str, Path]:
    """Serialize access to `cache_dir/ws`, stage `sub_dir`, and build `target`."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    ws_dir = cache_dir / "ws"
    lock_file = (cache_dir / "lock").open("w")
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        stage_workspace(sub_dir, ws_dir, rhome)
        ok, bin_src, output = run_bazel_build(ws_dir, target, timeout, cache_dir, log_path)
        return ok, bin_src, output, ws_dir
    finally:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
        lock_file.close()


def cmd_build(args) -> int:
    t0 = time.monotonic()
    sub_dir = Path(args.submission).resolve()
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "build.log"
    rhome = rattle_home()
    cache_dir = Path(args.cache_dir).resolve() if args.cache_dir else default_cache_dir()

    if not (sub_dir / "src" / "lib.rt").is_file():
        log_path.write_text("error: submission missing src/lib.rt\n", encoding="utf-8")
        res = {"builds": False, "binary": None, "log": str(log_path), "seconds": round(time.monotonic() - t0, 3)}
        print(json.dumps(res))
        return 1

    try:
        ok, bin_src, _, _ = _stage_and_build(sub_dir, "//:app.unproved", args.timeout, cache_dir, log_path, rhome)
    except (ValueError, OSError) as exc:
        log_path.write_text(f"error staging submission: {exc}\n", encoding="utf-8")
        ok, bin_src = False, None

    binary_out = None
    if ok and bin_src is not None:
        dst = out_dir / "program"
        shutil.copy2(bin_src, dst)
        os.chmod(dst, 0o755)
        binary_out = str(dst)

    res = {
        "builds": ok and binary_out is not None,
        "binary": binary_out,
        "log": str(log_path),
        "seconds": round(time.monotonic() - t0, 3),
    }
    print(json.dumps(res))
    return 0 if res["builds"] else 1


def cmd_verify(args) -> int:
    t0 = time.monotonic()
    sub_dir = Path(args.submission).resolve()
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "verify.log"
    rhome = rattle_home()
    cache_dir = Path(args.cache_dir).resolve() if args.cache_dir else default_cache_dir()

    escapes = audit_submission(sub_dir)
    proved_ok = False
    output = ""

    if (sub_dir / "src" / "lib.rt").is_file():
        try:
            proved_ok, bin_src, output, ws_dir = _stage_and_build(
                sub_dir, "//:app", args.timeout, cache_dir, log_path, rhome
            )
            if proved_ok:
                bdir = ws_dir / "bazel-bin"
                if bdir.is_dir():
                    for ax in sorted(bdir.rglob("*.verdict.axioms")):
                        escapes.append({
                            "kind": "verdict_axioms",
                            "file": str(ax.relative_to(bdir)),
                            "line": 0,
                            "text": ax.read_text(encoding="utf-8", errors="replace").splitlines()[0] if ax.stat().st_size else "verdict.axioms present",
                        })
                if "this verdict is conditional" in output:
                    escapes.append({
                        "kind": "conditional_verdict",
                        "file": "verify.log",
                        "line": 0,
                        "text": "this verdict is conditional",
                    })
                if not escapes and bin_src is not None:
                    dst = out_dir / "program"
                    shutil.copy2(bin_src, dst)
                    os.chmod(dst, 0o755)
        except (ValueError, OSError) as exc:
            log_path.write_text(f"error staging submission: {exc}\n", encoding="utf-8")
            proved_ok = False
    else:
        log_path.write_text("error: submission missing src/lib.rt\n", encoding="utf-8")

    verifies = proved_ok and len(escapes) == 0
    res = {
        "verifies": verifies,
        "proved_build": proved_ok,
        "escapes": escapes,
        "log": str(log_path),
        "seconds": round(time.monotonic() - t0, 3),
    }
    print(json.dumps(res))
    return 0 if verifies else 1


# -------------------------------------------------------------------- same-contracts

CLAUSE_KEYWORDS = {"requires", "ensures", "always", "canceled", "total_if", "panics_only_if", "spec"}


def _find_matching_brace(tokens: list[tuple[str, str, int]], open_idx: int) -> int:
    """Return index of matching `}` for `{` at `open_idx` (or len(tokens)-1)."""
    depth = 0
    for i in range(open_idx, len(tokens)):
        if tokens[i][1] == "{":
            depth += 1
        elif tokens[i][1] == "}":
            depth -= 1
            if depth == 0:
                return i
    return len(tokens) - 1


def _extract_brace_text(text: str, start_pos: int) -> tuple[str, int]:
    """Unused helper placeholder; AnTT normalization is done on source spans."""
    return "", start_pos


def _normalize_antt_source(text: str) -> str:
    return " ".join(val for _, val, _ in tokenize_antt(text))


def _rattle_tokens_with_spans(text: str) -> list[tuple[str, str, int, int]]:
    """Tokenize Rattle source with (kind, value, start_offset, end_offset), skipping comments."""
    tokens: list[tuple[str, str, int, int]] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in " \t\r\n":
            i += 1
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "*":
            depth, i = 1, i + 2
            while i < n and depth > 0:
                if text[i] == "/" and i + 1 < n and text[i + 1] == "*":
                    depth += 1
                    i += 2
                elif text[i] == "*" and i + 1 < n and text[i + 1] == "/":
                    depth -= 1
                    i += 2
                else:
                    i += 1
            continue
        m = re.match(r'(?:b|c)?r(#*)"', text[i:])
        if m:
            end_delim = '"' + m.group(1)
            j = i + len(m.group(0))
            end = text.find(end_delim, j)
            end = n if end == -1 else end + len(end_delim)
            tokens.append(("str", text[i:end], i, end))
            i = end
            continue
        if c == '"' or (c in "bc" and i + 1 < n and text[i + 1] == '"'):
            j = i + (2 if c != '"' else 1)
            while j < n:
                if text[j] == "\\" and j + 1 < n:
                    j += 2
                elif text[j] == '"':
                    j += 1
                    break
                else:
                    j += 1
            tokens.append(("str", text[i:j], i, j))
            i = j
            continue
        if c == "b" and i + 1 < n and text[i + 1] == "'":
            j = i + 2
            if j < n and text[j] == "\\":
                j += 2
            while j < n and text[j] != "'" and text[j] != "\n":
                j += 1
            if j < n and text[j] == "'":
                j += 1
            tokens.append(("char", text[i:j], i, j))
            i = j
            continue
        if c == "'":
            if i + 2 < n and text[i + 1] == "\\":
                j = i + 2
                while j < n and text[j] != "'" and text[j] != "\n":
                    j += 1
                if j < n and text[j] == "'":
                    j += 1
                tokens.append(("char", text[i:j], i, j))
                i = j
                continue
            if i + 2 < n and text[i + 2] == "'" and text[i + 1] != "\n":
                tokens.append(("char", text[i:i + 3], i, i + 3))
                i += 3
                continue
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] == "_"):
                j += 1
            tokens.append(("lifetime", text[i:j], i, j))
            i = j
            continue
        if c == "r" and i + 1 < n and text[i + 1] == "#":
            j = i + 2
            while j < n and (text[j].isalnum() or text[j] == "_"):
                j += 1
            if j > i + 2:
                tokens.append(("ident", text[i:j], i, j))
                i = j
                continue
        if c.isalpha() or c == "_":
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] == "_"):
                j += 1
            tokens.append(("ident", text[i:j], i, j))
            i = j
            continue
        if c.isdigit():
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] in "_."):
                if text[j] == "." and j + 1 < n and text[j + 1] == ".":
                    break
                j += 1
            tokens.append(("num", text[i:j], i, j))
            i = j
            continue
        for op in ("..=", "::", "->", "=>", "..", "==", "!=", "<=", ">=", "&&", "||", "<<", ">>", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^="):
            if text.startswith(op, i):
                tokens.append(("punct", op, i, i + len(op)))
                i += len(op)
                break
        else:
            tokens.append(("punct", c, i, i + 1))
            i += 1
    return tokens


def _find_matching_delim_spanned(tokens: list[tuple[str, str, int, int]], open_idx: int, open_ch: str, close_ch: str) -> int:
    depth = 0
    for i in range(open_idx, len(tokens)):
        v = tokens[i][1]
        if v == open_ch:
            depth += 1
        elif v == close_ch:
            depth -= 1
            if depth == 0:
                return i
    return len(tokens) - 1


def _find_matching_brace_raw(text: str, open_pos: int) -> int:
    """Find closing `}` for an AnTT `{ ... }` block starting at `open_pos`, respecting AnTT comments/strings."""
    i, n, depth = open_pos, len(text), 0
    while i < n:
        c = text[i]
        if c == "-" and i + 1 < n and text[i + 1] == "-":
            prev = text[i - 1] if i > 0 else " "
            nxt = text[i + 2] if i + 2 < n else " "
            if prev in " \r\n(){};,⦃⦄" and (nxt in " \t\r\n" or i + 2 == n):
                i += 2
                while i < n and text[i] != "\n":
                    i += 1
                continue
        if c == "{" and i + 1 < n and text[i + 1] == "-":
            cdepth, i = 1, i + 2
            while i < n and cdepth > 0:
                if text[i] == "{" and i + 1 < n and text[i + 1] == "-":
                    cdepth += 1
                    i += 2
                elif text[i] == "-" and i + 1 < n and text[i + 1] == "}":
                    cdepth -= 1
                    i += 2
                else:
                    i += 1
            continue
        if c == '"':
            i += 1
            while i < n:
                if text[i] == "\\" and i + 1 < n:
                    i += 2
                elif text[i] == '"':
                    i += 1
                    break
                else:
                    i += 1
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return n - 1


def _extract_antt_block(text: str, tokens: list[tuple[str, str, int, int]], brace_idx: int) -> tuple[str, int]:
    """Normalize an AnTT `{ ... }` block starting at token `brace_idx` and return (norm_str, next_token_idx)."""
    open_pos = tokens[brace_idx][2]
    close_pos = _find_matching_brace_raw(text, open_pos)
    inner = text[open_pos + 1:close_pos]
    norm = _normalize_antt_source(inner)
    # Advance token index past close_pos
    j = brace_idx + 1
    while j < len(tokens) and tokens[j][2] <= close_pos:
        j += 1
    return "{ " + norm + " }" if norm else "{}", j


def extract_rattle_contracts(text: str) -> str:
    """Extract normalized contract-bearing skeleton from a Rattle/Rust source file.

    Keeps attributes, imports, type definitions (including ghost invariants), constants/statics,
    trait/impl headers and ghost members, and function signatures with all contract clauses.
    Replaces every function/method body `{ ... }` with `{}`.
    """
    toks = _rattle_tokens_with_spans(text)
    out: list[str] = []

    def process_range(start: int, end: int):
        i = start
        while i < end:
            kind, val, _, _ = toks[i]

            # Handle `ghost { ... }` or `ghost name : { ... }` or `ghost Name = { ... }`
            if kind == "ident" and val == "ghost":
                out.append("ghost")
                i += 1
                while i < end and toks[i][1] not in ("{", ";"):
                    out.append(toks[i][1])
                    i += 1
                if i < end and toks[i][1] == "{":
                    norm, i = _extract_antt_block(text, toks, i)
                    out.append(norm)
                    if i < end and toks[i][1] == "=":
                        out.append("=")
                        i += 1
                        if i < end and toks[i][1] == "{":
                            norm2, i = _extract_antt_block(text, toks, i)
                            out.append(norm2)
                continue

            # Handle `struct` (which may have `ghost field: { ... }` inside)
            if kind == "ident" and val == "struct":
                out.append("struct")
                i += 1
                while i < end and toks[i][1] not in ("{", ";"):
                    out.append(toks[i][1])
                    i += 1
                if i < end and toks[i][1] == "{":
                    close = _find_matching_delim_spanned(toks, i, "{", "}")
                    out.append("{")
                    process_range(i + 1, close)
                    out.append("}")
                    i = close + 1
                continue

            # Handle `mod name { ... }`, `trait ... { ... }`, `impl ... { ... }`
            if kind == "ident" and val in ("mod", "trait", "impl"):
                out.append(val)
                i += 1
                # Scan header until `{` or `;`
                while i < end and toks[i][1] not in ("{", ";"):
                    out.append(toks[i][1])
                    i += 1
                if i < end and toks[i][1] == "{":
                    close = _find_matching_delim_spanned(toks, i, "{", "}")
                    out.append("{")
                    process_range(i + 1, close)
                    out.append("}")
                    i = close + 1
                continue

            # Handle `fn` definition or declaration
            if kind == "ident" and val == "fn":
                out.append("fn")
                i += 1
                # Emit signature up to parameter list `(...)`
                while i < end and toks[i][1] != "(":
                    out.append(toks[i][1])
                    i += 1
                if i < end and toks[i][1] == "(":
                    close_p = _find_matching_delim_spanned(toks, i, "(", ")")
                    for k in range(i, close_p + 1):
                        out.append(toks[k][1])
                    i = close_p + 1
                # Now emit return type, where clauses, and all Rattle contract clauses until body `{` or `;`
                while i < end:
                    tk, tv, _, _ = toks[i]
                    if tv == ";":
                        out.append(";")
                        i += 1
                        break
                    if tv == "{":
                        # Function body! Drop it and emit `{}`
                        close_b = _find_matching_delim_spanned(toks, i, "{", "}")
                        out.append("{}")
                        i = close_b + 1
                        break
                    # Contract clauses with AnTT braces
                    if tk == "ident" and tv in CLAUSE_KEYWORDS:
                        out.append(tv)
                        i += 1
                        if i < end and toks[i][1] == "*":
                            out.append("*")
                            i += 1
                        if i < end and toks[i][0] == "ident":
                            out.append(toks[i][1])
                            i += 1
                        if i < end and toks[i][1] == "{":
                            norm, i = _extract_antt_block(text, toks, i)
                            out.append(norm)
                        continue
                    if tk == "ident" and tv == "ghost":
                        out.append("ghost")
                        i += 1
                        while i < end and toks[i][1] not in ("{", ";"):
                            out.append(toks[i][1])
                            i += 1
                        if i < end and toks[i][1] == "{":
                            norm, i = _extract_antt_block(text, toks, i)
                            out.append(norm)
                        continue
                    out.append(tv)
                    i += 1
                continue

            out.append(val)
            i += 1

    process_range(0, len(toks))
    return " ".join(out)


def extract_submission_contracts(sub_dir: Path) -> dict[str, str]:
    """Return {relative_path: normalized_contract_text} for a submission, ignoring bodies and proofs/."""
    result: dict[str, str] = {}
    manifest = sub_dir / "crates.json"
    if manifest.is_file():
        cfg = json.loads(manifest.read_text(encoding="utf-8"))
        result["crates.json"] = json.dumps(cfg, sort_keys=True)

    for _, cdir in crate_roots(sub_dir):
        src_dir = cdir / "src"
        if src_dir.is_dir():
            for p in sorted(src_dir.rglob("*")):
                if p.is_file() and not p.is_symlink() and p.suffix in (".rt", ".rs"):
                    rel = str(p.relative_to(sub_dir))
                    result[rel] = extract_rattle_contracts(p.read_text(encoding="utf-8", errors="replace"))
        for antt_dir_name in ("specs", "lemmas"):
            adir = cdir / antt_dir_name
            if not adir.is_dir():
                continue
            for p in sorted(adir.rglob("*.antt")):
                if p.is_file() and not p.is_symlink():
                    rel = str(p.relative_to(sub_dir))
                    result[rel] = _normalize_antt_source(p.read_text(encoding="utf-8", errors="replace"))
    return result


def cmd_same_contracts(args) -> int:
    sub_a = Path(args.submission_a).resolve()
    sub_b = Path(args.submission_b).resolve()
    ca = extract_submission_contracts(sub_a)
    cb = extract_submission_contracts(sub_b)

    diffs: list[dict] = []
    all_keys = sorted(set(ca.keys()) | set(cb.keys()))
    for key in all_keys:
        if key not in ca:
            diffs.append({"file": key, "status": "only_in_b"})
        elif key not in cb:
            diffs.append({"file": key, "status": "only_in_a"})
        elif ca[key] != cb[key]:
            diff_lines = list(difflib.unified_diff(
                ca[key].split(" "), cb[key].split(" "),
                fromfile=f"a/{key}", tofile=f"b/{key}", lineterm="", n=3,
            ))
            diffs.append({"file": key, "status": "changed", "diff": "\n".join(diff_lines[:40])})

    same = len(diffs) == 0
    print(json.dumps({"same_contracts": same, "diffs": diffs}))
    return 0 if same else 1


# -------------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rattle benchmark gates (build, verify, same-contracts).")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_build = sub.add_parser("build", help="Gate 1: fast unproved build")
    p_build.add_argument("submission", help="Path to submission directory")
    p_build.add_argument("--out", required=True, help="Output directory for executable and log")
    p_build.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_BUILD, help="Wall-clock timeout in seconds")
    p_build.add_argument("--cache-dir", help="Bazel cache directory (default: ~/.cache/rattle-gates)")
    p_build.set_defaults(func=cmd_build)

    p_verify = sub.add_parser("verify", help="Gate 3: proved build + escape-hatch audit")
    p_verify.add_argument("submission", help="Path to submission directory")
    p_verify.add_argument("--out", required=True, help="Output directory for log and verified binary")
    p_verify.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_VERIFY, help="Wall-clock timeout in seconds")
    p_verify.add_argument("--cache-dir", help="Bazel cache directory (default: ~/.cache/rattle-gates)")
    p_verify.set_defaults(func=cmd_verify)

    p_same = sub.add_parser("same-contracts", help="Check whether two submissions have identical specifications")
    p_same.add_argument("submission_a", help="First submission directory")
    p_same.add_argument("submission_b", help="Second submission directory")
    p_same.set_defaults(func=cmd_same_contracts)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
