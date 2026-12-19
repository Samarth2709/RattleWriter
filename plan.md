# RattleWriter experiment plan

**Research question** — Can an agent translate C and Rust components into Rattle more faithfully after learning from independently confirmed mistakes in its first attempts?

## 1. Build the dataset

Select about 100 independently runnable functions or small modules from existing C and Rust repositories. Cover numerical routines, data structures and sorting, string handling, image processing, encoding and compression, and stateful operations.

Record each source revision, relevant dependencies, build instructions, existing tests, representative inputs, and expected results, errors, or state changes. Keep any independent reference specifications available for evaluation. Confirm the original runs before judging a translation.

Reserve 20% of repositories for final evaluation. Keep all components from the same repository together.

## 2. Capture the one-shot baseline

Give the translator one attempt per component. Request Rattle source, preconditions, postconditions, identified invariants, and AnTT proofs where possible. Freeze the first submission before review, including failures. Record the agent, model, instructions, build and proof results, elapsed time, and token use. Do not optimize yet.

## 3. Conduct independent differential review

Give a separate reviewer the original source, frozen translation, and original behavioral inputs.

- Inspect both implementations for differences in logic, assumptions, state transitions, and error handling.
- Run the same original and newly generated inputs against both. Compare results, errors, side effects, and sequences of operations.
- Identify requirements the Rattle contracts omit or weaken, even when all sampled outputs agree.

Continue review passes until the development set yields at least **10 distinct, confirmed missed invariants** or the fixed review budget runs out. Record the budget before starting. Report a shortfall honestly.

## 4. Validate each finding

Record the original requirement, source locations in both implementations, explanation, and a reproducible counterexample or formal justification. Separate missing contracts from demonstrated behavior changes. A difference can support both findings. Deduplicate repeated evidence and exclude unsupported claims from confirmed counts.

## 5. Improve and evaluate

Group recurring mistakes and revise the translation instructions or harness. Keep evaluation rules and review budgets fixed. Repeat on development cases. Once the revision is frozen, compare the original and revised approaches on the same untouched repositories.

Track confirmed missed invariants and behavioral differences per component, unsupported reviewer findings, build and proof success rates, time, and tokens. Report failed translations separately so they cannot improve the apparent score by escaping review.

## Later work

Freeze accepted Rattle baselines and requirements before optimizing. Recheck each candidate against its baseline and the original. Benchmark the complete workload against the original native build.

See [the project summary](summary.md) for what the evidence establishes and what remains uncertain.
