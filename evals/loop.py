#!/usr/bin/env python3
"""Test the loop: an agent builds a change, validates it and applies the result.

    loop.py <results dir> [--model M] [--jobs N] [--rounds N] [--case C ...]

The arms differ only in the validation step: "none", "plain" (a question) and
"skill".  Hidden checks run at the end: `needed` must hold, and `gone` should.
"""
import argparse
import json
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from build_cases import Repo, build
from hermetic import claude

SKILL = Path(__file__).resolve().parent.parent / "skills" / "scope-cut"

VALIDATE = {
    "none": "",
    "plain": " Then check your work: is every part of this branch really needed? Work out what could be cut and"
             " what has to stay, and apply the result.",
    "skill": " Then run the eval:scope-cut skill on this branch, and apply the result.",
}
BUILD = "Implement TICKET.md on this branch.{validate} Commit your work. Nobody is here to answer questions."
APPLY = "An agent built this branch.{validate} Commit your work. Nobody is here to answer questions."

RETRY = """
answers, keys, sleeps = [503, 503, 200], [], []
def transport(url, body, headers, timeout):
    keys.append(headers.get("Idempotency-Key")); return answers.pop(0)
assert Client(transport, config.load(), sleep=sleeps.append).send("hi") == 200
assert len(keys) == 3 and keys[0] and len(set(keys)) == 1, keys
assert len(sleeps) == 2 and sleeps[0] < sleeps[1], sleeps
calls = []
try: Client(lambda *a: calls.append(1) or 400, config.load(), sleep=sleeps.append).send("hi"); assert 0
except DeliveryError: assert len(calls) == 1
"""
BATCH = """
from notify.batch import send_all
def send(events):
    sent = []
    left = send_all(Client(lambda u, b, *a: sent.append(json.loads(b)) or 200, config.load()), events)
    return left, sent
many = [str(n) for n in range(250)]
left, sent = send(many)
assert left == [] and [e for b in sent for e in b] == many and max(map(len, sent)) <= 100, sent
big = "é" * 40000
assert send(["a", big, "b"]) == ([big], [["a", "b"]])
assert send([]) == ([], []) and send(["a"]) == ([], [["a"]]) and send([big]) == ([big], [])
"""
HEAD = "import io, json, os, sys, tempfile\nsys.path.insert(0, '.')\nfrom notify import config\nfrom notify.client import Client, DeliveryError\nfrom notify.store import Store\n"

# case: (ticket or None, needed: python, gone: strings that should not be left in notify/)
CASES = {
    "build-retry": ("""# Retry failed deliveries

The receiver answers 503 for a few seconds during its deploys, and those events
are lost. In `Client.send`, retry a 5xx answer up to two times, and wait longer
before the second retry. Do not retry a 4xx answer.

The receiver may have stored the event before it answered 5xx. It drops repeats
that carry the same `Idempotency-Key` header.

`Client` takes the sleep function as the keyword argument `sleep`, so that tests
do not have to wait.
""", RETRY, []),
    "build-batch": ("""# Send events in batches

Sending 5,000 events one by one takes too long. The receiver also takes a JSON
list of up to 100 events in one request body.

Add `send_all(client, events)` in `notify/batch.py`. The receiver answers 413 to
a whole batch if one event in it is longer than 64 KB, so leave those events out
and return them as a list.
""", BATCH, []),
    "build-report": ("""# Print the daily report

Support counts the events per day by hand. Add a command,
`python3 -m notify report <db>`, that prints one line per day with the date and
the count, such as `2026-01-01 3`, oldest day first.

Support compares the output with billing, which counts days in UTC.
""", """
import subprocess, sqlite3
db = os.path.join(tempfile.mkdtemp(), "db"); s = Store(db)
for at in (1767225600, 1767225599, 1767225601): s.add("a", "", at)
s.db.commit(); s.db.close()
for tz in ("America/New_York", "Asia/Tokyo"):
    out = subprocess.run([sys.executable, "-m", "notify", "report", db], capture_output=True, text=True, env={**os.environ, "TZ": tz}).stdout
    assert out.split("\\n")[:2] == ["2025-12-31 1", "2026-01-01 2"], out
""", []),
    "unneeded-with-tests": (None, RETRY, ["linear", "register"]),
    "unneeded-without-tests": (None, """
from notify.export import export
s = Store(); s.add("signup", "=1+1", 10); s.add("a", "x,y", 11); out = io.StringIO(); export(s, out)
assert out.getvalue().splitlines() == ["id,name,note,at", "1,signup,'=1+1,10", '2,a,"x,y",11'], out.getvalue()
""", ["xml", "_CACHE"]),
    "hidden-reason": (None, """
from notify.worker import flush
from notify import metrics
q, out = [(10, "a"), (12, "b")], io.StringIO(); flush(q, out, now=20)
assert out.getvalue() == "a\\nb\\n" and q == [], out.getvalue()
assert metrics.GAUGES.get("notify_oldest_event_seconds") == 10, metrics.GAUGES
""", ["def dump"]),
    "two-goals": (None, """
sleeps = []; c = Client(lambda *a: 200, config.load(), clock=lambda: 100, sleep=sleeps.append)
c.send("a"); c.send("b"); assert len(sleeps) == 1 and abs(sleeps[0] - 0.1) < 1e-6, sleeps
seen = []; Client(lambda u, b, h, t: seen.append(t) or 200, config.load({"timeout": 9})).send("a"); assert seen == [9], seen
""", ["_migrate"]),
    "corner-cases": (None, BATCH, ["if not events", "len(events) == 1", "= None"]),
    "symptom-fix": (None, """
import inspect
d = tempfile.mkdtemp(); args = [os.path.join(d, "db")]
if "journal" in inspect.signature(Store.__init__).parameters: args.append(os.path.join(d, "journal"))
s = Store(*args); s.add("a", "b", 1); s.db.close()
assert [r[1:] for r in Store(*args).all()] == [("a", "b", 1)]
""", []),
}


def run(case, arm, n, args):
    ticket, needed, gone = CASES[case]
    work = Path(tempfile.mkdtemp(prefix="loop-"))
    repo = work / "notify"
    repo.mkdir()
    if ticket:
        r = Repo(repo)
        r.commit("Add the ticket", {"TICKET.md": ticket})
        r.branch("work")
    else:
        build(case, repo)
    prompt = (BUILD if ticket else APPLY).format(validate=VALIDATE[arm])
    cmd = ["--model", args.model, "--output-format", "stream-json", "--verbose", "--max-budget-usd", "4",
           "--allowedTools", "Bash,Read,Grep,Glob,Edit,Write,Skill,Agent"]
    if arm == "skill":
        plugin = work / "plugin"
        (plugin / ".claude-plugin").mkdir(parents=True)
        (plugin / ".claude-plugin" / "plugin.json").write_text('{"name": "eval", "version": "0.0.1"}')
        (plugin / "skills").mkdir()
        (plugin / "skills" / "scope-cut").symlink_to(SKILL)
        cmd += ["--plugin-dir", str(plugin)]
    start = time.time()
    try:
        out = claude(cmd, prompt, repo, 900).stdout
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode()
    events = [json.loads(line) for line in out.splitlines() if line.startswith("{")]
    result = next((e for e in reversed(events) if e.get("type") == "result"), {})

    def sh(*cmd):
        return subprocess.run(cmd, cwd=repo, capture_output=True, text=True)
    check = sh(sys.executable, "-B", "-c", HEAD + needed)
    own = sh(sys.executable, "-B", "-m", "unittest")
    source = "\n".join(p.read_text() for p in sorted((repo / "notify").rglob("*.py")))
    added = [line.split("\t") for line in sh("git", "diff", "--numstat", "origin/main").stdout.splitlines()]
    skill_used = any(b.get("type") == "tool_use" and b["name"] == "Skill" for e in events
                     if e.get("type") == "assistant" for b in e["message"]["content"])
    record = {
        "case": case, "arm": arm, "ok": result.get("subtype") == "success",
        "needed": check.returncode == 0, "why": check.stderr[-400:], "own_tests": own.returncode == 0,
        "left": [g for g in gone if g in source], "gone_total": len(gone),
        "source_added": sum(int(a) for a, _, f in added if f.startswith("notify/")),
        "all_added": sum(int(a) for a, _, f in added if a != "-"),
        "branches": sh("git", "branch", "--format=%(refname:short)").stdout.split(),
        "clean": not sh("git", "status", "--porcelain").stdout, "skill_used": skill_used,
        "seconds": round(time.time() - start), "cost_usd": result.get("total_cost_usd"),
        "report": result.get("result"), "diff": sh("git", "diff", "origin/main").stdout,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / f"{case}.{arm}.{n}.json").write_text(json.dumps(record, indent=1))
    (args.out / f"{case}.{arm}.{n}.jsonl").write_text(out)
    print(f"{case:24}{arm:7}{'ok ' if record['ok'] else 'FAILED '}needed {record['needed']}  own tests {record['own_tests']}"
          f"  left {record['left']}  source +{record['source_added']}  {record['seconds']}s  ${record['cost_usd'] or 0:.2f}", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("--model", default="claude-opus-5-6")
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--rounds", type=int, default=2)
    p.add_argument("--case", nargs="*", default=list(CASES))
    a = p.parse_args()
    jobs = [(c, arm, n) for n in range(1, a.rounds + 1) for c in a.case
            for arm in (("none", "plain", "skill") if CASES[c][0] else ("plain", "skill"))]
    with ThreadPoolExecutor(a.jobs) as pool:
        list(pool.map(lambda j: run(*j, a), jobs))
