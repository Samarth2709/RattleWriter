# RattleWriter experiment plan

**Research question** — How faithfully can an agent translate an existing codebase into Rattle, and which translation methods reduce the confirmed failures?

The benchmark and the translation engines are separate. The benchmark defines components and scores finished translations. An engine is any method that produces a translation. Every engine is scored the same way, so their results can be compared.

## 1. Build the components

Each component is a complete program at a pinned revision: the code under test plus a small runner that takes one input and prints the result or the error type. A translation ports the whole program. Scoring compares what the two programs print.

- **Declared domain** — Each component states its valid inputs, as `domain` in its metadata does today. Hidden inputs stay inside it, so a port is never failed for limits the component did not ask it to handle.
- **Public files** — Source, build instructions, the repository's own tests, the domain and a few example inputs. An engine sees only these.
- **Hidden inputs** — Thousands of inputs with the original's recorded output. Generate them once per component, then freeze them with a hash.

The original program is the ground truth. Compare outputs exactly by default. Where the original's documentation leaves the result open, a component may declare a checker instead. Decide that when the component is built and freeze it with the inputs.

**Source languages** — Python first. People who translate for speed come from slow languages, and Python has no undefined behavior, so the original always gives a definite answer or a definite error. Its unbounded integers, Unicode strings and exceptions are also the guarantees a port can silently drop. Keep one C codebase for the audience that wants verification. Report Rust components in their own column, since Rattle accepts Rust nearly as written. The pilot components already in `dataset/` stay as the small C and Rust set.

**Sizes** — Cut the small components out of the same codebases as the large ones. When a whole codebase fails, its parts show whether the cause is a component or the scale.

| Size | What it is | Lines |
| --- | --- | --- |
| S1 | One pure function | 20–50 |
| S2 | A function with helpers and shared types | 100–300 |
| S3 | A stateful module with an API | 300–1,000 |
| S4 | A multi-module subsystem | 1,000–3,000 |
| S5 | A whole codebase | 10,000–20,000 |

Aim for about 20 components across three codebases: one Python and one C for development, and one Python held out for the final result. Keep all components from the same codebase on the same side.

**Screening** — A codebase qualifies when it is deterministic, takes text in and gives text out, has a strong test suite and carries a permissive license. For Python, require pure Python with no C extensions. Rattle's library has hash maps, ordered maps, strings and queues. It has no big integers and no regular expressions, so exclude code that depends on either. Exclude floating-point output and anything Rattle's own repository already contains.

## 2. Generate the hidden inputs

Agents write the runner, a seeded input generator and a fuzzing setup. Expected outputs always come from running the original. Programs decide whether the result is good enough:

- The original gives the same output on repeated runs.
- For C, no sanitizer reports an error. Drop inputs that reach undefined behavior.
- Branch coverage of the original clears a threshold set before generation.
- The inputs catch a set share of small bugs planted in the original.

If a check fails, the agent continues. A person reviews a one-page summary per component.

## 3. Score each translation

| Gate | Passes when | Decided by |
| --- | --- | --- |
| 1. Builds | The port compiles with build files the scorer supplies | Compiler |
| 2. Behaves | Its output matches the original on every hidden input | Output comparison |
| 3. Verifies | Rattle's proved build passes with no axioms, foreign code or unproved modules | Proof checker |
| 4. Holds the invariants | The audit confirms no issue | An agent proposes, programs confirm |

The headline is the share of runs that fail any gate, split by gate and size. Keep the share of hidden inputs passed as partial credit. Record model, prompt, cost, elapsed time and the port's speed against the original for every run. None of these is limited or scored. Report failed builds separately so they cannot improve the apparent score by escaping later gates.

## 4. Audit the invariants

Give a dedicated agent a long run per translation. It lists the invariants the original relies on, lists what the port states and does, and reports each difference as an issue with source locations in both.

| Kind of issue | Evidence that confirms it |
| --- | --- |
| Behavior differs | An input where the two programs print different output |
| Contract is missing or weaker | A modified port with the same contracts that still passes the proved build and behaves differently |
| Accepted inputs are narrower | An input in the declared domain that the port refuses |

Only confirmed issues count toward gate 4. Keep suspected issues on the list, give the agent a second pass to confirm them, and report the remainder separately. Group issues across components into recurring classes. Those classes are what the engines work to reduce.

Use the same audit model, prompt and run length for every engine. A contract issue can be confirmed only on a port that passes gate 3.

## 5. Keep comparisons fair

1. A run ends in one frozen submission. The scorer and the audit never run during it. An engine may build and run the original and write its own tests.
2. Hidden inputs and their generators stay out of this public repository and unreadable to the account that runs engines.
3. The held-out codebase reports pass or fail only.
4. Components, scorer, audit, Rattle revision and compiler are identical for every engine.
5. Run each engine three times per component where affordable, and compare component by component. With about 20 components, only clear differences count.

## 6. Capture the baselines

[Engine 001](engines/001/README.md) is the floor: one answer with no compiler and no feedback. The next baseline is one agent session with the public files, Rattle's documentation and the compiler, which builds and tests as often as it likes and submits once. Freeze every first submission before scoring, including failures.

## 7. Improve and evaluate

Read the issue classes from the development codebases and revise the engine. Keep the benchmark fixed. Once an engine is frozen, compare it with the baselines on the held-out codebase.

## Build order

1. Bootstrap the Rattle toolchain on x86-64 Linux and save the compiler.
2. Port one Python function and one C module by hand to prove the build, replay and proof steps, and to learn how well Python maps onto Rattle.
3. Build the scorer and test it by scoring each original against itself.
4. Choose the codebases and cut the components.
5. Generate, check and freeze the hidden inputs.
6. Score the baselines for the first numbers.
7. Add the audit for gate 4.

## Not covered

Floating point, concurrency, programs that do heavy file or network work, and proof of full equivalence. The benchmark detects differences. It cannot show there are none.

## Open questions

- Rattle's fit for Python sources is untested until step 2.
- The evidence for a contract issue requires an agent to write a verified variant of the port. Whether that is practical is untested.
- The translation and audit models are not chosen.

## Later work

Freeze accepted Rattle baselines and requirements before optimizing. Recheck each candidate against its baseline and the original. Benchmark the complete workload against the original native build.

See [the project summary](summary.md) for what the evidence establishes and what remains uncertain.
