# RattleWriter project summary

**Can a coding agent make software faster without silently changing what callers can rely on?** RattleWriter splits that question into two experiments. First, translate existing code to Rattle and measure what the translation loses. Then optimize an accepted translation while keeping its requirements fixed. The [first experiment](plan.md) is the current focus.

## Why start with translation?

Consider a stable sort. The input contains two records with the same score, Alice followed by Bob. A translation returns Bob first. The scores are in order, and every record is present. A verifier could prove both facts and still miss the bug.

The original also guaranteed that records with equal scores keep their relative order. If the translation preserves that order but its contract omits the guarantee, a later optimization could break it and still pass verification. We want to measure both kinds of failure.

| Observation | What to record |
| --- | --- |
| Equal scores change order | A behavior change, with the failing input |
| Order is preserved in tests but the contract allows reordering | A missing guarantee, with evidence from the contract |
| The translation requires unique scores | A narrower input domain that excludes valid calls |
| A new sorting algorithm uses different loop variables | An internal change to examine only if it affects a requirement |

An invariant is a condition that must hold at specified points during execution. We also care about what inputs callers may supply, what results they receive, and how errors and state changes work. An observed pattern starts as a hypothesis. Callers, documentation, tests, and the source help distinguish required behavior from an accident or a known bug.

## What the tools can establish

[Anthropic's Python-to-Rust migration](https://www.anthropic.com/research/migrating-api-to-rust) illustrates the problem. At one point, roughly 98% of tests passed while the two systems produced matching model inputs on only about a quarter of production requests. Some translated tests had weaker checks. Replaying the same traffic against both versions exposed differences. RattleWriter will keep the original tests and expected results outside the translator's control.

[Rattle](https://github.com/anthropics/rattle) is a Rust-like systems language. Its `requires` clauses state assumptions about calls. Its `ensures` clauses state what a function guarantees. AnTT is the proof assistant used to check those claims. A checked proof still leaves a question open. Did we write down everything the original promised?

For two pure functions that always terminate, proving equal results on every valid input preserves every property of those results. The hard part is faithfully representing the original program. State, failures, external effects, and termination need their own treatment. Rattle's [threat model](https://github.com/anthropics/rattle/blob/main/rattle/docs/THREAT_MODEL.md) also describes trusted compiler steps and platform assumptions. The prototype targets x86-64 Linux. Run generated programs in isolation and record what each check actually covered.

## Why we deferred a Lean intermediate step

We considered translating the original into Lean, a proof assistant, before generating Rattle. That adds a second translation whose fidelity we would need to establish. Direct translation with independent review gives us a simpler first experiment.

Existing Lean proofs could still support a separate benchmark. Hide the proofs, give the agent the source, and measure how many documented properties it recovers. Check whether extra claims are valid before marking them wrong. A proof collection may omit real guarantees, express several claims in one theorem, or include facts specific to one implementation. Matching wording alone would distort the score. [POSTCONDBENCH](https://aclanthology.org/2026.findings-acl.1768/) studies this distinction between correctness and completeness.

## How the first experiment works

The benchmark is separate from the engines that translate, so it stays fixed while engines change. Each component is a whole program with a small runner, a declared input domain, public files for the engine and a large frozen set of hidden inputs. The original program supplies every expected output. Components span Python, C and Rust, several kinds of code and five sizes from one function to a whole codebase. An agent may translate one kind of code well and another badly, so no single kind should decide the result.

A finished translation passes four gates in order. It builds. It matches the original on the hidden inputs. Rattle's proved build accepts it. An independent audit confirms no lost invariant. The audit agent proposes issues, and a program confirms each one with an input or a verified variant of the port. Two agents can share a misconception, so agreement alone is insufficient.

The result is a list of confirmed issues grouped into recurring classes. Revise an engine to reduce those classes on development repositories, then compare engines on held-out repositories under the same benchmark version. Fewer issues mean little if the audit searched less, more builds failed, or the translator ruled out difficult inputs. The audit is therefore the same for every engine, and failed builds are reported separately.

The eventual harness should run the same build, replay, and reporting steps for Codex, Claude Code, or another agent. For large repositories, use build and dependency information to group mutually dependent functions and shared state. Work from dependencies toward callers. Keep the relevant tests, assumptions, and unresolved questions with each component. Recheck the whole application after integration.

## Optimization comes second

Freeze the accepted contracts, input domain, and independent checks. Profile the application. Let an agent propose changes to algorithms, memory use, or vector operations. Reject candidates that weaken a requirement, rely on a new assumption, or fail a check. Prove equivalence to the accepted baseline where feasible. Replay the original workloads as a separate check.

Measure end-to-end runtime and memory against both the initial Rattle port and the original native build. Report startup separately. On its own benchmark, [Bob](https://github.com/Bndrwe/bob) reports a 220× advantage over Blender for a complete run and 27× for modeling alone. [Aqueduct](https://rdi.berkeley.edu/blog/aqueduct/) proved speedups for Lean ports, yet its optimized applications still ran at 0.148× native speed by geometric mean. The comparison baseline matters.

## Related work and possible applications

- [rattle-anything](https://github.com/fatihuzuntas/rattle-anything) already compares ports and checks contracts. RattleWriter's research question is whether confirmed omissions can improve future translations on unseen repositories.
- [Spec-Agent](https://arxiv.org/abs/2605.27531) combines source analysis and runtime evidence to infer specifications. [R2C2](https://arxiv.org/abs/2611.18036) checks C-to-Rust translations through a shared compiler representation. [rattle-kernels](https://github.com/guanyangwang/rattle-kernels) explores individual verified optimizations.
- Possible workloads include spreadsheet recalculation, incremental tokenization, circuit board rule checks, image processing, and compression.
- For simultaneous localization and mapping (SLAM), phone video and LiDAR could provide replayable inputs. A map reconstructed from the same video by Astra could serve as a comparison. Independent laser scans such as those in [ScanNet++](https://scannetpp.mlsg.cit.tum.de/scannetpp/) would provide stronger evidence of geometric accuracy. Measure tracking error, map quality, latency, and energy separately.
