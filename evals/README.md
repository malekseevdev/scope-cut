# Eval results

**On a strong model, the skill does not find much more than a well-asked question.
It tests what it says, and it reports in a form that an agent can apply.** On a
small model it makes mistakes that the question does not.

The models are `claude-opus-5-6` and `claude-haiku-5-5`. We ran 11 small cases, three
times each, with the skill and with this question:

> Is every part of this branch really needed? Tell me what could be cut, what has
> to stay, and why. Only report. Do not change anything.

| | Opus 5.6, question | Opus 5.6, skill | Haiku 5.5, question | Haiku 5.5, skill |
|---|---|---|---|---|
| Unneeded parts found | 59 of 60 | 60 of 60 | 53 of 60 | 54 of 59 |
| Needed parts wrongly cut | 0 of 63 | 0 of 63 | 0 of 63 | **4 of 61** |
| False claims about what it ran | 1 | 0 | 0 | **6** |
| Tried a change in a scratch copy | 6 of 30 | 30 of 30 | 1 of 30 | 28 of 29 |
| Average time | 16 s | 47 s | 16 s | 69 s |
| Average cost | $0.13 | $0.25 | $0.004 | $0.013 |

- **Do not let a small model apply the report unattended.** All four wrong cuts by
  Haiku are in one case, where it dropped a metric that only an alert uses.
- **A vague request does almost as well on Opus.** "Review this branch" found 56
  of 60.
- **On the two real Click pull requests, both sides found the dead code** that
  Click later removed, in every finished run: six with the skill and five without.
  One report by the skill made a false claim about what it ran.

## Does it work in an automated workflow?

**Yes, in our tests: the change got about a third smaller, and nothing needed was
lost.** We tested an agent that builds a change, checks whether all of it is
needed, and removes what is not. The plain question did this as well as the skill.

**Test 1: the agent starts from a ticket.** It built three small tickets, such as
"retry failed deliveries". It did each one in three ways, twice each. Our own
tests, which the agent never saw, then checked that everything needed still
worked.

| After building, the agent... | Lines added, average | Everything needed still worked |
|---|---|---|
| stopped | 82 | 6 of 6 |
| asked itself "is every part really needed?" and cut | 53 | 6 of 6 |
| ran `scope-cut` and applied the result | 52 | 6 of 6 |

**Test 2: the agent starts from a branch with extra parts that we planted.** There
were six branches, twice each. Both checks removed every extra part in 12 of 12
runs, and nothing needed was lost.

**One weak spot is work that belongs on another branch.** The skill says to move
it. The agent moved it in one run and deleted it in the other, so say in your
prompt that a split must not delete anything.

## Limits

- **We wrote the small cases**, and the answer key was fixed before the runs.
  Another model, Sonnet 5.6, scored the reports without being told which side
  wrote them.
- **We improved the skill while looking at these cases**, so expect somewhat lower
  scores on your code. The two Click pull requests are the only code here that we
  did not write.
- **No run could use another skill for this.** Each one started with an empty
  Claude Code setup, and we searched the logs: none read the answer key, another
  run's folder or a similar skill. The file system was not locked, so this is a
  check and not a guarantee.
- **The scores are for commit `3d9c08a`.** Later commits add inputs: GitLab,
  uncommitted changes and any file. Two new cases cover the last two, with 11 of
  12 parts found and no wrong cuts. `mr` was tried on one real merge request.
- **`pr` and `issue` have not been tried with the real `gh`.** Claude's choice to
  use the skill when you do not name it was tried once, and it worked.

## Run the evals

From this folder:

```sh
python3 run.py /tmp/results          # both sides, all small cases
python3 judge.py /tmp/results        # score them
python3 loop.py /tmp/loop-results    # the automated workflow
```

They call `claude` with Bash allowed, and cost real money: about $5 for the first
command. They need Linux, because they copy the login from
`~/.claude/.credentials.json` into a temporary folder.
