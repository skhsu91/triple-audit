#!/usr/bin/env python3
"""Find who makes the final call in a triple audit, and list the decisions.
Standard library only; no network access.

  weigh.py votes.json                       list the decisions and the final calls still needed
  weigh.py --check ID ID ID [topic ...]     are there scores for these three model IDs (and topics)?
  weigh.py --table                          print the weights and the deciding model for every topic
  weigh.py --save new-scores.json           check refreshed scores and keep them

votes.json:
  {"models": {"fable": "claude-fable-5-2", "opus": "...", "sonnet": "..."},
   "topics": ["code"],
   "labels": ["KEEP", "CHANGE", "REMOVE"],
   "votes": {"item 1": {"fable": ["KEEP", "high"], "opus": ["CHANGE", "low"], "sonnet": ["KEEP", "medium"]}},
   "item_topics": {"item 1": ["facts"]},
   "final": {"item 1": {"fable": ["KEEP", "high"], "opus": ["KEEP", "medium"]}}}
"models" holds the exact IDs the auditors ran on. "item_topics" is optional.
"final" holds the final calls; leave it out on the first run.
"conflict": ["item 1"] (optional) lists items where the labels match but the changes conflict.
"decider": ["opus"] (optional) is for a person's own rule about who makes the final call.
NEEDS FACT is always allowed as a vote. Leave out a dropped vote.
For a ranking, set "labels" to [] and write each vote as [score 0-100, confidence].
"""
import datetime, json, math, os, re, sys

TIERS = ["fable", "opus", "sonnet"]
BUNDLED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scores.json")
SAVED = os.path.join(os.path.expanduser("~"), ".claude", "triple-audit", "scores.json")
EVEN = 4  # models within this many points of the top weight count as equally strong
FAR_APART = 20  # ranking scores this far apart go to the person
BLENDS = {"general": ["facts", "reasoning", "business"]}


def load(path):
    """The JSON object in a file, or exit with a message."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("this must be a JSON object")
        return data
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
        if not scores["topics"]:
            bad.append("no topics")
        for topic, t in scores["topics"].items():
            if topic not in load(BUNDLED)["topics"]:
                bad.append(f"{topic}: not one of the topics in the bundled scores")
            if not t.get("use_for"):
                bad.append(f"{topic}: use_for is missing")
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
        try:
            saved = load(SAVED)
            bad = problems(saved)
        except SystemExit as e:
            bad = [str(e)]
        if bad:
            print(f"ignoring {SAVED}: {bad[0]}")
        else:
            found.append((saved, "refreshed"))
    return sorted(found, key=lambda s: (s[0]["read"], s[1] == "refreshed"), reverse=True)


def pick(models):
    """The scores measured on exactly these models, or None. A newer file wins topic by topic."""
    want = versions(models)
    found = [(s, kind) for s, kind in available() if versions(s["models"]) == want]
    if not found:
        return None, None
    topics = {}
    for s, _ in reversed(found):
        topics.update(s["topics"])
    return {**found[0][0], "topics": topics}, " and ".join(kind for _, kind in found)


def lacking(scores, topics):
    """The topics that have no scores, with blends spelled out."""
    parts = [part for t in topics if t != "equal" for part in BLENDS.get(t, [t])]
    return sorted({p for p in parts if p not in scores["topics"]})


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


def deciders(w, voted=TIERS):
    """The strongest model on the topic, or several if they are about even."""
    best = max(w[m] for m in voted)
    return [m for m in TIERS if m in voted and w[m] > best - EVEN]


def show(w):
    return " / ".join(f"{m} {w[m]:.0f}" for m in TIERS)


def topic_names(scores):
    return [*(b for b in BLENDS if not lacking(scores, [b])), *scores["topics"], "equal"]


def table():
    scores, kind = pick(available()[0][0]["models"])
    names = [f"{m.title()} {versions(scores['models'])[m]}" for m in TIERS]
    print(f"{kind} scores, read {scores['read']}\n")
    print(f"| Topic | Use it for | {' | '.join(names)} | Decides |\n|---|---|---|---|---|---|")
    uses = {"general": "anything broad or mixed", "equal": "nothing above fits"}
    for name in topic_names(scores):
        w = weights(scores, [name])
        use = uses.get(name) or scores["topics"][name]["use_for"]
        top = deciders(w)
        who = "most votes" if len(top) == 3 else " and ".join(m.title() for m in top)
        print(f"| `{name}` | {use} | {' | '.join(f'{w[m]:.0f}' for m in TIERS)} | {who} |")


def check(ids, topics):
    models = {version(i)[0]: i for i in ids}
    known = topic_names(load(BUNDLED))
    if not set(topics) <= set(known):
        sys.exit(f"topics {topics!r}: use names from {known}")
    scores, kind = pick(models)
    if scores and lacking(scores, topics):
        print(f"OUT OF DATE: no scores for these versions on {', '.join(lacking(scores, topics))}")
        return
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
    missing = lacking(new, load(BUNDLED)["topics"])
    print(f"saved to {SAVED}")
    if missing:
        print("these topics were not refreshed: " + ", ".join(missing))


def read_votes(item, votes, labels):
    if not isinstance(votes, dict):
        sys.exit(f'{item}: write the votes as {{"fable": ["LABEL", "high"], ...}}')
    for m, vote in votes.items():
        if m not in TIERS or not isinstance(vote, list) or len(vote) != 2:
            sys.exit(f'{item}: write the vote of {m} as ["LABEL", "high"]')
        value, sure = vote
        number = type(value) in (int, float) and 0 <= value <= 100
        if value != "NEEDS FACT" and not (value in labels if labels else number):
            sys.exit(f"{item}: fix the vote {m} {value!r}")
        if sure not in ("high", "medium", "low"):
            sys.exit(f"{item}: confidence of {m} must be high, medium or low, not {sure!r}")


def callers(w, voted, scored, rule):
    """Who makes the final call among the models that voted, and why nobody does if the list is empty."""
    if rule:
        return [m for m in rule if m in voted], "the chosen decider has no usable vote"
    if not scored:
        return [], "scores are missing for these versions"
    if len(deciders(w)) == 3:
        return [], "no strongest model on this topic"
    return deciders(w, voted), ""


def decide(item, votes, final, top, why_none, conflict):
    """(decision or None, how it was reached) for one item with labels."""
    backers = {}
    for m, (label, _) in votes.items():
        if label != "NEEDS FACT":
            backers.setdefault(label, []).append(m)
    agreed = len(backers) == 1 and not conflict
    no_call = None
    if not backers:
        no_call = None, "OPEN: no usable vote"
    elif sum(map(len, backers.values())) < len(votes):
        no_call = None, "OPEN: a fact is missing"
    elif len(votes) == 1:
        no_call = None, "OPEN: only one vote"
    elif agreed:
        no_call = next(iter(backers)), "UNANIMOUS" if len(votes) == 3 else "TWO VOTES, AGREED"
    elif not top:
        most = max(backers, key=lambda k: len(backers[k]))
        if why_none.startswith("no strongest") and len(backers[most]) == 2 and len(votes) == 3 and not conflict:
            no_call = most, f"MAJORITY: {why_none}"
        else:
            no_call = None, f"PERSON DECIDES: {why_none}"
    unasked = [m for m in final if no_call or m not in top]
    if unasked:
        sys.exit(f"{item}: no final call is needed from {' and '.join(unasked)}, remove it")
    if no_call:
        return no_call
    missing = [m for m in top if m not in final]
    if missing:
        return None, f"FINAL CALL NEEDED: {' and '.join(missing)}"
    calls = {final[m][0] for m in top}
    if "NEEDS FACT" in calls:
        return None, "OPEN: the final call needs a fact"
    if len(calls) > 1:
        return None, "PERSON DECIDES: " + ", ".join(f"{m} says {final[m][0]}" for m in top)
    label = calls.pop()
    how = f"FINAL CALL by {' and '.join(top)}"
    if any(len(ms) > 1 for k, ms in backers.items() if k != label):
        how += ", against most votes"
    changed = [m for m in top if votes[m][0] != label]
    if changed:
        how += f" ({' and '.join(changed)} changed from the first vote)"
    if all(final[m][1] == "low" for m in top):
        how += ", LOW CONFIDENCE"
    return label, how


def same_order(items):
    """True if no two auditors put any two items in opposite orders."""
    names = list(items)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            gaps = [items[a][m] - items[b][m] for m in items[a] if m in items[b]]
            if gaps and min(gaps) < 0 < max(gaps):
                return False
    return True


def rank(all_votes, finals, w, scored, rule):
    """Print a ranking. One rule covers the whole list, so scores from different deciders never mix."""
    items, waiting = {}, []
    for item, votes in all_votes.items():
        usable = {m: v[0] for m, v in votes.items() if v[0] != "NEEDS FACT"}
        if len(usable) < max(2, len(votes)):
            waiting.append(item)
        else:
            items[item] = usable
    voted = {m for votes in items.values() for m in votes}
    top, why_none = callers(w, voted, scored, rule)
    average = {k: sum(w[m] * s for m, s in v.items()) / sum(w[m] for m in v) for k, v in items.items()}
    far = {}
    if same_order(items):
        how, score, need_final = "all auditors give the same order", average, False
    elif not top:
        how, score, need_final = f"plain average: {why_none}", {k: sum(v.values()) / len(v) for k, v in items.items()}, False
        far = {k: v for k, v in items.items() if max(v.values()) - min(v.values()) >= FAR_APART}
    else:
        need_final = True
        missing = {k: [m for m in top if m not in finals.get(k, {})] for k in items}
        if any(missing.values()):
            print(f"FINAL CALL NEEDED: {' and '.join(top)} to score the whole list again")
            left = [k for k in items if missing[k]]
            if finals:
                print(f"no final score yet: {', '.join(left)}")
            how, score = "provisional, weighted average", average
        else:
            calls = {k: {m: finals[k][m][0] for m in top} for k in items}
            waiting += [k for k, c in calls.items() if "NEEDS FACT" in c.values()]
            calls = {k: c for k, c in calls.items() if k not in waiting}
            how, score = f"FINAL CALL by {' and '.join(top)}", {k: sum(c.values()) / len(c) for k, c in calls.items()}
            far = {k: c for k, c in calls.items() if max(c.values()) - min(c.values()) >= FAR_APART}
    unasked = [k for k, c in finals.items() if c and (not need_final or k not in items or set(c) - set(top))]
    if unasked:
        sys.exit(f"these final scores were not asked for, remove them: {', '.join(unasked)}")
    print(f"order: {how}")
    score = {k: round(s, 1) for k, s in score.items()}
    for item in sorted(score, key=lambda k: -score[k]):
        place = 1 + sum(s > score[item] for s in score.values())
        note = ", ".join(f"{m} {items[item][m]}" for m in TIERS if m in items[item])
        if how.startswith("FINAL"):
            note += f"; weighted average {average[item]:.1f}"
        if item in far:
            note += "; PERSON DECIDES its place: " + ", ".join(f"{m} {s}" for m, s in far[item].items())
        print(f"{place}. {item}: {score[item]:.1f} ({note})")
    for item in waiting:
        print(f"{item}: OPEN, no place yet (a fact or a score is missing)")


def count(path):
    data = load(path)
    for key, kind in (("models", dict), ("topics", list), ("labels", list), ("votes", dict)):
        if not isinstance(data.get(key), kind):
            sys.exit(f'{path}: "{key}" is missing or has the wrong form')
    votes, labels = data["votes"], data["labels"]
    item_topics, finals = data.get("item_topics", {}), data.get("final", {})
    conflicts, rule = data.get("conflict", []), data.get("decider", [])
    if not all(isinstance(x, k) for x, k in ((item_topics, dict), (finals, dict), (conflicts, list), (rule, list))):
        sys.exit("item_topics and final must be objects, conflict and decider must be lists")
    if not set(rule) <= set(TIERS):
        sys.exit(f"decider {rule!r}: use names from {TIERS}")
    for field, names in (("item_topics", item_topics), ("final", finals), ("conflict", conflicts)):
        for item in names:
            if item not in votes:
                sys.exit(f"{field} names {item!r}, which has no votes")
    known = topic_names(load(BUNDLED))
    for topics in [data["topics"], *item_topics.values()]:
        if not isinstance(topics, list) or not topics or not set(topics) <= set(known):
            sys.exit(f"topics {topics!r}: use a list from {known}")
    if not labels and (item_topics or conflicts):
        sys.exit("a ranking has one topic setting for the whole list: leave out item_topics and conflict")
    for item in votes:
        read_votes(item, votes[item], labels)
        read_votes(item, finals.get(item, {}), labels)

    scores, kind = pick(data["models"])
    if scores:
        print(f"{kind} scores, read {scores['read']}")
    else:
        print("NO SCORES FOR THESE MODEL VERSIONS: refresh them, or the person decides every split.")
        scores = {"topics": {}}
    if rule:
        print(f"the person's rule: {' and '.join(rule)} makes the final call")

    def setting(topics):
        gaps = lacking(scores, topics)
        if gaps:
            print(f"NO SCORES on {', '.join(gaps)}: refresh them, or the person decides every split there.")
        return weights(scores, topics), not gaps

    main = setting(data["topics"])
    print(f"weights for {' + '.join(data['topics'])}: {show(main[0])}")
    if not labels:
        rank(votes, finals, *main, rule)
        return
    for item, cast in votes.items():
        topics = item_topics.get(item, data["topics"])
        w, scored = main if topics == data["topics"] else setting(topics)
        name = item if topics == data["topics"] else f"{item} ({' + '.join(topics)}: {show(w)})"
        usable = [m for m in cast if cast[m][0] != "NEEDS FACT"]
        top, why_none = callers(w, usable, scored, rule) if usable else ([], "")
        label, how = decide(item, cast, finals.get(item, {}), top, why_none, item in conflicts)
        print(f"{name}: {label or '?'} [{how}] votes: "
              + ", ".join(f"{m} {cast[m][0]}" for m in TIERS if m in cast))


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["--table"]:
        table()
    elif len(args) >= 4 and args[0] == "--check":
        check(args[1:4], args[4:])
    elif len(args) == 2 and args[0] == "--save":
        save(args[1])
    elif len(args) == 1 and not args[0].startswith("-"):
        count(args[0])
    else:
        sys.exit(__doc__)
