"""Run a single frozen translation against a public pilot export."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "engines" / "001"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def references(config):
    docs = {}
    for name, expected in config["references"].items():
        url = f"https://raw.githubusercontent.com/anthropics/rattle/{config['revision']}/{name}"
        data = subprocess.check_output(["curl", "-fsSL", "--max-time", "45", url])
        if digest(data) != expected:
            raise ValueError(f"reference checksum mismatch for {name}")
        docs[name] = data.decode()
    return docs


def public_case(case):
    meta = json.loads((case / "metadata.json").read_text())
    if not re.fullmatch(r"[a-zA-Z0-9_]+", meta["id"]):
        raise ValueError("invalid case ID")
    runner = "runner.c" if meta["language"] == "C" else "runner.rs"
    files = {name: (case / name).read_text() for name in
             ["metadata.json", "public.json", runner, "build_original.py"]}
    for name, expected in sorted(meta["sha256"].items()):
        path = (case / "source" / name).resolve()
        if not path.is_relative_to((case / "source").resolve()):
            raise ValueError("invalid source path")
        data = path.read_bytes()
        if digest(data) != expected:
            raise ValueError(f"source checksum mismatch for {name}")
        files["source/" + name] = data.decode()
    return meta, files


def unpack(response, run):
    answer = json.loads(response)
    files = {}
    for item in answer["files"]:
        name, content = item["path"], item["content"]
        if not re.fullmatch(r"(src/(?:\w+/)*\w+\.rt|(?:specs|proofs|lemmas)/(?:\w+/)*\w+\.antt)", name, re.ASCII):
            raise ValueError(f"invalid submission path {name!r}")
        if name.lower() in files or not content.strip():
            raise ValueError("duplicate or empty file")
        files[name.lower()] = (name, content)
    if not any(name == "src/main.rt" for name, _ in files.values()) or not answer["assumptions"].strip():
        raise ValueError("missing main or assumptions")
    (run / "assumptions.md").write_text(answer["assumptions"])
    for name, content in files.values():
        path = run / "translation" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    shutil.copyfile(run / "BUILD.bazel.template", run / "translation/BUILD.bazel")


def translate(run, work, info):
    cmd = ["codex", "exec", "--ephemeral", "--ignore-user-config", "--no-subagents",
           "--skip-git-repo-check", "--sandbox", "read-only", "--json",
           "--disable", "shell_tool", "--disable", "apps", "--disable", "memories",
           "-c", 'web_search="disabled"', "-m", info["model"],
           "-c", f'model_reasoning_effort="{info["effort"]}"',
           "--output-schema", str(run / "schema.json"), "-"]
    info["command"] = cmd
    with (run / "request.txt").open() as prompt, (run / "events.jsonl").open("w") as events, \
            (run / "stderr.txt").open("w") as errors:
        result = subprocess.run(cmd, cwd=work, stdin=prompt, stdout=events, stderr=errors, timeout=1200)
    info["exit_code"] = result.returncode
    messages = []
    for line in (run / "events.jsonl").read_text().splitlines():
        event = json.loads(line)
        if event["type"] == "turn.completed":
            info["usage"] = event.get("usage")
        if event["type"] == "item.completed":
            item = event["item"]
            if item["type"] == "agent_message":
                messages.append(item["text"])
            elif item["type"] != "reasoning":
                raise ValueError(f'unexpected agent action: {item["type"]}')
    (run / "response.txt").write_text("\n".join(messages))
    if result.returncode or len(messages) != 1:
        raise ValueError("expected one successful submission, see events.jsonl and stderr.txt")
    unpack(messages[0], run)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=["001"], required=True)
    parser.add_argument("--case", required=True, help="unique pilot ID or prefix")
    parser.add_argument("--model")
    parser.add_argument("--dry-run", action="store_true", help="prepare inputs only")
    args = parser.parse_args()
    config = json.loads((ENGINE / "config.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        case = work / "public"
        subprocess.run([sys.executable, ROOT / "pilot.py", args.case, "--export", case], check=True)
        meta, files = public_case(case)
        docs = references(config)
        request = (ENGINE / "prompt.md").read_text() + "\n" + json.dumps(
            {"references": docs, "public_case": files}, ensure_ascii=False)
        if args.dry_run:
            print(meta["id"], len(files), "public files,", len(request.encode()), "request bytes")
            return
        run = ROOT / "runs" / args.engine / meta["id"]
        run.parent.mkdir(parents=True, exist_ok=True)
        try:
            run.mkdir()
        except FileExistsError:
            parser.error(f"already recorded, refusing to overwrite {run}")
        print(run, flush=True)
        start = time.monotonic()
        info = dict(engine=args.engine, case=meta["id"], source_revision=meta["revision"],
                    model=args.model or config["model"], effort=config["effort"],
                    started=datetime.now(timezone.utc).isoformat(), status="failed",
                    usage=None, build="not_run", proofs="not_run")
        try:
            for name in ["prompt.md", "schema.json", "config.json", "BUILD.bazel.template"]:
                shutil.copyfile(ENGINE / name, run / name)
            shutil.copyfile(__file__, run / "run.py")
            (run / "request.txt").write_text(request)
            info["cli"] = subprocess.check_output(["codex", "--version"], text=True).strip()
            translate(run, work, info)
            info["status"] = "submitted"
        except Exception as error:
            info["error"] = str(error)
            print(error, file=sys.stderr)
        finally:
            info["elapsed_seconds"] = round(time.monotonic() - start, 3)
            (run / "metadata.json").write_text(json.dumps(info, indent=2) + "\n")
            with (run / "SHA256SUMS").open("x") as sums:
                for path in sorted(run.rglob("*")):
                    if path.is_file() and path.name != "SHA256SUMS":
                        print(digest(path.read_bytes()), "  ", path.relative_to(run), sep="", file=sums)
        print(info["status"])
        return int(info["status"] != "submitted")


if __name__ == "__main__":
    sys.exit(main())
