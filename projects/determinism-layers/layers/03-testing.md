# Layer 3: Testing

## What it means

- [said] The post says that testing checks behavior on examples. It lists integration and end-to-end tests, snapshot and golden tests, property-based tests and fuzzing, model-based and differential tests, contract tests, and mutation testing ([post](https://x.com/poteto/status/2130046873268334977)).
- [doc] A mutation testing tool puts small faults, called mutants, into your code and then runs your tests. If a test fails, the mutant is killed. If every test passes, the mutant lived ([PIT](https://pitest.org/)).
- [doc] A property is an assertion about the relationship between a code's input and its output that should hold for all inputs. The library generates random inputs to test it ([fast-check](https://fast-check.dev/docs/introduction/what-is-property-based-testing/)).
- [doc] A contract test checks each side of an integration in isolation, to ensure that the messages it sends or receives match a shared, documented contract ([Pact](https://docs.pact.io/)).
- [said] The post adds "(less unit tests)" to its line on integration and end-to-end tests ([post](https://x.com/poteto/status/2130046873268334977)).
- [inference] That is Lauren Tan's position, not a finding. The post gives no reason and no measurement for it.
- [doc] Ham Vocke's article on Martin Fowler's site takes the other side. It recommends lots of small, fast unit tests, some coarser tests, and very few end-to-end tests, because end-to-end tests are flaky, slow and costly to maintain ([The Practical Test Pyramid](https://martinfowler.com/articles/practical-test-pyramid.html)).
- [inference] The article is practitioner advice too, so neither source settles the ratio for your codebase. Mutation testing lets you ask a narrower question, which is whether the tests you have notice a fault in this module.

## Why it makes agent output more predictable

- [said] The post says that most techniques on its list push agent judgment into determinism, which leads to more predictable results ([post](https://x.com/poteto/status/2130046873268334977)).
- [said] The talk argues that agents make it affordable to test far more than teams could before ([talk](https://www.youtube.com/watch?v=O_zcc6Xl12g)).
- [inference] A deterministic test gives an agent the same verdict on every run. The verdict is only as good as the assertions, and an agent can edit the assertions as well as the code.
- [doc] Line, statement and branch coverage measure only which code your tests execute. They do not check that the tests can detect a fault in that code ([PIT](https://pitest.org/)).
- [skill] The testing skill judges a test by two imagined edits. The test must fail when the behavior breaks, and it must keep passing when only the internals change ([principle-test-behavior-not-implementation](https://github.com/cursor/plugins/blob/main/pstack/skills/principle-test-behavior-not-implementation/SKILL.md)).
- [inference] Mutation testing automates the first of those edits. Nothing on this page automates the second, so a refactor that breaks tests is still yours to judge.

## Greenfield and brownfield

- [said] Lauren Tan says that brownfield projects started before agents tend to have it easier, because they likely already have patterns, lint rules and tests that people maintained ([reply](https://x.com/poteto/status/2131171538686931271)).
- [inference] The post, the talk and that reply do not say what to do when those tests are thin. They do not say how to run mutation testing or read a score, and they give no coverage figure to aim for.
- [inference] In a legacy module with few tests, write characterization tests before an agent changes it. A characterization test records what the code does today, including behavior that looks wrong. Run the tests on the untouched code first, and mark any recorded behavior you suspect is a bug.
- [inference] In a new codebase you have no old suite to weigh. Write the first property or contract test along with the module it covers.
- [doc] PIT's advice is to run mutation testing often, and only against the code that changed ([PIT](https://pitest.org/)).

## Cheapest first step in an existing codebase

- [inference] Pick one module where a wrong result costs the most. Prefer plain logic that already has fast tests, because the tool runs tests again for every mutant. Run mutation testing on that module alone and read the surviving mutants.
- [doc] With Gradle, apply `info.solidsoft.pitest`, set `targetClasses` to the module's package and run `gradle pitest`. The report is written under `build/reports/pitest`. For JUnit 5, also set `junit5PluginVersion` to a version that matches your JUnit version ([gradle-pitest-plugin](https://gradle-pitest-plugin.solidsoft.info/)).
- [doc] With npm, run `npm init stryker@latest` to install and configure Stryker, then `npx stryker run` ([getting started](https://stryker-mutator.io/docs/stryker-js/getting-started/)). The `--mutate` option limits the run to the production files you name, down to one file ([configuration](https://stryker-mutator.io/docs/stryker-js/configuration/)).

### Read the score

- [doc] Stryker's mutation score is detected mutants divided by valid mutants, times 100. Detected means killed or timed out. Valid adds the undetected ones, which either survived or had no test covering them. Mutants that cause a compile or runtime error are left out ([mutant states and metrics](https://stryker-mutator.io/docs/mutation-testing-elements/mutant-states-and-metrics/)).
- [doc] PIT also separates the two undetected outcomes. "Survived" means that the covering tests did not detect the mutant, and "No coverage" means that no test ran the mutated line ([PIT basic concepts](https://pitest.org/quickstart/basic_concepts/)).
- [doc] Stryker colors a score green from 80 and red below 60 by default, and by default no score fails the build ([configuration](https://stryker-mutator.io/docs/stryker-js/configuration/)).
- [inference] Those are display defaults, not evidence for a target. Compare a module only with itself, under the same tool version and the same set of mutators.

### Read a surviving mutant

- [doc] One of PIT's default mutators changes `a < b` to `a <= b` ([PIT mutators](https://pitest.org/quickstart/mutators/)).
- [inference] If that mutant survives, either no test uses equal values of `a` and `b`, or a test does and never checks the result that differs. Write the test that fails on the mutant and passes on the real code.
- [doc] Not every mutant behaves differently from the original code. PIT calls the ones that do not equivalent mutations ([PIT basic concepts](https://pitest.org/quickstart/basic_concepts/)).
- [doc] Stryker has no definitive way to find equivalent mutants. Its docs say to find them by hand, then rewrite the code or accept a score below 100% ([equivalent mutants](https://stryker-mutator.io/docs/mutation-testing-elements/equivalent-mutants/)).
- [inference] No test can kill an equivalent mutant, so a survivor is a question and not always a gap. Sort each one into a missing test to write, an equivalent mutant to note and leave, or unneeded code to delete.

### Or write one property test

- [inference] If one function has a slow but obvious implementation, write that version in the test file and assert that both give the same answer. This example checks a fast `unique` function against a slow one.

```ts
import fc from "fast-check";
import { expect, test } from "vitest";
import { unique } from "./unique.ts";

const slowUnique = (xs: number[]) => xs.filter((x, i) => xs.indexOf(x) === i);

test("unique agrees with the slow version", () => {
  fc.assert(
    fc.property(fc.array(fc.integer()), (xs) => {
      expect(unique(xs)).toEqual(slowUnique(xs));
    }),
  );
});
```

- [skill] The testing skill warns that a test can prove nothing when the code under test computes the expected value ([principle-test-behavior-not-implementation](https://github.com/cursor/plugins/blob/main/pstack/skills/principle-test-behavior-not-implementation/SKILL.md)).
- [inference] For that reason, the reference must not call the module or share a helper with it.
- [doc] fast-check runs 100 inputs per test by default and shrinks a failing input to a small counterexample. A fixed seed makes the run repeatable ([fast-check](https://fast-check.dev/docs/introduction/what-is-property-based-testing/)).

## How to tell it paid off

- [inference] Signal: two counts on the same module, before and after you add tests. The first is the mutation score. The second is the detection rate on a committed list of planted defects. Plant them one at a time, count how many make at least one test fail, and divide by the length of the list.
- [inference] Baseline: both counts at the commit before the first new test, recorded with the tool version and the mutator settings. Commit the list of planted defects before you write any new test, so that the tests are not written to fit it.
- [inference] No effect: the detection rate stays the same, or the score rises only because you excluded files or mutators. If every surviving mutant is equivalent, the module was already well tested, so move to another one.

## Her words

> Integration, and end-to-end tests (less unit tests) [post](https://x.com/poteto/status/2130046873268334977)

> Mutation testing, which checks whether your tests would actually catch a bug [post](https://x.com/poteto/status/2130046873268334977)

## In this Lab

- [lab] The [Spring Sandbox](../../spring-sandbox/README.md) is the Lab's baseline for this layer. Its [JUnit tests](../../spring-sandbox/src/test/java/lab/springsandbox) cover one domain class directly and one endpoint through MockMvc. A separate [ArchUnit rule](../../spring-sandbox/src/archunit/java/lab/springsandbox/ArchitectureTest.java) and Checkstyle run as their own stages.
- [lab] The [TypeScript Sandbox](../../ts-sandbox/README.md) has [vitest tests](../../ts-sandbox/test) that call its functions, send requests to its HTTP server and start the real process. Its lint is typescript-eslint's `recommended` set.
- [lab] Neither build file, [build.gradle](../../spring-sandbox/build.gradle) or [package.json](../../ts-sandbox/package.json), declares a mutation testing or property testing tool.
- [lab] Each Sandbox has a planted-defects script, [one for Spring](../../spring-sandbox/planted-defects) and [one for TypeScript](../../ts-sandbox/scripts/planted-defects.mjs). The script plants one defect per case in a temporary copy and checks that the expected stage fails.
- [inference] For the test stage, the planted defect is a test that always fails. That proves that the stage reports a failing test. It does not show that the tests would catch a fault in the service.
- [lab] [Goal #256](https://github.com/travism26/harness-lab/issues/256) asked for a check that flags pull requests that weaken assertions. [factory/test_weakening.py](../../../factory/test_weakening.py) reads a saved diff and lists removed or loosened asserts, deleted tests, new skip and xfail marks, and removed `pytest.raises` calls. It reads Python tests only, it reports without blocking, and Review and CI do not call it.

## Spring and React/TypeScript

- [doc] Spring, mutation testing: PIT works with Ant, Maven and Gradle. Arcmutate, which the page calls the "Pro Version", comes from the same team and adds support for Spring and Kotlin ([PIT](https://pitest.org/)).
- [doc] Spring, integration tests: the test pyramid article tests a Spring Boot service. It uses `@DataJpaTest` for the database, WireMock for a remote API, and REST-assured for end-to-end calls ([The Practical Test Pyramid](https://martinfowler.com/articles/practical-test-pyramid.html)).
- [doc] Java, property tests: jqwik runs on the JUnit platform and tries 1000 sets of inputs per property by default. Its guide has an anti-AI usage clause. The project says that it is not meant for AI coding agents, and every run prints a message to stdout that is aimed at them ([jqwik user guide](https://jqwik.net/docs/current/user-guide.html)).
- [inference] If agents run your Java tests, do not adopt jqwik. A JUnit test that loops over inputs from a seeded `java.util.Random` and compares the module with a reference covers the first step without it. Print the seed and the input when it fails.
- [doc] React/TypeScript, mutation testing: StrykerJS supports most JavaScript projects, including TypeScript and React ([StrykerJS](https://stryker-mutator.io/docs/stryker-js/introduction/)).
- [doc] React/TypeScript, property tests: fast-check works with Vitest, Jest, Mocha and other test runners ([fast-check](https://fast-check.dev/)).
- [doc] Both stacks, contract tests: Pact applies wherever two services communicate, such as an API client and a web front end. The consumer's tests generate the contract ([Pact](https://docs.pact.io/)). It can be used with JVM languages and JavaScript ([The Practical Test Pyramid](https://martinfowler.com/articles/practical-test-pyramid.html)).
