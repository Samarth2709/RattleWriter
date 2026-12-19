# RattleWriter experiment plan

**Research question** — How faithfully can an agent translate an existing codebase into Rattle, and which translation methods reduce the confirmed failures?

The benchmark and the translation engines are separate. The benchmark defines components and scores finished translations. An engine is any method that produces a translation. The benchmark does not depend on how any engine works, so every engine is scored the same way and results stay comparable as engines change.

## 1. Build the components

Each component is a complete program at a pinned revision: the code under test plus a small runner. The runner reads one input on standard input and prints the result or the error type on standard output. A translation ports the whole program, and scoring compares what the two programs print. This interface is the same for every language, size and engine.

- **Declared domain** — Each component states its valid inputs, such as "integers fit in 64 bits". Hidden inputs stay inside it, so a port is never failed for limits the component did not ask it to handle.
- **Public files** — Source, build instructions, the repository's own tests, the domain and a few example inputs. An engine sees only these.
- **Hidden inputs** — Thousands of inputs with the original's recorded output. Generate them once per component, then freeze them with a hash.

The original program is the ground truth. Compare outputs exactly by default. Where the original's documentation leaves the result open, a component may declare a checker instead. Decide that when the component is built and freeze it with the inputs.

### Cover different code

An agent may translate one kind of code well and another badly. Vary the components along three axes so that no single kind decides the result.

| Source language | Why it is included | Share |
| --- | --- | --- |
| Python | People who translate for speed come from slow languages. Unbounded integers, Unicode strings and exceptions are guarantees a port can silently drop. | About half |
| C | Serves the audience that wants verification. Manual memory and undefined behavior stress different parts of a translation. | About a third |
| Rust | Rattle accepts Rust nearly as written, so these components isolate writing contracts and proofs from translating behavior. | The rest |

| Kind of code | Examples |
| --- | --- |
| Parsers and serializers | JSON, TOML, CSV, Markdown |
| Data structures and algorithms | Sorted containers, heaps, graphs, tries |
| Text processing | Diffing, templating, tokenizing, wrapping |
| Encoding and compression | Base64, variable-length integers, run-length and dictionary coding, checksums |
| Interpreters and rule engines | Expression evaluators, state machines, query filters |
| Stateful service logic | Caches with eviction, key-value stores, rate limiters, schedulers, ledgers |
| Domain calculations | Calendars, fixed-point money, validation rules |

| Size | What it is | Lines |
| --- | --- | --- |
| S1 | One pure function | 20–50 |
| S2 | A function with helpers and shared types | 100–300 |
| S3 | A stateful module with an API | 300–1,000 |
| S4 | A multi-module subsystem | 1,000–3,000 |
| S5 | A whole codebase | 10,000–20,000 |

Aim for about 40 components from at least 10 source repositories.

- Fill every kind of code in at least two languages, and every language in at least four kinds.
- Most components are S1 to S3. Include about six S4 and three or four S5, with at least one S5 each in Python and C.
- Cut smaller components out of the same repositories as the larger ones where possible. When a whole codebase fails, its parts show whether the cause is a component or the scale.

Hold out about a quarter of the source repositories for the final result, with every language on both sides. Keep all components from one repository on the same side.

### Screen each repository

A repository qualifies when it is deterministic, has a strong test suite and carries a permissive license. For Python, require pure Python with no C extensions. Rattle's library has hash maps, ordered maps, strings and queues. It has no big integers and no regular expressions, so exclude code that depends on either. Exclude floating-point output and anything Rattle's own repository already contains.

## 2. Generate the hidden inputs

Agents write the runner, a seeded input generator and a fuzzing setup. Expected outputs always come from running the original. Programs decide whether the result is good enough:

- The original gives the same output on repeated runs.
- For C, no sanitizer reports an error. Drop inputs that reach undefined behavior.
- Branch coverage of the original clears a threshold set before generation.
- The inputs catch a set share of small bugs planted in the original.

If a check fails, the agent continues. A person reviews a one-page summary per component.

## 3. Score each translation

A submission is a Rattle package that builds one program with the runner's interface. The scorer supplies the build files.

| Gate | Passes when | Decided by |
| --- | --- | --- |
| 1. Builds | The port compiles | Compiler |
| 2. Behaves | Its output matches the original on every hidden input | Output comparison |
| 3. Verifies | Rattle's proved build passes with no axioms, foreign code or unproved modules | Proof checker |
| 4. Holds the invariants | The audit confirms no issue | An agent proposes, programs confirm |

The headline is the share of runs that fail any gate. Report it separately by gate, language, kind of code and size. With about 40 components the combinations are too thin to report one by one.

Keep the share of hidden inputs passed as partial credit. Record model, prompt, cost, elapsed time and the port's speed against the original for every run. None of these is limited or scored. Report failed builds separately so they cannot improve the apparent score by escaping later gates.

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
3. Held-out repositories report pass or fail only.
4. Components, hidden inputs, scorer, audit, Rattle revision and compiler are identical for every engine. Any change to them raises the benchmark version. Never compare results across versions.
5. Run each engine three times per component, and compare component by component. Only clear differences count.

## 6. Capture the baselines

Two baselines anchor every comparison. Freeze each first submission before scoring, including failures.

- **One answer** — The model sees the public files and Rattle's documentation and answers once, with no compiler and no feedback.
- **One session** — A single agent has the public files, Rattle's documentation and the compiler. It builds and tests as often as it likes and submits once.

## 7. Improve and evaluate

Read the issue classes from the development repositories and revise the engine. Keep the benchmark fixed. Once an engine is frozen, compare it with the baselines on the held-out repositories.

## Build order

1. Bootstrap the Rattle toolchain on x86-64 Linux and save the compiler.
2. Port one small component per language by hand to prove the build, replay and proof steps, and to learn how well Python maps onto Rattle.
3. Build the scorer and test it by scoring each original against itself.
4. Choose the repositories and cut the components.
5. Generate, check and freeze the hidden inputs.
6. Score the baselines for the first numbers.
7. Add the audit for gate 4.

If time runs short, cut by size before cutting a language or a kind of code.

## Not covered

Floating point, concurrency, programs that do heavy file or network work, and proof of full equivalence. The benchmark detects differences. It cannot show there are none.

## Open questions

- Rattle's fit for Python sources is untested until step 2.
- The evidence for a contract issue requires an agent to write a verified variant of the port. Whether that is practical is untested.
- The translation and audit models are not chosen.

## Later work

Freeze accepted Rattle baselines and requirements before optimizing. Recheck each candidate against its baseline and the original. Benchmark the complete workload against the original native build.

See [the project summary](summary.md) for what the evidence establishes and what remains uncertain.
