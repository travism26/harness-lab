# Layer 1: Codebase shape

## What it means

- [said] The post puts four things in this layer: types that rule out illegal states, refactoring toward deep modules with clear boundaries, codemods that edit the syntax tree, and deleting dead code and legacy APIs ([post, 2026-12-07](https://x.com/poteto/status/2130046873268334977)).
- [skill] The type skill tells an agent to make the compiler reject impossible states, to give two arguments that share a primitive type their own types, and to parse external data at the boundary ([principle-type-system-discipline](https://github.com/cursor/plugins/blob/main/pstack/skills/principle-type-system-discipline/SKILL.md)).
- [skill] The subtraction skill tells an agent to remove dead code first and then build on the simpler base ([principle-subtract-before-you-add](https://github.com/cursor/plugins/blob/main/pstack/skills/principle-subtract-before-you-add/SKILL.md)).
- [inference] The post names deep modules and does not define them. John Ousterhout's book "A Philosophy of Software Design" is the place to read about the term. That is a pointer, not a page we read.
- [inference] Our working test for a deep module has two questions. Can a caller use it after reading only its public signatures? Can you change how it stores or fetches data without editing a caller? In Spring that is often one package with one public service and package-private classes behind it. In TypeScript it is a folder that other folders import through one file. The Java compiler enforces package-private access. The one-file rule in TypeScript needs an import check, which belongs to layer 2.

## Why it makes agent output more predictable

- [said] The post argues that these techniques move agent judgment into determinism, and that more predictable results follow ([post, 2026-12-07](https://x.com/poteto/status/2130046873268334977)).
- [said] The talk describes the codebase as one of the largest inputs an agent gets, so workarounds and deprecated code in it are likely to be copied ([talk](https://www.youtube.com/watch?v=O_zcc6Xl12g)).
- [skill] The `correct` skill tells its agent to assume that every contributor is an agent that sees only the files it opened and copies the nearest example ([correct](https://github.com/cursor/plugins/blob/main/pstack/skills/correct/SKILL.md)).
- [inference] Two mechanisms follow. A deleted pattern cannot be copied from the current tree. A state that the types exclude fails the build, whoever wrote the code.
- [inference] None of these sources measures the effect on agents. Treat it as a claim to test on your own code.

## Greenfield and brownfield

- [said] In a reply, Lauren Tan says that agents struggle more with greenfield work past demo grade, and that a person needs more skill there to design the architecture ([reply, 2026-12-10](https://x.com/poteto/status/2131171538686931271)).
- [said] The same reply says that brownfield projects started before agents tend to have it easier, because they likely already have patterns, lint rules and tests that people maintained ([reply, 2026-12-10](https://x.com/poteto/status/2131171538686931271)).
- [inference] That is one practitioner's view, not a measurement. Its reason is also a condition: an old codebase without maintained patterns, lint rules and tests does not get the advantage.
- [inference] In a greenfield codebase, the first feature becomes the example for the second. Settle its package or folder boundaries and its core types, and review it line by line, before an agent adds the next one.
- [inference] In a brownfield codebase, the usual problem is two ways to do one thing. Decide which one wins before you clean up anything, because an agent that opens the wrong file cannot tell.

## Cheapest first step in an existing codebase

- [said] The talk's closing advice is to block new uses of an anti-pattern with a lint rule first, and to clean up the old uses after that. Its own examples are a ban on `useEffect` in product code and a ban on imports between two top-level directories ([talk](https://www.youtube.com/watch?v=O_zcc6Xl12g)).

1. [inference] Pick the one anti-pattern that people or agents keep copying. Your repeated review comments are a good place to look. Examples are a domain class that imports from the web layer, a `String` status compared with literals, or React state that an Effect keeps in sync with other state.
2. [inference] Make sure the replacement exists in the codebase, written the way you want it copied.
3. [inference] Count the uses at a fixed commit. Write down the commit, the command and the count.
4. [inference] Add a check that fails when a change adds a use and names the replacement. The check belongs to layer 2, static analysis.
5. [inference] Migrate the old uses in small pull requests, and delete the old code in the last one.

```bash
# Counts matching lines at a commit, without checking it out.
git grep -nF 'import com.example.legacy.' <commit> -- '*.java' | wc -l
```

- [inference] The post and the talk do not say which illegal states to remove first. Start with a type that has already caused a bug, where some fields are valid only for some values of a status field. Next, take two arguments of the same primitive type that callers can swap. Leave a state alone if nobody has ever produced it.
- [inference] They do not say when a codemod beats editing by hand. Use one when you can write the change as a single before-and-after rule, and when open branches will bring the old pattern back, because you can run it again. Edit by hand when each use needs its own decision.
- [skill] For legacy APIs, the migration skill moves the callers and deletes the old API in the same wave. It limits itself to code that no external user depends on ([principle-migrate-callers-then-delete-legacy-apis](https://github.com/cursor/plugins/blob/main/pstack/skills/principle-migrate-callers-then-delete-legacy-apis/SKILL.md)).
- [inference] For an API with external callers, the post, the talk and the skill are silent. Migrate your own callers now and block new ones. Reduce the old entry point to a call into the new code, announce a removal date, and log who still calls it. Delete it when the log has been empty for a period you chose in advance.
- [doc] In Java, `@Deprecated(forRemoval=true)` marks an API for removal in a future release, and its uses get a removal warning even inside deprecated code. The warnings appear only at compile time, so binaries that are already built get none ([JEP 277](https://openjdk.org/jeps/277)).

## How to tell it paid off

- [inference] Signal: the number of uses of the one pattern, from the same command at the baseline commit and at a later commit. Drop `wc -l` and compare the two lists by file as well, because clean-up can lower the total while new copies still arrive.
- [inference] Baseline: the count at the last commit before the check was switched on. Count at one older commit too, because a pattern that was already declining would have dropped without the check.
- [inference] No effect: new uses keep arriving, the check is suppressed instead of obeyed, or the same workaround returns under another name. A falling count shows that the pattern is going away. It does not show that agents write better code, and neither the post nor the talk gives a measure for this layer.

## Her words

> Codebase shape (the right thing is the easy thing) ([post, 2026-12-07](https://x.com/poteto/status/2130046873268334977))

> Deleting dead code and legacy APIs so agents can't copy the wrong pattern ([post, 2026-12-07](https://x.com/poteto/status/2130046873268334977))

> brownfield projects that were started prior to agents tend to have it easier, as they've likely already had established patterns, lint rules, tests that were carefully maintained by people. ([reply, 2026-12-10](https://x.com/poteto/status/2131171538686931271))

## In this Lab

- [lab] The [Spring Sandbox](../../spring-sandbox/README.md) has a `domain` package and a `web` package. An [ArchUnit rule](../../spring-sandbox/src/archunit/java/lab/springsandbox/ArchitectureTest.java) fails the build check when a domain class depends on the web package.
- [lab] Its [`PassRate`](../../spring-sandbox/src/main/java/lab/springsandbox/domain/PassRate.java) record rejects a total below 1 and a passed count outside 0 to the total. The guard is in the constructor, so `new PassRate(5, 4)` compiles and then throws.
- [lab] The [TypeScript Sandbox](../../ts-sandbox/README.md) derives its `StageStatus` type from one list of values in [`tally.ts`](../../ts-sandbox/src/tally.ts). [`server.ts`](../../ts-sandbox/src/server.ts) parses the request body as `unknown` and checks each status before use. The `Tally` type is two plain numbers, so it allows a passed count above the total.
- [lab] Today's baselines are Checkstyle, JUnit tests and the ArchUnit rule in the [Spring Sandbox](../../spring-sandbox/README.md), and `tsc`, typescript-eslint's `recommended` set and vitest tests in the [TypeScript Sandbox](../../ts-sandbox/README.md). Neither Sandbox contains a codemod or a sealed type.

## Spring and React/TypeScript

- [inference] The post names no Java tool for this layer, so the Java lines below are our fill.
- [doc] Java: a sealed class or interface (delivered in JDK 17) can be extended or implemented only by the types it permits. Records are implicitly final, and the JEP says that they work well with sealed types ([JEP 409](https://openjdk.org/jeps/409)).
- [doc] Java: from JDK 21, the compiler can tell that a pattern `switch` over a sealed type covers every permitted type, so it needs no `default`. The JEP advises leaving `default` out where possible, because it can hide a missing case ([JEP 441](https://openjdk.org/jeps/441)).
- [inference] On Java 17, sealed types are a finished feature, and that `switch` is only a preview. Use an enum with a `switch` expression when the variants carry no data, or put an abstract method on the sealed interface so that each variant must implement it.
- [doc] Java codemods: OpenRewrite runs refactoring recipes through a Gradle or Maven plugin, one repository at a time, and keeps the original formatting. You review the changes and commit them ([OpenRewrite docs](https://docs.openrewrite.org/)).
- [doc] OpenRewrite also covers JavaScript and TypeScript, and has a tiered licence. The parsers and base recipes for languages it added beyond Java have a source-available licence, which lets you run them on your own code at no cost ([rewrite README](https://github.com/openrewrite/rewrite)).
- [doc] TypeScript: a discriminated union gives each variant its own required fields and a shared literal field such as `kind`. Assigning the leftover value to `never` in the `default` branch makes a newly added variant a type error ([TypeScript handbook, narrowing](https://www.typescriptlang.org/docs/handbook/2/narrowing.html)).
- [doc] React: a value that can be calculated from props or state should be calculated during rendering, not stored in state and updated by an Effect. Effects are still needed to synchronize with external systems ([You Might Not Need an Effect](https://react.dev/learn/you-might-not-need-an-effect)).
- [inference] A text search for `useEffect` therefore counts needed Effects too. Count the narrower pattern, such as an Effect whose body only sets state.
- [doc] TypeScript codemods: jscodeshift runs a transform over many files. With `--dry` it changes nothing, and its `stats` function can count how often a construct appears. By default it uses the `babel` parser and transforms `.js` files. The `--parser` option accepts `ts` and `tsx` ([jscodeshift](https://github.com/benjamn/jscodeshift)).
- [doc] ts-morph wraps the TypeScript compiler API for navigating and changing the syntax tree ([ts-morph](https://ts-morph.com/)).
- [inference] Set both `--parser` and `--extensions` in a TypeScript codebase, or jscodeshift may skip your files. Use jscodeshift when the syntax in one file is enough to decide the edit. Use ts-morph when the edit depends on a type or on references in other files.
