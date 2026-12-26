# Anti-pattern scan

A model-free count of five harness anti-patterns from "Unhobbling agent harnesses" (Lance Martin, https://claude.dev/blog/unhobbling-agent-harnesses/) over the Lab's instruction files and the prompt strings the factory sends to Claude Code. It is a vendor-run toy benchmark's list, not a verdict. The script is standard-library Python 3.10 or newer, calls no model, opens no network connection, changes no instruction text, and writes only `projects/harness/antipattern-scan/report.md`. It is not part of `./check`, the Harness Project check, or any workflow.

The five categories, in report order: booster, verification-ritual, mandatory-delegation, scripted-reasoning, hidden-budget. The regexes, each with a one-line reason and the post's URL, are in `projects/harness/antipattern-scan/patterns.json`. The files read are named by `projects/harness/antipattern-scan/include.json`: any `CLAUDE.md` or `AGENTS.md` at any depth, any file under a `.claude` directory's `skills`, `commands` or `agents` folder, and the allowlisted prompt constants (read by AST, never imported) in `factory/ticket.py`, `factory/research.py`, `factory/review_pr.py` and `factory/check.py`. On the first run there was no `AGENTS.md`, no `.claude/commands` and no `.claude/agents`; the rules stay so a later file is picked up.

## Rerun

From the repo root:

```
python3 projects/harness/antipattern-scan/self_check.py
python3 projects/harness/antipattern-scan/scan.py
```

The self-check prints one `ok` line per check and exits 0. The scan prints `hits: N`, exits 0 even with hits, and rewrites `report.md`; a second run leaves it byte-identical. Flags `--root`, `--include`, `--patterns` and `--report` point it at another tree. Exit 1 means a read or config error (the previous report is untouched); exit 2 is a bad command line.

A prompt hit is reported at the source line of the literal that contributed the match's first character, plus the newlines in that literal's value before the match. With a backslash continuation, an escaped newline or adjacent literals, that can differ from the physical line.

## Booster rule

Only the all-caps whole words `IMPORTANT`, `MUST` and `CRITICAL` count, matched case-sensitively: `MUST_HAVE` and `MUST,` are hits; `MUSTARD`, `MUSTN'T`, and ordinary lowercase or title-case "must", "important" and "critical" are not. The factory prompts use lowercase "must" as plain requirement language.

## What it cannot detect

- A budget that lives outside the scanned text: the CLI's `--max-budget-usd` flag, a workflow timeout, a timeout constant in a module the scan does not read.
- A spelled-out number ("six thousand tokens") is not seen as visible, and a digit anywhere on the line exempts the first hidden-budget clause even if it is unrelated.
- Anti-patterns the post lists beyond these five (redundant review, fixed process guidance, narrow tools).
- Anything inside an interpolated name that is not spliced in, and files not in the include rules (`.claude/README.md`, `settings.json`, hook scripts, the agents Project's prompts, `docs/factory/grok-bots.md`, the paste prompt in `factory/scope.py`, `factory/bench.py`, the Harness tool loop).
- Whether a hit is a true anti-pattern. A zero count means zero regex hits under these rules.

## First-run precision

This note classifies the report committed beside it and can go stale on a later regeneration; the script never rewrites it.

The first report has no hits in any category, so there was nothing to classify and precision was not measured. No pattern was loosened to get hits; the planted fixture is the evidence the patterns can fire.

- booster: no hits
- verification-ritual: no hits
- mandatory-delegation: no hits
- scripted-reasoning: no hits
- hidden-budget: no hits

## What this is not

Not the Harness tool loop, not an Episode, not an Experiment request, and not the config audit in `projects/harness/config-audit/` (which uses harness-eval and needs a network install). It does not run /doctor prompt-audit or /claude-api harness-audit.
