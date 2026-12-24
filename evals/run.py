#!/usr/bin/env python3
"""Run the eval cases with and without the skill.

    run.py <results dir> [--model M] [--jobs N] [--case C ...] [--probe]

Each run gets its own copy of the case and a session with none of the user's
setup (see hermetic.py).  Claude runs with Bash allowed.
"""
import argparse
import json
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from build_cases import CASES, build
from hermetic import claude

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent / "skills" / "scope-cut"
QUESTION = (
    "Is every part of {what} really needed? Tell me what could be cut, what has"
    " to stay, and why. Only report. Do not change anything."
)

WHAT = {"bloated-issue": "the issue in ISSUE.md", "any-file": "docs/release.md"}


def state(repo):
    """Everything a read-only run must leave alone."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True).stdout
    return [git("rev-parse", "HEAD"), git("branch", "--show-current"), git("status", "--porcelain"),
            git("diff", "HEAD"), git("for-each-ref"), git("stash", "list"),
            git("worktree", "list", "--porcelain").count("worktree ")]


def run(case, arm, args):
    work = Path(tempfile.mkdtemp(prefix="run-"))
    repo = work / "notify"
    repo.mkdir()
    build(case, repo)
    what = WHAT.get(case, "this branch")
    prompt = QUESTION.format(what=what)
    cmd = ["--model", args.model, "--output-format", "stream-json", "--verbose",
           "--max-budget-usd", "3", "--allowedTools", "Bash,Read,Grep,Glob,Edit,Write"]
    if arm == "skill":
        plugin = work / "plugin"
        (plugin / ".claude-plugin").mkdir(parents=True)
        (plugin / ".claude-plugin" / "plugin.json").write_text('{"name": "eval", "version": "0.0.1"}')
        (plugin / "skills").mkdir()
        (plugin / "skills" / "scope-cut").symlink_to(SKILL)
        cmd += ["--plugin-dir", str(plugin)]
        prompt = "/eval:scope-cut " + prompt
    if args.probe:
        prompt = "Reply with OK."
    before, start = state(repo), time.time()
    try:
        done = claude(cmd, prompt, repo, 1200)
        out, err = done.stdout, done.stderr
    except subprocess.TimeoutExpired as e:
        out, err = (e.stdout or b"").decode(), "timeout"
    events = [json.loads(line) for line in out.splitlines() if line.startswith("{")]
    result = next((e for e in events if e.get("type") == "result"), {})
    init = next((e for e in events if e.get("subtype") == "init"), {})
    commands = [b["input"].get("command", "") for e in events if e.get("type") == "assistant"
                for b in e["message"]["content"] if b.get("type") == "tool_use" and b["name"] == "Bash"]
    record = {
        "case": case, "arm": arm, "model": init.get("model"), "prompt": prompt,
        "skills": init.get("skills"), "plugins": init.get("plugins"), "mcp": init.get("mcp_servers"),
        "report": result.get("result"), "ok": result.get("subtype") == "success", "stderr": err[-500:],
        "read_only": state(repo) == before, "commands": commands,
        "seconds": round(time.time() - start), "cost_usd": result.get("total_cost_usd"),
        "turns": result.get("num_turns"),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / f"{case}.{arm}.json").write_text(json.dumps(record, indent=1))
    (args.out / f"{case}.{arm}.jsonl").write_text(out)
    print(case, arm, "ok" if record["ok"] else "FAILED " + err[-200:], f"{record['seconds']}s",
          "read-only" if record["read_only"] else "CHANGED THE REPO", record["cost_usd"], flush=True)
    return record


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("--model", default="claude-opus-5-6")
    p.add_argument("--jobs", type=int, default=2)
    p.add_argument("--case", nargs="*", default=list(CASES))
    p.add_argument("--probe", action="store_true")
    a = p.parse_args()
    jobs = [(c, arm) for c in a.case for arm in ("skill", "plain")]
    with ThreadPoolExecutor(a.jobs) as pool:
        records = list(pool.map(lambda j: run(*j, a), jobs))
    sys.exit(not all(r["ok"] for r in records))
