# RattleWriter

RattleWriter studies how reliably AI agents can translate existing software into [Rattle](https://github.com/anthropics/rattle) while preserving the behavior and guarantees of the original.

- [Experiment plan](plan.md) defines the dataset, baseline, review process, and success criteria.
- [Project summary](summary.md) explains the design decisions, prior work, limitations, and later optimization phase.

**Status** — Engine 001 produced a first stable sort candidate. Compilation, proof checking and independent review are pending.

Run `python3 pilot.py 001 --public-only` to replay the three public cases against the original C implementation.

## Translation engine

[Engine 001](engines/001/README.md) makes one submission per public pilot component.
Preview the inputs with `python3 harness/run.py --engine 001 --case 001 --dry-run`.
The live command records the first attempt, including failures, under `runs/001/<case_id>/`.

## First trial

Start with one independently runnable component from the development set. Confirm the original builds and save its outputs. Use separate agent sessions for translation and review. The prompts below work as starting instructions for Codex or Claude Code.

### Translator

> Read the supplied source, build instructions, dependencies, and public tests. Make one faithful translation to Rattle. Include the contracts, proofs, and assumptions you used. Preserve inputs, outputs, errors, and state changes. Leave performance optimization for later. State which proof obligations remain open. Submit the first candidate without reviewer feedback.

### Independent reviewer

> Compare the frozen candidate with the original implementation. Inspect both statically, then replay the same inputs against both in an isolated test environment. Look for changes in accepted inputs, results, errors, and state. Identify missing or weakened guarantees separately from observed behavioral differences. Give source locations and a reproducer or formal justification for each finding. Report failed builds and untested cases explicitly. Leave both implementations unchanged.
