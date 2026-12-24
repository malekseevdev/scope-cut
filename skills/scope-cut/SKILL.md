---
name: scope-cut
description: "Ask whether each part of a change or an issue is really needed, working down from the goal. Names the goal and the smallest thing that achieves it, then makes every other decision justify itself. Tests a cut by reverting it in a scratch worktree where that is cheap, and looks up who asked for the part. Reports the minimal version and a cut list ordered by lines saved. Read-only: recommends, never applies. Not a code simplifier: those preserve behaviour, so they cannot propose dropping a part. Use on a pull request that feels oversized, on your own branch before pushing, or on an issue that reads like template-filling."
license: MIT
---

# scope-cut: is this really needed?

**Print a report that says which parts of a change could go.** Apply nothing.

## Input

```
/scope-cut                 # the current branch
/scope-cut pr <N>          # a pull request
/scope-cut issue <N>       # an issue description
```

- **Branch:** read the diff with `git diff origin/<default>...HEAD`. It covers
  commits only, so say so if the tree has uncommitted changes. Look `<default>`
  up with `git symbolic-ref refs/remotes/origin/HEAD`. If that is unset, use
  `git remote show origin`. Never assume `main`.
- **Pull request:** read the diff with `gh pr diff <N>`. Read the rest with
  `gh pr view <N> --json title,body,author,baseRefName,headRefOid`. For a
  stacked PR, `baseRefName` is the parent branch, and `gh pr diff` already
  compares against it.
- **Issue:** read it with `gh issue view <N> --json title,body,comments`. Judge
  the description and any spec it links to.

On another forge or tracker, use its own CLI, such as `glab mr diff`. If there
is none, ask the user to paste the text.

**The `git` commands below use `<base>` and `<head>`:**

- **`<base>`:** `origin/<default>` for a branch, `origin/<baseRefName>` for a PR.
- **`<head>`:** `HEAD` for a branch, `headRefOid` for a PR.

For a PR, fetch both first with `git fetch origin` and
`git fetch origin pull/<N>/head`. If `origin` is a fork, use the upstream
remote instead.

## Method

**Work down from the goal, in this order.** You can only judge a part against
what it is for, so never start at the hunks.

1. **State the goal in one sentence.** Say what must be true when the work is
   done. If one sentence is not enough, stop there. Report that the work has more
   than one goal, and list them.
2. **Name the smallest thing that achieves the goal.** Name an action, not a
   design. For example, "add one row to the rate-limit table", not "introduce
   a RateLimitPolicy loader with a cache".
3. **Group everything else into decisions.** A decision is one choice the
   author made, with every hunk it caused. One decision may span four files,
   and one file may hold three decisions. For each one ask: what does someone
   do differently because this exists?
4. **Give every decision one verdict**, from the list below.

### Verdicts

- **`load-bearing`:** the goal, or something that worked before, fails without
  it. Name what fails.
- **`speculative`:** nothing uses it, or it serves a need that has not arrived
  (YAGNI, "you aren't gonna need it"). Before you use this verdict, check all
  four and say what you found:
  - no code calls it (`git grep` the symbol);
  - no test asserts on it, apart from tests added with it;
  - no dashboard or alert queries it;
  - no runbook or doc step mentions it.
- **`your call`:** the owner has to decide. Either it changes what a user sees,
  or it works but may cost more to maintain than it is worth. State the tradeoff
  in one line and stop.

**Add `unverified` if you neither ran the tests nor finished the checks above.**
Name what you could not check. For example: `speculative, unverified (dashboards
are not in this repo)`.

### Costs

**Use two costs to choose between `load-bearing` and `your call`, and to write
the tradeoff:**

- **Review cost:** how much a reviewer must hold in mind to approve it.
- **Maintenance cost:** what someone must now keep alive. Examples are a flag to
  remember, a second config that drifts from the first, and a doc that must
  change with the code.

## Evidence

### Test the cut

**Where the tests are fast, revert the decision and run them.** Report whether
they pass or fail. Tests that still pass show that no test needs the decision,
not that nothing does.

**Revert the tests added with the decision too.** An unneeded feature often
arrives with its own tests, and their failure does not show that anyone needs
the feature.

**Ask before you run code the user did not write.** A PR's test suite runs with
the user's credentials.

Work in a scratch worktree, never in the user's tree:

```
dir=$(mktemp -d)/scratch; echo "$dir"
git worktree add --detach "$dir" <head>
```

- **Note the printed path.** A later shell call does not remember `$dir`.
- **Keep `--detach`.** Without it, git refuses a branch that is already
  checked out.

Revert the one decision there, run the tests, then clean up:

```
git worktree remove --force <the path you noted>
```

**Check that the tests import the scratch code.** A new worktree has no
`.venv` or `node_modules`, so it is tempting to borrow the ones in the user's
checkout. An editable install there still points at the original code, and the
tests pass without testing the revert. Print the imported module's path to be
sure.

**Find the right tests by path or by symbol.** Look for tests that mirror the
source path or name the changed symbol. `CONTRIBUTING.md`, `AGENTS.md`,
`CLAUDE.md` or the CI config gives the test command.

**Reason instead of testing when testing is not cheap.** Skip integration and
end-to-end suites, and do not install a toolchain. If the searches do not settle
the verdict either, mark it `unverified`.

### Find out why it is there

**Look for the reason before you propose a cut.** This is Chesterton's fence:
don't remove a fence until you know why it was put up. Look in:

- **History:** `git log -S'<symbol>' --format='%h %an%n%B' <base>..<head>` and `git blame`.
- **PR discussion:** `gh pr view <N> --comments`.
- **Inline review threads:** `gh api --paginate
  repos/{owner}/{repo}/pulls/<N>/comments`. `gh` fills in `{owner}` and
  `{repo}` itself.

**If you find nothing, write `no record found`.** That is normal on an unpushed
branch. It means the reason is undocumented, not that there is none.

**Say so when a decision came from a review bot.** A bot's finding is a
suggestion, and the owner can decline even a correct one. Often a coding
agent applied it and the owner never noticed.

## Signs of a part that could go

**These are leads, not verdicts.** A part that works but has a simpler
replacement is `your call`.

- **A mechanism that protects another mechanism.** Remove the one that caused
  the problem, not the fallback that hides it.
- **An opt-in for something that is always true.** An example is a flag that
  every caller has to pass.
- **A test for a rule the structure could enforce.** For example, a test checks
  that every model sets `updated_at`. Make the column `nullable=False` and
  delete the test.
- **A flag, branch or setting that only ever has one value.**
- **A special case that could be the general case.** Examples are a reserved
  row, a first-run path and one tenant's flag. Look for a data shape in which
  the case cannot arise, and say what that version would cost.
- **In an issue, text that changes nobody's work:**
  - a list of exclusions nobody proposed;
  - an acceptance criterion that re-tests what the platform already does;
  - an acceptance criterion that waits on someone outside the repo;
  - a link with no reason to read it.

## Output

```
Goal: <one sentence>
Smallest thing that achieves it: <action> (<lines>)

Decision            Lines/files   Why it exists     Verdict
<what was decided>  +54/-12, 4    a review bot      speculative: no caller, test, alert or doc
<what was decided>  +20, 2        no record found   your call: <tradeoff in one line>
<what was decided>  +8, 1         a reviewer asked  load-bearing: 3 older tests fail without it

To maintain: <what each load-bearing decision obliges someone to keep up>
Minimal version: <N> lines (from <M>), plus <K> lines that are your call.
```

- **Rows:** write one per decision, not one per file. List `speculative` first,
  then `your call`, then `load-bearing`. Put the largest first in each group.
- **Totals:** count added plus deleted lines. `<N>` is the smallest thing plus
  the `load-bearing` rows, `<K>` is the `your call` rows, and `<M>` is the whole
  diff.

**For an issue, print the goal and a proposed description instead of the table
and totals.** The description has three parts:

- **Why:** the fact that justifies the work.
- **Do:** the action.
- **Done when:** the result someone can observe.

Then list what you would cut, with one reason each.

## Rules

- **Never change the user's tree, and never post.** Print the report and let
  the user pass it on. Do not comment on the PR or the issue.
- **Never present a guess as a checked fact.** Mark it `unverified`.
- **Leave user-visible choices to the owner.** The owner is the PR author or the
  issue assignee.

<!-- Maintainers: if this skill starts to need a scoring rubric, a phase model
     or an auto-fix mode, it has become the thing it exists to find. -->
