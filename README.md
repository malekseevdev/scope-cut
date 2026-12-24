# scope-cut

**Occam's razor for your diff: what in this change doesn't need to exist?**

`scope-cut` is an agent skill that makes each part of a change justify itself.
A code review asks whether the code is correct. A simplifier tidies the code
and keeps what it does. `scope-cut` asks which parts should not be there at all.

It names the goal of the change and the smallest thing that achieves it. Then
it gives every other decision in the diff a verdict: `load-bearing`,
`speculative` or `your call`.

- **It judges decisions, not files.** The report has one row per choice the
  author made, with its line count.
- **It tests its claims.** Where tests are fast, it reverts the decision in a
  scratch worktree and runs them. If it can't check a claim, it marks the
  verdict `unverified`.
- **It looks for the reason first.** Before it proposes a cut, it searches the
  history and the review threads for who asked for the part.
- **It is read-only.** It prints a report. It never edits your working tree or
  posts a comment.

## Example

This is a real report on [pallets/click#3896](https://github.com/pallets/click/pull/3896),
a merged PR of 218 changed lines. The PR lets a test set any `Context` setting
through `CliRunner.invoke()`.

```
Goal: a test can set the Context's color through CliRunner.invoke().
Smallest thing that achieves it: add a context_settings parameter and pass it
to cli.main() (19 lines, with the changelog entry).

Decision                       Lines/files  Why it exists         Verdict
Rework the prompt color tests  +21/-33, 1   PR text: "evidence"   your call: catches a prompt bug the old tests miss, but tests prompts, not the new parameter
New docs section               +32, 1       no record found       your call: a worked example, but repeats the docstring
Extend the pager color test    +21/-5, 1    PR text: "evidence"   your call: catches a pager bug the old tests miss, but tests the pager, not the new parameter
Test a setting given twice     +20, 1       no record found       your call: stops a silent override, but pins Python's own error text
Test color combinations        +43, 1       the goal              load-bearing: the only direct test of the goal
Test override of the command   +23, 1       no record found       load-bearing: the only test that fails if settings leak into the next call
Fix an older docs example      -1, 1        no record found       load-bearing: the example's assertion fails without it

To maintain: one public parameter, and its rule that it overrides the command's settings.
Minimal version: 86 lines (from 218), plus 132 lines that are your call.
```

Nothing here is `speculative`. The report leaves the maintainers four choices,
and each one names what they would lose.

## Install

To install the skill for all your projects in Claude Code:

```sh
git clone https://github.com/malekseevdev/scope-cut
mkdir -p ~/.claude/skills
cp -r scope-cut/skills/scope-cut ~/.claude/skills/
```

To install it for one project, use that project's `.claude/skills/` in both
commands instead.

It needs `git`. To read pull requests and issues, it also needs the GitHub CLI,
`gh`.

## Use

```
/scope-cut             # the current branch
/scope-cut pr 123      # a pull request
/scope-cut issue 45    # an issue description
```

## License

[MIT](LICENSE)
