# determinism-layers

A guide to seven layers that make agent output more predictable. The layers come from a post by Lauren Tan, whose argument is that judgment belongs in code you own (types, lints, tests, proofs, runtime checks) before it belongs in rules and prompts. The guide is for someone with an existing Spring or React/TypeScript codebase who wants to know what each layer means, what to try first, and how to tell whether it paid off.

- `[said]` Her post calls "software factory" "a meaningless weasel word" and lists techniques to name instead ([post, 2026-12-07](https://x.com/poteto/status/2130046873268334977)).
- `[inference]` The post lists the layers. The ranking of what to try first is ours, not hers.
- `[inference]` Hers is a first-party account, because she describes tools and practices that she works on. Read it as one practitioner's view, not as a measurement.

Her words are quoted briefly, and every quote is linked to its source. The guide does not claim that she endorses it. Everything here is generic. Spring and React/TypeScript are named as stacks, and no one's systems are described.

Terms are in the [glossary](GLOSSARY.md). Every page the guide cites is in [sources.md](sources.md).

## Reading order

These files are in `projects/determinism-layers/`. Read them in this order:

1. [`layers/01-codebase-shape.md`](layers/01-codebase-shape.md)
2. [`layers/02-static-analysis.md`](layers/02-static-analysis.md)
3. [`layers/03-testing.md`](layers/03-testing.md)
4. [`layers/04-formal-methods.md`](layers/04-formal-methods.md)
5. [`layers/05-runtime.md`](layers/05-runtime.md)
6. [`layers/06-feedback-loop.md`](layers/06-feedback-loop.md)
7. [`layers/07-agent-judgment.md`](layers/07-agent-judgment.md)
8. [`checklist.md`](checklist.md), the ranked steps for an existing codebase

## Tags

Every claim on a layer page starts with one tag that says where the claim comes from.

| Tag | Meaning |
| --- | --- |
| `[said]` | Her words in a post, a reply or the talk, with a link. |
| `[skill]` | What a skill file she publishes says, with a link. It describes how her agent skills behave, not what a codebase must do. |
| `[doc]` | What a tool's own documentation says, with a link to a page that was read. |
| `[inference]` | Our own conclusion. No source says it. |
| `[lab]` | Something this repository does or measured, with a link. |

## What the proofs do not show

Two proofs are planned as separate work and are not linked from this Project yet, one in the Spring Sandbox and one in the TypeScript Sandbox. Each one will measure what a check can detect: which planted defects it catches, whether it reports anything on correct code, and how long it takes.

Neither proof will show that an agent produces better code because of a layer. That question needs a later experiment.

## Implemented and not implemented

Implemented today:

- The check. `./projects/determinism-layers/check`, run from the repo root, runs the tests, ruff and mypy, and then validates the guide's structure and the checklist's order. The validator uses no network and no model.
- The sources. [sources.md](sources.md) lists each page with the date it was opened and how much of it was read.
- The seven layer pages under `layers/`.
- The [checklist](checklist.md): sixteen ranked steps. The check recomputes the ranking from effort and impact, so the order is arithmetic. The values are our inference.

Not implemented: the two Sandbox proofs. They are separate work, and nothing here links to them yet.

The check proves structure only. It can tell that a quote has a link, but not that the quote matches its source. A person has to check that.
