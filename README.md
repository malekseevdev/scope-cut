# scope-cut

**Occam's razor for your diff: what in this change doesn't need to exist?**

AI agents write code faster than anyone can ask "do we need this?". `scope-cut` is
an agent skill that asks it about every part of a change. It tries the cuts in a
scratch copy and shows you the smallest version that still does the job.

![A Claude Code session: /scope-cut checks a branch and reports that 35 of its 109 lines are enough](assets/demo.gif)

**One of these examples is real code. The other three are small test cases** that we
wrote to try the skill, not production systems:

| | The change | What `scope-cut` found |
|---|---|---|
| **Real code** | About 100 lines copied from Python's standard library, in [a merged Click pull request](https://github.com/pallets/click/pull/3420) | The copy is not needed. The file changes by **60 lines instead of 141**. |
| Test case | Eight threads, to send a backlog of 5,000 events | The receiver takes 500 events per request. A plain loop needs **2 seconds instead of 125**, timed against a fake receiver. |
| Test case | A 41-line journal that restores events lost in a restart | The events were never committed. **One line** fixes the cause. |
| Test case | Retries, with a choice of retry strategies | Nobody uses the choice. **74 of 109 lines** can go, and the tests still pass. |

For the Click example, we rebuilt the smaller version by hand. Click's default tests
pass, and 183,776 random inputs gave the same output. The test cases are in
[`evals/`](evals).

## Install

For all your projects in Claude Code:

```sh
git clone https://github.com/malekseevdev/scope-cut
mkdir -p ~/.claude/skills
cp -r scope-cut/skills/scope-cut ~/.claude/skills/
```

The skill is a plain `SKILL.md` file, so other agents that read this format may be
able to use it. We have tested it only in Claude Code.

Then open a branch that feels too big, and run:

```
/scope-cut
```

It only reports. It never edits your working tree or posts a comment.

## What you get

This is the report on the last test case above, shortened:

```
Goal: An event sent while the receiver answers 503 during a deploy still arrives, once.
Design: looks right: the sender drops an event after one 503, and nothing in the repo already retries.
Smallest thing that achieves it: try the POST up to three times on a 5xx, waiting 1s then 2s (30 lines)

Decision                          Lines/files  Why it exists       Verdict
Pluggable retry strategies        +74, 4       no record found     speculative: no other caller, older test, alert or doc uses it
Retry loop, waits, injected sleep +26/-4, 2    commit message      load-bearing: without it, 503, 503, 200 raises DeliveryError
Same Idempotency-Key every try    +3, 2        commit message      load-bearing: an event stored before a 5xx would be stored again
Changelog line                    +2, 1        existing changelog  load-bearing: only record that send() can now block longer

To maintain: the try count and waits must cover the receiver's deploys.
Minimal version: 35 lines (from 109), plus 0 lines that are your call.
```

> **1. Remove the strategy layer: `recommended`**
>
> - **Change:** delete `notify/strategies.py` and `tests/test_strategies.py`.
>   Remove `"retry_strategy"` from `DEFAULTS`. In `notify/client.py`, replace
>   `self.sleep(self.strategy.delay(attempt))` with `self.sleep(attempt)`.
> - **Saves:** 74 of 109 lines, two files and one config setting.
> - **Loses:** the option to pick another delay through config. Nothing in this
>   repo uses it.
> - **Evidence:** I made this cut in a scratch worktree. All 4 remaining tests
>   pass, including the retry test.

The retry loop is the "smallest thing", so its 30 lines count once: 30 + 3 + 2 = 35.

The strategies came with their own passing tests, so test coverage alone would
not have shown that nobody needs them.

## How it works

**A code review asks whether the code is correct. `scope-cut` asks whether it should
be there.** It works from the top down, because a part can be needed by a design
that should not exist:

1. **Goal:** what must be true when the work is done, and who needs it?
2. **Design:** does this approach fix the cause, and is it the simplest one?
3. **Decisions:** does each choice the author made serve the goal?
4. **Hunks:** does each piece of the diff belong to one of those decisions?

Every decision gets a verdict: `load-bearing`, `speculative`, `split out` or
`your call`. Three rules keep the cuts safe:

- **Test it.** Where tests are fast, revert the part in a scratch worktree and run
  them. Mark a claim that can't be checked as `unverified`.
- **Find out why it is there.** Search the history and the review threads before
  proposing a cut
  ([Chesterton's fence](https://en.wikipedia.org/wiki/G._K._Chesterton#Chesterton's_fence)).
  In one test case, that saved a newline that looked redundant: a commit message said
  that a nightly import loses data without it.
- **Leave the owner's decisions to the owner.** Each option is `recommended` or
  `optional`, and says what you lose.

## Why not just ask?

**A prompt gives you an opinion. `scope-cut` gives you a tested list of cuts that
you, or an agent, can act on.**

| Opus 5.6, 11 small cases, 3 runs each | A well-asked question | `scope-cut` |
|---|---|---|
| Tried a change in a scratch copy | 6 of 30 | **30 of 30** |
| Needed parts wrongly cut | 0 of 63 | 0 of 63 |
| Unneeded parts found | 59 of 60 | 60 of 60 |
| Average time and cost | **16 s, $0.13** | 47 s, $0.25 |

- **It proves the cut.** That matters when you ask an author to delete their work,
  or when an agent applies the report and nobody reads it first.
- **It questions the design.** The Click author wrote that there was "no clean way"
  to avoid the copy. All six runs with the skill found one, and three of the five
  finished runs without it.
- **It is the same check every time,** for everyone on a team.

**It is not a better detector.** On a strong model, a good question finds nearly the
same parts. If you want a quick opinion on a small change, just ask.

**Use a strong model.** On Haiku 5.5, the skill wrongly cut 4 of 61 needed parts, and
the plain question cut none. Do not let a small model apply the report unattended.

The [full results](evals/README.md) include the limits of these tests.

## Use

```
/scope-cut                    # the current branch, with uncommitted changes
/scope-cut against feature-x  # the branch, compared with another base
/scope-cut pr 123             # a GitHub pull request
/scope-cut mr 123             # a GitLab merge request
/scope-cut issue 45           # an issue description
/scope-cut plan docs/plan.md  # a plan, before anyone builds it
/scope-cut docs/release.md    # any other file, folder or pasted text
```

It does not run code from someone else's pull request unless you allow it. Without
that, it marks the verdicts it could not test as `unverified`.

### Check any file

**A file does not have to be code, or part of a change.** This is a report,
shortened, on a nine-step release checklist that we wrote as a test case:

```
Decision                      Why it exists              Verdict
Step 9 and the release table  no record found            speculative: an annotated tag records the same facts
Step 6, run the tests again   no record found            speculative: repeats step 1 on the same source
Step 8, Windows installer     no record found            speculative: installer/build.bat has never been in this repo
Step 5, check the file name   1.4.0 shipped as           load-bearing: the only check on the version before
                              1.3.1.dev4 (f49f4a6)       the upload
```

Step 5 looks redundant. The skill kept it because an old commit message says what
went wrong without it.

To read pull requests, merge requests and issues, it needs the GitHub CLI (`gh`) or
the GitLab CLI (`glab`). `pr` and `issue` have not been tried with the real `gh` yet.

## Let an agent clean up after itself

**An agent can build a change, check it with `scope-cut` and apply the result.** In
our tests, that made changes about a third smaller, and hidden tests found nothing
missing. Telling the agent to question its own work did
[equally well](evals/README.md#does-it-work-in-an-automated-workflow).

```
Implement TICKET.md on this branch. Then run the scope-cut skill on the branch.
Apply the options marked `recommended`, and run the full test suite after each one.
If an option is a split, move that work to its own branch. Do not delete it.
Commit your work, and list the `optional` options that you left.
```

- **`recommended`** options have evidence. **`optional`** ones need an owner's
  decision or a check that the agent could not do.
- **Put your own limits in the prompt.** The skill does not know your workflow. If
  an agent must not replace a design on its own, say so there.
- **Write reasons in commit messages.** The skill reads the history, so a reason
  that exists only in a chat is lost.

### In a longer pipeline

**Check the scope before the expensive steps.** Every cut changes the commit, so
tests, tidying and reviews that ran earlier have to run again.

1. **Build:** an agent implements the ticket, runs the fast tests, and commits.
   The commit message gives the reason for anything that looks odd.
2. **Check:** a fresh agent runs `scope-cut` and only reports. It did not write
   the change, so it has no reason to defend it.
3. **Apply:** the first agent applies the `recommended` options.
4. **Tidy:** a simplifier cleans up what is left.
5. **Verify:** the full test suite runs, and then the code review.

This prompt starts the check in step 2:

```
Run /scope-cut against main on this branch. The ticket is TICKET.md.
Only report. Do not edit, commit or push.
```

Then send each part of the report to whoever can act on it:

| In the report | Who acts |
|---|---|
| `recommended` cut or simpler design | The agent that built the change |
| `recommended` split | The same agent moves it to its own branch. It does not delete it. |
| `optional` | The owner decides |
| Problems | The agent that built the change, or the reviewer |

If branches are stacked, name the parent: `/scope-cut against feature-x`. Otherwise
the parent's changes count as part of this one.

This order is advice. The
[loop test](evals/README.md#does-it-work-in-an-automated-workflow) covers a simpler
setup, where one agent builds, checks and applies.

## License

[MIT](LICENSE)

<!-- Maintainers: if this skill starts to need a scoring rubric or an auto-fix
     mode, it has become the thing it exists to find. -->
