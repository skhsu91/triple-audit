# Triple Audit

A Claude skill that asks three Claude models (Fable, Opus and Sonnet) the same question separately, checks their facts, and combines their answers into one recommendation. A model's vote counts more on topics where it scores higher on matching benchmarks.

Use it for decisions that are costly to get wrong or hard to undo: deleting things, shipping a risky change, cutting a list, ranking options.

## Install

In Claude Code, run these two commands in a session:

```
/plugin marketplace add skhsu91/triple-audit
/plugin install triple-audit@skhsu91-skills
```

To update later, run `claude plugin update triple-audit@skhsu91-skills` in your shell.

Or copy the folder `skills/triple-audit` to `~/.claude/skills/`.

It needs a recent Claude Code, or another app that can start subagents on a chosen model, plus access to all three models and Python 3. On some plans, Fable is billed as extra usage. See [Fable on your plan](https://support.claude.com/en/articles/15424964-claude-fable-models-on-your-plan).

## Use

Ask in plain words, and say what the decision is for:

> Triple audit this list of files I plan to delete. I can't restore them afterward.

Or run `/triple-audit:triple-audit`. If something important is missing, Claude asks before it starts.

## How it works

1. Claude writes one neutral brief with the question, the material and the limits.
2. It checks which versions of the three models are newest, and refreshes the benchmark scores if they changed.
3. Three fresh agents, one per model, answer the brief without seeing each other's answers.
4. Claude checks the facts behind the votes. A checked fact can overrule a majority.
5. A script counts the votes with weights for the topic.
6. You get a recommendation, a table of every vote, and the dissents. Anything that can't be undone waits for your yes.

## Weights and new models

The weights cover 14 topics, such as code, facts, numbers, writing and security. They come from 33 public benchmarks with a score for each model, read on December 25, 2026. The [weights table](skills/triple-audit/SKILL.md#6-weigh-the-votes) and the [scores with their sources](skills/triple-audit/scripts/scores.json) are in this repository.

When a new Fable, Opus or Sonnet comes out, Claude looks up new scores on the web and saves them in `~/.claude/triple-audit/scores.json` on your computer. Old scores are never used for a new version. Until new scores exist, every vote counts the same, but if the new model disagrees with the other two, the majority doesn't win by default.

## Limits

- **One model can outvote two, but only with more than half the weight on the topic.** With today's scores, no model has that on any single topic, so the weights settle three-way splits, order rankings, and flag strong dissents. A new version that pulls far ahead would get it.
- **Weighting may not help much.** In [a study of nine AI judges](https://arxiv.org/pdf/2605.29800), accuracy weights beat a plain majority by 0.2 points on one test and by nothing on three others, and the best single judge matched or beat the whole panel. Expect the value to come from separate answers, checked facts and visible dissent.
- **Agreement isn't proof.** All three models come from one company and can share the same mistake.
- **It uses at least three times the tokens of one audit.** Skip it for small or easily reversed choices.

## Privacy

The skill has no server and collects nothing. The auditors run in your own Claude session and may search the web, and the brief tells them to keep private details out of searches. They may also see your project's instruction files. The brief tells them to ignore those and report what they saw, which is an instruction, not a guarantee.

This is an independent project, not made or endorsed by Anthropic. Benchmark scores belong to their publishers.

## Development

Run `python3 tests/test_weigh.py` after a change to the script or the scores. It also checks that the table in `SKILL.md` matches them.

## License

[MIT](LICENSE)
