# Triple Audit

A Claude skill that asks three Claude models (Fable, Opus and Sonnet) the same question separately, checks their facts, and gives you one recommendation. Where they disagree, the model that scores highest on benchmarks for that kind of question reads all three answers and makes the final call.

Use it for decisions that are costly to get wrong or hard to undo: deleting things, shipping a risky change, cutting a list, ranking options.

## Install

In Claude Code, run these two commands in a session:

```
/plugin marketplace add skhsu91/triple-audit
/plugin install triple-audit@skhsu91-skills
```

To update later, run `claude plugin update triple-audit@skhsu91-skills` in your shell.

Or copy the folder `skills/triple-audit` to `~/.claude/skills/`.

It needs a recent Claude Code, or another app that can start subagents on a chosen model, and access to all three models. On some plans, Fable is billed as extra usage. See [Fable on your plan](https://support.claude.com/en/articles/15424964-claude-fable-models-on-your-plan).

## Use

Ask in plain words, and say what the decision is for:

> Triple audit this list of files I plan to delete. I can't restore them afterward.

Or run `/triple-audit:triple-audit`. If something important is missing, Claude asks before it starts.

## How it works

1. Claude writes one neutral brief with the question, the material and the limits.
2. It checks which versions of the three models are newest, and refreshes the benchmark scores if they changed.
3. Three fresh agents, one per model, answer the brief without seeing each other's answers.
4. Claude checks the facts behind the answers.
5. Where the three disagree, the strongest model on the topic makes the final call. It gets the three answers without model names, plus the checked facts. If two models are about equally strong and make different calls, you decide. If no model is clearly strongest, most votes win.
6. Rankings work the same way: if the three orders differ, the strongest model scores the list again.
7. You get a recommendation, a table of every vote, and the best argument on each side of a disagreement. Anything that can't be undone waits for your yes.

## Who is strongest, and new models

A table of weights shows which model is strongest on each topic. It covers 14 topics, such as code, facts, numbers, writing and security. The weights come from 33 public benchmarks with a score for each model, read on December 25, 2026. The [weights table](skills/triple-audit/SKILL.md#6-find-who-makes-the-final-call) and the [scores with their sources](skills/triple-audit/scores.json) are in this repository.

When a new Fable, Opus or Sonnet comes out, Claude looks up new scores on the web and saves them in `~/.claude/triple-audit/scores.json` on your computer. If the new model scores highest on a topic, it makes the final calls there from then on. Old scores are never used for a new version. Until new scores exist, you decide whenever the three disagree.

## Limits

- **The strongest model can be wrong.** Benchmarks show which model is usually stronger on a topic, not which one is right this time. The report always shows when a final call went against the other two.
- **The method is untested as a whole.** In [a study of nine AI judges](https://arxiv.org/pdf/2605.29800), the best single judge matched or beat the whole panel, which is one reason why the strongest model decides here. But the study found its best judge afterwards, using the correct answers. This skill picks one in advance from public benchmarks, and nobody has measured how well that works, or how much it helps to let that model read the other answers first.
- **Agreement isn't proof.** All three models come from one company and can share the same mistake.
- **It uses at least three times the tokens of one audit,** and more when the final call is needed. Skip it for small or easily reversed choices.

## Privacy

The skill has no server and collects nothing. It never sends anything to the author. The auditors run in your own Claude session.

**What can leave your session:** web searches and page requests, made with Claude's own web tools. They go to Anthropic's models page, to the public benchmark sites linked in the [scores file](skills/triple-audit/scores.json), and to public pages that help check a fact. A search can contain words from your question.

**What it stores:** benchmark scores in `~/.claude/triple-audit/scores.json`, and the brief and the votes in a temporary folder. Both stay on the computer that runs the session.

**What the auditors can see:** the material you give them. They usually also load your personal, project and local instruction files, and may receive other background from the session. The brief tells them to keep private details out of searches, to change nothing, and to ignore and report any background. Those are instructions, not technical blocks.

This is an independent project, not made or endorsed by Anthropic. Benchmark scores belong to their publishers.

## Support

Report a problem or ask a question in [GitHub issues](https://github.com/skhsu91/triple-audit/issues).

## License

[MIT](LICENSE)
