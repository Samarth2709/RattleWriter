# Engine 001 · One-shot translation

One public C or Rust pilot component goes into one fresh Codex CLI session.
The first answer is final, including malformed answers and failed submissions.
There is no build feedback, reviewer access, repair pass or automatic resubmission.

## Run from the project root

Requires Python 3.9+, curl, internet access and a signed-in Codex CLI
(tested with 0.179.0). The live command sends the exported public case and
two pinned upstream guides to the selected model. It consumes model usage.

```sh
python3 harness/run.py --engine 001 --case 001 --dry-run
/Users/samarthkumbla/.local/bin/with-sandisk python3 harness/run.py --engine 001 --case 001
```

The first command prepares inputs without calling the model. The second is
the guarded command for this Mac. Elsewhere use the Python command directly.
Use a unique ID or prefix from the [pilot manifest](../../dataset/manifest.jsonl).
The two 001s select the engine and stable sort case independently.
The default is gpt-6.3-astra at medium effort. An explicit `--model` selects
a different model before a case's first attempt. The run slot is per engine
and case, even across models.

## Handoff

The harness calls `pilot.py --export`, verifies the source and documentation
digests, then passes the [prompt](prompt.md), [Rattle guide](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/GUIDE.md),
[AnTT primer](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/antt/docs/primer.md)
and public files on stdin. It uses a temporary working directory, disables
shell, apps, web search, memory and subagents, and rejects unexpected agent
actions. A read-only CLI sandbox alone does not isolate filesystem reads.

Keep the entire ignored `runs/001/<case_id>/` folder. The harness reserves
the directory before invoking Codex and refuses to overwrite it. An interrupted
run without a final manifest is incomplete. Preserve it for accounting.

- `translation/` holds the candidate Bazel package for a Rattle workspace.
  The harness supplies only the build rule. Treat all generated code as untrusted.
- `assumptions.md` records the translator's claims and open questions.
- `metadata.json` records status, source revision, requested model and effort,
  CLI version, elapsed time and reported usage. Submitted means the answer
  unpacked successfully. Build and proof status stay at `not_run`.
- `request.txt`, the engine files, CLI events, stderr and response preserve
  the attempt. Verify file integrity from the run directory with
  `shasum -a 256 -c SHA256SUMS`. The manifest detects edits, without
  providing immutable storage.

Sayem can build and review a copy in an isolated x86-64 Linux environment,
using the same argument vectors and output conventions as the public runner.
Record findings outside the frozen directory. No generated program is run here.

Run offline harness tests with `python3 -m unittest harness.test_run`.
