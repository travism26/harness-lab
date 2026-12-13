# Layer 7: Agent judgment

## What it means

- [said] The post puts rules, skills, prompts and code review in this layer, and only for things that no tool in the other layers can decide ([post, 2026-12-07](https://x.com/poteto/status/2130046873268334977)).
- [said] It calls that part "a tiny sliver", and says that rules and skills need evals to confirm that they improve outcomes ([post, 2026-12-07](https://x.com/poteto/status/2130046873268334977)).
- [doc] Claude Code's docs say that Claude treats a CLAUDE.md file as context, not as enforced configuration. Claude tries to follow it, with no guarantee of strict compliance ([Claude Code memory](https://code.claude.com/docs/en/memory)).
- [skill] The `correct` skill writes docs and agent rules last, and only for judgment calls, because nothing fails when an agent skips them ([correct](https://github.com/cursor/plugins/blob/main/pstack/skills/correct/SKILL.md)).

### What is left for a reviewer

- [said] The talk says that each correction turned into a check leaves less to look for in code review. The review it describes now looks mainly at evidence, such as videos, screenshots and diagrams ([talk](https://www.youtube.com/watch?v=O_zcc6Xl12g)).
- [doc] Google's review guide calls the overall design of a change the most important thing to cover. It also asks whether the code is more complex than it should be, and says that a human must ensure that tests are valid ([Google's review guide](https://google.github.io/eng-practices/review/reviewer/looking-for.html)).
- [inference] Formatting, types, import direction and failing tests should not reach a reviewer once layers 1 to 6 decide them. These questions still do. Is this the right change to make? Does it fit the design? Is it more general than the problem needs? Do the tests check the behavior you asked for, or did someone weaken them to make them pass? Does the change edit a check or an instruction file, and why?
- [doc] Anthropic's article on agent evals lists model-based graders as non-deterministic, and says that they need calibration with human graders ([Demystifying evals for AI agents](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents)).
- [inference] A model reviewer is therefore judgment too, even when it runs on every pull request. Do not count its approval as a check.

## Why it makes agent output more predictable

- [inference] Alone, this layer is the least predictable of the seven. It helps by getting smaller. A claim that becomes a check gets the same verdict on every run, and a shorter text is easier to keep correct.
- [doc] Claude Code's docs say that longer CLAUDE.md files use more context and reduce adherence. They set a target of under 200 lines per file ([Claude Code memory](https://code.claude.com/docs/en/memory)).
- [said] Lauren Tan goes further. She increasingly feels that most, if not all, unstructured text in a codebase is a liability, and says that evals may show that it hurts model performance ([post, 2026-12-03](https://x.com/poteto/status/2128593148456898836)).
- [inference] Neither page gives a number for this. Treat both as claims to test on your own repository.

## Greenfield and brownfield

- [inference] Lauren Tan's posts on rules and skills do not separate new codebases from old ones, so the advice here is ours. In a new codebase, start with an almost empty instruction file. Add a line only when the same mistake has happened twice and you cannot write a check for it.
- [doc] Claude Code's docs also act on the second occurrence, but their answer is to add the line to CLAUDE.md ([Claude Code memory](https://code.claude.com/docs/en/memory)).
- [skill] The `correct` skill tries architecture, types, a lint and a test first ([correct](https://github.com/cursor/plugins/blob/main/pstack/skills/correct/SKILL.md)).
- [inference] In an old codebase, the text is already there and some of it is out of date. Look for contradictions before you look for length.
- [doc] When two instructions contradict each other, Claude may pick one arbitrarily ([Claude Code memory](https://code.claude.com/docs/en/memory)).
- [skill] The `no-prose` skill tells its agent to keep operational, risk and policy rules until real code enforces them and passes verification ([no-prose](https://github.com/cursor/plugins/blob/main/pstack/skills/no-prose/SKILL.md)).

## Cheapest first step in an existing codebase

- [said] Lauren Tan's audit prompt has four steps. Inventory the text and classify each claim, move enforceable claims into checks, run a blinded ablation on the text that is left, and report ([audit prompt, 2026-12-03](https://x.com/poteto/status/2128595523787431957)).
- [inference] Do only the first step now. It needs no model, it changes nothing, and it gives you a byte count to compare with later.

1. [inference] List the tracked instruction files with their sizes. Run this at the repository root, on a clean checkout.

```bash
git ls-files -z -- \
  ':(glob)**/CLAUDE.md' ':(glob)**/AGENTS.md' ':(glob)**/SKILL.md' \
  ':(glob)**/.claude/*/**/*.md' ':(glob)**/.cursor/rules/**' \
  .github/copilot-instructions.md \
  | xargs -0 wc -c | sort -n
```

2. [inference] Correct the list by hand. Remove test fixtures that only look like instruction files, and count a symlinked file once. Add the files of any other agent tool you use, and each document that an instruction file tells the agent to read.
3. [inference] Split each file into claims. The prompt does not define a claim. We use one instruction that an agent can follow or break on its own.
4. [said] Put each claim in one of three classes: it restates code or types, it is mechanically enforceable, or it is irreducible judgment ([audit prompt, 2026-12-03](https://x.com/poteto/status/2128595523787431957)).
5. [inference] Next to each claim in the first two classes, write the file that already says it or the check that could enforce it. Stop there.

- [inference] Bytes are not tokens. A token count depends on the model, and some files load only when they are needed. The byte count compares your repository with itself, and any machine can repeat it.
- [doc] For example, the sample on the AGENTS.md site has three code style lines: "TypeScript strict mode", "Single quotes, no semicolons" and "Use functional patterns where possible" ([AGENTS.md](https://agents.md/)).
- [inference] In a project with `strict` in `tsconfig.json`, the first line restates code. The second is mechanically enforceable, by a formatter. The third is irreducible judgment.
- [skill] `no-prose` deletes claims that restate package scripts ([no-prose](https://github.com/cursor/plugins/blob/main/pstack/skills/no-prose/SKILL.md)).
- [doc] Claude Code's docs list build commands among the facts to keep in CLAUDE.md ([Claude Code memory](https://code.claude.com/docs/en/memory)).
- [inference] Those two sources disagree, and neither gives a measurement. We would keep the one command that runs every check, and delete any list that an agent can read from a file.

### The ablation is a procedure, not a result

- [inference] An ablation removes part of the text and compares the agent's work with and without it. Blinded means that the judge does not know which version produced the work.
- [said] The prompt compares three conditions: all the text, domain-only instructions, and minimal root instructions. It asks for one or two real tasks, three fresh runs per condition, and a prune rule written before the first run ([audit prompt, 2026-12-03](https://x.com/poteto/status/2128595523787431957)).
- [skill] `no-prose` has the same method with more safeguards. For example, each new check must fail on a real violation before the text goes, and the judge model comes from another vendor ([no-prose](https://github.com/cursor/plugins/blob/main/pstack/skills/no-prose/SKILL.md)).
- [inference] Neither one publishes a result or explains why one or two tasks would be enough. Nothing in them shows that a finding on one model holds for another, so repeat the ablation when you change the model.
- [inference] Three runs on one or two tasks cannot separate a small effect from the normal difference between runs. Suppose the text makes no difference. On one task, all three runs of one version still beat all three runs of the other about one time in ten, by luck alone.
- [doc] Anthropic's article suggests 20 to 50 simple tasks from real failures as a start. It says that small samples are enough while each change has a large effect, and that smaller effects may need larger evals ([Demystifying evals for AI agents](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents)).

## How to tell it paid off

- [inference] Signal: two numbers on the corrected file list. The first is the total bytes, before and after. The second is the enforced share. Take the claims you classed as mechanically enforceable at the baseline, count those that a named check now enforces, and divide by how many there were. Count a claim only after its check has failed on a real or planted violation.
- [inference] Baseline: both numbers at one fixed commit, before the first edit. Save the commit, the command, the file list and the classified claims. Do not change that claim list later, because the share divides by it. Keep it out of the files you are counting.
- [inference] No effect: the bytes fall only because text moved elsewhere, such as into an imported file, a document outside the list or a longer prompt. To find out, write down where each removed claim went. If the enforced share does not rise, no rule became a check. Both numbers describe the text, and neither shows that agents write better code.

## Her words

> Rules, skills, prompts, and code review, only for things no tool above can decide ([post, 2026-12-07](https://x.com/poteto/status/2130046873268334977))

> increasingly feel like most if not all of the unstructured text you have in your codebase is a liability ([post, 2026-12-03](https://x.com/poteto/status/2128593148456898836))

> in a way i think of rules and skills as temporary bugfixes for model behavior ([reply, 2026-12-07](https://x.com/poteto/status/2130075631274623336))

## In this Lab

- [lab] The factory's [Review](../../../docs/factory/README.md) is a model that reads each pull request from a branch of this repository with read-only tools. [Its code](../../../factory/review_pr.py) lets two kinds of finding block: a requirement of the Ticket that is missing, and one that is implemented wrongly. Scope creep, open questions and every finding about the repository's standards are reported and block nothing.
- [lab] A block sends a factory draft back for rework, at most twice, and sets a failing commit status. The [setup guide](../../../docs/factory/setup.md) says that the status stops no merge until the owner adds a ruleset that requires it. The factory App has no permission to merge, so a person does it.
- [lab] The [root CLAUDE.md](../../../CLAUDE.md) is short and sends the agent to [CODING_STANDARDS.md](../../../CODING_STANDARDS.md) and to files in `docs/agents/`. A count of CLAUDE.md files alone would miss those.
- [lab] Two rules run as [hooks](../../../.claude/README.md). One refuses shell commands and commits that contain secret-shaped values. The other can hold a session open until a check has passed, and it is off by default.
- [lab] [Goal #279](https://github.com/travism26/harness-lab/issues/279) is closed. It left a [scan of the Lab's agent setup](../../harness/config-audit/README.md), made with a pinned scanner and no model. The scan looks for security and autonomy risks. It does not classify claims or count bytes.
- [lab] [Goal #296](https://github.com/travism26/harness-lab/issues/296) is open, and nothing from it is on `main`. It asks for a scan, with no model, that reports patterns such as uppercase "MUST" and "double-check your work" in instruction files.

## Spring and React/TypeScript

- [doc] Both stacks: a file in `.claude/rules/` with a `paths` field loads only when Claude works with matching files, such as `src/api/**/*.ts`. Splitting a file with `@path` imports does not reduce context, because the imported files load with it ([Claude Code memory](https://code.claude.com/docs/en/memory)).
- [doc] Both stacks in one repository: AGENTS.md files can be nested, and the one closest to the edited file wins ([AGENTS.md](https://agents.md/)). By default, Claude Code reads AGENTS.md only when there is no CLAUDE.md in the working directory or above it ([Claude Code memory](https://code.claude.com/docs/en/memory)).
- [doc] Both stacks: if something must run at a fixed point, such as before every commit, Claude Code's docs say to write it as a hook ([Claude Code memory](https://code.claude.com/docs/en/memory)).
- [doc] React/TypeScript: Prettier's `semi` and `singleQuote` options cover the line "Single quotes, no semicolons" ([Prettier options](https://prettier.io/docs/options)).
- [doc] Spring: with the Spotless plugin, `./gradlew build` fails on a format violation and names the command that fixes it ([Spotless for Gradle](https://github.com/diffplug/spotless/blob/main/plugin-gradle/README.md)).
- [inference] The same three classes in a Spring file could look like this. "We use Java 21" restates the build file. "Controllers do not call repositories" is mechanically enforceable, by an ArchUnit rule. "Add a second endpoint when two callers need different things" is irreducible judgment.
