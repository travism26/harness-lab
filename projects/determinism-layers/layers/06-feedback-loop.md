# Layer 6: The feedback loop

## What it means

- [said] The post calls this layer "what makes all of the above usable by agents". It lists CI gates, hermetic and reproducible builds, sandboxed environments, fast test loops and evals ([post, 2026-12-07](https://x.com/poteto/status/2130046873268334977)).
- [inference] Layers 1 to 5 produce checks. This layer is how an agent gets the results while it works: one command, a fast answer, and the same answer in CI.
- [doc] Bazel's docs say that hermetic builds are insensitive to the software installed on the host machine, depend on specific versions of tools and libraries, and do not rely on services outside the build environment. The same page says that a hermetic build system always returns the same output for the same source and configuration ([Bazel, hermeticity](https://bazel.build/basics/hermeticity)).
- [doc] A build is reproducible if any party can recreate bit-by-bit identical artifacts from the same source code, build environment and build instructions ([Reproducible Builds, definition](https://reproducible-builds.org/docs/definition/)).
- [inference] This page keeps the two words apart: hermetic is about the inputs, and reproducible is about the output. A build that downloads the newest version of a library has an undeclared input, so it is not hermetic, even if two runs today give identical files. A build that writes the current time into a jar is not reproducible, even if every library is pinned.
- [said] The talk also gives agents a way to run the app. A "feature map" lists the app's features from the user's point of view, and agents reuse a custom CLI to drive the app. The talk says that this cuts token use and that the CLI can be tested ([talk](https://www.youtube.com/watch?v=O_zcc6Xl12g)).

## Why it makes agent output more predictable

- [skill] The `correct` skill tells its agent to run the same command locally and in CI ([correct](https://github.com/cursor/plugins/blob/main/pstack/skills/correct/SKILL.md)).
- [inference] An agent can act only on a result that it sees. If a check runs only in CI, the agent may finish before the result exists, and a person has to bring the failure back.
- [inference] Speed and stability matter for the same reason. A slow check tends to run less often, so each failure has more changes behind it. A flaky check can report correct code as broken, and the agent may then change code that was right.
- [said] The talk warns about the order of work. If the inner coding loop produces slop, then "automating that loop just produces more slop" ([talk](https://www.youtube.com/watch?v=O_zcc6Xl12g)).
- [inference] We read the inner loop as one agent, one change and one check command. Make that work before you start agents on a schedule. The post, the talk and the skill give no measurement of the effect.

## Greenfield and brownfield

- [inference] In a new codebase, add the check command, the lockfile and the CI step in the first commit. Each later check is then one more line in a script.
- [inference] In an existing codebase, the checks often exist in several places: some in the CI configuration, some in the README, some only in an IDE. The first job is to move them into one script, not to add new ones.
- [inference] Her post, her talk and the `correct` skill do not say how fast the checks must be, how to make a legacy build hermetic, or what an eval set for code changes looks like. The lines below fill those gaps.
- [doc] **Speed.** Martin Fowler writes that the Extreme Programming guideline of a ten-minute build is within reason for most projects ([Continuous Integration](https://martinfowler.com/articles/continuousIntegration.html)).
- [inference] That guideline is about people, and we found none for agents. Work out your own: multiply the time of one run by the number of runs in one task. Eight runs of ten minutes are 80 minutes of waiting. If your agent has a time limit for one command, stay under it.
- [inference] **A legacy build.** Do not start by replacing the build tool. Pin the version of the build tool, commit a lockfile, and install only what the lockfile names. The last section gives the commands for Gradle and npm. These steps fix tool and library versions. They do not fix the JDK or Node version, the operating system, environment variables, the clock or a shared database.
- [doc] To find the inputs that are left, Bazel's page suggests a build in a Docker container that holds only the checked-out source and an explicit list of tools. A hidden dependency then shows up as an error. The page also says that if you run a build step twice and the file hashes differ, the build is not reproducible ([Bazel, hermeticity](https://bazel.build/basics/hermeticity)).
- [inference] Your first target can be smaller: one commit gets the same pass or fail on a laptop, in the agent's sandbox and in CI.
- [inference] **Sandboxed environments.** The post names them and does not describe one. We read it as a disposable container or machine with no production credentials, where two agents do not share a port or a database.
- [doc] **Evals.** Each task in SWE-bench, a public benchmark, holds a repository, a base commit, a problem statement, a reference patch, a test patch and two lists of tests, `FAIL_TO_PASS` and `PASS_TO_PASS` ([SWE-bench datasets](https://www.swebench.com/SWE-bench/guides/datasets/)).
- [inference] You can build a small set in that shape from your own merged pull requests. It tests the agent and its instructions, while the check command tests one change. Layer 7, agent judgment, covers how to test whether instructions help.

## Cheapest first step in an existing codebase

1. [inference] List every command that CI runs to judge a change, and every command that the README tells people to run first.
2. [inference] Put them in one executable script at the root, such as `./check`. Run every check even after one fails, so that the agent sees all the failures at once. Exit non-zero if any check failed. Name the script in the README and in your agent's instruction file.
3. [inference] Make CI call that script instead of its own list of commands. Then break one thing on purpose, and confirm that the script fails locally and in CI.

```bash
#!/usr/bin/env bash
set -uo pipefail # no -e, because the later checks must still run
cd "$(dirname "$0")" || exit 1
failed=0
run() {
	echo "==> $*"
	"$@" || { echo "FAILED: $*"; failed=1; }
}
npm ci || exit 1 # no later check can run without the packages
run npx --no -- tsc --noEmit
run npx --no -- eslint .
run npx --no -- vitest run
exit "$failed"
```

```yaml
# GitHub Actions steps. Install the pinned JDK or Node version between these two.
- uses: actions/checkout@v7
- run: ./check
```

- [inference] In a Gradle project, replace the `npm ci` line and the three `run` lines with `run ./gradlew check --continue`. With `--continue`, Gradle still runs the tasks that do not depend on the failed one.
- [inference] **Slow checks.** Time each check before you move any. If the total is over your limit, put the slowest suites in a second script that CI also runs and that anybody can run locally. During an edit, an agent can run only the affected tests. That selection can miss a test, so it still runs `./check` before it pushes.
- [doc] Fowler describes that split as a fast commit build and a slower second stage. When the second stage finds a bug, he wants a new test in the commit build where that is possible ([Continuous Integration](https://martinfowler.com/articles/continuousIntegration.html)).
- [doc] **Flaky tests.** A Google post defines a flaky result as a test that both passes and fails with the same code. It says that reporting a failure only after three failures in a row reduces false alarms, but encourages developers to ignore flakiness. Quarantine takes the test off the critical path, and it can mask a real bug ([Flaky Tests at Google](https://testing.googleblog.com/2016/05/flaky-tests-at-google-and-how-we.html)).
- [doc] Fowler advises a separate suite for such tests, with a limit on how many it may hold or how long a test may stay there ([Eradicating Non-Determinism in Tests](https://martinfowler.com/articles/nonDeterminism.html)).
- [inference] Do not hide a retry inside `./check`, because it removes the number you need to see. Do not let an agent quarantine a test that its own change broke.

```bash
# 20 runs at one commit that is known to pass. Each line: exit code, seconds.
for i in $(seq 20); do
	start=$SECONDS
	./check >/dev/null 2>&1
	echo "$? $((SECONDS - start))"
done | sort -n -k2
```

- [inference] Gradle skips a task when its inputs have not changed, so 20 passing runs may contain one real test run. Add `--rerun-tasks` to the Gradle line for this measurement.

## How to tell it paid off

- [inference] Signal: three numbers for `./check`. Wall time is the time from start to exit: take the median of the 20 runs, with the fastest and the slowest. Flake rate is the number of failed runs divided by 20, at a commit that is known to pass. Local reproduction is a share: take the last 20 failed CI runs, run the command once on a developer's machine at the exact commit that each one tested, and divide the number that fail in the same check by 20.
- [inference] Baseline: the same three numbers before CI calls the script. If no single command exists yet, run the README's commands one after another and measure those. Record the number of tests too, because the time also falls when somebody removes tests.
- [inference] No effect: CI still fails on something that the script does not run, the wall time grows until people and agents skip the command, or the quarantine suite grows. Twenty clean runs do not prove a flake rate of zero. A command that fails 5% of the time still passes 20 runs in a row about 36% of the time. These numbers describe the loop, and they do not show that agents write better code.

## Her words

> The feedback loop (what makes all of the above usable by agents) ([post, 2026-12-07](https://x.com/poteto/status/2130046873268334977))

> automating that loop just produces more slop and you need to throw more and more and more tokens at the problem, which we all know is very expensive. ([talk](https://www.youtube.com/watch?v=O_zcc6Xl12g))

## In this Lab

- [lab] The root [`check`](../../../check) runs the factory's tests, then ruff and mypy. The [CI workflow](../../../.github/workflows/ci.yml) runs the same `./check` on every pull request and on every push to main. It then runs `projects/<name>/check`, the script that a person runs, for each Project that it selects. The [factory README](../../../docs/factory/README.md) explains the selection.
- [lab] The command is the same, but the machine is not. The [workflow](../../../.github/workflows/ci.yml) uses `ubuntu-latest` and installs uv, plus Go for a Project that has a `go.mod`. It does not install a JDK or Node, and the [TypeScript Sandbox](../../ts-sandbox/README.md) accepts two Node majors for that reason.
- [lab] The root [`check`](../../../check) stops at the first command that fails. The checks of the [Spring Sandbox](../../spring-sandbox/check) and the [TypeScript Sandbox](../../ts-sandbox/check) continue after a failure, except for a Stage that cannot run without the failed one, and they report the time of each Stage.
- [lab] The Spring Sandbox pins the Gradle version and its checksum in the [wrapper properties](../../spring-sandbox/gradle/wrapper/gradle-wrapper.properties). It locks libraries in [`gradle.lockfile`](../../spring-sandbox/gradle.lockfile) and build plugins in [`buildscript-gradle.lockfile`](../../spring-sandbox/buildscript-gradle.lockfile). The TypeScript Sandbox runs `npm ci` from its [`package-lock.json`](../../ts-sandbox/package-lock.json) as the first Stage.
- [inference] Neither Sandbox build is hermetic, because the JDK, Node and the operating system come from the host.
- [lab] The [research record](../../../docs/software-factory/workflows.md) describes the agent workflows that were studied. It records that the review step here reads the diff, and that the factory does not require a verifier that runs the app.

## Spring and React/TypeScript

- [doc] **Spring: Gradle Wrapper** runs a declared Gradle version and downloads it if necessary. Create the wrapper files with `gradle :wrapper`, and commit them. With `distributionSha256Sum` set, the build fails if the downloaded Gradle has a different checksum ([Gradle Wrapper](https://docs.gradle.org/current/userguide/gradle_wrapper.html)).
- [doc] **Spring: Gradle dependency locking.** Turn it on with `dependencyLocking { lockAllConfigurations() }`, run `./gradlew dependencies --write-locks`, and commit `gradle.lockfile`. `LockMode.STRICT` also fails the build when a locked configuration has no lock state ([dependency locking](https://docs.gradle.org/current/userguide/dependency_locking.html)).
- [doc] Three limits apply. `lockAllConfigurations()` does not cover the buildscript's own plugins. Locking should not be used with `-SNAPSHOT` versions. In a multi-project build, the `dependencies` task runs on only one project ([dependency locking](https://docs.gradle.org/current/userguide/dependency_locking.html)).
- [doc] **Spring: Testcontainers** starts databases and message brokers in Docker containers for a test run. Its docs say that sharing such resources between users or CI pipelines makes results non-deterministic ([Testcontainers](https://testcontainers.com/getting-started/)).
- [inference] We read no Maven page, so this page gives no Maven commands. The aims are the same: a pinned Maven version and exact library versions, with no ranges or snapshots.
- [doc] **React/TypeScript: `npm ci`** needs an existing lockfile. It exits with an error when the lockfile does not match `package.json`, removes `node_modules` first, and never writes to either file ([npm ci](https://docs.npmjs.com/cli/v11/commands/npm-ci)).
- [doc] **React/TypeScript: Vitest** has a `--changed` option that runs only the tests affected by the changed files. Its similar `related` command follows imports with a literal path, but not imports with a computed path such as `import(filepath)` ([Vitest CLI](https://vitest.dev/guide/cli)).
