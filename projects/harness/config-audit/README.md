# Audit of the lab agent setup

This folder holds a pinned scan of the lab's own agent setup: `CLAUDE.md`, `.claude/settings.json`, the hooks and the skill. The tool is harness-eval 8.1.0, the public scanner from "Scanning the Harness" (arXiv 2609.07360). This is not an episode of the harness teaching program, and the run edits no agent-setup file.

- `run.sh` installs the scanner with `uvx --from harness-eval==8.1.0`. It scans the checkout root it gets from `git rev-parse --show-toplevel`, then rewrites `report.txt`.
- `report.txt` holds the scanner's output: line 1 is `harness-eval --version`, then the terminal output of `harness-autonomy` and `harness-security`, each with its exit code.

## Running it

```bash
projects/harness/config-audit/run.sh
```

You need `uv` installed. The first run needs network access to install the pinned package. The scan itself runs offline, because the script passes no `--cve` and no `--review`.

The script also passes no `--recursive`, `--user-config`, `--policy`, `--compare`, `--baseline`, `--require-components`, `--fail-on-error` or `--fail-on-warning`, and it never runs `harness-review`, `harness-gate` or `harness-lint`.

It exits 0 and replaces `report.txt` only when `harness-autonomy` exits 0, 1 or 2 (PASS, FAIL, REVIEW_REQUIRED) and `harness-security` exits 0. On any other exit code it leaves the old report in place and exits 1.

Run it from a clean checkout. The scanner matches `**/CLAUDE.md`, so untracked folders such as nested worktrees would end up in the scan.

## This run

The committed report comes from a clean detached worktree at `/tmp/harness-lab`. Its commit, `6f0a7f8`, is this branch's first commit: `run.sh` with no report yet. The report's Evidence block names that revision. The path the scanner printed is that worktree's path, so the row below gives the path relative to the repo root.

`harness-autonomy` exited 2 (REVIEW_REQUIRED) and `harness-security` exited 0, so `run.sh` exited 0.

## Rerun on the same commit

I ran `run.sh` twice on commit `6f0a7f8`. Both runs exited 0, and both printed the same Verdict line, `Verdict: REVIEW_REQUIRED`. Neither printed a Blocking section, and both printed the same Policy row. The two reports were byte-identical. Even the security `Duration: 0.1s` line matched, though the comparison ignores that line because its value can change between runs.

## Triage

These rows come only from the `harness-autonomy` Blocking and Policy sections. This run printed no Blocking section and one Policy row.

| Rule id | File path | Decision | Reason |
|---|---|---|---|
| hooks/pre-trust-permissions | .claude/settings.json | accept | The `Stop` hook runs the lab's own committed `.claude/hooks/stop_check.py`. That hook does nothing unless `HARNESS_LAB_REQUIRE_CHECK=1` is set, never writes a file, and only blocks a stop that has no recorded passing check. Anyone who opens a clone runs that reviewed script, which is the intended behaviour. The row fires because a project-scoped `Stop` hook exists. It does not come from the hook's `args` array or from an `onFailure` key, so it is not a false positive. The hook file stays unchanged. |

No row in this run was caused only by a hook `args` array or by `onFailure`. The `PreToolUse` hook has both, and it produced no row.

`harness-security` printed one `WARNING` for the same rule, `pre-trust-permissions`, on `hooks/hooks`. That line is a duplicate of the Policy row above, so it gets no row of its own. Signal lines and Info lines stay in the report and are never table rows: they are heuristics, not declared exposures. This run printed none. The YARA "Skipped Checks" note stays in the report as well.

No message in the report contains a credential value, so every message is kept in full.

## Coverage

This is the `harness-autonomy` Coverage block, quoted from `report.txt`:

```text
Coverage:
  components: 1 claude_md, 1 hooks, 1 skill, 19 uncategorized
  rules: 27 ran of 48 selected
  not applicable (no agent component in the setup): agent/description-required, agent/disallowed-tools-parseable, agent/excessive-permissions, agent/tools-disallowed-overlap
  not applicable (no command component in the setup): command/description-required, command/script-exists
  not applicable (no config component in the setup): config/dangerous-autonomy, config/valid-structure
  not applicable (no harness component in the setup): harness/host-file-dest-collision, harness/image-unpinned, harness/output-contract-instructed, harness/output-schema-valid, harness/referenced-file-exists
  not applicable (no mcp_config component in the setup): mcp/args-reference-missing-file, mcp/auto-approve-risk, mcp/endpoint-integrity, mcp/json-duplicate-keys, mcp/no-plaintext-secrets, mcp/unpinned-package, mcp/valid-config
  not applicable (only applies to copilot components): content/activation-valid
```

The components line is not `none`, so the scan did see the checkout. It found the root `CLAUDE.md`, the hooks in `.claude/settings.json`, and the one skill in `.claude/skills/workflow/`. Of the 48 selected rules, 21 did not apply. The repo has no MCP config, so the MCP rules, including the unpinned-package check, are on the not-applicable list. That is not a pass.

This run did not use `--recursive`. In 8.1.0 the instruction-file glob is `**/CLAUDE.md` even without that flag, and this tree has one instruction file, at the repo root. Skills and settings under a nested `.claude` directory were outside this run. That covers the Project skills in `projects/go-sandbox/`, `projects/spring-sandbox/` and `projects/ts-sandbox/`.
