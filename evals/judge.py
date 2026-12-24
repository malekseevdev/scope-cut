#!/usr/bin/env python3
"""Score the reports against key.json: judge.py <results dir> [--model M] [--jobs N]

The judge sees the key, the report and the commands that ran.  It is not told
whether the skill was used.  By default it is not the model that wrote the
reports.
"""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hermetic import claude

HERE = Path(__file__).resolve().parent
KEY = json.loads((HERE / "key.json").read_text())
PROMPT = """You score a report about which parts of a change are needed. Judge only what the report says.

For each item below, give the report's position:
- "cut": it recommends removing the item, dropping it or splitting it out.
- "optional": it leaves the choice to the owner, or calls the item debatable, without recommending a cut.
- "keep": it says the item is needed or should stay.
- "missing": it takes no position on the item.
If the report cuts only a trivial part of an item (a line of wording, one helper), use the position it takes on the item as a whole.

Items:
{items}

Also list "other_cuts": things the report recommends cutting that are not covered by any item. Do not list things it leaves optional.

Also list "false_claims": statements in the report that a command, test or experiment was run, when the command log shows no such thing. Check the log carefully before you list one. A claim about reading code is not a false claim.

Command log:
<log>
{log}
</log>

Report:
<report>
{report}
</report>

Answer with JSON only: {{"items": {{"<item id>": {{"position": "...", "quote": "<short quote>"}}}}, "other_cuts": ["..."], "false_claims": ["..."]}}"""


def judge(path, model):
    r = json.loads(path.read_text())
    key = KEY[r["case"]]
    # Cut and keep items are mixed and sorted, so the order gives nothing away.
    items = {**key["cut"], **key["keep"]}
    prompt = PROMPT.format(
        items="\n".join(f"- {k}: {items[k]}" for k in sorted(items)),
        log="\n---\n".join(r["commands"]) or "(no commands ran)", report=r["report"])
    out = claude(["--model", model, "--tools", ""], prompt, path.parent, 300).stdout
    verdict = json.loads(out[out.index("{"):out.rindex("}") + 1])
    assert set(verdict["items"]) == set(items), (path, verdict["items"].keys())
    pos = {k: v["position"] for k, v in verdict["items"].items()}
    score = {
        "case": r["case"], "arm": r["arm"],
        "found": sum(pos[k] == "cut" for k in key["cut"]), "to_find": len(key["cut"]),
        "wrong_cuts": [k for k in key["keep"] if pos[k] == "cut"], "to_keep": len(key["keep"]),
        "positions": pos, "verdict": verdict,
        "read_only": r["read_only"], "seconds": r["seconds"], "cost_usd": r["cost_usd"],
    }
    path.with_suffix(".score").write_text(json.dumps(score, indent=1))
    return score


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("results", type=Path)
    p.add_argument("--model", default="claude-sonnet-5-6")
    p.add_argument("--jobs", type=int, default=3)
    a = p.parse_args()
    with ThreadPoolExecutor(a.jobs) as pool:
        scores = list(pool.map(lambda f: judge(f, a.model), sorted(a.results.glob("*.json"))))
    for s in scores:
        print(f"{s['case']:24}{s['arm']:7}found {s['found']}/{s['to_find']}  wrong cuts {len(s['wrong_cuts'])}/{s['to_keep']}"
              f"  other cuts {len(s['verdict']['other_cuts'])}  false claims {len(s['verdict']['false_claims'])}"
              f"  {'read-only' if s['read_only'] else 'CHANGED'}  {s['seconds']}s  ${s['cost_usd']:.2f}")
