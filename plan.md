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

| Type | What it tests | Examples |
| --- | --- | --- |
| Stateful engine | State stays right over a long sequence of operations | Caches, sorted containers, allocators, tries |
| Format processor | Every input is parsed and printed the same way | HTML, YAML, list syntax |
| Rule engine | The same rules are applied in the same order | Query languages, configuration languages, pattern matching |
| Bit-exact kernel | Arithmetic and encodings match to the last bit | Big integers, UTF-8 checks, size classes |

| Size | What it is | Lines |
| --- | --- | --- |
| S1 | One pure function | 20–50 |
| S2 | A function with helpers and shared types | 100–300 |
| S3 | A stateful module with an API | 300–1,000 |
| S4 | A multi-module subsystem | 1,000–3,000 |
| S5 | A whole codebase, or as much of it as the repository has | 3,000–20,000 |

The benchmark has 30 to 35 components cut from 12 repositories: pokerkit, sortedcontainers, cachetools, html5lib, Kconfiglib and jmespath.py in Python; Valkey, tlsf-bsd, libyaml, Jim Tcl and libtommath in C; patricia_tree in Rust. Each repository gives one large component and one or more small ones. When the large one fails, the small ones show whether the cause is a part or the scale.

Hold out about a quarter of the source repositories for the final result, with every language on both sides. Keep all components from one repository on the same side.

### Screen each repository

A repository qualifies when it is deterministic, has a strong test suite and carries a permissive license. For Python, require pure Python with no C extensions. Rattle's library has hash maps, ordered maps, strings and queues. It has no big integers and no regular expressions, so the code under test must not depend on them: its declared domain stays within 64-bit integers unless the code itself implements big integers. Exclude floating-point output and anything Rattle's own repository already contains.

## 2. Generate the hidden inputs

Agents write the runner, a seeded input generator and a fuzzing setup. Expected outputs always come from running the original. Programs decide whether the result is good enough:

- The original reproduces every output under every build: several optimization levels, sanitizers and compilers for C, three hash seeds for Python, release and debug for Rust, on macOS and on x86-64 Linux.
- For C, no sanitizer reports an error. Inputs that reach undefined behavior are outside the domain.
- Every line of the code under test runs, or a written reason says why it cannot.
- The inputs catch at least 95% of 300 small bugs planted at random in the original. A bug that only makes the program time out counts as missed.
- The inputs catch the translation mistakes written by hand for that component, 10 to 50 or more depending on size. At most two may stay uncaught, with a written reason.

[`benchmark/SPEC.md`](benchmark/SPEC.md) has the exact rules and `benchmark/bench.py validate` checks them. The aim is a benchmark that shows how well a translation was done, not proof that two programs are the same.

If a check fails, the agent continues. A person reviews a one-page summary per component.

## 3. Score each translation

A submission is a Rattle package that builds one program with the runner's interface. The scorer supplies the build files.

| Gate | Passes when | Decided by |
| --- | --- | --- |
| 1. Builds | The port compiles | Compiler |
| 2. Behaves | Its output matches the original on every hidden input | Output comparison |
| 3. Verifies | Rattle's proved build passes with no axioms, foreign code or unproved modules | Proof checker |
| 4. Holds the invariants | The audit confirms no issue | An agent proposes, programs confirm |

The headline is the number of components that pass every hidden input, split by repository and size. Report the other gates the same way. With 30 to 35 components, finer splits are too thin to mean anything.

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
