# Results

Measured in one session on a CI runner. Counts, not rates: six corpus rows are anecdotes.

## Before

- Base commit (`git merge-base HEAD origin/main`): `a0886ae895f9901aa60138206a3c5eb032e462d8`
- `java -version`: openjdk version "25.0.5.1" 2026-11-17 LTS (Temurin-25.0.5.1+2)
- `./gradlew --version`: Gradle 9.9.2, Kotlin 2.4.21, Groovy 4.0.33, launcher JVM 25.0.5.1
- `measure defects`:

| id | class | caught | first failing stage |
| --- | --- | --- | --- |
| S-C1 | control | yes | test |
| S-C2 | control | yes | test |
| S-C3 | control | yes | test |
| S-T1 | target | no | - |
| S-T2 | target | no | - |
| S-T3 | target | no | - |

- Five `./check --json` runs, wall seconds: 9.0, 8.9, 8.8, 9.1, 8.7. Median 8.9, range 8.7 to 9.1 (warm Gradle daemon and caches).
- `./planted-defects`: ok on every row (five rows).
- Mutation score before the new test: 12 of 13 mutants killed. The survivor is the boundary mutant `total < 1` to `total <= 1` in `PassRate.java`, which is S-T1.

## After

The step: PIT 1.31.1 through `info.solidsoft.gradle.pitest:gradle-pitest-plugin:1.19.0` and `pitest-junit5-plugin:1.2.3`, over `lab.springsandbox.domain` and `lab.springsandbox.web`, plus `PassRateBoundaryTest` (one test, `new PassRate(1, 1).percent()` is 100).

- `measure defects`:

| id | class | caught | first failing stage |
| --- | --- | --- | --- |
| S-C1 | control | yes | test |
| S-C2 | control | yes | test |
| S-C3 | control | yes | test |
| S-T1 | target | yes | test |
| S-T2 | target | no | - |
| S-T3 | target | no | - |

- Mutation score: 13 of 13 mutants killed (before: 12 of 13).
- Five `./check --json` runs, wall seconds: 9.0, 8.7, 8.8, 8.7, 8.4. Median 8.7, range 8.4 to 9.0. `./check` still has four Stages and passes all four. `./planted-defects` is ok on every row.
- Surviving mutants not killed: none. PIT generated no mutant for S-T2 (the mutators here do not remove an `L` suffix, and the arithmetic mutants it did generate were already killed) or for S-T3 (it does not mutate annotations), so those two defects are outside its reach, not killed.

## Cost

- `measure pit --runs 5` wall seconds: median 12.6, min 12.5, max 13.2. Each run is `./gradlew pitest --rerun` on a warm daemon.
- New locked dependencies: `info.solidsoft.gradle.pitest:gradle-pitest-plugin:1.19.0` (buildscript classpath), and for the `pitest` configuration `org.pitest:pitest`, `pitest-command-line`, `pitest-entry`, `pitest-html-report` (all 1.31.1), `pitest-junit5-plugin:1.2.3`, `antlr:antlr:2.7.7`, `jopt-simple:4.9`, `stringtemplate:3.2.1`, `commons-lang3:3.18.0`, `commons-text:1.14.0`, and ASM `asm-analysis`, `asm-commons`, `asm-tree` and `asm-util` 9.11.1 (`asm` 9.11.1 also joins the `pitest` configuration).
- Lines added: `build.gradle` 23, `gradle.lockfile` 15 (1 line changed), `buildscript-gradle.lockfile` 1, `README.md` 1, `PassRateBoundaryTest.java` 13.
- Strict locking: PIT coexists with `LockMode.STRICT` and `lockAllConfigurations()`, both unchanged. The one friction: `settings.gradle` lists only Maven Central for plugins. Central has no plugin marker for `info.solidsoft.pitest`, and its newest plugin jar (1.15.0) fails on Gradle 9.9.2 ("Could not get unknown property 'baseDir' for extension 'reporting'"). Version 1.19.0 exists only on the Gradle Plugin Portal, so `build.gradle` adds that repository to the buildscript block and applies the plugin by class path. This widens the Sandbox's registry from one to two. It is locked by coordinates but not by checksum.

## Verdict

Verdict: paid off

All four clauses hold: S-T1, missed before, is caught after (one target of three); every control is caught before and after; `./check` passes four of four Stages and `./planted-defects` is ok on every row; the added check's median is 12.6 seconds, under 60. The prediction held: the baseline caught the three controls and missed the three targets, and PIT reached S-T1 but not S-T2 or S-T3. Two caveats. PIT's reach here is narrow: two of three targets remain uncaught. And the test that killed the survivor is one assertion a person could have written without PIT, so this shows PIT finds that gap, not that it finds gaps nothing else would.
