# Layer 2: Static analysis

## What it means

- [said] The post puts type checking, custom lint rules, formatters, import-boundary checks, dependency rules and dead-code detection in this layer. It says the layer catches problems before anything runs. [Post](https://x.com/poteto/status/2130046873268334977)
- [said] The talk says that a correction you keep giving an agent belongs in a deterministic check, not in one more line of a rules file. It also says that the check's message should send the agent to the root cause. [Talk](https://www.youtube.com/watch?v=O_zcc6Xl12g)
- [inference] A static check reads source or compiled code without running your program. It finds only what a type or a rule describes, so a wrong formula that type-checks gets past it. Catching that fault is the job of layer 3, testing.

## Why it makes agent output more predictable

- [said] The post says that most of its techniques move agent judgment into determinism, and that the results become more predictable and use fewer tokens. [Post](https://x.com/poteto/status/2130046873268334977)
- [skill] The `correct` skill leaves docs and agent rules until last, because nothing fails when an agent skips them. [Skill](https://github.com/cursor/plugins/blob/main/pstack/skills/correct/SKILL.md)
- [inference] A rule gives the same verdict on the same code every time, whoever wrote the code. The verdict is what becomes predictable. The agent's first draft may be no better.
- [inference] The post gives no measurement of that effect. We also found none of whether error text that names the fix changes what an agent does next. Name the fix anyway, because it costs one sentence and a person can use it too.

## Greenfield and brownfield

- [said] Lauren Tan's reply says that projects started before agents tend to have it easier, because they likely already have established patterns, lint rules and carefully maintained tests. [Reply](https://x.com/poteto/status/2131171538686931271)
- [inference] In a new codebase, make every rule fail the build from the first commit. There are no old violations to exempt.
- [doc] ESLint's docs say that a new rule is hard to enable as `"error"` when the codebase has many violations and the rule cannot fix them itself, and that it gets harder as the codebase grows. [ESLint bulk suppressions](https://eslint.org/docs/latest/use/suppressions)
- [inference] An existing codebase therefore needs two things for each rule: the rule, and a committed record of today's violations. The build fails on any violation outside the record, and the record may only shrink.

## Cheapest first step in an existing codebase

- [inference] List last month's review comments and take the two that were repeated most. Turn each into a rule that names the replacement and fails only on new violations. Clean up the old violations later.
- [said] The talk closes with the same order: first a lint rule that stops new uses of an anti-pattern, then the cleanup of the old uses. [Talk](https://www.youtube.com/watch?v=O_zcc6Xl12g)
- [skill] In `correct`, a mistake counts as a class once it has happened twice. The lint error names the file, type or function to use instead. If the pattern is already common, the check fails only when a change adds more. Each new check is proved on a real past mistake. [Skill](https://github.com/cursor/plugins/blob/main/pstack/skills/correct/SKILL.md)
- [inference] Her material does not say how to write a custom rule, how to fail only on new violations, or which rules to pick. The lines below fill those gaps from the tools' own documentation.
- [doc] **Which rules.** typescript-eslint recommends its pre-defined configs over enabling rules one by one. [typescript-eslint rules](https://typescript-eslint.io/rules/)
- [inference] A preset cannot know which of your own modules is deprecated. Your review comments are the source for those rules.
- [doc] **Writing one, TypeScript.** `no-restricted-imports` bans a module and appends your message to the error. It covers static imports only. [no-restricted-imports](https://eslint.org/docs/latest/rules/no-restricted-imports)
- [doc] For anything else, a custom rule exports `meta` and `create` and calls `context.report()`. You can import it straight into your config file under a local plugin name, and test it with `RuleTester`. [Custom rules](https://eslint.org/docs/latest/extend/custom-rules)
- [doc] **Writing one, Java.** An ArchUnit rule is a chain of calls such as `noClasses().that()...should()...`, and `because(...)` documents the reason. `DescribedPredicate` and `ArchCondition` cover what the predefined calls cannot express. [ArchUnit, sections 7.1, 7.3 and 7.6](https://www.archunit.org/userguide/html/000_Index.html)
- [doc] **Only new violations, ESLint.** `eslint --suppress-rule <rule>` records existing violations in `eslint-suppressions.json`, which you commit. Only rules set to `"error"` are suppressed. When a recorded violation is gone, ESLint exits non-zero until you run `--prune-suppressions`. [ESLint bulk suppressions](https://eslint.org/docs/latest/use/suppressions)
- [doc] **Only new violations, ArchUnit.** `FreezingArchRule.freeze(rule)` stores the current violations on the first run, reports only new ones after that, and removes fixed ones from the store. Creating the store needs `freeze.store.default.allowStoreCreation=true`. [ArchUnit, section 8.6](https://www.archunit.org/userguide/html/000_Index.html)
- [doc] **Only new violations, dependency-cruiser.** `--baseline` writes the known violations to a file and `--ignore-known` ignores them in later runs. `--baseline-mode shrink-only` removes entries and never adds any. [dependency-cruiser CLI](https://github.com/sverweij/dependency-cruiser/blob/main/doc/cli.md)

```js
// One entry in eslint.config.js. Then run: npx eslint --suppress-rule no-restricted-imports .
{ rules: { "no-restricted-imports": ["error", { patterns: [{
	group: ["**/legacy/http.ts"],
	message: "Import `request` from src/http/client.ts instead.",
}] }] } }
```

```java
@ArchTest
static final ArchRule NO_NEW_LEGACY_CLIENT = FreezingArchRule.freeze(noClasses()
	.that().resideOutsideOfPackage("..legacy..")
	.should().dependOnClassesThat().resideInAPackage("..legacy..")
	.because("new code calls com.example.http.ApiClient instead"));
```

- [inference] The records have holes. We ran both snippets, with ESLint 10.15.0 and ArchUnit 1.5.1, and found one in each. ESLint keeps a count per file and rule, so replacing one old violation with a new one in the same file passes. ArchUnit's default store is keyed by the rule text, so rewording `because(...)` records every current violation again and passes.
- [inference] Set `freeze.store.default.allowStoreUpdate=false` in CI. With that setting, the reworded rule failed in our run. For every tool, review a change that grows the record as carefully as a change that turns the rule off.

## How to tell it paid off

- [inference] Signal: two counts per rule. The first is violations over time on the main branch, taken at a fixed interval: the size of the record (the sum of the `count` values in `eslint-suppressions.json`, or the lines in ArchUnit's store file for that rule) plus the inline disable comments for that rule. The second is detection on a fixed set of planted violations. Write each one from a real past mistake, apply it to a temporary copy, and count how many of them the check reports.
- [inference] Baseline: the first count on the day you add the rule, and what your existing checks report on the same planted set before you add it. Also count how often reviewers wrote that comment in the month you started from.
- [inference] No effect: the existing checks already caught every planted violation, reviewers still write the comment, the record does not shrink, or inline disable comments rise as the record falls.

## Her words

> Type checking, custom lint rules, formatters [Post](https://x.com/poteto/status/2130046873268334977)

> Architecture and import-boundary checks, dependency rules [Post](https://x.com/poteto/status/2130046873268334977)

> prior to agents, we spent considerable effort codemodding and linting against anti-patterns in react that humans would write [Reply](https://x.com/poteto/status/2131171538686931271)

## In this Lab

- [lab] The [Python comment check](../../../factory/comment_ratchet.py) fails when a tracked Python file has more `#` comment lines than its [recorded count](../../../factory/comment_baseline.txt), and the error names the file and both counts. It also fails when a recorded count is above the count on the default branch, so a branch cannot raise its own limit. It came from [Goal #221](https://github.com/travism26/harness-lab/issues/221).
- [lab] The check blocks new comments and deletes none. A one-time [audit](../../../docs/python-comment-audit.md) sorts the existing ones by what to do with them later.
- [lab] The TypeScript Sandbox is this layer's baseline. Its [ESLint config](../../ts-sandbox/eslint.config.js) uses typescript-eslint `recommended`, which uses no type information, next to a separate `tsc` Stage and vitest tests. It has no custom rule, import-boundary rule or unused-export check. See its [README](../../ts-sandbox/README.md).
- [lab] The Spring Sandbox has one [ArchUnit rule](../../spring-sandbox/src/archunit/java/lab/springsandbox/ArchitectureTest.java), that the domain package does not depend on the web package. It also has a trimmed [Checkstyle file](../../spring-sandbox/config/checkstyle/checkstyle.xml) with every rule at error severity, and JUnit tests. See its [README](../../spring-sandbox/README.md).
- [lab] Both Sandboxes keep a script that plants one defect at a time in a temporary copy and checks that the expected Stage fails: [Spring](../../spring-sandbox/planted-defects) and [TypeScript](../../ts-sandbox/scripts/planted-defects.mjs). You can copy the method for your own planted violations.

## Spring and React/TypeScript

- [doc] **Spring: ArchUnit** checks dependencies between packages, classes, layers and slices, and finds cycles. It reads bytecode and runs in a plain Java unit test framework. [ArchUnit](https://www.archunit.org/userguide/html/000_Index.html)
- [doc] **Spring: Checkstyle** checks naming, imports, formatting, Javadoc and class design, one source file at a time. It does not determine expression types. [Checkstyle](https://checkstyle.org/)
- [doc] **Spring: Error Prone** hooks into the build, extends the compiler's type analysis to catch more mistakes, and suggests fixes. [Error Prone](https://errorprone.info/)
- [inference] Start with ArchUnit for a comment about what may call what, and Checkstyle for a comment about how one file is written. We read no page for a Java tool that finds unused public code, so this page names none.
- [doc] **React/TypeScript: typescript-eslint** has rules that use type information, such as `no-floating-promises`. You can turn on one of them without changing your preset, if you also set `parserOptions`. Typed rules make ESLint wait for a TypeScript build of the project. [Typed linting](https://typescript-eslint.io/getting-started/typed-linting/)
- [doc] **React/TypeScript: dependency-cruiser** checks imports against your own `forbidden`, `allowed` and `required` rules. A `forbidden` rule takes path patterns for both ends of the import. [Rules reference](https://github.com/sverweij/dependency-cruiser/blob/main/doc/rules-reference.md)
- [doc] **React/TypeScript: Knip** finds unused files, exports and dependencies. [Knip](https://knip.dev/)
- [inference] To ban `useEffect`, use `no-restricted-imports` with `importNames: ["useEffect"]` on `react`. A call to `React.useEffect` through the default import gets past it. To ban imports between two directories, use a dependency-cruiser `forbidden` rule.
