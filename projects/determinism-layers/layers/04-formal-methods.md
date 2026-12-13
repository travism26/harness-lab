# Layer 4: Formal methods

## What it means

- [said] The post names three things in this layer: model checking with TLA+, proof assistants such as Lean or Coq, and SMT solvers such as Z3 with design by contract ([post, 2026-12-07](https://x.com/poteto/status/2130046873268334977)).
- [doc] A TLA+ specification describes a system and what it can do. A model checker such as TLC generates the possible behaviors and checks your properties in each one. If a property fails, it returns the steps that reproduce the failure ([Learn TLA+, conceptual overview](https://learntla.com/intro/conceptual-overview.html)).
- [doc] An invariant is a property that must be true in every state of every behavior, such as "no account can overdraft" ([Learn TLA+, conceptual overview](https://learntla.com/intro/conceptual-overview.html)).
- [doc] Lean is a programming language and a proof assistant. One proof covers every input a function could receive, and you write it in the same language as the program ([Lean](https://lean-lang.org/)).
- [doc] Z3 checks whether logical formulas can be satisfied. Its guide calls it a low-level tool that is best used as a component inside other tools ([Z3 guide](https://microsoft.github.io/z3guide/docs/logic/intro/)).
- [doc] In design by contract, a method has preconditions that must be true when it is called and postconditions that must be true after it succeeds. A class has invariants that must be true about each instance ([Java assertions guide](https://docs.oracle.com/javase/8/docs/technotes/guides/language/assert.html)).
- [inference] The post names Z3 and design by contract without an example, and the talk does not mention them. This page gives them one line each and puts the first step on TLA+.

## Why it makes agent output more predictable

- [said] The post describes this layer as one that proves behavior on all inputs ([post, 2026-12-07](https://x.com/poteto/status/2130046873268334977)).
- [doc] For TLA+, that needs two limits. First, TLC cannot check an infinite number of behaviors, so you give it bounds, and an error may appear only with larger values ([Learn TLA+, conceptual overview](https://learntla.com/intro/conceptual-overview.html)).
- [doc] Second, TLA+ tests designs and not code. It has no built-in way to check a design against the code ([Learn TLA+, FAQ](https://learntla.com/intro/faq.html)).
- [said] The talk says that formal verification can help you see whether your agents understand your intent and goals ([talk](https://www.youtube.com/watch?v=O_zcc6Xl12g)).
- [inference] A model gives the same verdict on the same design every time, whoever proposed the design. An agent can still write code that differs from a correct design, so this layer does not replace layer 3, testing.
- [inference] Of the seven layers, this one has the weakest public evidence in Lauren Tan's material, and we judge its cost to be the highest. You learn a new language, and you maintain a second description of the system. Treat the layer as unmeasured.
- [said] Her evidence is that the team has found "quite a few bugs" this way and is "still experimenting" ([talk](https://www.youtube.com/watch?v=O_zcc6Xl12g)).
- [inference] She gives no hours, no count of bugs and no comparison with another method.

## Greenfield and brownfield

- [inference] Her post, talk and replies do not say when this layer pays off, or what a team with an existing codebase should model first. The lines below are our fill.
- [doc] The author of Learn TLA+ says that TLA+ is not the best investment for a team that does not test yet ([Learn TLA+, FAQ](https://learntla.com/intro/faq.html)).
- [doc] The FAQ recommends it for concurrent and distributed systems, and for systems that span more than one codebase. It lists numerical code, string handling and real-time limits as weak spots ([Learn TLA+, FAQ](https://learntla.com/intro/faq.html)).
- [inference] In a greenfield codebase, write the model before the code, while the design is still cheap to change.
- [inference] In a brownfield codebase, the design may exist only in the code. You have to work it out first, and you can get it wrong. Start where an incident already gives you a known answer to test the model against.
- [doc] A paper from Amazon Web Services reports that engineers there learned TLA+ from scratch and got useful results in two to three weeks. It describes large distributed systems, and its authors are the engineers who adopted the method ([Use of Formal Methods at Amazon Web Services, 2014](https://lamport.azurewebsites.net/tla/formal-methods-amazon.pdf)).

## Cheapest first step in an existing codebase

- [inference] Write one small TLA+ model of one state machine that has had an incident, and check one invariant with TLC. Good candidates are a retry or idempotency flow, an order or payment with several steps, and a lock or ordering rule.
- [doc] The Amazon paper describes one engineer's first specification, which covered an algorithm with a known bug. Learning TLA+ and writing it took two weeks. TLC found the bug in seconds. It then showed that the fix the team had already reviewed still failed, by a different path ([Use of Formal Methods at Amazon Web Services, 2014](https://lamport.azurewebsites.net/tla/formal-methods-amazon.pdf)).

1. [inference] Write the invariant as one plain sentence. Example: a payment request is charged at most once, even if the client sends it twice.
2. [inference] List the steps that the code does not do as one atomic unit. Here they are: check whether the request was seen, charge the card, record the request as seen.
3. [inference] Write one TLA+ action per step, and let two copies of the request run at the same time.
4. [inference] Run TLC on the design as it is today. It should find the incident: both copies pass the check before either one records it. If it does not, the model is missing a step, so fix the model before you trust it.
5. [inference] Change the model to the proposed fix, such as recording the request in the same step as the check. Run TLC again, then ask what happens if the process stops between that step and the charge.
6. [inference] Turn each counterexample into a test of the real code, and write down the hours you spent.

- [doc] Learn TLA+ has a complete specification with the same kind of race. Two bank transfers both pass a balance check before either one withdraws the money ([Learn TLA+, conceptual overview](https://learntla.com/intro/conceptual-overview.html)).
- [doc] TLC runs on Java. The command is `java -jar tla2tools.jar -config configfile.cfg specfile.tla` ([Learn TLA+, beyond the Toolbox](https://learntla.com/topics/cli.html)).

### Keep the model in step with the code

- [said] Lauren Tan says that keeping the specifications in sync with the code is still difficult ([reply, 2026-12-07](https://x.com/poteto/status/2130051332526489634)).
- [skill] Her verification skill tells an agent to record which files and functions each check covers, and the commit at which someone last confirmed the match. It also asks to see each property fail on a broken variant of the code ([create-formal-verification-skill](https://github.com/cursor/plugins/blob/main/pstack/skills/create-formal-verification-skill/SKILL.md)).
- [skill] The `statechart` skill says to replay each bug path from the model against the real code. If the bug does not occur there, treat the model as wrong until you prove otherwise ([statechart](https://github.com/cursor/plugins/blob/main/pstack/skills/statechart/SKILL.md)).
- [inference] You can do the first part with no new tool. Put the commit and the file paths in a comment at the top of the model, and compare them with `git log <commit>.. -- <paths>` when you review a change.

## How to tell it paid off

- [inference] Signal: the number of counterexamples that were real bugs and that review and tests had missed, next to the hours spent to write and maintain the model. Also note whether the modeled files changed within three months without an update to the model.
- [inference] Baseline: the incidents and bugs recorded for that one flow in the 12 months before the model, with the hours spent on them. Neither the post nor the talk gives a figure to compare with.
- [inference] No effect: TLC finds only the bug you already knew, or the counterexamples do not occur in the real code, or nobody updates the model when the code changes. One model on one flow is a small sample, so it can tell you whether to write a second one and no more.

## Her words

> it's still difficult to keep them in sync with the actual code, but it has helped find and fix distributed system bugs ([reply, 2026-12-07](https://x.com/poteto/status/2130051332526489634))

> not a silver bullet and we're treating it as another tool, another layer ([talk](https://www.youtube.com/watch?v=O_zcc6Xl12g))

## In this Lab

- [lab] The Lab has no TLA+ model, no Lean proof and no SMT solver. The nearest thing to a contract is the constructor of [`PassRate`](../../spring-sandbox/src/main/java/lab/springsandbox/domain/PassRate.java) in the Spring Sandbox. It throws when the total is below 1 or the passed count is outside 0 to the total.
- [lab] The factory has rules that a model could state as invariants. Two examples are one Ticket at a time, and a stop after two rework rounds that Review and the CI gate count together. They are enforced in code and workflow settings, and the [factory README](../../../docs/factory/README.md) lists where.

## Spring and React/TypeScript

- [inference] TLA+ models a design, so the same model serves both stacks. What differs is the flow you pick.
- [inference] Spring: look at a `@Transactional` method that also calls a remote service, a message listener that can receive the same message twice, and a scheduled job that runs on more than one instance.
- [inference] React/TypeScript: look at optimistic updates that can arrive out of order, a token refresh that several requests trigger at once, and a form that can be submitted twice.
- [doc] Java contracts: the language has no full design-by-contract feature, but `assert` supports an informal style. Assertions are disabled by default at run time. The guide says to check the arguments of a public method with an exception instead ([Java assertions guide](https://docs.oracle.com/javase/8/docs/technotes/guides/language/assert.html)).
- [doc] Z3 has Java bindings, and a WebAssembly build with TypeScript types is published on npm as `z3-solver` ([Z3 README](https://github.com/Z3Prover/z3)).
- [inference] Leave Z3 and Lean until you have a specific question for them, such as whether two pricing rules can both apply to one order. Neither is a first step for a web application.
