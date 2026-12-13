# Layer 5: Runtime

## What it means

- [said] The post says that this layer checks what actually happens in production. It lists runtime verification, assertions and invariants, then deterministic simulation testing with record and replay, then observability, tracing, feature flags and canary releases ([post, 2026-12-07](https://x.com/poteto/status/2130046873268334977)).
- [inference] An invariant is a rule that must hold every time the code reaches it, such as "a refund is never larger than the amount paid". On this page, runtime verification means that a system checks its own invariants while it runs.
- [said] The talk uses "runtime verification" for something else: "giving your agent a way to run the code for itself", with the debugging tools that developers use ([talk](https://www.youtube.com/watch?v=O_zcc6Xl12g)).
- [inference] That second meaning is an agent's ability to run and observe the app while it works. It belongs to layer 6, the feedback loop, and this page does not cover it.
- [doc] Deterministic simulation testing puts the software in a simulated environment that controls sources of variation such as clocks, thread interleaving and randomness. A bug found there can be reproduced reliably ([Antithesis, deterministic simulation testing](https://antithesis.com/docs/resources/deterministic_simulation_testing/)).
- [inference] Simulation runs before release, although the post's heading is about production.
- [inference] The post does not explain record and replay. We read it as storing the inputs of a real run so that you can run them again.

## Why it makes agent output more predictable

- [said] The post says that most techniques on its list push agent judgment into determinism, which leads to more predictable results ([post, 2026-12-07](https://x.com/poteto/status/2130046873268334977)).
- [doc] Google's SRE Workbook says that test environments are not identical to production and that tests probably do not cover every scenario, so some defects will reach production ([Canarying Releases](https://sre.google/workbook/canarying-releases/)).
- [inference] An invariant check gives the same verdict on the same values, whoever wrote the code. It does not change what an agent writes. It reports a wrong result for an input that no test tried, and it names the rule that broke.
- [inference] The check reports a fault only after the code has run, so it is later than layers 1 to 3. If a type can express the rule, use layer 1, codebase shape. Keep runtime checks for rules that compare two records, two services or two points in time.
- [inference] Neither the post nor the talk gives a measurement for this layer.

## Greenfield and brownfield

- [inference] The post and the talk do not say how to start simulation testing in an ordinary service, what to assert and where, or how to use flags and canary releases. The rest of this page fills those gaps from documentation, two skills that Lauren Tan publishes and our own reasoning.
- [doc] FoundationDB simulates a whole cluster in one single-threaded process, with its network, its disks and machine failures. The simulator is tightly integrated with Flow, the project's own asynchronous runtime for C++ ([FoundationDB](https://apple.github.io/foundationdb/testing.html)).
- [doc] Antithesis describes two ways to do it. The first is to make every nondeterministic component of the system pluggable. Antithesis calls this way "generally impractical for systems already in production". The second is to run ordinary software inside a deterministic hypervisor, with external dependencies mocked or replaced ([Antithesis, deterministic simulation testing](https://antithesis.com/docs/resources/deterministic_simulation_testing/)).
- [inference] Antithesis sells the second way, so read its comparison with that in mind.
- [inference] Simulation needs control over time, the network and randomness. An ordinary Spring or Node service reads the system clock and opens real connections, and so do its libraries. Simulation is therefore not the first step there.
- [inference] In a new service, pass the clock, the random source and the network clients in as parameters from the first commit. In an existing service, do that only in the module you are changing. Its tests can then control time and randomness, even if you never build a simulator.

## Cheapest first step in an existing codebase

- [inference] Pick two invariants that the business already states, for example in a contract or on a help page. Assert each one at the boundary, log each failure with its context, and count how often it fails in staging.
- [skill] On where to check, the boundary skill tells an agent to validate data where it crosses a system boundary, and not to validate it again inside ([principle-boundary-discipline](https://github.com/cursor/plugins/blob/main/pstack/skills/principle-boundary-discipline/SKILL.md)).
- [skill] On what to log, the TypeScript skill prefers structured log entries with enough context to debug from an id ([typescript-best-practices](https://github.com/cursor/plugins/blob/main/pstack/skills/typescript-best-practices/SKILL.md)).
- [inference] Log ids, not whole payloads, because a payload can hold personal data or secrets.
- [inference] Count every check, not only the failures. A count of zero failures looks the same when the invariant holds and when the check never ran.
- [doc] The `always` assertion in Antithesis follows the same rule. The condition must be reached at least once and must hold every time ([Antithesis, asserting correctness](https://antithesis.com/docs/product/writing_tests/assertions/)).

```java
// registry is Micrometer's MeterRegistry, log is an SLF4J Logger.
boolean holds(String invariant, boolean ok, String context) {
	registry.counter("invariant.checks", "invariant", invariant, "held", String.valueOf(ok)).increment();
	if (!ok) log.error("invariant failed: {} {}", invariant, context);
	return ok;
}

// Reject: no money has moved yet.
if (!holds("refund-within-paid", amount <= order.paid() - order.refunded(), "order=" + order.id())) {
	throw new ResponseStatusException(HttpStatus.CONFLICT, "refund is larger than the amount left");
}

// Record and continue: the order is already stored, and the customer still needs to see it.
holds("total-is-sum-of-lines", order.total() == order.lineSum(), "order=" + order.id());
```

```ts
import { metrics } from "@opentelemetry/api";

const checks = metrics.getMeter("invariants").createCounter("invariant.checks");

export function holds(invariant: string, ok: boolean, context: Record<string, unknown>): boolean {
	checks.add(1, { invariant, held: ok });
	if (!ok) console.error(JSON.stringify({ ...context, event: "invariant failed", invariant }));
	return ok;
}
```

### Reject the request, or record and continue

- [inference] Reject when nothing has changed yet and a wrong result would be hard to undo, such as a payment. The caller gets an error and nothing wrong is stored.
- [inference] Record and continue when the wrong value already exists, or when an error page would hurt the user more than the wrong value does.
- [inference] Record first when you are not sure that the invariant is true, because old data often breaks it. Read the failures from staging, correct the invariant or the data, and then switch to reject.
- [inference] A check before a write does not stop two requests that run at the same time. Keep the transaction or the database constraint as well.

### Next: a feature flag or a canary release

- [doc] A feature flag changes behavior at run time without a deployment, and it can expose a new feature to a small group of users first. OpenFeature is one API for flags that connects to the flag system you choose ([OpenFeature](https://openfeature.dev/docs/reference/intro)).
- [doc] A canary release is a partial, time-limited deployment that you compare with the rest of the service, which is the control. The SRE Workbook advises separate metrics for the two groups and only one canary at a time ([Canarying Releases](https://sre.google/workbook/canarying-releases/)).
- [inference] Compare the share of failed checks for each invariant between the canary and the control. Judge rejected requests separately, because a client can cause them with a bad request.

## How to tell it paid off

- [inference] Signal: two numbers. The first is how many faults that broke an invariant were caught before release, out of all such faults found in the period. The second is the time from the deployment that introduced a regression to its detection, by a failed check or by a person.
- [inference] Baseline: the same two numbers for the last five bugs that broke a rule the business states, or for as many as you can find. Take the deployment time from the deployment log and the time of the first report from the issue tracker. Do this before you add the first check.
- [inference] No effect: people still report these faults before a check does, every failure is a bad request from a client, or the number of checks is zero. More failures in the first weeks are not a bad result, because the checks also find old faults.

## Her words

> Runtime (checks what actually happens in production) ([post, 2026-12-07](https://x.com/poteto/status/2130046873268334977))

> Deterministic simulation testing (FoundationDB and Antithesis do this), record and replay ([post, 2026-12-07](https://x.com/poteto/status/2130046873268334977))

## In this Lab

- [lab] In the Spring Sandbox, the [`PassRate`](../../spring-sandbox/src/main/java/lab/springsandbox/domain/PassRate.java) constructor throws when the total is below 1 or the passed count is outside 0 to the total. The [controller](../../spring-sandbox/src/main/java/lab/springsandbox/web/PassRateController.java) turns that into a 400. Its handler neither logs nor counts the failure.
- [lab] In the TypeScript Sandbox, [`server.ts`](../../ts-sandbox/src/server.ts) parses the body as `unknown` and rejects invalid JSON or an unknown status with a 400, and a body over 64 KiB with a 413. It does not log or count those either.
- [lab] The AI gateway has one example of each choice. It [refuses to start](../../ai-gateway/cmd/gateway/main.go) on a listen address other than `127.0.0.1` or `::1`. When it [cannot append a record](../../ai-gateway/internal/gateway/gateway.go) after the reply is sent, it logs that and continues.
- [lab] Its [audit file](../../ai-gateway/README.md) gets one record per call, with the status, the latency and the raw bodies. That is observation, not an invariant check, and the raw bodies are why the file stays private.
- [lab] Neither [build.gradle](../../spring-sandbox/build.gradle) nor [package.json](../../ts-sandbox/package.json) declares a metrics, feature flag or simulation library.

## Spring and React/TypeScript

- [doc] Spring: Actuator auto-configures Micrometer, and you inject `MeterRegistry` to add your own metrics. The `/actuator/metrics` endpoint filters by tag with `?tag=KEY:VALUE`. It is not available by default and must be exposed ([Spring Boot metrics](https://docs.spring.io/spring-boot/reference/actuator/metrics.html)).
- [doc] Java: the `assert` statement is disabled at run time by default. Oracle's Java 8 guide also says not to use it to check the arguments of public methods ([Programming With Assertions](https://docs.oracle.com/javase/8/docs/technotes/guides/language/assert.html)).
- [inference] For a production invariant, use an `if` statement as in the example above, not `assert`.
- [doc] Node: initialize the OpenTelemetry SDK before any other module loads. Otherwise the API uses a no-op implementation and the counter produces no data ([OpenTelemetry JavaScript](https://opentelemetry.io/docs/languages/js/instrumentation/)).
- [doc] Both stacks: OpenTelemetry's SDK tracks at most 2000 attribute combinations per metric by default. Above that limit it adds new combinations to one overflow data point, so a count filtered by one attribute comes out too low ([OpenTelemetry metrics](https://opentelemetry.io/docs/concepts/signals/metrics/)).
- [inference] So put the invariant's name on the counter, and put the order id only in the log entry.
- [inference] React: the boundary is the code that reads an API response. `console.error` stays in the user's browser, so send a failed check to your own backend.
- [said] React: the talk mentions Bombadil, under property-based testing for UIs ([talk](https://www.youtube.com/watch?v=O_zcc6Xl12g)).
- [inference] [Bombadil](https://github.com/antithesishq/bombadil) therefore belongs to layer 3, testing. It is not a check in production.
