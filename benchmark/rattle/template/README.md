# Rattle submission template

Copy this directory as a starting point for a Rattle submission.
See `../SUBMISSION.md` for the full submission format and rules.

- `src/lib.rt`: plain Rattle crate root exporting `pub fn run(input: &[u8]) -> Vec<u8>`.
- `specs/`: optional AnTT specification files (`*.antt`).
- `proofs/`: optional AnTT proof files (`Lib.antt`, `Invariants.antt`, etc.).
- `lemmas/`: optional AnTT lemmas shared across crates.

Do not include `BUILD.bazel`, `MODULE.bazel`, or `src/main.rt` — the scorer supplies the
build files and the fixed stdin-to-stdout `main` crate.
