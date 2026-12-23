# Determinism proof: PIT mutation testing on the Spring Sandbox

Layer 3 of the seven-layer guide asks whether one cheap, deterministic step makes
agent output more predictable. This folder tests one such step on the Spring
Sandbox: mutation testing with PIT. It measures what a check can detect, with a
defect corpus and a success rule fixed before the step lands.

## Protocol

1. The corpus, the success rule and the measure script are committed first. The
   step lands afterwards, and the same measurement runs again.
2. Each corpus row is one edit to a temporary copy of the Sandbox. The copy runs
   `./check --json`. A row is caught when any Stage fails. The real tree is never
   changed. If a find string is not in its file, the script fails loudly.
3. The class of a row (control or target) is the baseline expectation, a hypothesis
   that the baseline run confirms or corrects. Controls are defects the existing
   check should already catch. Targets are defects it should miss.
4. Nothing is added to the Sandbox's `./check`: its Summary keeps four Stages.
5. Success rule. The step has "paid off" only if all of these hold:
   (a) at least one target the baseline missed is caught after the step;
   (b) every control is caught before and after;
   (c) there are no false positives: `./check` passes every Stage and
   `./planted-defects` says ok on every row;
   (d) the added check's median wall time is at most 60 seconds over at least 5 runs.
   Otherwise the result is "not paid off", naming the clause that failed. If the
   baseline already catches every target, the result is "no measurable gain".
6. Six rows are anecdotes. The report prints counts and the corpus, not a rate.
7. If the proof cannot run (no JDK, no network, a plugin that conflicts with strict
   dependency locking), that is the finding. It does not loosen dependency locking,
   drop a Stage or invent a number.

## Corpus

Also in `corpus.json`, which `measure` reads.

| id | class | defect | file |
| --- | --- | --- | --- |
| S-C1 | control | the body of `percent()` becomes `(int) (passed * 100L / total)`, which rounds down | `PassRate.java` |
| S-C2 | control | the `passed > total` part of the constructor guard is removed | `PassRate.java` |
| S-C3 | control | the endpoint returns `new Body(rate.passed(), rate.total(), rate.passed())` | `PassRateController.java` |
| S-T1 | target | `total < 1` becomes `total <= 1`, so a total of 1 is rejected | `PassRate.java` |
| S-T2 | target | the `L` suffixes are dropped from the `percent()` arithmetic, so large counts overflow | `PassRate.java` |
| S-T3 | target | `@RequestParam int passed` becomes `@RequestParam(defaultValue = "0") int passed` | `PassRateController.java` |

## What this does not show

It measures what a check can detect, not whether an agent writes better code. Six
rows on one small Sandbox say nothing about other codebases or about agents.

## Rerun

From `projects/spring-sandbox/`, with a JDK 17 or newer and network access:

```
determinism-proof/measure defects
determinism-proof/measure pit --runs 5
```

`measure pit` exits 2 and says so when PIT is not configured in `build.gradle`.
