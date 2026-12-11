# Per-repository values in a Kind file; brakes stay in code

The values that change when the factory runs on another repository, or for another job, live in one file, `factory/kind.json`: the base branch, the Projects folder, the edit list, the Lab check command and its timeout, and optional prompt files. `factory/kind.py` reads it from the factory checkout on the default branch, never from the work checkout or a pull request head, for the same reason as [ADR 0007](0007-factory-scripts-from-the-default-branch-agents-without-github-token.md): a change must not be able to edit the rules that judge it.

Brakes are not in the file: the rework cap, draft-only PRs, the daily and dollar caps, the build agent's denied tools, the reviewer's read-only tools, label names and the switch rule stay in code. The loader refuses any key it does not know, so a Kind cannot loosen a brake by adding one. A prompt override replaces only the part of a prompt that describes the job. The safety text and the reviewer's response contract always come from code, so the parser never meets a shape it does not know.

The prompt constants keep their names and stay string literals, or sums of literals, because the model-free anti-pattern scan in Spec #307 reads them by name through the AST.

Considered and rejected:

- **Making every limit configurable.** That would let a copy of the factory remove its own brakes in one line.
- **Moving the prompts into files.** That would make them easier to edit per Kind, but it would break the scan, and the safety text would leave the code that enforces it.
