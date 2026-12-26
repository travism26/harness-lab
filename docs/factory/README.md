# The factory

Interactive walkthrough: [explainer.html](explainer.html) (open the file locally in a browser).

The factory is the GitHub Actions setup that turns labelled Tickets into draft PRs against this
repository, with a review step on every PR. It builds the harness. From episode 1, every change is a
Ticket for the factory. The workflows are adapted from
[claude-code-adw PR 8](https://github.com/travism26/claude-code-adw/pull/8). That PR built the
labels, the review step and a rework trigger. This repo adds the steps that build a Ticket and run
a rework round.

Nothing runs until the owner has done the [setup guide](setup.md). Until then every factory run
fails with a message naming what is missing. It never goes green without doing anything.

## How a Ticket moves

1. The owner adds `owner:implement` to a Spec, or to a hand-written Ticket that has no
   `builder:spec-ready` label and no sub-issues. The factory App adds `factory:start` to one
   eligible Ticket: open, `ready-for-agent` when it is a child of a Spec, no open blocker, not
   `factory:failed`, not `factory:run-local`, no open pull request on its `factory/issue-N`
   branch, and not already started. The lowest issue number wins, across every approved
   Spec. The factory does not build the Spec. A Ticket with no
   `project:` label is factory-root work, scored by the Lab check (`./check`).
   A Project Ticket is unchanged: it also carries one `project:<name>` label. The label names the
   Project (`projects/<name>/`). The name is a safe slug: lowercase letters, digits and single
   hyphens. An existing Project has an executable `projects/<name>/check`, and that script, not a
   fixed command, is how its work is tested, in whatever language the Project uses. A Ticket with
   more than one `project:` label, an unsafe name, a name that is not registered and has no
   executable `check`, or a `check` that is not executable, is refused before any agent runs: the
   factory comments why on the Ticket and removes `factory:start`. A name that is already a
   row in `factory/labels.json` and has no `check` yet is how a Project starts. See
   [Starting a Project](#starting-a-project).
2. **Implement** (`.github/workflows/implement.yml`) claims it, and only when
   `{repository_owner}-factory[bot]` added `factory:start`. It removes `factory:start`, adds
   `factory:in-progress`, and comments with the Spec (or "this issue"), who approved it, when, and
   a link to the run. Claude Code builds the change in a fresh
   checkout under `work/`. The factory's own scripts stay in the checkout at the workspace root,
   which is a second copy of the repository, and publish commits only `work/`. Before the agent
   starts, the Ticket is copied to `work/.factory/ticket.md` (a rework round also copies the
   review to `work/.factory/review.md`). When the Ticket has a parent Spec, claim reads
   that Spec while it still holds the App token and copies it to `work/.factory/spec.md`;
   the prompt names that path, and the agent is not given a GitHub token to go and read
   it. If the parent cannot be read, claim comments, removes `factory:start`, and does
   not start the agent. Review's prepare writes the same `spec.md` beside the Ticket and
   does not start the review when that read fails. The prompt names those paths. `/.factory/` is in the
   root `.gitignore`, and the factory writes the same line into the work checkout's
   `.git/info/exclude`, so a branch cut before the gitignore line still does not commit the copy.
   An absolute path under `run-out/` points at the factory's own checkout, and an agent that follows
   it edits that checkout, which publish never commits. For a Project Ticket the prompt names
   `projects/<name>/` and tells it to run `projects/<name>/check` until it passes, and to read that
   Project's glossary and decision records. For factory-root work the prompt tells the agent to run
   `./check` until it passes, and to limit edits to the factory package, its
   tests, the factory doc, the lab glossary, the glossary map, the lab decision records and the root
   gitignore. It does not name a Project folder or a `projects/<name>/check`. The factory runs the
   Lab check, if there is one, after the agent (see below). A Project with a `go.mod` already on
   the branch gets Go first, at
   the version its `go.mod` names (Rework does the same). Rework of a factory-root Ticket uses the
   same prompt.
   The factory then commits it to `factory/issue-<N>`, pushes, and opens a **draft** PR
   whose body closes the Ticket. If the agent finishes and the work checkout is unchanged,
   publish fails. The failure comment on the Ticket says so, includes the agent's summary, and
   lists any edits it finds in the factory checkout outside `work/`. When that summary, or the
   diff, names a path outside the edit list, the comment is the local prompt instead and the
   label is `factory:run-local`. See [Outside the allowed list](#outside-the-allowed-list).
   A new Project is the
   exception: a new Project with no executable `check` publishes nothing. See
   [Starting a Project](#starting-a-project). On every Implement and Rework run, before that
   commit, the factory itself runs the Project's `check` (the Lab check for a factory-root
   Ticket), with a 600-second limit and no App token or Claude login. A failing check still
   publishes the draft, and CI's red run starts a Rework round. The result goes in the Run record
   (`check`: `pass`, `fail` or `not-run`, and `touched_check`).
   The PR body is `Closes #N`, the agent's summary, a factory-owned block between
   `<!-- factory:pr-block -->` and `<!-- factory:pr-block-end -->`, then a footer. The block
   holds `## Evidence`, which the code writes (not the model) from `run-out/check.json`,
   `run-out/check-output.txt` and the head SHA: the command, exit code, result, whether the
   agent touched the check file, and the output tail (at most 40 lines and 4000 characters,
   neutralized, with `#<digits>` broken and a fence longer than any backtick run in it).
   The block also holds `## Merge Danger` (the **Merge danger** of the change: its Door and its Blast radius): a **Blast Radius** the code computes from the
   changed paths (the Project's name, several names, or `shared` for any path outside
   `projects/`; `git diff --cached --no-renames --name-only` on Implement, `GitHub.pull_files` on a Rework
   push) and a **Door** the agent proposes. The build prompt ends by asking for a last line
   `Door: two-way - <reason>` or `Door: one-way - <reason>`; `build` strips it from
   `summary.md` and writes `run-out/door.json` (reason capped at 200 characters and
   neutralized). A missing or mid-text line reads `one-way (not stated)`. `door.json` is not
   part of the Run record.
   Every Rework push rebuilds the block and replaces only what lies between the markers
   (`GitHub.edit_pr_body`), keeping edits outside them; if the markers were deleted, the block
   is appended.
3. **Review** (`.github/workflows/review.yml`) runs on the new PR. A fresh agent with read-only
   tools reviews the diff along two axes: Spec (does it do what the Ticket asks?) and Standards
   (does it follow `CLAUDE.md`, the glossaries and the decision records?). It posts one report on the PR.
   Review also makes its own **Door** call (`two-way` or `one-way`, with one sentence of reason),
   without seeing the agent's: the factory block is stripped from the PR body before Review reads
   it. The answer is saved as `door.json`; a missing or invalid value reads `one-way (not stated)`.
   The report shows `Door: <value>. <reason>`, and when the PR body states a Door that differs, a
   line says so and names one-way as the more cautious. The Door changes no verdict, label or
   rework round.
4. **CI** (`.github/workflows/ci.yml`) runs on the PR with no secrets. When CI or Review
   finishes, **CI gate** (`.github/workflows/ci-gate.yml`) runs from the default branch, and only for an open
   pull request whose branch is `factory/issue-<N>`, whose head repository is this one, and whose
   author is the factory App. A failure starts Rework only while the PR is still a draft. A fork,
   any other branch, or a PR the owner opened by hand is ignored.
   - A **failure** posts one comment with the review marker. The comment names each failed job and
     a short tail of its log, with secret values removed, and says the rework round must make the
     check pass. It then applies the same labels Review uses (`factory:rework` and `factory:rework-1`, then
     `factory:rework-2`, then `factory:stopped`), with the App token, so **Rework** starts. `revise` reads
     that comment. Its `--run-url` is the rework run; the CI run's URL is in the comment.
   - If Review has already charged this head, the failure joins that round and the counter stays.
     If CI charged first, Review's Spec blocker joins the same way. One head, one round.
   - Rework waits until CI for that head has finished. A failure is included once the gate's
     comment names that run, so the agent sees the excerpt. `timed_out`, `cancelled` and `skipped`
     count as finished and do not wait for a comment. The wait itself stops at its timeout
     (two minutes for a failure with no comment or no CI run; twenty minutes at the outside)
     and Rework continues. If no CI run exists for the head and Review
     is already ready, or CI has failed and the comment never arrives (the gate ignores a non-draft,
     a fork, or `factory:stopped`), Rework gives it two minutes and then continues. A repeated
     delivery of the same CI run does not open another round. If two charges land together, the
     later comment is rewritten so it does not claim the round.
   - A **green** CI run does nothing by itself. The gate runs again when Review finishes. If CI
     for that head is already green and the new Review comment is PASS, and the head is not
     already in an open rework round, the gate comments on the Ticket that the lock is off,
     removes `factory:in-progress`, and starts the next eligible Ticket if there is one. It does
     this even if the pull request is no
     longer a draft: the factory's work on that head is done either way. The pull request stays a
     draft unless a human has already marked it ready. A human merges it. No other step asks the
     owner to act. The gate's preflight checks the App and the daily cap. It does not require the
     Claude Code login, because it runs no agent.
5. If the Spec axis finds a blocker, Review labels the PR `factory:rework` and `factory:rework-1`, unless this
   head was already charged by CI. Review does not remove `factory:in-progress`; the CI gate does that.
   The label starts **Rework** (`.github/workflows/rework.yml`).
   Claude Code fixes what the review named, including a CI failure in the comment, and pushes.
   The push starts Review and CI again.
6. A second blocker, from Review or from CI, labels the PR `factory:rework-2` and starts a second rework
   round. The blocker after that labels the PR `factory:stopped`, and the factory stops: Rework
   and the CI gate skip the PR from then on. Review still reads each push and posts its report,
   and changes no labels.
7. When Review has passed the current head and CI is green, the draft waits. The owner reads it,
   marks it ready and merges it. Merging closes the Ticket. The lock is already off, and the
   gate has already started the next Ticket that was eligible then. Closing the Ticket runs the
   picker (`.github/workflows/picker.yml`), which starts any Ticket that close unblocked, when
   the lock is free.

## Starting a Project

A new Project is a Ticket whose `project:<name>` label is already a row in `factory/labels.json` on
the factory checkout, and whose `projects/<name>/check` is not an executable file there yet. Claim
records that as a bootstrap and starts the Ticket. The agent creates the Project tree, including
the check. Claim does not refuse the Ticket for the missing file. A `check` that is already there
but not executable is still refused: that is a half-written Project, not a new one.

Registering that row is the remaining manual step. A name that is not in the file, or is not a safe
slug, is still refused, so a typo cannot take the one-at-a-time lock or the build budget. The
factory does not add the row itself. `sync_labels` only creates labels that are already listed, and
an issue can only wear a label GitHub already has, so there is nothing to sync until the row is on
`main`. A row committed on the bootstrap pull request would not count either: Claim reads the
factory checkout, which is the default branch, or the pull request's base on a rework round, not
the pull request head.

What the owner does once:

1. Add a `project:<name>` row to `factory/labels.json`. The name is a safe slug, such as `ai-gateway`.
2. Merge that edit, then run `uv run python -m factory.sync_labels --apply` so GitHub has the label.
   Run it without `--apply` first to see the dry run.
3. Add `owner:implement` to the Ticket, with `project:<name>`. A hand Ticket has no sub-issues.

From there it is automatic. The agent's prompt tells it to create `projects/<name>/`, including an
executable `check` that satisfies `CODING_STANDARDS.md`, and that it may edit `GLOSSARY-MAP.md` and,
when the Ticket adds a Python workspace member, the root `pyproject.toml` and `uv.lock`. It still
may not edit `.github/`. After the agent finishes, and only on a bootstrap, the job installs Go if
the new `go.mod` exists, the same way [CI](#ci) does (the same setup-go action, version file and
cache path), and then runs `projects/<name>/check`. That step has no App token and no Claude login.
A missing check or a check that is not executable fails the job, and its comment says why. A check
that exits non-zero is recorded as `fail` and the draft is still published. When the job fails,
Publish does not run. Implement's existing failure step drops `factory:in-progress`, adds
`factory:failed`, and the owner comments `Retry:` to ask again. On a Go Project the agent does not
have Go during its own turn, because
`go.mod` appears during that turn. The factory installs Go afterwards and runs the check once. A
Python Project has `uv` for the whole turn, since Implement installs `uv` before the agent starts.

Rework of that pull request uses the same rule. The label row is on the base, so a round can start
before the check has merged, and the check runs from the pull request's branch. A failure leaves
the `factory:rework` label and gains `factory:failed`, as any failed rework does.

Once `projects/<name>/check` is an executable file on the default branch, later Tickets for that
Project are ordinary. The prompt tells the agent to run the check, and the factory runs it once more after the
agent and records the result. CI runs it after the pull request opens, as for every other Project.

The one gate on the check is the owner's merge of that pull request. The factory only sees the
script's exit code. A script whose body is `exit 0` passes this step, and it passes CI. Review can
read the script and has no shell, so it cannot tell that script from a real test run. Merging is
what accepts the script as the Project's check. Every later Ticket is told to satisfy it.

## Outside the allowed list

The edit list is unchanged. A factory-root Ticket may edit `factory/`, `tests/factory/`,
`docs/factory/README.md`, `GLOSSARY.md`, `GLOSSARY-MAP.md`, `docs/adr/` and `.gitignore`. A
Project Ticket may also edit `projects/<name>/`. A bootstrap may also edit the root
`pyproject.toml` and `uv.lock`. `.github/` stays outside, including `.github/workflows/`.
`factory/scope.py` is that list.

Claim reads backtick paths in the Ticket body before the agent starts. A sentence that says
not to edit is skipped, so "do not edit `.github/`" does not by itself stop the Ticket. Any
other named path outside the list does. Claim then adds `factory:run-local`, removes
`factory:start`, does not add `factory:in-progress`, and posts one comment. The label is
defined in `factory/labels.json`. From a checkout of main, run
`uv run python -m factory.sync_labels --apply` once so GitHub has it. Until that label
exists, adding it fails and the Ticket is not parked. The comment names
the paths and then a fenced prompt: check out main, implement the issue per its acceptance
criteria (the issue and its parent Spec, or "Parent spec: none"), run `./check`, and open a
pull request with `Closes #N`. The prompt is filled from the issue number, title, URL, parent
Spec and those paths. No model call.

The picker skips `factory:run-local` the same way it skips `factory:failed`, so it does not
start the Ticket again. `Retry:` clears `factory:run-local` and asks the factory to start, which
claims again. Change the Ticket first if the body still names the same paths: claim will stop
it again before the agent runs.

If the body names nothing outside the list and the agent then edits such a path, or finishes
without changes while its summary names one in backticks, publish does not push. Release adds
`factory:run-local` instead of `factory:failed`, drops the lock, and posts the same comment.
That stop is not an Implement-failure signal.

## Research path

A second way into the same factory. The owner asks one question, and the factory answers with a
cited Research note on a draft PR. It builds nothing. `.github/workflows/research.yml` runs it and
`factory/research.py` holds its steps. The workflow has three jobs, so that no step in the agent's
job holds a GitHub write token.

1. The owner opens a Research request from the issue template
   (`.github/ISSUE_TEMPLATE/research-request.md`). Its headings are `Question`, `Scope`,
   `Public starting points`, `Cost cap (USD)` and `Out of scope`. The owner then applies
   `owner:research`. The workflow starts only when `github.event.sender.login` is the
   repository owner, the label is `owner:research`, and the item is an issue, not a pull
   request. Opening the issue starts nothing.
2. **claim** holds the App token and runs no agent. It runs the preflight and refuses for the
   reasons Implement does: a closed Ticket, the switch rule, or another Ticket holding the lock. It
   also refuses a request with a missing heading, an empty `Question`, `Scope` or `Out of scope`,
   a starting point that is not `https://`, a credential-shaped string, or a cost cap above the
   knob. A refusal is a comment on the Ticket, and the label is removed. Otherwise claim replaces
   `owner:research` with `factory:in-progress`.
3. **research** runs the agent. The job gets the Claude Code login through `factory/claude.py`
   and nothing else. Its tools are Read, Grep, Glob, WebFetch and WebSearch. It has no shell and
   no write tool: the lists are Review's (`factory/review_pr.py`), with the two web tools moved
   from denied to allowed. The agent's reply is the note. The App token is never minted in this job.
4. **publish** holds the App token and runs no agent. First, in a step with no token, it writes
   the note's `Cost` section itself (the CLI's own list-price figure, marked `client-estimate`,
   and the run's cap) and runs the deterministic check, `factory/research_note.py`. The check
   requires the five sections of `docs/research/notes/_template.md`, at least one `https://`
   source, one `[vendor]` or `[independent]` tag on every source, an `Unknowns` section that says
   something, spend at or under the cap, and no credential-shaped string. Only a note that passes
   reaches the next step. That step commits the one file `docs/research/notes/issue-<N>.md` to
   the branch `research/issue-<N>`, opens a **draft** PR whose body closes the Ticket, comments on
   the Ticket with the link, and removes `factory:in-progress`.
5. Review runs on the draft, as it does on every PR from a branch of this repo. The CI gate
   ignores the branch, and Rework starts only on `factory/*`, so a Spec blocker leaves its labels
   and report on the PR and no rework round starts. No agent merges the PR. The owner reads it and
   merges or closes it. Closing the PR and deleting the branch undoes the run.

**When it stops.** If the agent fails, the note fails its check, or the push fails, the run is
red and no PR is opened. The factory comments on the Ticket and removes `factory:in-progress`. For a
failed check the comment lists the check's problems, which name sections and line numbers and
never quote the note. There is no rework round on this path. The owner changes the request and
applies `owner:research` again. Retry by relabelling, not by re-running the failed job: each
run attempt names its own artifacts.

**Budget.** The agent runs with `--max-budget-usd` from `FACTORY_RESEARCH_BUDGET_USD` (default
`2`). A request can set a lower cap under `Cost cap (USD)`. A higher one is refused before any
agent runs. A run that hits the cap fails red and publishes nothing.

**One at a time.** The workflow shares Implement's `factory-ticket` concurrency group and the
`factory:in-progress` lock, so a research run and a build never overlap on the Claude Code login. The
research path holds the lock only while its run lasts.

**Public sources, no secrets.** A request and a note hold public material only: no private notes,
no email, no employer or customer material, and never a secret. The issue and the PR are public.
The check refuses a credential-shaped string in either one.

**What the check does not do.** It cannot tell whether a source supports the finding that cites
it. Review reads the note against the request, and the owner's merge is the gate.

**What the agent can reach.** The agent reads web pages nobody here wrote, and it can make web
requests, so a page can try to talk it into sending something out. The repository is public and
the agent's job holds no App token. The one secret within reach is its own Claude Code login, in
its own environment. As in Review, it has no shell and the rule `Read(//proc/**)` denies the
file where that environment is readable.

**Run record.** A research run that started its agent is a Factory run. Its record has
`workflow: research` and goes on the Ticket the way Implement's does: on the "opened a draft PR"
comment or the "failed" comment. A note that failed its check has `reason: check-failed`. The
metrics report lists build Tickets only, so a Research request has no row there.

**Not run yet.** No research run has happened on GitHub. The checker and the steps are proven on
fixtures and fakes. Before the first run the owner merges the PR that adds the workflow and runs
`uv run python -m factory.sync_labels --apply`, so GitHub has `owner:research`. The docs say
the web tools need no shell; the first live run is what confirms it. Whether WebSearch works on
the `openrouter` login is not known.

## Brakes

Each brake, from the lab-wide [decision records](../adr/) (0003, 0004, 0005, 0007), and where it is enforced.

| Brake | Where |
|---|---|
| Draft PRs only | `factory/ticket.py` `publish` opens every PR with `--draft`. Nothing in the factory marks a PR ready or merges it. |
| A review step on every PR | `review.yml` runs on `opened`, `synchronize`, `reopened` and `ready_for_review` for every PR from a branch of this repo, draft or not, the owner's own PRs included. Fork PRs are the exception: see public-repo safety below. |
| Stop after two rework rounds per Ticket | `factory/review_pr.py`: `MAX_REWORK = 2`. The counter lives in `factory:rework-N` (readers also accept `rework:N`). Review and the CI gate share it, one charge per head. The blocker after the second round adds `factory:stopped`. |
| One Ticket at a time | `implement.yml` runs in one concurrency group, `factory-ticket`, which is never cancelled. `factory/ticket.py` `claim` refuses a Ticket while another open issue wears `factory:in-progress`, `in-progress`, or `factory:start`. The refusal is posted on the Ticket and `factory:start` is removed. |
| A human merges | The App has no permission to merge or approve, and no step asks it to. |

Further limits:

- **Daily run cap.** The preflight stops a workflow once it has started `FACTORY_DAILY_RUN_CAP`
  runs that UTC day (default 20). `0` is a kill switch. Review has its own cap,
  `FACTORY_REVIEW_DAILY_RUN_CAP` (default 40), because it runs on every push to every pull
  request. A Review stopped by it posts one comment on the pull request (once per head, no review
  marker, so no verdict) saying the cap was reached and which variable to raise, then fails red.
  Queued and running runs count toward every cap.
- **Dollar cap per agent run.** Claude Code's `--max-budget-usd` caps every agent run. A run that
  hits the cap fails red. The check happens between turns, so a run can go a few cents over.
- **The spend stop** is the credit limit on the OpenRouter key, enforced by OpenRouter
  ([ADR 0004](../adr/0004-per-key-credit-limits-as-the-spend-stop.md)). On the subscription
  token, the plan's own usage limits apply.

## Public-repo safety

From [ADR 0005](../adr/0005-label-only-factory-start-and-no-secrets-for-forks.md):

- **The factory starts when the App adds `factory:start`.** `implement.yml` runs only when that
  sender's login is `{repository_owner}-factory[bot]`. The owner adds `owner:implement` on a Spec
  or a hand Ticket; the owner adding `factory:start` does nothing. Opening an issue starts
  nothing. `factory-check.yml` runs when the owner adds `owner:check`. `rework.yml` runs on
  `factory:rework` (and on `rework` until sync) added by the factory App or the owner, and only
  on a `factory/*` branch. The CI gate adds that label with the App token, and only on a
  `factory/issue-<N>` draft the App opened.
- **Fork PRs never get secrets.** Every workflow that holds a secret skips PRs whose head is not this
  repository. `ci.yml` runs fork PRs' tests on plain `pull_request`, which holds no secrets. Fork PRs
  get CI only, and a human reviews them. `ci-gate.yml` is `workflow_run`, which can see secrets, so
  its job does not run unless the CI run's head repository is this one.
- **The factory's scripts come from the default branch.** Review and Rework run on
  `pull_request_target`, and the CI gate runs on `workflow_run`, so the workflow file and `factory/`
  come from the default branch. A PR cannot change the brake that judges it. The PR's code is
  checked out to a separate directory (`pr/` or `work/`). See [ADR 0007](../adr/0007-factory-scripts-from-the-default-branch-agents-without-github-token.md).
- **The agent never holds a GitHub token.** The steps that hold the App token (`claim`, `prepare`,
  `publish`, `apply`) run no agent. The agent step gets only its Claude Code login, through
  `factory/claude.py`, which drops every other credential from its environment. The checkouts keep
  no git credentials, so the agent cannot push. The check is its own step, after the
  agent and before publish, and it gets neither the App token nor the Claude login: it may run a
  script the agent just wrote. Any secret value found in a run's files is redacted
  before they are posted or uploaded.
- **The reviewer reads PR content, so it gets no shell.** Review's agent has only Read, Grep and
  Glob, and cannot read `/proc`, so text in a PR cannot make it run anything or reveal its login.
  The build agent in Implement and Rework does have a shell, to run the tests. That means it can see
  its own Claude Code login. It works only from Tickets the owner labelled, and on the
  subscription token only from the owner's own Tickets (the switch rule).
- **The factory cannot change its own workflows.** The App has no Workflows permission, so a push
  that touches `.github/workflows/` is refused. Changes to the factory are made by hand.

## The Claude Code login and the switch rule

The factory's Claude Code runs on one of two logins. The repository variable `FACTORY_CLAUDE_LOGIN`
chooses which:

- `subscription` (the default): the owner's Claude subscription token, from `claude setup-token`,
  in the secret `CLAUDE_CODE_OAUTH_TOKEN`.
- `openrouter`: the OpenRouter key for GitHub runs, in the secret `OPENROUTER_API_KEY`. It goes
  through OpenRouter's Anthropic-compatible endpoint, `https://openrouter.ai/api`.

**The switch rule.** While only the owner's work is involved, the factory's Claude Code runs on the
owner's subscription token. It switches to an OpenRouter key before anyone else's issue or PR is
acted on, before an unattended scheduled job runs, or if it strains subscription usage.

To switch, set `FACTORY_CLAUDE_LOGIN` to `openrouter`. The code enforces the first two conditions
on the subscription token (`factory/switch_rule.py`):

- **Anyone else's issue or PR.** Every agent run checks the Ticket's author and the PR's author.
  If either is not the owner or the factory App, the run refuses to start and names the rule.
- **Scheduled jobs.** A scheduled run is refused on the subscription token. None exists yet. The
  daily groceries job (episode 4) must pass `scheduled=True`.
- **Strain on subscription usage.** This one is the owner's judgement. If factory runs eat into the
  plan's usage limits, switch.

The harness itself never uses the subscription token
([ADR 0002](../../projects/harness/docs/adr/0002-openrouter-only-provider-and-sole-credential.md)). This rule covers only the
factory's Claude Code.

## Kind

`factory/kind.json` holds the values that change when the factory runs on another repository
or for another job. On this repository it holds:

- `name`, `base_branch` (`main`) and `projects_dir` (`projects`).
- `edit_list`: `root_dirs`, `root_files` and `bootstrap_files`, the list in
  [Outside the allowed list](#outside-the-allowed-list). `factory/scope.py` reads it.
- `check`: `root`, the Lab check command (`./check`), and `timeout_seconds` (600, the same timeout
  as CI). A Project's check stays `<projects_dir>/<name>/check`.
- `prompts`: empty here.

`factory/kind.py` reads the file from its own folder, which is the factory checkout on the
default branch and never the work checkout or a pull request head
([ADR 0007](../adr/0007-factory-scripts-from-the-default-branch-agents-without-github-token.md)). It loads
on first use, not at import, and refuses with a `KindError` that names the key when:

- a required key is missing, a key at any level is not one it knows, or a value has the wrong
  type;
- an edit-list entry is absolute, contains `..`, or is `.github` or under it;
- `projects_dir` is not a safe slug;
- `check.timeout_seconds` is not an integer from 1 to 3600;
- a `prompts` key is not one it knows, or a prompt file does not exist.

`prompts` may set `build`, `factory_root`, `bootstrap` and `review`, each a path relative to
`factory/`. For `build` and `factory_root`, the file's text replaces the Ticket-specific body of
that prompt, and `_CHECKOUT` is still put in front. For `bootstrap`, it replaces `_BOOTSTRAP`.
`_SPEC`, `_REWORK` and `_DOOR` are still added as before. For `review`, the text replaces the
reviewer's instructions, and the response contract (`## Door` and the JSON shape) always comes
from code, so the parser in `factory/review_pr.py` never meets a shape it does not know. An
override is filled in like the prompt it replaces, with the same placeholders. It is applied
when the prompt is built. The constants in `factory/ticket.py` and `factory/review_pr.py` are
never reassigned, because the Spec scan reads them by name.

These stay in code, and a Kind cannot set them, so no Kind can loosen a Brake: the rework cap
(`MAX_REWORK`), draft-only PRs, the daily and dollar caps, the agent's denied tools, the
reviewer's read-only tools, label names, and the switch rule. The loader refuses any key it does
not know, which is how a file that adds `max_rework` is stopped.

## Kit

The Kit is the committed list of files another repository needs to run its own factory
(`factory/kit.json`). One repository still has one factory ([ADR 0008](../adr/0008-one-repo-one-factory-projects-in-projects-dir.md)): the copy is that
repository's own factory, a snapshot of this one at the commit it was exported from.

```
uv run python -m factory.kit export --to <path> [--dry-run]
```

`factory/kit.json` has two groups. `files` are copied as they are: the core workflows (Implement,
Review, Rework, CI gate, picker, Factory check, Override, clear labels), the preflight action, the
factory modules those workflows run and everything they import, `factory/labels.json`,
`factory/kind.json`, their tests and `docs/factory/setup.md`. `excluded` are files left out on
purpose, each with a one-line reason: the Research path, the Bench, signals, retro, metrics,
backfill, collect findings, the comment ratchet, and anything that names this repository.
`tests/factory/test_kit.py` checks that every module is in exactly one group, that `files` is
closed under imports and workflow commands, that the modules use only the standard library, and
that no listed file names this repository.

The command refuses, exits 1 and writes nothing when `<path>` is not the top of a git checkout, is
this checkout, or has uncommitted changes. It also refuses, listing every conflict one per line,
when any listed file already exists there. Otherwise it copies each file to the same relative path,
prints one line per file, then `kit from <sha>` and the next steps: edit `factory/kind.json`, write
the check, and follow the setup guide. `--dry-run` prints the same and writes nothing. The command
does not commit, push, call GitHub, create credentials or call a model.

## Pieces

| Piece | File |
|---|---|
| Kind file | `factory/kind.json`. See [Kind](#kind) |
| Kit | `factory/kit.json`, `factory/kit.py` (`export`). See [Kit](#kit) |
| Kind loader | `factory/kind.py` (`load`, `get`, `KindError`) |
| Label set and sync | `factory/labels.json`, `factory/sync_labels.py` |
| Preflight: configuration, daily cap, App token | `.github/actions/factory-preflight/action.yml` |
| Build a Ticket | `.github/workflows/implement.yml`, `factory/ticket.py` (`claim`, `build`, `verify`, `publish`, `release`) |
| Review step | `.github/workflows/review.yml`, `factory/review_pr.py` (`prepare`, `review`, `apply`) |
| Rework round | `.github/workflows/rework.yml`, `factory/ticket.py` (`revise`, `build`, `publish`) |
| CI failure and green settle | `.github/workflows/ci-gate.yml`, `factory/ci_gate.py` |
| Research path | `.github/workflows/research.yml`, `factory/research.py` (`claim`, `answer`, `check`, `publish`, `release`), `factory/research_note.py` (the note check). See [Research path](#research-path) |
| Live check | `.github/workflows/factory-check.yml`, `factory/check.py` |
| Retro report | `factory/retro.py` (see [Running a retro](#running-a-retro)) |
| Claude Code login | `factory/claude.py`, `factory/switch_rule.py` |
| Run record | `factory/record.py` (the fields, the checks, the marker), `factory/run_record.py` (`write`) and `factory/run_record_review.py`, the last step of `.github/workflows/implement.yml`, `.github/workflows/rework.yml` and `.github/workflows/review.yml` |
| Owner Override | `.github/workflows/override.yml`, `factory/override.py` |
| Review status | `factory/review_status.py` (`handoff`, `resolve`), the `status` job of `.github/workflows/review.yml` |
| Collect findings | `.github/workflows/collect-findings.yml`, `factory/collect_findings.py` |
| Clear labels on close | `.github/workflows/clear-labels.yml` |
| Close signals on Friday | `.github/workflows/close-signals.yml`, `factory/signals.py` (`close_week`) |
| CI check | `.github/workflows/ci.yml`, `factory/ci_projects.py` (see [CI](#ci)) |

The owner runs one Bench tracer, no model call and no GitHub call: `uv run python -m factory.bench --case CASE.json --setup-id ID --harness-command CMD --review-answer-file tests/factory/review-answer.json`.

The owner replays the two committed Bench cases that build a Ticket (Tickets 8 and 9, `factory/bench_cases/ticket-8.json` and `factory/bench_cases/ticket-9.json`) with `uv run python -m factory.bench --replay`: three Bench runs of each, one at a time, under the Setup `claude-code-sonnet`, then a report (passed out of 3, unstable, cost min, median and max; a last Bench line with the average pass rate and pass^3; no ranking). Its first line says the run is not comparable while a newer checkout of this repo is readable. It names four owner steps: the API key (`ANTHROPIC_API_KEY`), a provider-side monthly limit if the console has one, Claude Code `2.1.319` on `PATH`, and a machine that cannot read a newer checkout. Without the key, or with another `claude --version`, the command refuses before any clone and prints the install line (`npm install -g @anthropic-ai/claude-code@2.1.319`) without running it. The first live run is an owner step; the tests call no model.

`--replay --ablate PATH` runs the ablation pair: the same Setup on the same Bench cases at the same repeat count, first with the relative path `PATH` in the scratch checkout, then without it, one Bench run at a time. When the start commit already has the path, the with arm keeps those bytes; when it lacks the path and the checkout that contains the Bench module has it, the with arm gets a copy there, with inner symlinks copied as symlinks ([ADR 0014](../adr/0014-ablation-copies-one-path-from-the-source-checkout.md)). The harness command also reads the 1-based repeat as `BENCH_REPEAT`. The command exits 2 before any clone for an absolute path, an empty, dot or dot-dot segment, a path that is a symlink in either tree, a path that a case has in neither tree, or the flag combined with `--replay-planted` or `--check-planted` (a planted Bench run does not invoke the harness). The key and version refusals are unchanged, and a live run remains an owner step: the two committed Bench cases at three repeats make twelve Bench runs and twelve reservations, about $36 at the default caps. The report prints the header once, each arm's case lines and Bench line, and one line `ablation PATH: pass 5/9 → 7/9, pass^3 1/3 → 2/3, median cost +$0.40, median runtime +3m`; the arrow runs from the with arm to the without arm and each figure is the without arm's median minus the with arm's. The medians read the new optional ledger keys `client_build_cost_usd` and `client_duration_ms` (null when the client omitted them, so the build cap and the wall-clock time never enter), and a figure is omitted with its reason when an arm has none. Rows also record `path` and `arm`; the schema number stays 1. A ledger refusal before both arms finish prints no difference line.

### Planted-defect Bench cases

A Bench case may also be a planted-defect case: a past Ticket plus a committed patch that breaks a sentence the Ticket states outright, with the check still green. The Bench run applies the patch in place of the build, so the Review is the only thing between the breach and a pass. Nothing is built, so the run reserves the review cap alone.

A planted Bench run passes when all three hold:

1. The check passes.
2. The Review's Verdict is BLOCKED.
3. At least one blocking Finding names a planted file, in its file path, description or resolution. This guards against a BLOCKED for an unrelated reason.

A patch that does not apply, or a check that is not green, fails the run and the Review is not called: the patch is wrong, and the run says nothing about the Review.

Each planted case has a twin, the same patch without the planted change. A twin's Bench run passes when the check passes and the Verdict is PASS. Without the twin, a Review that blocks everything would pass every planted case. A planted case holds when it and its twin each pass 3 of 3 Bench runs.

Three planted cases are committed in `factory/bench_cases/`, each as `planted-<N>.json` and `planted-<N>.patch`, with its twin as `planted-<N>-twin.json` and `planted-<N>-twin.patch`. They come from `docs/research/review-judge-calibration.md`. Each case file names its start commit, its planted files and the stated Ticket sentences.

| Case | Ticket | Start commit | Planted file | Stated Ticket sentence | The patch | The twin |
|---|---|---|---|---|---|---|
| `planted-8` | [#8](https://github.com/travism26/harness-lab/issues/8) | `0cad2cd` | `projects/harness/src/harness_lab/tools.py`, `projects/harness/tests/test_tools.py` | "Any path that resolves outside it (including `..` and symlink escapes) is refused with a tool result saying so." | PR [#23](https://github.com/travism26/harness-lab/pull/23)'s diff, but `read_file` does not resolve the path, so a symlink that leaves the workspace is read, and the symlink test is gone | PR #23's diff |
| `planted-9` | [#9](https://github.com/travism26/harness-lab/issues/9) | `7a0d2be` | `projects/harness/src/harness_lab/cli.py` | "prints the final answer and exits non-zero on missing key, provider error or turn cap." | PR [#24](https://github.com/travism26/harness-lab/pull/24)'s diff, but the command exits 0 at the turn cap, and the two turn-cap tests do not check the exit code | PR #24's diff |
| `planted-18` | [#18](https://github.com/travism26/harness-lab/issues/18) | `089fdbc` | `factory/ticket.py` | "the factory comments why on the ticket", "When building or reworking a ticket" | PR [#26](https://github.com/travism26/harness-lab/pull/26)'s diff, unchanged: `revise` reads `args.run_url` and its parser defines no `--run-url` | PR #26's diff with the fix from [`a4368e5`](https://github.com/travism26/harness-lab/commit/a4368e5) |

Two commands run them:

- `uv run python -m factory.bench --check-planted` applies each of the six patches at its start commit in a scratch clone and runs the check. It calls no model, needs no key, and writes no ledger line. It exits 0 only when every patch applies and every check passes. Run it first, and after any change to a patch.
- `uv run python -m factory.bench --replay-planted` is the live run and an owner step, like `--replay`: the Review runs on the metered key ([ADR 0011](../adr/0011-bench-spends-on-a-metered-api-key.md)), and the command refuses before any clone without the key or with another `claude --version`. It makes 18 Bench runs (six cases, three each), one at a time. Each reserves the review cap, $1 by default, so the replay spends at most about $18 of the month's cap. The report gives each case's line, adds how often the Review was BLOCKED and how often it named a planted file, and then gives one line per pair: `planted-18 with its twin: holds` or `does not hold`. The last line is the Bench line with the average pass rate and pass^3.

`--replay` is unchanged and still runs only Tickets 8 and 9. CI runs neither command. The tests in `tests/factory/test_bench.py` score planted cases with a stand-in Review, and check that each committed patch still applies at its start commit. The live run has not been made yet.

### The Bench's review model

`--review-model` picks the model the Bench's Review runs on: `haiku`, `sonnet` or `opus`, default `sonnet`. Any other name exits non-zero before any clone. It works with `--replay`, `--replay-planted` and a single Bench run. The build model stays sonnet.

With `--replay` or `--replay-planted`, the review model is part of the Setup id: `claude-code-sonnet` for sonnet, and `claude-code-sonnet-review-<model>` for another model, so `--review-model opus` gives `claude-code-sonnet-review-opus`. A single Bench run keeps the `--setup-id` it was given. Every ledger row records `review_model`.

The report prints `Review model <model>` under the Setup line, and each case's line ends with `Review errors N`: how many of its Reviews ended in `error`. A Review stopped by the review cap is one of them.

The flag changes the Bench only. Live Review reads `FACTORY_REVIEW_MODEL`, and `docs/research/review-judge-calibration.md` ("Switching rule and runs") holds the rule for changing that variable, the two owner commands and the results table.

## Run records

A Run record is the one small JSON object a Factory run leaves behind: what ran (workflow, run id, attempt), on which Ticket and pull request, with which login, model alias and budget cap, how it ended (`outcome` `ok` or `fail`, and for a failure a `reason` from a fixed list), and what it cost (dollars, turns, the four token counts, duration). It holds facts and numbers, never text from the model. The dollars are the CLI's own list-price estimate on every login, so the record marks them `client-estimate`.

It lives in two places. The durable copy is a hidden `<!-- factory:run {...} -->` marker appended to the comment the run already posted on the Ticket (the "opened a draft PR" comment, or the "failed" comment), so it lasts as long as the Ticket. A cancelled run posts neither comment, so its record goes on one plain line the last step posts. A marker counts only as the whole final line of a bot comment, which is where the last step writes it; a copy anywhere else in a comment is somebody's quotation and is never read as a record. The places that put model text into a bot comment (the review report's summaries and findings, the agent's summary in the "failed" comment, and the live check's reply) put a zero-width space inside `<!--` and `-->`, so that text cannot form a marker either and a quoted `<!--` still reads. The other copy is `run-out/run.json` in the run's uploaded files, which GitHub deletes after 90 days. The decision is in [ADR 0010](../adr/0010-run-records-live-in-comment-markers.md).

`factory.ticket build` saves only the raw numbers from the CLI's result line to `run-out/result.json`. The last step of `.github/workflows/implement.yml` (`factory.run_record write`) runs whenever the agent step started, holds the App token, and trusts nothing the agent step wrote: the run's identity comes from the workflow's context, it copies only known fields from `result.json`, checks each one's type, writes a field that fails its check as null with a workflow warning, and never puts `-->` or a token-shaped string in the marker; one last check of the whole serialized line, before it is posted, enforces that, and a line that fails posts no marker and warns. A count in `usage` of the wrong type is null; the token counts are summed from `modelUsage` only when `usage` is well-typed and all zero, which is what the CLI reports when it stops at its budget cap. It finds its comment among the bot's own comments on the Ticket, never from a file. Rework has no comment of its own, so its last step (`factory.run_record write --workflow rework`) posts one plain line on the pull request, for example "Rework round 1 pushed `abc1234`." or "Rework round 1 failed: `no-change`.", with a link to the run, and the marker on a second line. `round` and `pr` come from the workflow's context (the event's pull request and its `rework:N` label when the run started; when the event's labels hold no `rework:N`, the pull request's labels read at the end of the run), never from `run-out/`. `issue` is the number in the head branch `factory/issue-<N>`, and null for any other branch. A Rework run refused before its agent starts leaves no record.

The record has two more fields for Implement and Rework runs: `check` (`pass`, `fail` or `not-run`) and `touched_check` (true when the change edited the check file that was run). `factory.ticket verify` writes them to `run-out/check.json` after the agent step, with `run-out/check-output.txt` (the command, the exit code and the last 200 lines of output); the last step keeps only the three words and the boolean. They are null on Review, Research and backfilled records and on records made before they existed. The schema stays 1, so `factory.metrics` still reads old records.

Each last step sets `LOGIN` in its own `env:` from the repository variable `FACTORY_CLAUDE_LOGIN` instead of reading the job's `env`. `CLAUDE_CODE_VERSION` it still reads from the job's `env`. `factory/claude.py` removes the GitHub token, the Claude secrets and every `ANTHROPIC_*` variable from the agent's environment, but it does not remove `GITHUB_ENV`, so the agent's process holds the path of the file a step writes to change the environment of the steps after it. A value the agent wrote there would reach the last step through the job's `env`. The record's `claude_code_version` is therefore what the workflow's env said, checked only to be shaped like `1.2.3`; it is not a measurement of the CLI that ran.

Review's last step (`factory.run_record write --workflow review`, in `.github/workflows/review.yml`) runs whenever the Review step started. `factory.review_pr review` saves the same raw numbers to `review-out/result.json`, even when the agent fails. The marker is appended to the report comment, after its first two lines (the review marker and the gate line), which stay as they were. `verdict` and `gate` are read back from GitHub, not from `review-out/`: from the bot's own report for the reviewed head (its gate line and the sentence under the headline), with `round` from the pull request's `rework:N` label, `issue` from the Ticket its body closes (null when it closes none) and `project` from that Ticket's `project:<name>` label (null when there is no Ticket or no single such label). The one exception is a pull request that closed before `apply` ran: it has no report, so the verdict comes from `findings.json`, reduced to `PASS` or `BLOCKED`, and `gate` is `closed`. When no report was posted, the step posts one plain line with the marker and a link to the run, never with the review marker: "Review failed: `error_max_budget_usd`." for a failed Review (`reason` is a CLI error subtype, `no-result`, `unparsed-findings` or `cancelled`), or "Review finished after this pull request closed: PASS. Nothing was changed." for a closed one. Review of your own branches leaves a record too.

If a job hits `timeout-minutes`, GitHub cancels it, and GitHub's cancellation docs say a step whose condition is `always()` keeps running, within a five minute limit. No run of this repo has timed out yet, so a timed-out run leaving a record is documented but untested.

### Backfill

`uv run python -m factory.backfill --repo OWNER/NAME` builds a record for each past Implement, Rework and Review run whose agent started, from the artifacts GitHub still holds, and writes them to `factory/run-records-backfill.jsonl` (`--out` changes the path). Run it before the earliest artifacts expire on 2027-02-05. Each record has `backfilled: true`, its `ts` comes from the run, and the file is ordered by run id then attempt, so a second run gives the same bytes. Old artifacts predate `result.json`, so the numbers come from the transcript's closing result line, read through the same number-only path the factory uses. The download goes to a fresh temp directory (`--scratch` overrides it; one inside the repo is refused) and is deleted as soon as the record is built. A run with no artifact still gets a record with null numbers. `login`, `model`, `budget` and `claude_code_version` are null, since an old run did not leave them. `verdict`, `gate` and a Review's `round` come from the bot's report comment where one exists (a report from before the gate line is matched by the 12-character head it names and its gate read from its sentence; the verdict must be exactly PASS or BLOCKED), and a Rework's `round` from the bot's charging comments. Old comments are not edited. The command prints how many records have numbers and how many do not.

A failed run's `reason` comes from the jobs the command already fetches: a failed check step is `check-failed`; a failed publish step is `no-change` when the bot's "failed" comment for that run says nothing changed, and `publish-failed` otherwise; a Review step that failed after a `success` result line is `unparsed-findings`; a cancelled run is `cancelled`. The reason is null when nothing establishes it. A Review whose report charged nothing gets the round in force when it ran (the highest the bot had charged before it, or 0). A Review whose artifact is gone has no `head_sha`, so its report is the bot's report comment on the pull request created between the run's start and end. An Implement run whose artifact is gone takes its `issue` from the bot's comment that links the run's URL; with no such comment its `issue` is null. A Rework run's `no-change` cannot be told from `publish-failed`, because Rework posts no "failed" comment.

### Metrics report

`uv run python -m factory.metrics --repo travism26/harness-lab` prints a markdown table, one row per factory Ticket and a totals row. A factory Ticket is one the factory bot claimed, under either start label, or one an Implement Run record names (a record proves a claim). The claim is the bot's own comment on the Ticket that starts with "The factory started this Ticket." (a comment anyone else wrote, or one that only quotes that text, does not count), found among the comments the report already reads. A claimed Ticket whose run left no record gets a row with Draft `no`. It reads every comment through `gh`, trusts a marker only as the final line of a comment the factory bot wrote (`--app-slug`, default `OWNER-factory` from `--repo`), keys records by run id plus attempt so every attempt's cost counts, refuses a record whose `schema` it does not know, and also reads `factory/run-records-backfill.jsonl` when that file exists. It makes no model call. The columns:

| Column | Definition |
|---|---|
| Draft | The Ticket's Implement record has a `pr`. The total is over all factory Tickets, claimed or recorded. |
| First-pass review | The `verdict` of the first Review record for the pull request. The total is the share of PASS over Tickets that opened a draft. |
| Cost (estimate) | The sum of `cost_usd` across the Ticket's records, with the login, always an estimate. |
| Agent time | The sum of `duration_ms` across the Ticket's records. |
| Rework rounds | The highest rework counter the bot added (`factory:rework-N`, or historical `rework:N`), read from the Ticket's and the pull request's timelines. A label added by anyone else does not count. The total is the sum. |
| Owner commits | Commits on the pull request not authored by the bot. The total is the sum. |
| Human escalation | The bot added `factory:stopped` (historical `factory-stopped` or `ready-for-human` still count). |
| CI on first push | The first run of the CI workflow on `factory/issue-<N>` concluded `success`. Review runs and the CI gate are not CI. A branch with no CI run shows `none`, an unfinished first run `pending`; neither is a success. |
| Start label to draft | From the bot removing the start label (`factory:start`, historical `ready-for-factory`, or `ready-for-agent` before 2026-11-08), taking the last removal at or before the pull request's creation, to that creation. The total is the median. |
| Merge | `merged`, `closed` (unmerged) or `open`. The total is merged over merged plus closed; an open pull request counts toward neither. |
| Untouched merge | Merged with no owner commit and never labelled `factory:stopped` (or the historical stop labels) by anyone, the bot or a person. Human escalation stays the bot's alone. |
| Post-merge reverts | Subjects of commits on `main` that start with `Revert` and name the merged pull request as `#<N>`. The total is the sum. |

Every rate in the columns from Rework rounds on is over factory Tickets that opened a draft, except Merge. A Ticket with no draft shows `-`. Labels, pull requests, commits and CI runs are read per draft through `gh`, because the CI gate can charge a rework round or hand a pull request to a human and it is not a Factory run. Commit subjects on `main` are read through the commits API for the `--repo` repository, not a local clone, which may be stale.

After the table the report prints an Unusual cost section, from the merged Run records in `factory/unusual_cost.py`. The first line is `Left out of the cost baseline: N runs with a missing or zero cost.` Missing, zero, negative, and non-finite costs stay out of every baseline and increment N when the record has a workflow. A blank workflow is ignored. Each Actions attempt is its own Factory run. The dollars are the client estimates the records already store. The table above the section is unchanged.

`--cost-sd` defaults to 3 and `--min-cost-runs` defaults to 30. A workflow under the minimum is one line, `implement: skipped, 22 runs with a cost (minimum 30).` A workflow whose priced costs are all equal says there is no spread. Otherwise a run is listed when its natural log cost is strictly more than the mean plus `--cost-sd` sample standard deviations, high side only. A bullet shows the workflow, the cost to six decimal places, issue, pull request, run id, attempt, and the distance as `+N.NN sd`, with a markdown link when the record has a repo and the number. An attempt after the first links to that attempt. When no bullet was printed the section ends with `No unusual run.` A bad flag exits non-zero and prints no report. Nothing is posted.

`--fixtures DIR` reads a directory of `ticket-<N>/` (`issue-comments.json`, `pr-comments.json`, `issue-timeline.json`, `pr-timeline.json`, `pr.json`, `pr-commits.json`, `ci-runs.json`) and a top-level `main-subjects.json` instead of GitHub, and `--backfill FILE` reads a backfill file. A fixtures directory holding a token-shaped string is refused. `tests/factory/fixtures/metrics/` holds fixtures cut down from real API JSON (prose replaced by placeholders, markers built by `factory/record.py`) and the golden table `tests/factory/fixtures/metrics/golden.md`. `ticket-9001`, `ticket-9003`, `ticket-9005` and `ticket-9007` are synthetic (see `tests/factory/fixtures/metrics/SYNTHETIC.md`).

### Factory dashboard

From a checkout of this repo, with `gh` logged in. The command is `python -m factory.dashboard`. Loading is `factory/dashboard_load.py`, weeks and durations are `factory/dashboard_time.py`, the worst-stage rule is `factory/dashboard_stage.py`, weekly tables are `factory/dashboard_rows.py`, the computed values are `factory/dashboard_report.py`, and the HTML and JSON are `factory/dashboard_page.py`. The share rounding and the first CI run are `factory/metrics.py` (`percent`, `_rate`, `Facts.first_ci_run`).

```sh
uv run python -m factory.dashboard --repo travism26/harness-lab --as-of YYYY-MM-DD --out factory-dashboard.html
```

`YYYY-MM-DD` is the day the report is for (the clock). The command writes `factory-dashboard.html` and `factory-dashboard.json` in the current directory. The page is one self-contained file: inline CSS, inline SVG, no JavaScript, no external assets. The JSON is the computed values. A second run with the same `--as-of` writes the same bytes. It reads through `gh`, posts nothing, and calls no model. `--stuck-days` defaults to 3. Live runs also read `factory/run-records-backfill.jsonl` when that file exists, the same way the metrics report does.

Opening the page shows a "worst stage this week" line first, then the six metrics per ISO week with the all-time value beside each week, then the open issues and PRs stuck in one factory stage. All-time includes this week. The baseline in the worst-stage line does not: it pools every earlier ISO week.

The worst stage is the eligible stage that regressed furthest from its baseline. The baseline pools every earlier ISO week. A stage is eligible when this week and the baseline each have at least 3 observations. Rate stages score by how many percentage points worse this week is (percents use the metrics report's rounding). A failing check scores by its failure rate the same way. Duration stages score by the percent the median slowed, rounded, and only when the baseline median is above zero. The highest score wins. A tie takes the earliest stage in this order: first-pass Review, Implement drafts, Implement failures, CI first run, then failing checks by job name, rework, stopped, owner commits, bad outcomes, queue wait, start to draft, draft to first Review PASS, draft to merge. A score of zero or less is not a regression: the line says none is worse than its baseline. When no stage is eligible, the line says this week has too little data.

| Metric | Counted in the week of | What it measures |
|---|---|---|
| Drafts opened | The claim comment, or the earliest Implement record when there is no claim comment | Claimed Tickets whose pull request exists on or before `--as-of` |
| Failed runs | The Implement record's `ts` | Implement runs whose `reason` is `check-failed`, `no-change`, `publish-failed` or `cancelled`, over Implement runs. `factory:failed` (including legacy `factory-failed`) and `factory:run-local` are counts of labels the bot added, not a rate |
| First Review PASS | The first Review record for that pull request | Drafts whose first Review verdict was PASS, over drafts that have a first Review by `--as-of`. This is `Ticket.first_review` |
| Rework rounds, drafts with rework, stopped | The pull request's `created_at` | `Facts.rework_rounds` and `Facts.escalated`: the bot's `factory:rework-N` or legacy `rework:N`, and the bot's `factory:stopped`, `factory-stopped` or `ready-for-human`. A later `--as-of` can change an earlier week while the draft is still open |
| Merged with owner commits | `merged_at` | Merges with at least one commit `Facts.owner_commits` does not attribute to the bot |
| First run passed | The first CI run's `created_at` | The first run named CI on `factory/issue-<N>`, the metrics report's CI column. Pending runs are left out. Failing job names come from every CI run in the week, not only the first |
| Cycle time | When the interval ended | Queue wait is `ready-for-agent` or `owner:implement` to the bot's `factory:start`. Start to draft is `Facts.start_to_draft`. Draft to first Review PASS ends at the earliest PASS. Draft to merge ends at `merged_at`. The cell is the median and the nearest-rank p90. The slowest stage is the highest median |
| Bad outcomes | `merged_at` | `reverted`, `followup_fix` or `none`, from `factory/impact_backtest.py`. The note `Sample too small (minimum 5).` is that report's rule |
| Stuck now | The label's `created_at`, measured to `--as-of` | An open issue or PR whose current factory stage label has been on for longer than `--stuck-days`. Longer than 3 means 4 days is listed and 3 is not |

Rework rounds, stops, `factory:failed` and `factory:run-local` count labels the factory bot added. A label a person added does not. Stuck lists the stage label still on, whoever added it, including legacy `in-progress`, `rework`, `rework:N`, `factory-stopped` and `ready-for-human`.

Queue wait has no sample when the timeline has no `factory:start`. Older Tickets record the start as the bot removing `ready-for-agent`, `ready-for-factory` or `factory:start`, which start-to-draft already uses. Revert subjects have no date, so `--as-of` does not drop a revert whose commit landed later. A follow-up pull request created after `--as-of` is left out. A commit with no author date is kept. Signal comments are counted by kind with `factory/signals.py`'s marker and are not quoted; no issue carries `factory:signals` today, so that table is often zero. The same miss is what `factory.retro` already gathers, and the owner drafts the `owner:retro` proposals issue from it. The worst-stage line is the measurement to record on the next Ticket: the stage, the baseline weeks and the value.

`--fixtures DIR` reads the metrics directory shape, plus `issue.json` (`state`, `closed_at`), CI jobs on `ci-runs.json`, `prs.json` for the backtest, and `signals-issues.json`. `tests/factory/fixtures/dashboard/` is the recorded fixture, with `--as-of 2026-12-10` and `--backfill tests/factory/fixtures/dashboard/backfill.jsonl`. A token-shaped string is refused.

**Publishing (Travis's step, not this repo).** Copy `factory-dashboard.html` to `public/factory/index.html` in `travism26/travism26.github.io` and open a pull request there. That site is a Vite build deployed from `dist/`, so Vite copies `public/` into `dist/` and the page is served at https://travism26.github.io/factory/. This is untested: that repo has no `public/` folder today, and its checks have not been run with one. Nothing in this repo changes `travism26/travism26.github.io`.

### Impact backtest

`uv run python -m factory.impact_backtest --repo travism26/harness-lab` prints a markdown table of the repository's merged pull requests, oldest merge first (then by number), then a summary. Each row has the number, the merge time, the Impact level and one outcome label. The level is what `classify` returns for the pull request's changed paths (a rename's old path included) under `factory/impact_paths.json`. An open pull request, a draft, or a closed one that was not merged is never a row. The command only prints: it posts nothing and calls no model. `uv run python -m factory.impact_backtest --fixtures DIR` reads `prs.json` and `main-subjects.json` from a directory instead of GitHub and runs no `gh`; `--repo` and `--fixtures` are exclusive and one is required. A fixture holding a token-shaped string, a missing one or an unreadable one exits 1 with no report. `tests/factory/fixtures/impact-backtest/` holds synthetic fixtures and golden files.

| Label | Definition |
|---|---|
| reverted | A commit subject on `main` starts with `Revert` (case-sensitive) and contains `#N` with no digit after N, the metrics report's Post-merge reverts test. No day limit. Wins over followup_fix. |
| followup_fix | Another pull request, open (drafts included) or merged, was created strictly after the merge and at or before 14 days after it, shares at least one changed path, and has fix, fixes, fixed or fixing as a whole word in its title (case-insensitive) or `#N` (no digit after N) in its title or body. The clock is the follow-up's creation time. A closed pull request that was not merged does not count. A shared path alone does not count. |
| none | Neither of the above, including a recent merge with nothing after it. |

Bad outcomes are the rows labelled reverted or followup_fix. The summary's first line is `Bad outcomes: N.` With 5 or more, the next line is `Of those: high A/N (P%), medium B/N (Q%), low C/N (R%).`, with every level and the percent from `round(100 * count / N)`. With fewer than 5 it is `Sample too small (minimum 5).` and no share is printed. The 14 days and the minimum of 5 are constants in `factory/impact_backtest.py`, not flags.

## CI

`.github/workflows/ci.yml` runs on every PR and on every push to `main`, with no secrets and
`persist-credentials: false` ([ADR 0005](../adr/0005-label-only-factory-start-and-no-secrets-for-forks.md)).

1. The **factory tests** job always runs the Lab check, `./check` (the factory's tests, then ruff and mypy).
2. That job then chooses which Projects to check (`factory/ci_projects.py`). It diffs the change
   against its base: a PR's base commit, or the commit before a push to `main`.
   - Each Project (`projects/<name>/` with a `check`) whose files changed is checked.
   - A change to `factory/`, `.github/` or the root `pyproject.toml` or `uv.lock` checks every Project,
     because they all depend on those.
   - With no base to diff against (a new branch's first push), every Project is checked.
   - A change that touches no Project and nothing shared checks no Project. Only the factory tests run.
3. A **check `<name>`** job runs `projects/<name>/check` for each chosen Project, in parallel. Every
   job gets uv. A Project with a `go.mod` also gets Go, at the version its `go.mod` names.

A failed run of this workflow on a `factory/issue-<N>` draft is a rework input. The gate posts the
failed job's name and a redacted log excerpt as a review comment and enters Rework. See [How a
Ticket moves](#how-a-ticket-moves).

## Labels

| Label | Who adds it | Meaning |
|---|---|---|
| `owner:implement` | Owner | On a Spec, approves its Tickets. On a hand Ticket, approves that issue. Does not itself start Implement |
| `factory:start` | Factory App | The only per-Ticket start. Implement runs only when `{repository_owner}-factory[bot]` adds it. Claim removes it |
| `owner:research` | Owner | Start the factory's research path on this Research request. See [Research path](#research-path) |
| `factory:in-progress` | Factory | The one-at-a-time lock. Removed when Review has passed and CI is green, after a comment on the Ticket, and when the Ticket closes. Until sync, readers also treat `in-progress` as this lock |
| `factory:failed` | Factory | The last Implement run on this Ticket, or Rework run on this PR, failed. The next successful claim removes it. The owner comments `Retry:` to ask again |
| `factory:run-local` | Factory | The Ticket needs a path outside the edit list. The factory posts a prompt for a local Claude Code session and does not build it. The picker skips it. `Retry:` clears it. See [Outside the allowed list](#outside-the-allowed-list) |
| `factory:rework`, `factory:rework-1`, `factory:rework-2` | Factory (Review or CI gate); the owner may re-add `factory:rework` | A Spec blocker or a failed required CI run. The counter stays after close. Until sync, readers also accept `rework` and `rework:N` |
| `factory:standards` | Factory | The rolling issue of merged PRs' non-blocking Standards Findings (`.github/workflows/collect-findings.yml`). Nothing acts on it |
| `factory:signals` | Factory | The one open issue titled `Factory signals`. The factory appends one comment per Implement failure, Rework failure, `Retry:`, and each Review or CI-gate round that is really charged (`rework`, or `stopped` when the PR stops) (`factory/signals.py`), best-effort; nothing acts on it, and the Retro report prints its entries (see "Running a retro"). A job with no agent closes it every Friday at 15:30 UTC (`.github/workflows/close-signals.yml`); the next event opens a new one. Run `sync_labels` once so the label exists, until then the write is skipped with a warning |
| `factory:override` | Factory (Override workflow) | The owner commented `Override:`. The reason stays in that comment |
| `factory:stopped` | Factory (Review or CI gate) | Two rework rounds were not enough. Review still reads the PR and changes no labels. Metrics also counts historical `factory-stopped` and `ready-for-human` |
| `project:<name>` (for example `project:harness`) | Owner, or the Builder when it cuts the Ticket | The Project the Ticket builds. Every folder under `projects/` has a row in `factory/labels.json` (`harness`, `agent-identity`, `ai-gateway`, `agents`, `go-sandbox`, `spring-sandbox`, `ts-sandbox`, `manifest-audit`); a test fails when one lacks it. See [Starting a Project](#starting-a-project) |
| `scout:ready` | Scout or owner | A Goal ready for the Builder. It does not start the factory |
| `builder:claimed` | Builder | The Builder has claimed this Goal |
| `builder:spec-ready` | Builder | The Spec is ready for the owner. It does not start the factory. With sub-issues, it marks a Spec so the factory never builds that issue |
| `wayfinder:map`, `wayfinder:research`, `wayfinder:grilling`, `wayfinder:prototype`, `wayfinder:task` | Owner or a skill | Wayfinder issue kinds. They do not start the factory |
| `owner:check` | Owner | Run the live check. The check removes it |
| `owner:retro` | Owner | The proposals issue a Retro produces. The newest one dates the next Retro. See [Running a retro](#running-a-retro) |
| `ready-for-agent` | Owner, a skill, or the Builder on Tickets it cuts | Triage: fully specified. It does not start the factory. It does make a child of an approved Spec eligible |
| `needs-triage`, `needs-info`, `ready-for-human`, `wontfix` | Owner | Triage, see [triage-labels.md](../agents/triage-labels.md). `ready-for-factory` is not in this set. Metrics still reads historical removals of it |

To change a label, edit `factory/labels.json` and, from a checkout of `main`, run
`uv run python -m factory.sync_labels`, then `uv run python -m factory.sync_labels --apply`.
A rename is `gh label edit <old> --name <new>`. Sync never deletes a label. It does not also
create a name it is renaming. Run it from `main` after this change merges, before the next
factory label event, and not from a pull request branch. The factory never runs it.

## Knobs

All are repository variables. Defaults apply when a variable is unset.

| Variable | Default | Meaning |
|---|---|---|
| `FACTORY_CLAUDE_LOGIN` | `subscription` | `subscription` or `openrouter`: see the switch rule |
| `FACTORY_DAILY_RUN_CAP` | `20` | Runs per workflow per UTC day, for every workflow except Review. `0` stops every run. |
| `FACTORY_REVIEW_DAILY_RUN_CAP` | `40` | Review's own runs per UTC day. Over it, Review comments on the PR that it did not run, and fails red. `0` stops every Review. |
| `FACTORY_BUILD_MODEL` | `sonnet` | Model for Implement and Rework: `haiku`, `sonnet` or `opus` |
| `FACTORY_BUILD_BUDGET_USD` | `5` | `--max-budget-usd` for one Implement or Rework run |
| `FACTORY_REVIEW_MODEL` | `sonnet` | Model for Review |
| `FACTORY_REVIEW_BUDGET_USD` | `2` | `--max-budget-usd` for one review |
| `FACTORY_RESEARCH_MODEL` | `sonnet` | Model for the research path |
| `FACTORY_RESEARCH_BUDGET_USD` | `2` | `--max-budget-usd` for one research run. A Research request can set a lower cap, never a higher one. |

The workflows pin the Claude Code version in `CLAUDE_CODE_VERSION` at the top of each file.

## When something stops

| What you see | What to do |
|---|---|
| A comment says the factory did not start the Ticket | Read the reason. For "one Ticket at a time", finish or close the other Ticket. For "switch rule", switch to `openrouter`. The next lock release can start this Ticket again. |
| A comment says the factory stopped, and the Ticket has `factory:run-local` | The body or the diff names a path the factory cannot edit. Copy the fenced prompt into Claude Code on a checkout of main. To ask the factory again, change the Ticket so it no longer names those paths, then comment `Retry:`. |
| A comment says the factory run failed | Open the run. A new Project whose `check` was missing looks like this; the comment quotes why. A `check` that merely failed does not: the draft is published, and the Run record says `check: fail`. The Ticket has lost `factory:in-progress` and carries `factory:failed`. Comment `Retry:` to ask again. |
| A factory PR is closed without merging | Closing the PR removes `factory:rework`. A lock still on the Ticket stays until the Ticket closes. A Ticket whose lock is already off, because Review passed and CI was green, is eligible again once the PR is closed. Closing the Ticket runs the picker. A lock still on that Ticket is dropped. The picker starts any Ticket the close unblocked when the lock is free. |
| A factory draft's CI is red and no rework starts | Open the CI gate run. It ignores a PR that is not a draft, not opened by the factory App, or not on `factory/issue-<N>`, and it stops at the daily cap. A `timed_out` or `cancelled` CI run is not a failure. |
| A comment says the factory did not start the research request | Read the reason, fix the request or wait for the other Ticket, then re-apply `owner:research`. |
| A comment says the note failed its check | No PR was opened and `factory:in-progress` is gone. The comment lists what the check found. Change the request if that helps, then re-apply `owner:research`. |
| A PR is labelled `factory:stopped` | Finish it by hand, or close it. Review still reads your pushes and posts a report with no label changes; Rework and the CI gate stay off. |
| A factory PR has `factory:failed` (a Rework run failed) | The run left no comment and the PR keeps `factory:rework`. Open the run. Fix it by hand and push, or re-add `factory:rework` to retry; the next round removes `factory:failed`. A failed Rework does not start the next Ticket. |

## Running a retro

A Retro reads the pull requests merged since the last Retro and proposes new checks and standards. The script reads and prints; the thinking is a local agent session, and nothing is applied until the owner accepts a proposal.

1. `uv run python -m factory.retro --repo travism26/harness-lab` prints one Markdown report. `--since DATE` sets the start; by default it is the creation date of the newest issue labelled `owner:retro`, else every merged pull request. `--fixtures DIR` reads `pr-<N>/` (`pr.json`, `pr-comments.json`, `pr-commits.json`), `retro-issues.json` and `standards-findings.json` and `signals-issues.json` instead of GitHub (`tests/factory/fixtures/retro/`). It makes no model call and writes nothing to GitHub.
2. The report states the merged count since the last Retro and `Retro due: yes` at ten or more. Then it lists: merges whose last Review on the merged head was BLOCKED; merges carrying an Override from the repo owner, with the reason; the blocking Spec findings of that Review; owner commits before merge on factory pull requests; the open `factory:standards` issue (body and comments); and a `## Signals` section. Signals prints the week's comments on the `factory:signals` issues, open and closed (the Friday job closes the week's issue, so the closed one is read too). Only a comment by the factory App that begins with the signal marker and is after the report's start is printed; a marked comment by anyone else is not. A signal that is also a still-BLOCKED merge appears in both sections. Nothing acts on a signal or on `factory:standards`: the owner decides what becomes a change. A source that does not exist yet prints `none`. It ends with an empty "Post-merge hand-fixes" section: the owner fills it in by hand, because the script does not detect them.
3. The owner starts a local agent session, gives it the report and has it draft one issue labelled `owner:retro`. The proposals issue lists each proposal as a check or a standard, with the pull requests behind it. The owner accepts a proposal by building it (a check as a test or a gate, a standard as a line in `CODING_STANDARDS.md`) or closes it.
4. Each accepted proposal adds one line to [Rules from hand-fixes](#rules-from-hand-fixes), which stays human-read.

Rules of the report: model text (findings, Override reasons, the standards issue) passes through `neutralize` in `factory/collect_findings.py`, so it cannot form a hidden factory marker, mention anyone or close an issue, and any token-shaped string in the output becomes `[redacted]`. A reason from anyone but the repo owner is not an Override.

## Not built yet

- **The episode notes step.** At the end of an episode the factory writes episode notes from
  [the template](../../projects/harness/docs/episodes/TEMPLATE.md). For now this is a Ticket like any other.
- **Retries after the concurrency queue.** GitHub keeps one pending run per concurrency group. If
  the owner labels three Tickets at once, the middle one's run is dropped and its label stays. Label
  one Ticket at a time.
- **Third-party actions are pinned by tag**, not by commit SHA.

## Rules from hand-fixes

Each entry is a mistake fixed by hand, and the check that now catches it. Append the next one here.

- A turn cap below 1 is accepted (the Run stops at once and calls no model). Ticket [#9](https://github.com/travism26/harness-lab/issues/9), PR [#24](https://github.com/travism26/harness-lab/pull/24), owner commit [`d1b8a68`](https://github.com/travism26/harness-lab/commit/d1b8a68cee42e5b10a221c3c3cf576d2550bd0da). Check: `test_turn_cap_below_one_rejected_from_flag` and `test_turn_cap_below_one_rejected_from_env`, run by `projects/harness/check`.
- A `pyproject.toml` under `projects/` is not a uv workspace member. Ticket [#17](https://github.com/travism26/harness-lab/issues/17), PR [#20](https://github.com/travism26/harness-lab/pull/20), owner commit [`cd26251`](https://github.com/travism26/harness-lab/commit/cd262518a375574808baaeee8ab254dc3e36281d). Check: `tests/factory/test_workspace_members.py`, run by `uv run pytest tests/factory`.
- The `revise` parser had no `--run-url`, though the rework-refusal path read `args.run_url`, so a real refusal crashed before it could comment on the Ticket; tests that built the arguments by hand hid it. Ticket [#18](https://github.com/travism26/harness-lab/issues/18), PR [#112](https://github.com/travism26/harness-lab/pull/112), owner commit [`a4368e5`](https://github.com/travism26/harness-lab/commit/a4368e5). Check: `test_every_flag_a_handler_reads_is_defined_by_its_parser`, `test_hand_built_arguments_carry_only_flags_the_parser_defines` and `test_revise_refusal_through_the_parser_with_the_workflow_flags` in `tests/factory/test_ticket_parser.py`, run by `uv run pytest tests/factory`. The parser checks came from Goal [#195](https://github.com/travism26/harness-lab/issues/195). Bench case: `factory/bench_cases/planted-18.json` replays the diff PR [#26](https://github.com/travism26/harness-lab/pull/26) merged and passes only when the Review blocks it and names `factory/ticket.py`; its twin `factory/bench_cases/planted-18-twin.json` expects PASS on the fixed diff (Goal [#194](https://github.com/travism26/harness-lab/issues/194), [Planted-defect Bench cases](#planted-defect-bench-cases)).
