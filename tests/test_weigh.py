"""Run with: python3 tests/test_weigh.py"""
import copy, json, os, pathlib, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(ROOT, "skills", "triple-audit")
SCRIPT = os.path.join(SKILL, "scripts", "weigh.py")
NOW = {"fable": "claude-fable-5-2", "opus": "claude-opus-5-6", "sonnet": "claude-sonnet-5-6"}
NEXT = {**NOW, "opus": "claude-opus-6"}


def votes(f, o, s):
    return {m: [v, "high"] for m, v in zip(("fable", "opus", "sonnet"), (f, o, s)) if v is not None}


class Weigh(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name
        self.scores = json.loads(pathlib.Path(SKILL, "scripts", "scores.json").read_text())

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, *args, ok=True):
        p = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True,
                           env={**os.environ, "HOME": self.home, "USERPROFILE": self.home})
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        return p.stdout + p.stderr

    def write(self, data):
        path = os.path.join(self.home, "in.json")
        pathlib.Path(path).write_text(json.dumps(data))
        return path

    def count(self, items, ok=True, **extra):
        data = {"models": NOW, "topics": ["code"], "labels": ["A", "B", "C"], "votes": items, **extra}
        return self.run_script(self.write(data), ok=ok)

    def test_table_in_skill_is_current(self):
        table = self.run_script("--table").split("\n\n", 1)[1].strip()
        self.assertIn(table, pathlib.Path(SKILL, "SKILL.md").read_text())

    def test_first_run(self):
        out = self.count({"all": votes("A", "A", "A"), "split": votes("A", "B", "C"), "opus alone": votes("A", "B", "A"),
                          "fable alone": votes("B", "A", "A"), "fact": votes("NEEDS FACT", "A", "A"),
                          "none": votes(*["NEEDS FACT"] * 3), "one": votes(None, "A", None),
                          "agreed": votes("A", None, "A"), "facts": votes("A", "A", "B"),
                          "taste": votes("A", "A", "B"), "taste split": votes("A", "B", "C")},
                         item_topics={"facts": ["facts"], "taste": ["equal"], "taste split": ["equal"]})
        for line in ("all: A [UNANIMOUS]", "split: ? [FINAL CALL NEEDED: opus]", "opus alone: ? [FINAL CALL NEEDED: opus]",
                     "fable alone: ? [FINAL CALL NEEDED: opus]", "fact: ? [OPEN: a fact is missing]",
                     "none: ? [OPEN: no usable vote]", "one: ? [OPEN: only one vote]",
                     "agreed: A [TWO VOTES, AGREED]", "[FINAL CALL NEEDED: fable and opus]",
                     "A [MAJORITY: no strongest model on this topic]", "? [PERSON DECIDES: no strongest model on this topic]"):
            self.assertIn(line, out)

    def test_final_calls(self):
        items = {k: votes("A", "B", "A") for k in ("holds", "moves", "unsure", "fact")}
        final = {"holds": votes(None, "B", None), "moves": votes(None, "A", None),
                 "unsure": {"opus": ["B", "low"]}, "fact": votes(None, "NEEDS FACT", None)}
        out = self.count(items, final=final)
        self.assertIn("holds: B [FINAL CALL by opus, against most votes] votes: fable A, opus B, sonnet A", out)
        self.assertIn("moves: A [FINAL CALL by opus (opus changed from the first vote)]", out)
        self.assertIn("unsure: B [FINAL CALL by opus, against most votes, LOW CONFIDENCE]", out)
        self.assertIn("fact: ? [OPEN: the final call needs a fact]", out)

    def test_two_deciders(self):
        items = {k: votes("A", "B", "B") for k in ("same", "differ", "half")}
        final = {"same": votes("B", "B", None), "differ": votes("A", "B", None), "half": votes("A", None, None)}
        out = self.count(items, topics=["facts"], final=final)
        self.assertIn("same: B [FINAL CALL by fable and opus (fable changed from the first vote)]", out)
        self.assertIn("differ: ? [PERSON DECIDES: fable says A, opus says B]", out)
        self.assertIn("half: ? [FINAL CALL NEEDED: opus]", out)

    def test_missing_decider(self):
        self.assertIn("[FINAL CALL NEEDED: fable and sonnet]", self.count({"x": votes("A", None, "B")}))

    def test_conflicting_changes(self):
        items = {"x": votes("A", "A", "A")}
        self.assertIn("x: ? [FINAL CALL NEEDED: opus]", self.count(items, conflict=["x"]))
        self.assertIn("x: ? [PERSON DECIDES", self.count(items, conflict=["x"], topics=["equal"]))

    def test_persons_own_rule(self):
        items = {"x": votes("A", "B", "A")}
        for topic in ("facts", "equal"):
            self.assertIn("x: ? [FINAL CALL NEEDED: opus]", self.count(items, topics=[topic], decider=["opus"]))

    def test_split_of_two_votes_without_strongest(self):
        self.assertIn("x: ? [PERSON DECIDES", self.count({"x": votes("A", "B", None)}, topics=["equal"]))

    def test_ranking(self):
        items = {"a": votes(90, 72, 90), "b": votes(75, 80, 75), "open": votes("NEEDS FACT", 99, 99)}
        out = self.count(items, labels=[])
        self.assertIn("FINAL CALL NEEDED: opus to score the whole list again", out)
        self.assertIn("open: OPEN, no place yet", out)
        out = self.count(items, labels=[], final={"a": votes(None, 70, None), "b": votes(None, 82, None)})
        self.assertIn("order: FINAL CALL by opus", out)
        self.assertIn("1. b: 82.0 (fable 75, opus 80, sonnet 75; weighted average 76.9)", out)
        self.assertIn("2. a: 70.0", out)
        self.assertIn("no final score yet: b", self.count(items, labels=[], final={"a": votes(None, 70, None)}))

    def test_ranking_same_order_and_ties(self):
        out = self.count({"a": votes(90, 60, 70), "b": votes(80, 50, 60), "c": votes(80, 50, 60)}, labels=[])
        self.assertIn("order: all auditors give the same order", out)
        self.assertIn("2. b:", out)
        self.assertIn("2. c:", out)

    def test_ranking_far_apart(self):
        items = {"a": votes(90, 20, 20), "b": votes(50, 50, 50)}
        out = self.count(items, labels=[], topics=["equal"])
        self.assertIn("a: 43.3 (fable 90, opus 20, sonnet 20; PERSON DECIDES its place", out)
        out = self.count(items, labels=[], topics=["facts"], final={"a": votes(90, 20, None), "b": votes(50, 50, None)})
        self.assertIn("a: 55.0 (fable 90, opus 20, sonnet 20; weighted average 47.2; PERSON DECIDES its place", out)

    def test_blend_gives_each_topic_half(self):
        self.assertIn("fable 34 / opus 37 / sonnet 28", self.count({"x": votes("A", "A", "A")}, topics=["general", "code"]))

    def test_bad_input_is_named(self):
        self.count({"x": votes("A", "Z", "A")}, ok=False)
        self.count({"x": {"fable": "A"}}, ok=False)
        self.count({"x": {"fable": ["A", "Low"]}}, ok=False)
        self.count({"x": votes(800, 1, 1)}, ok=False, labels=[])
        self.count({"x": votes("A", "A", "A")}, ok=False, topics=["cod"])
        self.count({"x": votes("A", "A", "A")}, ok=False, item_topics={"y": ["facts"]})
        self.count({"x": votes("A", "A", "B")}, ok=False, final={"y": votes(None, "A", None)})
        self.count({"x": votes("A", "A", "B")}, ok=False, final={"x": votes(None, "Z", None)})
        self.count({"x": votes("A", "A", "B")}, ok=False, final={"x": votes("A", None, None)})
        self.count({"x": votes("A", "A", "A")}, ok=False, final={"x": votes(None, "A", None)}, topics=["equal"])
        self.count(["x"], ok=False)
        self.count({"x": ["A"]}, ok=False)
        self.count({"x": votes(1, 1, 1)}, ok=False, labels=[], item_topics={"x": ["facts"]})

    def test_new_version_never_uses_old_scores(self):
        self.assertIn("CURRENT", self.run_script("--check", *NOW.values()))
        self.assertIn("opus is 6, scores are for 5.6", self.run_script("--check", *NEXT.values()))
        out = self.count({"x": votes("A", "B", "C")}, models=NEXT)
        self.assertIn("NO SCORES FOR THESE MODEL VERSIONS", out)
        self.assertIn("fable 33 / opus 33 / sonnet 33", out)

    def test_refresh(self):
        new = copy.deepcopy(self.scores)
        new["models"] = NEXT
        new["topics"] = {"code": new["topics"]["code"]}
        self.assertIn("not refreshed: automation", self.run_script("--save", self.write(new)))
        self.assertIn("CURRENT: refreshed", self.run_script("--check", *NEXT.values()))
        self.assertIn("CURRENT: bundled", self.run_script("--check", *NOW.values()))
        self.assertIn("opus 38", self.count({"x": votes("A", "B", "C")}, models=NEXT))
        self.assertIn("NO SCORES on facts", self.count({"x": votes("A", "B", "C")}, models=NEXT, topics=["facts"]))
        self.assertIn("OUT OF DATE: no scores for these versions on facts",
                      self.run_script("--check", *NEXT.values(), "code", "facts"))
        self.assertIn("OUT OF DATE: no scores for these versions on business, facts, reasoning",
                      self.run_script("--check", *NEXT.values(), "general"))
        new["topics"] = {"facts": self.scores["topics"]["facts"]}
        self.run_script("--save", self.write(new))
        self.assertIn("opus 38", self.count({"x": votes("A", "B", "C")}, models=NEXT))
        self.assertIn("opus 39", self.count({"x": votes("A", "B", "C")}, models=NEXT, topics=["facts"]))

    def far_ahead(self):
        new = copy.deepcopy(self.scores)
        new["models"] = {**NOW, "fable": "claude-fable-6"}
        new["topics"] = {"code": new["topics"]["code"]}
        for b in new["topics"]["code"]["benchmarks"].values():
            b.update(scale="percent", scores={"fable": 90, "opus": 70, "sonnet": 70})
        self.run_script("--save", self.write(new))
        return new["models"]

    def test_new_leader_takes_over(self):
        models = self.far_ahead()
        items = {"x": votes("A", "B", "B")}
        self.assertIn("x: ? [FINAL CALL NEEDED: fable]", self.count(items, models=models))
        out = self.count(items, models=models, final={"x": votes("A", None, None)})
        self.assertIn("x: A [FINAL CALL by fable, against most votes]", out)

    def test_without_scores_the_person_decides(self):
        out = self.count({"new": votes("A", "B", "B"), "old": votes("B", "B", "A"), "all": votes("A", "A", "A")},
                         models={**NOW, "fable": "claude-fable-6"})
        self.assertIn("new: ? [PERSON DECIDES: scores are missing", out)
        self.assertIn("old: ? [PERSON DECIDES: scores are missing", out)
        self.assertIn("all: A [UNANIMOUS]", out)

    def test_partial_refresh_keeps_other_topics(self):
        new = copy.deepcopy(self.scores)
        new["topics"] = {"code": new["topics"]["code"]}
        self.run_script("--save", self.write(new))
        self.assertIn("facts: fable 39 / opus 39", self.count({"x": votes("A", "A", "A")}, topics=["facts"]))
        self.run_script("--table")

    def test_unreadable_saved_file_is_ignored(self):
        path = pathlib.Path(self.home, ".claude", "triple-audit", "scores.json")
        path.parent.mkdir(parents=True)
        path.write_text("{")
        out = self.run_script("--check", *NOW.values())
        self.assertIn("ignoring", out)
        self.assertIn("CURRENT: bundled", out)

    def test_bad_refresh_is_refused(self):
        for change in ({"fable": None}, {"fable": 640}):
            new = copy.deepcopy(self.scores)
            new["topics"]["code"]["benchmarks"]["ProgramBench"]["scores"].update(change)
            self.assertIn("not saved", self.run_script("--save", self.write(new), ok=False))
        for topics in ({}, {"coding": self.scores["topics"]["code"]},
                       {"code": {"benchmarks": self.scores["topics"]["code"]["benchmarks"]}}):
            self.run_script("--save", self.write({**self.scores, "topics": topics}), ok=False)
        self.assertFalse(os.path.exists(os.path.join(self.home, ".claude")))


if __name__ == "__main__":
    unittest.main()
