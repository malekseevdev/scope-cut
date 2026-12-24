---
name: scope-cut
description: "Check top-down whether a change is really needed: the goal, the design, each decision, then the hunks. Finds a design that fixes the wrong problem, parts nobody needs, special cases a better shape would remove, and hunks that serve no decision. Reports the minimal version and a cut list. Read-only: recommends, never applies. Not a code simplifier: those preserve behaviour, so they cannot propose dropping a part. Use on a pull request that feels oversized or solves the wrong problem, on your own branch before pushing, on a plan before anyone builds it, or on an issue that reads like template-filling."
license: MIT
---

# scope-cut: is this really needed?

**Print a report that says which parts of a change could go.** Never change the
user's tree, and never post to the PR or issue.

## Input

- **Nothing given:** the commits on the current branch since it left the default
  branch. Look the default branch up, never assume `main`. If the tree has
  uncommitted changes, say that you left them out.
- **`pr <N>`:** the diff against the PR's own base, the description and the
  discussion. `gh pr view --comments` leaves out inline review threads, so get
  them with `gh api --paginate repos/{owner}/{repo}/pulls/<N>/comments`.
- **`issue <N>`:** the description and any spec it links to.
- **`plan <path>`:** every file of the plan and the ticket it answers. Judge what
  it would make people build, roll out and run, not how it is written.

## Method

**Work from the top down: goal, design, decisions, hunks.** Each level has to
serve the one above it.

1. **Goal:** say in one sentence what must be true when the work is done, and
   who needs it. If one sentence is not enough, the work has more than one goal.
   List them, and give everything outside the main goal the verdict `split out`.
2. **Design:** ask whether this approach is the right way to reach the goal.
3. **Smallest version:** name the smallest thing that achieves the goal. Name an
   action, not a structure.
4. **Decisions:** group the rest of the change into decisions. A decision is one
   choice the author made, with every hunk it caused. For each one ask what
   someone does differently because it exists, and give it a verdict.
5. **Hunks:** check that every hunk belongs to a decision and does what that
   decision needs. A hunk that belongs to none is `split out`. Report a hunk
   that works against the goal as a problem.

### The design

**A part can be needed by a design that should not exist.** Ask three questions:

- **Does it fix the cause?** Find what produces the problem, and reproduce it if
  that is cheap. A change that repairs the damage afterwards may hide a smaller
  fix.
- **Is every "only", "can't" and "has to" true?** List the beliefs the design
  rests on. Try to disprove each one from the code, the docs or a quick
  experiment, not from the author's text.
- **Is there a much simpler design?** Compare it with doing nothing, with
  something that already exists, and with fixing it in another place.

**Then write one of two results:**

- **`looks right`:** say what you checked. This is the normal result. A design
  you would have done differently still looks right.
- **`question it`:** the cause is elsewhere, a belief is false, or a much simpler
  design does the job. Give the evidence, the replacement and what the
  replacement loses. Raise three objections at most.

If you question the design, still judge the decisions, in case the owner keeps
it. Say that their verdicts hold only within that design.

### Verdicts

- **`load-bearing`:** the goal, or something that worked before, fails without
  it. Name what fails.
- **`speculative`:** nothing uses it, it serves a need that has not arrived, or a
  simpler version does the same job. Name the simpler version. Before you say
  that nothing uses it, check all four:
  - no code calls it;
  - no test asserts on it, apart from tests added with it;
  - no dashboard or alert queries it;
  - no runbook or doc step mentions it.
- **`split out`:** it serves another goal, or none. It may be good work, but it
  does not belong in this change.
- **`your call`:** the owner has to decide. It changes what a user sees, or it
  may cost more to maintain than it is worth. State the tradeoff in one line and
  stop.

**Add `unverified` if you could not finish the checks**, and name what you could
not check.

## Evidence

**Where the tests are fast, revert the decision and run them.** Tests that still
pass show that no test needs the decision, not that nothing does.

- **Ask before you run code the user did not write.** A PR's test suite runs with
  the user's credentials.
- **Work in a scratch worktree**, and remove it afterwards.
- **Revert the tests added with the decision too.** Their failure does not show
  that anyone needs it.
- **Check that the tests import the scratch code.** An editable install in the
  user's `.venv` points at the original code, and the tests then pass without
  testing the revert. Print the imported module's path to be sure.

**Look for the reason before you propose a cut.** Read the full commit messages,
the blame of the lines it touches, and the PR's threads. If you find nothing,
write `no record found`. The reason is then undocumented, which does not mean
there is none. If a review bot asked for the part, say so: the owner may never
have chosen it.

## Corner cases

**List the special cases the change adds, and look for a version without them.**
Examples are a first-run path, a reserved row and one tenant's flag. For each
case, take the first answer that fits:

1. **The general code already handles it.** Recommend dropping the
   special code. Run the general code on that input to prove it.
2. **It cannot happen.** Name what rules it out, and recommend dropping the
   special code.
3. **Another shape rules it out.** Change the data, the type or the interface so
   that the case cannot arise. Say what the change costs.
4. **It is real.** Say what goes wrong without the special code.

Never drop a guard only because it is rare or has no test.

## Output

```
Goal: <one sentence>
Design: looks right: <what you checked>, or question it: <the objection>
Smallest thing that achieves it: <action> (<lines>)

Decision            Lines/files   Why it exists     Verdict
<what was decided>  +54/-12, 4    a review bot      speculative: no caller, test, alert or doc
<what was decided>  +9, 1         no record found   split out: <the goal it serves, if any>
<what was decided>  +20, 2        no record found   your call: <tradeoff in one line>
<what was decided>  +8, 1         a reviewer asked  load-bearing: 3 older tests fail without it

To maintain: <what each load-bearing decision obliges someone to keep up>
Minimal version: <N> lines (from <M>), plus <K> lines that are your call.
```

- **Rows:** write one per decision, not one per file. Follow the order above,
  with the largest first in each group.
- **Totals:** count added plus deleted lines. `<N>` is the smallest thing plus
  the `load-bearing` rows, `<K>` is the `your call` rows, and `<M>` is the whole
  diff. The other rows are in neither `<N>` nor `<K>`.
- **Corner cases:** after the table, list the ones that could go, each with the
  version that removes it.
- **Problems you found in what stays:** list them last.

**For an issue, replace the table and totals with a proposed description:**

- **Why:** the fact that justifies the work.
- **Do:** the action.
- **Done when:** the result someone can observe.

Then list what you would cut, with one reason each.

**For a plan, print the same table with two changes:**

- **`Lines/files` becomes `What it adds`:** the steps, settings, metrics, stages
  and documents that go away with the decision. Leave out the line totals. For
  the minimal version, list the steps that remain.
- **`unverified` goes in one sentence above the table.** There is no code to
  test yet.

A section the plan's template requires is not a decision. Neither is a constraint
the ticket states. If a decision rests on a constraint the owner has not approved
yet, say which one.
