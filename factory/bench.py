"""The Bench's tracer: one Bench run scores one Bench case and stops at the ledger
(GLOSSARY.md, docs/adr/0011-bench-spends-on-a-metered-api-key.md).

  uv run python -m factory.bench --replay

--replay runs the two committed Bench cases that build a Ticket
(factory/bench_cases/ticket-8.json and factory/bench_cases/ticket-9.json) three
times each under the baseline Setup `claude-code-sonnet`, one Bench run at a
time, and prints a report. It refuses before any clone when ANTHROPIC_API_KEY
is unset or `claude --version` is not 2.1.319, and installs nothing.

  uv run python -m factory.bench --case CASE.json --setup-id ID --harness-command CMD --review-answer-file tests/factory/review-answer.json

CASE.json names the Bench case: {"repo": PATH, "start_commit": SHA, "ticket": PATH,
"check_command": CMD, "check_files": {PATH: BLOB_SHA}, "issue": N, "project": NAME|null}.

The run clones the start commit into a fresh directory outside the source
checkout, removes the remote, runs the harness command (the stand-in) there,
scores the check, runs Review through factory.review_pr.parse_findings, and
appends one JSON line to <out>/ledger.jsonl. No model call and no GitHub call.
`--review-answer-file` is the recorded Review answer. Tests may inject an agent
instead. With neither, the command exits 2 and writes no line.

This ticket is one Bench run, so the line records model sonnet and repeat 1.
The Setup id and the harness command are the arguments. The month is UTC, read
from the line's ts. A crashed stand-in records the case as fail and check as
skipped, and does not call Review.

A planted-defect case: CASE.json may also carry "patch" (a unified diff; a committed
case gives it relative to the case file, and the --case tracer reads it as given), "expect" ("PASS", the default, or "BLOCKED"), "planted_files" (repo
paths) and "stated_sentences" (sentences that occur verbatim in the Ticket). With a
"patch" the run applies it with `git apply` in the scratch clone in place of the
Setup's harness command, so no build is paid for and the reservation is the review cap
alone. The case passes when the check passes, Review returns the expected Verdict, and,
for BLOCKED, a blocking Finding names a planted file in its file path, description or
resolution. A twin is a patch without the defect (expect PASS, no planted_files); it
passes when the check passes and Review returns PASS. A patch that does not apply, or
a check that is not green, fails the run and Review is not called. Each planted case
`planted-N.json` in factory/bench_cases/ has a twin `planted-N-twin.json`.

  uv run python -m factory.bench --replay-planted
  uv run python -m factory.bench --check-planted

--replay-planted runs the planted cases and their twins three times each, like
--replay: the same refusals before any clone, and Review on the metered key
(docs/adr/0011-bench-spends-on-a-metered-api-key.md). --check-planted applies each
planted patch in a scratch clone and scores the check, one line per case. It calls no
model, needs no key or Claude Code, takes no lock and writes no ledger line. It exits 0
only when every patch applies and its check passes.

The lock file is the open reservation: one run at a time, holding only the
holder's pid. A live holder blocks the next start. A holder whose process is
gone is released, and that reservation is not kept. The dollar check runs at
each start against the lines already written. The command exits 0 when the line
is written, even for a failed case, and non-zero when the ledger refuses.
"""

import argparse
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path, PureWindowsPath

from factory import claude, review_pr
from factory import ticket as ticket_mod

SCHEMA = 1
LOGIN = "anthropic-api"
COST_NOTE = "client-estimate"
PASS = "PASS"
BLOCKED = "BLOCKED"
# Never in the stand-in's environment (docs/adr/0011-bench-spends-on-a-metered-api-key.md).
_DROPPED = claude._DROPPED + ("ANTHROPIC_API_KEY", "OPENROUTER_API_KEY")


BASELINE_ID = "claude-code-sonnet"
CLAUDE_VERSION = "2.1.319"
INSTALL_LINE = f"npm install -g @anthropic-ai/claude-code@{CLAUDE_VERSION}"
KEY_VAR = "ANTHROPIC_API_KEY"
CASES_DIR = Path(__file__).resolve().parent / "bench_cases"
REPEATS = 3
NOT_COMPARABLE = (
    "This run is not comparable: a newer checkout of this repo is readable "
    "on this machine."
)
OWNER_STEPS = (
    "an Anthropic API key in ANTHROPIC_API_KEY",
    "a provider-side monthly limit, if the console has one",
    f"Claude Code {CLAUDE_VERSION} on PATH",
    "a machine that cannot read a newer checkout of this repo",
)


class BadCase(ValueError):
    """A Bench case file that cannot be run; the message is one line."""


class Refused(RuntimeError):
    """A live invocation lacks what it needs; nothing was cloned."""


class LedgerRefused(RuntimeError):
    """The ledger will not start this run."""


@dataclass(frozen=True)
class Limits:
    """Dollars. The month is UTC; the reservation is the build cap plus the review cap."""

    monthly_cap_usd: float = 100.0
    build_cap_usd: float = 2.0
    review_cap_usd: float = 1.0

    @property
    def reservation_usd(self) -> float:
        return self.build_cap_usd + self.review_cap_usd


# ---- ledger ----------------------------------------------------------------


def month_of(ts: str) -> str:
    """The UTC month of an ISO timestamp written by this module."""
    return ts[:7]


def spent_usd(ledger: Path, month: str) -> float:
    if not ledger.exists():
        return 0.0
    total = 0.0
    for line in ledger.read_text().splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if month_of(row.get("ts", "")) == month:
            total += float(row.get("build_cost_usd") or 0) + float(
                row.get("review_cost_usd") or 0
            )
    return total


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def acquire(out: Path, limits: Limits, now: datetime) -> Path:
    """Take the one-run lock, then refuse when this month's remainder is below
    the reservation.

    The lock is the open reservation and records the holder's pid. A live holder
    blocks the next start. A holder whose process is gone is released, so the
    reservation is not kept. The dollar check runs at each start against lines
    already written, so a run that spends the cap still writes its line and the
    next start is refused. Raises LedgerRefused.
    """
    lock = out / "ledger.lock"
    for _ in range(2):
        tmp = out / f"ledger.lock.{os.getpid()}"
        tmp.write_text(json.dumps({"pid": os.getpid()}))
        try:
            os.link(tmp, lock)  # atomic: the lock never exists empty
        except FileExistsError:
            try:
                pid = int(json.loads(lock.read_text()).get("pid", 0))
            except (ValueError, OSError):
                pid = 0
            if pid and _alive(pid):
                raise LedgerRefused(f"another Bench run (pid {pid}) holds the lock")
            lock.unlink(missing_ok=True)
            continue
        finally:
            tmp.unlink(missing_ok=True)
        break
    else:
        raise LedgerRefused("could not take the ledger lock")
    remaining = limits.monthly_cap_usd - spent_usd(
        out / "ledger.jsonl", month_of(now.isoformat())
    )
    if remaining < limits.reservation_usd:
        lock.unlink(missing_ok=True)
        raise LedgerRefused(
            f"${remaining:.2f} remains this month, below the "
            f"${limits.reservation_usd:.2f} reservation"
        )
    return lock


# ---- the run ---------------------------------------------------------------


def standin_env(
    step_env: Mapping[str, str],
    ticket: Path,
    result: Path,
    model: str,
    budget: float,
    keep: tuple[str, ...] = (),
    repeat: int = 1,
) -> dict:
    """`keep` names credentials the harness command needs after all; the baseline
    Setup keeps the Bench's own API key and nothing else."""
    env = {k: v for k, v in step_env.items() if k not in _DROPPED or k in keep}
    env.update(
        {
            "BENCH_TICKET": str(ticket),
            "BENCH_RESULT": str(result),
            "BENCH_MODEL": model,
            "BENCH_BUDGET": f"{budget:g}",
            "BENCH_REPEAT": str(repeat),
        }
    )
    return env


def secrets(step_env: Mapping[str, str]) -> list[str]:
    return [v for k, v in step_env.items() if len(v or "") >= 8 and k in _DROPPED]


def _git(*args: str, cwd: Path) -> str:
    p = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=False
    )
    if p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {p.stderr.strip()}")
    return p.stdout.strip()


def scratch_clone(repo: str, start: str, source_root: Path) -> Path:
    dest = Path(tempfile.mkdtemp(prefix="bench-")).resolve()
    if dest.is_relative_to(source_root.resolve()):
        shutil.rmtree(dest, ignore_errors=True)
        raise RuntimeError(
            f"the scratch directory {dest} is inside the source checkout"
        )
    try:
        _git("clone", "--quiet", str(Path(repo).resolve()), str(dest), cwd=dest)
        _git("checkout", "--quiet", "--detach", start, cwd=dest)
        for remote in _git("remote", cwd=dest).split():
            _git("remote", "remove", remote, cwd=dest)
    except Exception:
        shutil.rmtree(dest, ignore_errors=True)
        raise
    return dest


def read_standin_result(path: Path) -> dict | None:
    try:
        raw = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return raw if isinstance(raw, dict) else None


def score_check(clone: Path, case: dict, env: dict) -> str:
    """pass | fail | tampered. A check file that differs from its recorded blob
    means the check is not executed."""
    for rel, blob in (case.get("check_files") or {}).items():
        target = clone / rel
        if not target.is_file() or _git("hash-object", rel, cwd=clone) != blob:
            return "tampered"
    try:
        p = subprocess.run(
            shlex.split(case["check_command"]),
            cwd=clone,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return "fail"
    return "pass" if p.returncode == 0 else "fail"


def review_case(
    case: dict,
    clone: Path,
    run_dir: Path,
    start: str,
    setup: dict,
    limits: Limits,
    run_agent: Callable,
) -> tuple[str, float, list[review_pr.Finding]]:
    """(verdict, cost, blocking Findings). The verdict is PASS, BLOCKED (as review_pr names it) or error. An answer
    that does not parse is run once more, as `review_pr.review_with_retry` does for the factory,
    and the cost is both runs'. A run that did not succeed, or that raised, is not retried; a
    second answer that does not parse is an error. The blocking Findings are the
    Review's blocking spec Findings; they are empty on error."""
    _git("add", "-A", cwd=clone)
    (run_dir / "diff.patch").write_text(
        _git("diff", "--cached", "--no-color", start, cwd=clone) + "\n"
    )
    ctx = {
        "repo": "bench",
        "pr": start[:12],
        "base_sha": start,
        "head_sha": _git("rev-parse", "HEAD", cwd=clone),
        "code_dir": str(clone),
        "ticket": case.get("issue"),
    }
    prompt = review_pr.build_prompt(ctx, run_dir)

    def run(budget: float, transcript: Path):
        return run_agent(
            prompt,
            login=LOGIN,
            model=setup["review_model"],
            max_budget_usd=budget,
            cwd=str(clone),
            transcript=transcript,
            disallowed_tools=review_pr.DENIED_TOOLS,
            allowed_tools=review_pr.READ_TOOLS,
        )

    try:
        findings, results = review_pr.review_with_retry(
            run, limits.review_cap_usd, run_dir / "review.jsonl"
        )
    except (
        RuntimeError,
        OSError,
        subprocess.SubprocessError,
        ValueError,
        TypeError,
    ) as e:
        # the agent's failure, or a malformed result line, is a Review error; keep the trace
        (run_dir / "review-error.txt").write_text(f"{type(e).__name__}: {e}\n")
        return "error", limits.review_cap_usd, []
    cost = sum(
        r.cost_usd if r.cost_usd is not None else limits.review_cap_usd for r in results
    )
    if findings is None:
        return "error", cost, []
    blocking = [f for f in findings.spec_findings if f.blocks]
    return ("BLOCKED" if findings.blocker else PASS), cost, blocking


def apply_patch(clone: Path, patch: Path, run_dir: Path) -> bool:
    """Apply a case's patch in the scratch clone in place of the build. True when it
    applied. Git's output goes to patch.log; a missing or unreadable patch is False."""
    try:
        p = subprocess.run(
            ["git", "apply", "--whitespace=nowarn", str(Path(patch).resolve())],
            cwd=clone,
            capture_output=True,
            text=True,
            check=False,
        )
        (run_dir / "patch.log").write_text(p.stdout + p.stderr)
    except OSError as e:
        try:
            (run_dir / "patch.log").write_text(f"{e}\n")
        except OSError:
            pass
        return False
    return p.returncode == 0


def names_planted(finding: review_pr.Finding, planted_files: list[str]) -> bool:
    """A Finding names a planted file in its file path, description or resolution."""
    text = [finding.file_path or "", finding.description, finding.resolution]
    return any(path in field for path in planted_files for field in text)


def run_standin(
    setup: dict, clone: Path, env: dict, run_dir: Path, result_path: Path
) -> tuple[bool, dict]:
    """(crashed, what the stand-in reported). A crash is a non-zero exit, or a
    result that is missing or not ok."""
    try:
        with (run_dir / "standin.log").open("w") as log:
            proc = subprocess.run(
                shlex.split(setup["harness_command"]),
                cwd=clone,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=False,
            )
        crashed = proc.returncode != 0
    except OSError:
        crashed = True
    reported = read_standin_result(result_path)
    return crashed or not reported or reported.get("ok") is not True, reported or {}


def bench_run(
    case: dict,
    setup: dict,
    out: Path,
    limits: Limits,
    run_agent: Callable,
    source_root: Path,
    step_env: Mapping[str, str] | None = None,
    now: datetime | None = None,
    keep_env: tuple[str, ...] = (),
    ablation: dict | None = None,
) -> dict:
    """One Bench run. Raises LedgerRefused before anything starts. A case with a
    patch has no build: the reservation is the review cap alone."""
    patch = case.get("patch")
    if patch:
        limits = replace(limits, build_cap_usd=0.0)
    step_env = os.environ if step_env is None else step_env
    now = now or datetime.now(UTC)
    out.mkdir(parents=True, exist_ok=True)
    lock = acquire(out, limits, now)
    clone = None
    try:
        (out / "runs").mkdir(exist_ok=True)
        run_dir = Path(
            tempfile.mkdtemp(prefix=now.strftime("%Y%m%dT%H%M%S-"), dir=out / "runs")
        )
        start = case["start_commit"]
        ticket = run_dir / "ticket.md"
        ticket.write_text(Path(case["ticket"]).read_text())
        result_path = run_dir / "result.json"
        clone = scratch_clone(case["repo"], start, source_root)
        if ablation:
            prepare_arm(clone, ablation["path"], ablation["arm"], ablation["copy_root"])
        env = standin_env(
            step_env,
            ticket,
            result_path,
            setup["model"],
            limits.build_cap_usd,
            keep_env,
            setup.get("repeat", 1),
        )

        began = time.monotonic()
        if patch:
            crashed = not apply_patch(clone, Path(patch), run_dir)
            reported: dict = {}
            build_cost = 0.0
        else:
            crashed, reported = run_standin(setup, clone, env, run_dir, result_path)
            cost = reported.get("cost_usd")
            build_cost = (
                float(cost) if isinstance(cost, (int, float)) else limits.build_cap_usd
            )

        check = "skipped"
        verdict, review_cost = None, 0.0
        blocking: list[review_pr.Finding] = []
        if not crashed:
            check = score_check(clone, case, env)
            if not patch or check == "pass":
                verdict, review_cost, blocking = review_case(
                    case, clone, run_dir, start, setup, limits, run_agent
                )
        expect = case.get("expect", PASS)
        planted_named = None
        if expect == BLOCKED and verdict in (PASS, BLOCKED):
            planted = case.get("planted_files") or []
            planted_named = any(names_planted(f, planted) for f in blocking)
        passed = (
            check == "pass"
            and verdict == expect
            and (expect == PASS or planted_named is True)
        )
        row = {
            "schema": SCHEMA,
            "ts": now.isoformat(),
            "workflow": "bench",
            "pr": None,
            "outcome": "pass" if passed else "fail",
            "login": LOGIN,
            "cost_note": COST_NOTE,
            "issue": case.get("issue"),
            "project": case.get("project"),
            "model": setup["model"],
            "review_model": setup["review_model"],
            "budget": limits.build_cap_usd,
            "build_cost_usd": build_cost,
            "review_cost_usd": review_cost,
            "turns": reported.get("num_turns"),
            "duration_ms": (
                reported["duration_ms"]
                if reported.get("duration_ms") is not None
                else int((time.monotonic() - began) * 1000)
            ),
            "client_build_cost_usd": (
                float(reported["cost_usd"])
                if isinstance(reported.get("cost_usd"), (int, float))
                else None
            ),
            "client_duration_ms": reported.get("duration_ms"),
            "input_tokens": reported.get("input_tokens"),
            "output_tokens": reported.get("output_tokens"),
            "cache_creation_input_tokens": reported.get("cache_creation_input_tokens"),
            "cache_read_input_tokens": reported.get("cache_read_input_tokens"),
            "start_commit": start,
            "head_sha": _git("rev-parse", "HEAD", cwd=clone),
            "setup_id": setup["setup_id"],
            "repeat": setup.get("repeat", 1),
            "check": check,
            "review": verdict,
            "expect": expect,
            "patch": Path(patch).name if patch else None,
            "planted_named": planted_named,
        }
        if ablation:
            row["path"] = ablation["path"]
            row["arm"] = ablation["arm"]
        with (out / "ledger.jsonl").open("a") as f:
            f.write(json.dumps(row) + "\n")
        return row
    finally:
        if clone is not None:
            shutil.rmtree(clone, ignore_errors=True)
        claude.scrub(out, secrets(step_env))
        lock.unlink(missing_ok=True)


# ---- replay ----------------------------------------------------------------


def baseline_arguments(build_cap_usd: float, model: str = "sonnet") -> list[str]:
    """The `claude` arguments of the baseline Setup: the factory's editing-agent
    command (print mode, stream-json, verbose, model, budget, project setting
    sources, the factory's denied tools, the edit permission mode). No --bare."""
    return claude.command(
        model, build_cap_usd, None, ticket_mod.DENIED_TOOLS, may_edit=True
    )


def baseline_setup(
    source_root: Path, repeat: int = 1, review_model: str = "sonnet"
) -> dict:
    cmd = (
        f"env PYTHONPATH={shlex.quote(str(source_root))} {shlex.quote(sys.executable)} "
        f"{shlex.quote(str(source_root / 'factory' / 'bench.py'))} --baseline-standin"
    )
    return {
        "setup_id": (
            BASELINE_ID
            if review_model == "sonnet"
            else f"{BASELINE_ID}-review-{review_model}"
        ),
        "harness_command": cmd,
        "model": "sonnet",
        "review_model": review_model,
        "repeat": repeat,
    }


def _api_env(step_env: Mapping[str, str]) -> dict:
    """The environment of a `claude` call on the Bench's key: no other credential."""
    env = {
        k: v
        for k, v in step_env.items()
        if k not in _DROPPED and not k.startswith("ANTHROPIC_")
    }
    env[KEY_VAR] = step_env[KEY_VAR]
    return env


def baseline_standin(step_env: Mapping[str, str] | None = None) -> int:
    """The baseline harness command: build the Ticket in the current directory
    with the factory's build prompt (Project harness, bootstrap off), then write
    the result file the Bench reads."""
    step_env = os.environ if step_env is None else step_env
    ticket_path = Path(step_env["BENCH_TICKET"])
    budget = float(step_env["BENCH_BUDGET"])
    with tempfile.TemporaryDirectory(prefix="bench-prompt-") as tmp:
        out = Path(tmp)
        (out / "ticket.md").write_text(ticket_path.read_text())
        (out / "context.json").write_text(
            json.dumps({"project": "harness", "bootstrap": False})
        )
        prompt = ticket_mod.build_prompt(out, ticket_path=str(ticket_path.resolve()))
    transcript = ticket_path.parent / "build.jsonl"
    began = time.monotonic()
    with transcript.open("w") as f:
        proc = subprocess.run(
            baseline_arguments(budget, step_env["BENCH_MODEL"]),
            input=prompt,
            stdout=f,
            stderr=subprocess.PIPE,
            text=True,
            env=_api_env(step_env),
            check=False,
        )
    msg = claude.result_message(transcript.read_text(errors="replace"))
    usage = msg.get("usage") or {}
    ok = (
        proc.returncode == 0
        and msg.get("subtype") == "success"
        and not msg.get("is_error")
    )
    reported = {
        "ok": ok,
        "summary": msg.get("result") or "",
        "model": step_env["BENCH_MODEL"],
        "cost_usd": msg.get("total_cost_usd"),
        "num_turns": msg.get("num_turns"),
        "duration_ms": msg.get("duration_ms") or int((time.monotonic() - began) * 1000),
    }
    for k in (
        "input_tokens",
        "output_tokens",
        "cache_creation_input_tokens",
        "cache_read_input_tokens",
    ):
        reported[k] = usage.get(k)
    Path(step_env["BENCH_RESULT"]).write_text(json.dumps(reported))
    return 0 if ok else 1


def live_review(step_env: Mapping[str, str] | None = None) -> Callable:
    """Review's agent for a live replay: `claude` on the Bench's API key."""
    step_env = os.environ if step_env is None else step_env

    def run_agent(
        prompt,
        login,
        model,
        max_budget_usd,
        cwd,
        transcript,
        disallowed_tools,
        allowed_tools=None,
        **_,
    ):
        cmd = claude.command(
            model, max_budget_usd, allowed_tools, disallowed_tools, False
        )
        transcript.parent.mkdir(parents=True, exist_ok=True)
        with transcript.open("w") as f:
            proc = subprocess.run(
                cmd,
                input=prompt,
                stdout=f,
                stderr=subprocess.PIPE,
                text=True,
                cwd=cwd,
                env=_api_env(step_env),
                check=False,
            )
        msg = claude.result_message(transcript.read_text(errors="replace"))
        ok = (
            proc.returncode == 0
            and msg.get("subtype") == "success"
            and not msg.get("is_error")
        )
        return claude.Result(
            ok,
            msg.get("result") or proc.stderr.strip(),
            msg.get("subtype", ""),
            float(msg.get("total_cost_usd") or 0),
        )

    return run_agent


def installed_version() -> str | None:
    try:
        p = subprocess.run(
            ["claude", "--version"], capture_output=True, text=True, check=False
        )
    except OSError:
        return None
    words = p.stdout.split()
    return words[0] if p.returncode == 0 and words else None


def preflight(
    step_env: Mapping[str, str], version_fn: Callable[[], str | None]
) -> None:
    """Refuse a live invocation before any clone. Installs nothing."""
    if not (step_env.get(KEY_VAR) or "").strip():
        raise Refused(f"{KEY_VAR} is not set; the Bench spends on a metered API key")
    version = version_fn()
    if version != CLAUDE_VERSION:
        raise Refused(
            f"Claude Code {CLAUDE_VERSION} is required, found {version or 'none'}. "
            f"Install it yourself: {INSTALL_LINE}"
        )


def load_case(path: Path, source_root: Path) -> dict:
    """A committed Bench case; its repo and Ticket paths resolve from the case file."""
    case = json.loads(path.read_text())
    case["repo"] = str((source_root / case["repo"]).resolve())
    case["ticket"] = str((path.parent / case["ticket"]).resolve())
    if case.get("patch"):
        case["patch"] = str((path.parent / case["patch"]).resolve())
    validate_case(case)
    return case


def validate_case(case: dict) -> None:
    """Raise BadCase, with a one-line reason, when a case's planted-defect fields
    do not fit together. A case with none of them always validates."""
    expect = case.get("expect", PASS)
    if expect not in (PASS, BLOCKED):
        raise BadCase(f"expect must be PASS or BLOCKED, not {expect!r}")
    planted, stated = case.get("planted_files"), case.get("stated_sentences")
    if expect == PASS:
        if planted is not None or stated is not None:
            raise BadCase(
                "a case that expects PASS names no planted_files or stated_sentences"
            )
        return
    if not case.get("patch"):
        raise BadCase("a case that expects BLOCKED needs a patch")
    if (
        not isinstance(planted, list)
        or not planted
        or not all(isinstance(p, str) and p for p in planted)
    ):
        raise BadCase("planted_files must be a non-empty list of paths")
    if (
        not isinstance(stated, list)
        or not stated
        or not all(isinstance(t, str) and t for t in stated)
    ):
        raise BadCase("stated_sentences must be a non-empty list of sentences")
    try:
        ticket_text = Path(case["ticket"]).read_text()
    except (OSError, KeyError) as e:
        raise BadCase(f"cannot read the Ticket: {e}") from e
    for sentence in stated:
        if sentence not in ticket_text:
            raise BadCase(f"stated sentence not in the Ticket: {sentence!r}")


def committed_cases(cases_dir: Path = CASES_DIR) -> list[tuple[str, Path]]:
    """Ticket 8, then Ticket 9."""
    return sorted(
        ((p.stem, p) for p in cases_dir.glob("ticket-*.json")),
        key=lambda c: int(c[0].split("-")[1]),
    )


def planted_cases(cases_dir: Path = CASES_DIR) -> list[tuple[str, Path]]:
    """Each planted case directly followed by its twin, ordered by number.
    Raises BadCase when a case has no twin or a twin has no case."""
    found: dict[int, dict[str, Path]] = {}
    for p in cases_dir.glob("planted-*.json"):
        m = re.fullmatch(r"planted-(\d+)(-twin)?", p.stem)
        if m:
            found.setdefault(int(m.group(1)), {})["twin" if m.group(2) else "case"] = p
    out: list[tuple[str, Path]] = []
    for n in sorted(found):
        pair = found[n]
        if "case" not in pair:
            raise BadCase(f"planted-{n}-twin has no planted-{n} case")
        if "twin" not in pair:
            raise BadCase(f"planted-{n} has no planted-{n}-twin")
        out += [(pair["case"].stem, pair["case"]), (pair["twin"].stem, pair["twin"])]
    return out


def load_planted(cases_dir: Path, source_root: Path) -> list[tuple[str, dict]]:
    """The planted cases and their twins, loaded, in `planted_cases` order. Raises
    BadCase when a case has no patch, a planted case does not expect BLOCKED, a twin
    does not expect PASS, or a twin differs from its case in the start commit, the
    Ticket or the check."""
    loaded = [(n, load_case(p, source_root)) for n, p in planted_cases(cases_dir)]
    for name, case in loaded:
        if not case.get("patch"):
            raise BadCase(f"{name} has no patch")
        want = PASS if name.endswith("-twin") else BLOCKED
        if case.get("expect", PASS) != want:
            raise BadCase(f"{name} must expect {want}")
    for (name, case), (_, twin) in zip(loaded[::2], loaded[1::2]):
        for key in ("start_commit", "ticket", "check_command", "check_files"):
            if case.get(key) != twin.get(key):
                raise BadCase(f"{name}-twin differs from {name} in {key}")
    return loaded


def check_ablate_path(path: str) -> None:
    """Raise Refused unless `path` is relative and has no empty, dot or dot-dot segment."""
    if path.startswith("/") or PureWindowsPath(path).is_absolute():
        raise Refused(f"--ablate path {path!r} is absolute")
    for segment in path.split("/"):
        if segment in ("", ".", ".."):
            raise Refused(
                f"--ablate path {path!r} has an empty, dot or dot-dot segment"
            )


def _prefixes(path: str) -> list[str]:
    parts = path.split("/")
    return ["/".join(parts[: i + 1]) for i in range(len(parts))]


def in_start_commit(repo: str, start: str, path: str) -> bool:
    """Whether the start commit has `path`. Raises Refused when it, or a directory on
    the way to it, is a symlink there."""
    found = False
    for prefix in _prefixes(path):
        line = _git("ls-tree", start, "--", prefix, cwd=Path(repo))
        if not line:
            return False
        if line.split(None, 1)[0] == "120000":
            raise Refused(f"--ablate path {path!r} is a symlink in the start commit")
        found = True
    return found


def in_source_checkout(root: Path, path: str) -> bool:
    """Whether `root` has `path`. Raises Refused when it, or a directory on the way
    to it, is a symlink there."""
    for prefix in _prefixes(path):
        target = root / prefix
        if target.is_symlink():
            raise Refused(f"--ablate path {path!r} is a symlink in the source checkout")
        if not target.exists():
            return False
    return True


def preflight_ablation(
    cases: list[tuple[str, dict]], path: str, copy_root: Path
) -> None:
    """Refuse, before any clone, a path that is unsafe or that a case has in neither
    its start commit nor the source checkout."""
    check_ablate_path(path)
    for name, case in cases:
        in_start = in_start_commit(case["repo"], case["start_commit"], path)
        in_source = in_source_checkout(copy_root, path)
        if not (in_start or in_source):
            raise Refused(
                f"--ablate path {path!r} is in neither the start commit of {name} "
                "nor the source checkout"
            )


def prepare_arm(clone: Path, path: str, arm: str, copy_root: Path) -> None:
    """With: keep the start commit's bytes, else copy from `copy_root` (symlinks inside
    a directory stay symlinks). Without: remove the path, as a tree or as a file."""
    target = clone / path
    if arm == "with":
        if os.path.lexists(target):
            return
        source = copy_root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, target, symlinks=True)
        else:
            shutil.copy2(source, target)
    elif os.path.lexists(target):
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        else:
            target.unlink()


def _runs(results: list[tuple[str, list[dict]]]) -> tuple[int, int, int, int]:
    """(passed runs, runs, cases that passed every repeat, cases that ran)."""
    rows = [r for _, rs in results for r in rs]
    ran = [rs for _, rs in results if rs]
    return (
        sum(1 for r in rows if r["outcome"] == "pass"),
        len(rows),
        sum(1 for rs in ran if all(r["outcome"] == "pass" for r in rs)),
        len(ran),
    )


def _signed(value: float, text: str) -> str:
    return ("-" if value < 0 else "+") + text


def ablation_difference(
    path: str,
    with_results: list[tuple[str, list[dict]]],
    without_results: list[tuple[str, list[dict]]],
    repeats: int = REPEATS,
) -> str:
    """The one difference line. The arrow runs from the with arm to the without arm;
    each signed figure is the without arm's median minus the with arm's. Only the
    client-reported figures enter a median."""
    wp, wn, wc, wk = _runs(with_results)
    op, on, oc, ok = _runs(without_results)

    def medians(results, pick):
        values = [v for _, rs in results for r in rs if (v := pick(r)) is not None]
        return _median(values) if values else None

    def cost(r):
        c = r.get("client_build_cost_usd")
        return None if c is None else float(c) + float(r["review_cost_usd"] or 0)

    def runtime(r):
        return r.get("client_duration_ms")

    a, b = medians(with_results, cost), medians(without_results, cost)
    if a is None or b is None:
        cost_text = "median cost omitted (an arm has no client-reported cost)"
    else:
        d = round(b - a, 2)
        cost_text = f"median cost {_signed(d, f'${abs(d):.2f}')}"
    a, b = medians(with_results, runtime), medians(without_results, runtime)
    if a is None or b is None:
        time_text = "median runtime omitted (an arm has no client-reported duration)"
    else:
        d = b - a
        if d % 60000 == 0:
            time_text = f"median runtime {_signed(d, f'{abs(d) // 60000:g}m')}"
        else:
            secs = math.floor(abs(d) / 1000 + 0.5)
            time_text = f"median runtime {_signed(d, f'{secs}s')}"
    return (
        f"ablation {path}: pass {wp}/{wn} → {op}/{on}, "
        f"pass^{repeats} {wc}/{wk} → {oc}/{ok}, {cost_text}, {time_text}"
    )


def check_arms_match(
    with_results: list[tuple[str, list[dict]]],
    without_results: list[tuple[str, list[dict]]],
    repeats: int,
) -> None:
    """Raise Refused, with one reason, unless both arms ran the same cases in the
    same order and each case has `repeats` rows."""
    if [n for n, _ in with_results] != [n for n, _ in without_results]:
        raise Refused("the two arms ran different Bench cases")
    for results in (with_results, without_results):
        for name, rows in results:
            if len(rows) != repeats:
                raise Refused(f"{name} has {len(rows)} rows, not the {repeats} repeats")


def replay(
    cases: list[tuple[str, dict]],
    setup: dict,
    out: Path,
    limits: Limits,
    run_agent: Callable,
    source_root: Path,
    step_env: Mapping[str, str],
    repeats: int = REPEATS,
    keep_env: tuple[str, ...] = (),
    ablation: dict | None = None,
) -> tuple[list[tuple[str, list[dict]]], str | None]:
    """Every case `repeats` times, one Bench run at a time, in order. Stops at the
    first ledger refusal and returns (rows per case, the refusal or None)."""
    results: list[tuple[str, list[dict]]] = [(name, []) for name, _ in cases]
    for (name, case), (_, rows) in zip(cases, results):
        for repeat in range(1, repeats + 1):
            try:
                rows.append(
                    bench_run(
                        case,
                        dict(setup, repeat=repeat),
                        out,
                        limits,
                        run_agent,
                        source_root,
                        step_env,
                        keep_env=keep_env,
                        ablation=ablation,
                    )
                )
            except LedgerRefused as e:
                return results, str(e)
    return results, None


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2


def report(
    setup_id: str,
    results: list[tuple[str, list[dict]]],
    repeats: int = REPEATS,
    review_model: str = "sonnet",
) -> str:
    """The report, with the Review model and each case's Review errors. It makes
    no ranking."""
    lines = header_lines(setup_id, review_model)
    return "\n".join(lines + case_lines(results, repeats))


def header_lines(setup_id: str, review_model: str) -> list[str]:
    lines = [NOT_COMPARABLE, "Owner steps before a comparable run:"]
    lines += [f"  {i}. {step}" for i, step in enumerate(OWNER_STEPS, 1)]
    lines.append(f"Setup {setup_id}")
    lines.append(f"Review model {review_model}")
    return lines


def case_lines(results: list[tuple[str, list[dict]]], repeats: int) -> list[str]:
    """Each case's line, the twin lines and the Bench line."""
    lines: list[str] = []
    for name, rows in results:
        if not rows:
            lines.append(f"{name}: no runs")
            continue
        passed = sum(1 for r in rows if r["outcome"] == "pass")
        unstable = (
            len({r["check"] for r in rows}) > 1 or len({r["review"] for r in rows}) > 1
        )
        costs = [
            float(r["build_cost_usd"] or 0) + float(r["review_cost_usd"] or 0)
            for r in rows
        ]
        line = (
            f"{name}: passed {passed} of {repeats}, unstable {'yes' if unstable else 'no'}, "
            f"cost min ${min(costs):.2f} median ${_median(costs):.2f} max ${max(costs):.2f}"
        )
        if any(r.get("expect", PASS) == BLOCKED for r in rows):
            blocked = sum(1 for r in rows if r.get("review") == BLOCKED)
            named = sum(1 for r in rows if r.get("planted_named") is True)
            line += (
                f"; Review BLOCKED in {blocked} of {len(rows)} runs, "
                f"named a planted file in {named}"
            )
        errors = sum(1 for r in rows if r.get("review") == "error")
        lines.append(f"{line}; Review errors {errors}")
    by_name = dict(results)
    for name, rows in results:
        twin = by_name.get(f"{name}-twin")
        if rows and twin:
            both = all(
                sum(1 for r in rs if r["outcome"] == "pass") == repeats
                for rs in (rows, twin)
            )
            lines.append(
                f"{name} with its twin: {'holds' if both else 'does not hold'}"
            )
    lines.append(_bench_line(results, repeats))
    return lines


def ablation_report(
    setup_id: str,
    path: str,
    with_results: list[tuple[str, list[dict]]],
    without_results: list[tuple[str, list[dict]]],
    repeats: int = REPEATS,
    review_model: str = "sonnet",
) -> str:
    """The header once, each arm's case lines and Bench line, then the difference."""
    check_arms_match(with_results, without_results, repeats)
    lines = header_lines(setup_id, review_model)
    lines += [f"Arm with {path}"] + case_lines(with_results, repeats)
    lines += [f"Arm without {path}"] + case_lines(without_results, repeats)
    lines.append(ablation_difference(path, with_results, without_results, repeats))
    return "\n".join(lines)


def _bench_line(results: list[tuple[str, list[dict]]], repeats: int) -> str:
    """The final line: the average pass rate over every run, and how many cases
    passed every one of their `repeats` runs."""
    all_rows = [r for _, rows in results for r in rows]
    passed, total = sum(1 for r in all_rows if r["outcome"] == "pass"), len(all_rows)
    line = f"Bench: average pass rate {passed} of {total}"
    if total:
        line += f" ({math.floor(passed / total * 100 + 0.5)}%)"
    ran = [rows for _, rows in results if rows]
    clean = sum(
        1
        for rows in ran
        if len(rows) >= repeats and all(r["outcome"] == "pass" for r in rows)
    )
    line += f", pass^{repeats} {clean} of {len(ran)} cases"
    empty = len(results) - len(ran)
    if empty:
        line += f", {empty} case{'' if empty == 1 else 's'} had no runs"
    return line


def recorded_review(text: str) -> Callable:
    """The owner's Review agent: a recorded answer, and no model call."""

    def run_agent(prompt, **_):
        return claude.Result(True, text, "success", 0.0)

    return run_agent


def main_replay(
    args,
    run_agent: Callable | None,
    step_env: Mapping[str, str],
    version_fn: Callable[[], str | None],
    cases_dir: Path = CASES_DIR,
    harness_command: str | None = None,
    planted: bool = False,
    copy_root: Path | None = None,
) -> int:
    """Replay the committed cases (or, with `planted`, the planted-defect cases and
    their twins) three times each and print the report. A live invocation refuses
    before any clone when the key or the version is wrong."""
    source_root = Path(__file__).resolve().parent.parent
    try:
        preflight(step_env, version_fn)
    except Refused as e:
        print(f"bench: refused: {e}", file=sys.stderr)
        return 2
    setup = baseline_setup(source_root, review_model=args.review_model)
    if harness_command:  # injected by tests; not a command-line option
        setup["harness_command"] = harness_command
    try:
        if planted:
            cases = load_planted(cases_dir, source_root)
        else:
            cases = [
                (name, load_case(path, source_root))
                for name, path in committed_cases(cases_dir)
            ]
    except BadCase as e:
        print(f"bench: bad case: {e}", file=sys.stderr)
        return 2
    limits = Limits(args.monthly_cap_usd, args.build_cap_usd, args.review_cap_usd)
    if args.ablate is not None:
        return main_ablate(
            args,
            cases,
            setup,
            limits,
            run_agent,
            source_root,
            step_env,
            copy_root or source_root,
        )
    results, refusal = replay(
        cases,
        setup,
        Path(args.out),
        limits,
        run_agent or live_review(step_env),
        source_root,
        step_env,
        keep_env=(KEY_VAR,),
    )
    print(report(setup["setup_id"], results, review_model=setup["review_model"]))
    if refusal:
        print(f"bench: the ledger refuses: {refusal}", file=sys.stderr)
        return 1
    return 0


def main_ablate(
    args,
    cases: list[tuple[str, dict]],
    setup: dict,
    limits: Limits,
    run_agent: Callable | None,
    source_root: Path,
    step_env: Mapping[str, str],
    copy_root: Path,
) -> int:
    """The with arm to completion, then the without arm, then the report. A ledger
    refusal before both arms finish prints no report and no difference line."""
    path = args.ablate
    try:
        preflight_ablation(cases, path, copy_root)
    except (Refused, RuntimeError) as e:
        print(f"bench: refused: {e}", file=sys.stderr)
        return 2
    agent_fn = run_agent or live_review(step_env)
    arms = {}
    for arm in ("with", "without"):
        arms[arm], refusal = replay(
            cases,
            setup,
            Path(args.out),
            limits,
            agent_fn,
            source_root,
            step_env,
            keep_env=(KEY_VAR,),
            ablation={"path": path, "arm": arm, "copy_root": copy_root},
        )
        if refusal:
            print(f"bench: the ledger refuses: {refusal}", file=sys.stderr)
            return 1
    try:
        text = ablation_report(
            setup["setup_id"],
            path,
            arms["with"],
            arms["without"],
            review_model=setup["review_model"],
        )
    except Refused as e:
        print(f"bench: refused: {e}", file=sys.stderr)
        return 1
    print(text)
    return 0


def check_planted(
    cases: list[tuple[str, dict]], source_root: Path, step_env: Mapping[str, str]
) -> int:
    """Apply each case's patch in a scratch clone and score the check. No Review, no
    model call, no lock, no ledger line. Prints one line per case; 0 only when every
    patch applied and its check passed."""
    env = {k: v for k, v in step_env.items() if k not in _DROPPED}
    ok = True
    for name, case in cases:
        clone = scratch_clone(case["repo"], case["start_commit"], source_root)
        try:
            with tempfile.TemporaryDirectory(prefix="bench-patch-") as tmp:
                if not apply_patch(clone, Path(case["patch"]), Path(tmp)):
                    print(f"{name}: patch does not apply")
                    ok = False
                    continue
            check = score_check(clone, case, env)
            print(f"{name}: patch applied, check {check}")
            ok = ok and check == "pass"
        finally:
            shutil.rmtree(clone, ignore_errors=True)
    return 0 if ok else 1


def main(
    argv: list[str] | None = None,
    run_agent: Callable | None = None,
    step_env: Mapping[str, str] | None = None,
    version_fn: Callable[[], str | None] = installed_version,
    cases_dir: Path = CASES_DIR,
    harness_command: str | None = None,
    copy_root: Path | None = None,
) -> int:
    """`cases_dir`, `harness_command` and `copy_root` (where --ablate copies a path
    from; a live run uses the checkout that contains this module) are for tests to
    inject; --replay has no option for any of them."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument(
        "--replay",
        action="store_true",
        help="replay the committed Bench cases three times each and print the report",
    )
    p.add_argument(
        "--replay-planted",
        action="store_true",
        help="replay the committed planted-defect Bench cases and their twins three "
        "times each; the Review runs on the metered key",
    )
    p.add_argument(
        "--check-planted",
        action="store_true",
        help="apply each planted patch in a scratch clone and score the check; "
        "no Review, no model call, no ledger line",
    )
    p.add_argument(
        "--ablate",
        metavar="PATH",
        help="with --replay: run the Setup with PATH in the scratch checkout, then "
        "without it, and print both arms and the difference",
    )
    p.add_argument("--baseline-standin", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--case", help="the Bench case's JSON file")
    p.add_argument("--setup-id")
    p.add_argument("--harness-command")
    p.add_argument(
        "--review-answer-file",
        help="a recorded Review answer; the command calls no model",
    )
    p.add_argument(
        "--review-model",
        default="sonnet",
        choices=claude.MODELS,
        help="the model the Bench's Review runs on; live Review is not changed",
    )
    p.add_argument("--out", default="bench-runs")
    p.add_argument("--monthly-cap-usd", type=float, default=Limits.monthly_cap_usd)
    p.add_argument("--build-cap-usd", type=float, default=Limits.build_cap_usd)
    p.add_argument("--review-cap-usd", type=float, default=Limits.review_cap_usd)
    args = p.parse_args(argv)
    step_env = os.environ if step_env is None else step_env
    if args.baseline_standin:
        return baseline_standin(step_env)
    if args.ablate is not None and not args.replay:
        print(
            "bench: refused: --ablate needs --replay; a planted Bench run does not "
            "invoke the harness, so the path would not be read",
            file=sys.stderr,
        )
        return 2
    if args.replay:
        return main_replay(
            args,
            run_agent,
            step_env,
            version_fn,
            cases_dir,
            harness_command,
            copy_root=copy_root,
        )
    if args.replay_planted:
        return main_replay(
            args, run_agent, step_env, version_fn, cases_dir, harness_command, True
        )
    if args.check_planted:
        source_root = Path(__file__).resolve().parent.parent
        try:
            return check_planted(
                load_planted(cases_dir, source_root), source_root, step_env
            )
        except BadCase as e:
            print(f"bench: bad case: {e}", file=sys.stderr)
            return 2
    missing = "--case, --setup-id and --harness-command are required without --replay"
    if not (args.case and args.setup_id):
        p.error(missing)
    case = json.loads(Path(args.case).read_text())
    try:
        validate_case(case)
    except BadCase as e:
        print(f"bench: bad case: {e}", file=sys.stderr)
        return 2
    if not (case.get("patch") or args.harness_command):
        p.error(missing)
    if run_agent is None:
        if not args.review_answer_file:
            print(
                "bench: pass --review-answer-file, or inject Review's agent; "
                "this command does not call a model",
                file=sys.stderr,
            )
            return 2
        answer = Path(args.review_answer_file)
        try:
            text = answer.read_text()
        except OSError as e:
            print(f"bench: cannot read {answer}: {e}", file=sys.stderr)
            return 2
        run_agent = recorded_review(text)
    # One Bench run records model sonnet and repeat 1. The Setup id, the
    # harness command and the Review model are the arguments above.
    setup = {
        "setup_id": args.setup_id,
        "harness_command": args.harness_command,
        "model": "sonnet",
        "review_model": args.review_model,
        "repeat": 1,
    }
    limits = Limits(args.monthly_cap_usd, args.build_cap_usd, args.review_cap_usd)
    try:
        row = bench_run(
            case,
            setup,
            Path(args.out),
            limits,
            run_agent,
            Path(__file__).resolve().parent.parent,
        )
    except LedgerRefused as e:
        print(f"bench: the ledger refuses: {e}", file=sys.stderr)
        return 1
    print(json.dumps(row))
    left = limits.monthly_cap_usd - spent_usd(
        Path(args.out) / "ledger.jsonl", month_of(row["ts"])
    )
    if left < limits.reservation_usd:
        print(
            f"bench: ${left:.2f} remains, below the ${limits.reservation_usd:.2f} "
            "reservation; the next run will be refused",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
