#!/usr/bin/env python3
"""Weigh the votes of a triple audit. Standard library only; no network access.

  weigh.py votes.json                       count the votes
  weigh.py --check ID ID ID                 are the scores for these three model IDs?
  weigh.py --table                          print the weights for every topic
  weigh.py --save new-scores.json           check refreshed scores and keep them

votes.json:
  {"models": {"fable": "claude-fable-5-2", "opus": "...", "sonnet": "..."},
   "topics": ["code"],
   "labels": ["KEEP", "CHANGE", "REMOVE"],
   "votes": {"item 1": {"fable": ["KEEP", "high"], "opus": ["CHANGE", "low"], "sonnet": ["KEEP", "medium"]}},
   "item_topics": {"item 1": ["facts"]}}
"models" holds the exact IDs the auditors ran on. "item_topics" is optional.
NEEDS FACT is always allowed as a vote. Leave out a dropped vote.
For a ranking, set "labels" to [] and write each vote as [score 0-100, confidence].
"""
import datetime, json, math, os, re, sys

TIERS = ["fable", "opus", "sonnet"]
BUNDLED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scores.json")
SAVED = os.path.join(os.path.expanduser("~"), ".claude", "triple-audit", "scores.json")
BLENDS = {"general": ["facts", "reasoning", "business"]}


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        sys.exit(f"{path}: {e}")


def version(model_id):
    """'claude-opus-5-6-20261221' -> ('opus', '5.6')"""
    m = re.search(r"(fable|opus|sonnet)-(\d{1,2})(?:-(\d{1,2}))?(?!\d)", str(model_id).lower())
    if not m:
        sys.exit(f"can't read a model tier and version from {model_id!r}")
    return m[1], m[2] + (f".{m[3]}" if m[3] else "")


def versions(models):
    if sorted(models) != sorted(TIERS):
        sys.exit(f"name one model for each of {TIERS}")
    for tier, model_id in models.items():
        if version(model_id)[0] != tier:
            sys.exit(f"{model_id!r} is not a {tier} model")
    return {tier: version(models[tier])[1] for tier in TIERS}


def problems(scores):
    """What is wrong with a scores file, as a list of sentences."""
    bad = []
    try:
        if datetime.date.fromisoformat(scores["read"]) > datetime.date.today() + datetime.timedelta(days=1):
            bad.append("the read date is in the future")
        versions(scores["models"])
        for topic, t in scores["topics"].items():
            if topic in BLENDS or topic == "equal":
                bad.append(f"{topic}: this name is reserved")
            if not t["benchmarks"]:
                bad.append(f"{topic}: no benchmarks, leave the topic out")
            for name, b in t["benchmarks"].items():
                where = f"{topic} / {name}"
                values = [b["scores"].get(m) for m in TIERS]
                if any(type(v) not in (int, float) for v in values):
                    bad.append(f"{where}: needs a number for all three models")
                elif b["scale"] == "percent" and not all(0 <= v <= 100 for v in values):
                    bad.append(f"{where}: a percentage must be 0 to 100")
                elif b["scale"] == "elo" and not all(500 <= v <= 4000 for v in values):
                    bad.append(f"{where}: this doesn't look like an Elo rating")
                if b["scale"] not in ("percent", "elo"):
                    bad.append(f"{where}: scale must be percent or elo")
                if not b["sources"] or not all(s.startswith("https://") for s in b["sources"]):
                    bad.append(f"{where}: needs an https source")
    except (KeyError, TypeError, AttributeError, ValueError) as e:
        bad.append(f"wrong structure: {type(e).__name__} {e}")
    return bad


def available():
    """Bundled scores, plus refreshed ones if this computer has them. Refreshed ones win a tie."""
    found = [(load(BUNDLED), "bundled")]
    if os.path.exists(SAVED):
        saved = load(SAVED)
        if problems(saved):
            print(f"ignoring {SAVED}: {problems(saved)[0]}")
        else:
            found.append((saved, "refreshed"))
    return sorted(found, key=lambda s: (s[0]["read"], s[1] == "refreshed"), reverse=True)


def pick(models):
    """The newest scores measured on exactly these models, or None."""
    want = versions(models)
    return next(((s, kind) for s, kind in available() if versions(s["models"]) == want), (None, None))


def newer_than_scores(models):
    """The models that are newer than any version we have scores for."""
    number = lambda v: [int(x) for x in v.split(".")]
    known = [versions(s["models"]) for s, _ in available()]
    return [t for t, v in versions(models).items() if number(v) > max(number(k[t]) for k in known)]


def mean(rows):
    return [sum(r[i] for r in rows) / len(rows) for i in range(3)]


def log_odds(benchmark):
    values = [benchmark["scores"][m] for m in TIERS]
    if benchmark["scale"] == "elo":
        return [v * math.log(10) / 400 for v in values]
    values = [min(95, max(5, v)) for v in values]
    return [math.log(v / (100 - v)) for v in values]


def topic_odds(scores, topic):
    if topic == "equal" or topic not in scores["topics"]:
        return [0, 0, 0]
    rows = [log_odds(b) for b in scores["topics"][topic]["benchmarks"].values()]
    # With fewer than three benchmarks, each missing one counts as "no difference".
    return [sum(r[i] for r in rows) / max(3, len(rows)) for i in range(3)]


def weights(scores, topics):
    avg = mean([mean([topic_odds(scores, t) for t in BLENDS.get(name, [name])]) for name in topics])
    odds = [math.exp(x - max(avg)) for x in avg]
    return dict(zip(TIERS, [100 * x / sum(odds) for x in odds]))


def show(w):
    return " / ".join(f"{m} {w[m]:.0f}" for m in TIERS)


def topic_names(scores):
    return [*BLENDS, *scores["topics"], "equal"]


def table():
    scores, kind = available()[0]
    names = [f"{m.title()} {versions(scores['models'])[m]}" for m in TIERS]
    print(f"{kind} scores, read {scores['read']}\n")
    print(f"| Topic | Use it for | {' | '.join(names)} |\n|---|---|---|---|---|")
    uses = {"general": "anything broad or mixed", "equal": "nothing above fits, or pure taste"}
    for name in topic_names(scores):
        w = weights(scores, [name])
        use = uses.get(name) or scores["topics"][name]["use_for"]
        print(f"| `{name}` | {use} | {' | '.join(f'{w[m]:.0f}' for m in TIERS)} |")


def check(ids):
    models = {version(i)[0]: i for i in ids}
    scores, kind = pick(models)
    if scores:
        print(f"CURRENT: {kind} scores, read {scores['read']}, match {', '.join(ids)}")
        return
    have = available()[0][0]["models"]
    old = [f"{t} is {versions(models)[t]}, scores are for {versions(have)[t]}"
           for t in TIERS if versions(models)[t] != versions(have)[t]]
    print("OUT OF DATE: " + "; ".join(old))


def save(path):
    new = load(path)
    bad = problems(new)
    if bad:
        sys.exit("not saved:\n- " + "\n- ".join(bad))
    if os.path.exists(SAVED):
        old = load(SAVED)
        if not problems(old) and versions(old["models"]) == versions(new["models"]):
            new["topics"] = {**old["topics"], **new["topics"]}
    os.makedirs(os.path.dirname(SAVED), exist_ok=True)
    with open(SAVED, "w", encoding="utf-8") as f:
        json.dump(new, f, indent=1)
    missing = [t for t in load(BUNDLED)["topics"] if t not in new["topics"]]
    print(f"saved to {SAVED}")
    if missing:
        print("these topics have no refreshed scores and count as equal: " + ", ".join(missing))


def count(path):
    data = load(path)
    for key in ("models", "topics", "labels", "votes"):
        if key not in data:
            sys.exit(f'{path}: "{key}" is missing')
    scores, kind = pick(data["models"])
    unscored = []
    if scores:
        print(f"{kind} scores, read {scores['read']}")
    else:
        print("NO SCORES FOR THESE MODEL VERSIONS: every vote counts the same. Refresh the scores to use weights.")
        unscored = newer_than_scores(data["models"])
        scores = {"topics": {}}
    known = topic_names(load(BUNDLED)) + list(scores["topics"])
    item_topics = data.get("item_topics", {})
    for topics in [data["topics"], *item_topics.values()]:
        if not isinstance(topics, list) or not topics or not set(topics) <= set(known):
            sys.exit(f"topics {topics!r}: use a list from {sorted(set(known))}")
    for item in item_topics:
        if item not in data["votes"]:
            sys.exit(f"item_topics names {item!r}, which has no votes")
    print(f"weights for {' + '.join(data['topics'])}: {show(weights(scores, data['topics']))}")

    labels, ranking = data["labels"], []
    for item, votes in data["votes"].items():
        topics = item_topics.get(item, data["topics"])
        W = weights(scores, topics)
        name = item if topics == data["topics"] else f"{item} ({' + '.join(topics)}: {show(W)})"
        for m, vote in votes.items():
            if m not in TIERS or not isinstance(vote, list) or len(vote) != 2:
                sys.exit(f'{item}: write the vote of {m} as ["LABEL", "high"]')
            value, sure = vote
            number = type(value) in (int, float) and 0 <= value <= 100
            if value != "NEEDS FACT" and not (value in labels if labels else number):
                sys.exit(f"{item}: fix the vote {m} {value!r}")
            if sure not in ("high", "medium", "low"):
                sys.exit(f"{item}: confidence of {m} must be high, medium or low, not {sure!r}")
        note = "OPEN, provisional: " if any(v[0] == "NEEDS FACT" for v in votes.values()) else ""
        votes = {m: v for m, v in votes.items() if v[0] != "NEEDS FACT"}
        if not votes:
            print(f"{name}: OPEN, no usable vote")
            continue
        total = sum(W[m] for m in votes)
        if not labels:
            s = [v[0] for v in votes.values()]
            weighted = sum(W[m] * v[0] for m, v in votes.items()) / total
            ranking.append((name, weighted, sum(s) / len(s), f"{note}range {min(s)}-{max(s)}, {len(s)} votes"))
            continue
        backers = {}
        for m, (label, _) in votes.items():
            backers.setdefault(label, []).append(m)
        share = {k: 100 * sum(W[m] for m in ms) / total for k, ms in backers.items()}
        # The side with more weight wins, so one model beats two only with more than half the weight.
        # A lone model that is unsure of itself never does.
        unsure = [k for k in share if len(votes) == 3 and len(share) == 2 and len(backers[k]) == 1
                  and votes[backers[k][0]][1] == "low"]
        top = max(share, key=lambda k: (k not in unsure, round(share[k], 6), len(backers[k])))
        n = len(backers[top])
        if len(votes) == 1:
            result = "ONE VOTE ONLY"
        elif n == len(votes):
            result = "UNANIMOUS" if n == 3 else "TWO VOTES, AGREED"
        elif n == 2:
            lone = next(m for m in votes if m not in backers[top])
            strongest = W[lone] >= max(W.values()) - 1e-9 and max(W.values()) - min(W.values()) > 1
            if lone in unscored:
                result = "MAJORITY, DISSENT FROM A NEWER MODEL WITHOUT SCORES"
            else:
                result = "STRONG DISSENT" if strongest else "MAJORITY, DISSENT"
        elif len(share) == 2 and len(votes) == 3:
            result = "STRONGEST MODEL OUTVOTES TWO"
        else:
            result = "SPLIT"
        if all(votes[m][1] == "low" for m in backers[top]):
            result += ", LOW CONFIDENCE"
        order = sorted(share, key=lambda k: (k != top, -share[k]))
        print(f"{name}: {note}[{result}] " + "; ".join(
            f"{k} {len(backers[k])} vote{'s' * (len(backers[k]) > 1)}, {share[k]:.0f}% of the weight" for k in order))
    if ranking:
        plain_order = [r[0] for r in sorted(ranking, key=lambda r: -r[2])]
        for place, (name, weighted, plain, note) in enumerate(sorted(ranking, key=lambda r: -r[1]), 1):
            print(f"{place}. {name}: weighted {weighted:.1f}, plain {plain:.1f} "
                  f"(plain place {plain_order.index(name) + 1}), {note}")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["--table"]:
        table()
    elif len(args) == 4 and args[0] == "--check":
        check(args[1:])
    elif len(args) == 2 and args[0] == "--save":
        save(args[1])
    elif len(args) == 1 and not args[0].startswith("-"):
        count(args[0])
    else:
        sys.exit(__doc__)
