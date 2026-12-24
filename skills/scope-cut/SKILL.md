---
name: scope-cut
description: "Check top-down whether a change is really needed: the goal, the design, each decision, then the hunks. Reports the minimal version and a cut list. Read-only: recommends, never applies. Not a code simplifier: those preserve behaviour, so they cannot propose dropping a part. Use on a pull request that feels oversized or solves the wrong problem, on your own branch before pushing, on a plan before anyone builds it, or on an issue that reads like template-filling."
license: MIT
---

# scope-cut: is this really needed?

**Print a report that says which parts of a change could go, and how to simplify
it.** The check itself never changes the user's tree and never posts to the PR or
issue. Whoever asked for the report, a person or an agent, decides what to apply.

## Input

- **Nothing given:** everything on the current branch since it left the default
  branch, or since the base the caller names. Look the default branch up, never
  assume `main`. Include uncommitted and untracked files, and say which parts of
  the report are about them.
- **`pr <N>` or `mr <N>`:** the diff against its own base, the description and the
  discussion. Use the host's CLI. The inline threads need a call of their own:
  - GitHub: `gh api --paginate repos/{owner}/{repo}/pulls/<N>/comments`
  - GitLab: `glab api --paginate projects/:id/merge_requests/<N>/discussions`
- **`issue <N>`:** the description, the comments and any spec it links to.
- **`plan <path>`:** every file of the plan, and the ticket if it names one. Judge
  what it would make people build, roll out and run, not how it is written.
- **Any other file, folder or text:** all of it, as if it were new. Take the goal
  from its content, its history and what uses it. If the goal is a guess, say so.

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
   decision needs. Give a hunk that belongs to none its own row.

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
  design does the job. Raise three objections at most, with the evidence for
  each. Put the replacement in the options.

If you question the design, still judge the decisions, in case the owner keeps
it. Say that their verdicts hold only within that design.

### Verdicts

- **`load-bearing`:** the goal, or something that worked before, fails without
  it. Name what fails. If a simpler version would do, it is `speculative`.
- **`speculative`:** nothing uses it, it serves a need that has not arrived, or a
  simpler version does the same job. Name the simpler version, if there is one.
  Before you say that nothing uses it, check all four:
  - no code calls it;
  - no test asserts on it, apart from tests added with it;
  - no dashboard or alert queries it;
  - no runbook or doc step mentions it.
- **`split out`:** it serves another goal and is worth keeping. If it serves none,
  it is `speculative`.
- **`your call`:** the owner has to decide. The goal does not need it, but it
  changes what a user sees. Or it is needed, but may cost more to maintain than it
  is worth. State the tradeoff in one line, and say which side you would pick.

**Append `unverified` to the verdict if you could not finish the checks**, and name
what you could not check: `speculative, unverified: <what>`.

## Evidence

**Where the tests are fast, revert the decision and run them.** Tests that still
pass show that no test needs the decision, not that nothing does.

- **Do not run code from someone else's PR or MR unless the caller allowed it.** It runs
  with the user's credentials. Append `unverified` to the verdict instead.
- **Work in a scratch worktree**, and remove it afterwards, even if a test fails
  or times out. Create it with `git worktree add --detach`, so that it neither
  fails nor adds a branch. Copy the uncommitted changes into it if you are
  checking them, but not the ignored files.
- **Use the environment that is already there.** A new worktree has none, so call
  the interpreter in the user's checkout by its full path. Do not install
  packages, and do not run end-to-end or VM suites. If the tests need that,
  append `unverified`.
- **Give every command a time limit.** The change may contain an endless loop.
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
case:

- **Run the general code on that input.** If the result is right, or if something
  rules the input out, recommend dropping the special code.
- **Otherwise look for another shape.** A change to the data, the type or the
  interface may rule the case out. Say what that change costs.

Never drop a guard only because it is rare or has no test.

## Output

```
Goal: <one sentence>
Design: looks right: <what you checked>, or question it: <each objection in one line>
Smallest thing that achieves it: <action> (<lines>)

Decision            Lines/files   Why it exists     Verdict
<what was decided>  +54/-12, 4    a review bot      speculative: no caller, test, alert or doc
<what was decided>  +9, 1         no record found   split out: <the goal it serves>
<what was decided>  +20, 2        no record found   your call: <tradeoff in one line>
<what was decided>  +8, 1         a reviewer asked  load-bearing: 3 older tests fail without it

To maintain: <what each load-bearing decision obliges someone to keep up>
Minimal version: <N> lines (from <M>), plus <K> lines that are your call.
```

- **Rows:** `speculative`, `split out`, `your call`, `load-bearing`, with the largest
  first in each group.
- **Totals:** count added plus deleted lines. `<N>` is the smallest thing, the
  `load-bearing` rows and any simpler version that replaces a `speculative` row.
  `<K>` is the `your call` rows, and `<M>` is the whole diff. Count each line
  once, even if the smallest thing also has a row. If you question the design,
  compute `<N>` for the current design and give the size of the replacement in its
  option.
- **Options to simplify:** after the table, number every way to make the change
  smaller: a simpler design, a cut, a split, a corner case that could go. Mark
  each one `recommended` or `optional`, put the best first, and say which options
  exclude each other. If there are none, write `none`.
- **`recommended` or `optional`:** a `your call` cut is always `optional`. So is an
  `unverified` one, except in an issue or a plan, where there is no code to test.
- **Problems:** list last any hunk that works against the goal, and any fault in
  what stays.

**Write each option so that someone who has only the report can apply it:**

- **Change:** the files and functions to edit, and what replaces them.
  For a `split out` part, the change is to move it to its own branch or issue, not
  to delete it.
- **Saves:** the lines or steps that go away.
- **Loses:** what no longer works, or `nothing found`.
- **Evidence:** what you ran and what it showed, or `unverified` and what to check
  first.

**For an issue, keep the `Goal`, `Design` and `Smallest thing` lines, without line
counts. Replace the rest of the block with a proposed description:**

- **Why:** the fact that justifies the work.
- **Do:** the action.
- **Done when:** the result someone can observe.

Then list the cuts as options, in the format above. Look for these four in
particular:

- a list of exclusions that nobody proposed;
- a criterion that checks what already works;
- a link with no reason to read it;
- a sign-off from outside the repo that no rule requires.

**For a plan, print the same report with three changes:**

- **`Lines/files` becomes `What it adds`:** the steps, settings, metrics, stages
  and documents that go away with the decision. Give no line counts.
  `Minimal version` lists the steps that remain, then the steps that are your call.
- **`unverified` goes in one sentence above the table.** There is no code to
  test yet.
- **`Change` in an option** names the files and sections of the plan.

A section the plan's template requires is not a decision. Neither is a constraint
the ticket states, but the design check may still question it. If a decision
rests on a constraint the owner has not approved yet, say which one.
