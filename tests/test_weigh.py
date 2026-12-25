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

    def test_results(self):
        out = self.count({"all": votes("A", "A", "A"), "split": votes("A", "B", "C"), "opus alone": votes("A", "B", "A"),
                          "fable alone": votes("B", "A", "A"), "fact": votes("NEEDS FACT", "A", "A"),
                          "none": votes(*["NEEDS FACT"] * 3), "one": votes(None, "A", None)})
        for line in ("all: [UNANIMOUS]", "split: [SPLIT] B 1 vote, 38%", "opus alone: [STRONG DISSENT] A 2 votes",
                     "fable alone: [MAJORITY, DISSENT] A 2 votes", "fact: OPEN, provisional: [TWO VOTES, AGREED]",
                     "none: OPEN, no usable vote", "one: [ONE VOTE ONLY]"):
            self.assertIn(line, out)

    def test_ranking_with_open_item(self):
        out = self.count({"x": votes(90, 50, 70), "y": votes("NEEDS FACT", 80, 80)}, labels=[])
        self.assertIn("1. y: weighted 80.0", out)
        self.assertIn("OPEN, provisional", out)

    def test_blend_gives_each_topic_half(self):
        self.assertIn("fable 34 / opus 37 / sonnet 28", self.count({"x": votes("A", "A", "A")}, topics=["general", "code"]))

    def test_bad_input_is_named(self):
        self.count({"x": votes("A", "Z", "A")}, ok=False)
        self.count({"x": {"fable": "A"}}, ok=False)
        self.count({"x": {"fable": ["A", "Low"]}}, ok=False)
        self.count({"x": votes(800, 1, 1)}, ok=False, labels=[])
        self.count({"x": votes("A", "A", "A")}, ok=False, topics=["cod"])
        self.count({"x": votes("A", "A", "A")}, ok=False, item_topics={"y": ["facts"]})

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
        self.assertIn("count as equal: facts", self.run_script("--save", self.write(new)))
        self.assertIn("CURRENT: refreshed", self.run_script("--check", *NEXT.values()))
        self.assertIn("CURRENT: bundled", self.run_script("--check", *NOW.values()))
        self.assertIn("opus 38", self.count({"x": votes("A", "B", "C")}, models=NEXT))
        self.assertIn("opus 33", self.count({"x": votes("A", "B", "C")}, models=NEXT, topics=["facts"]))
        new["topics"] = {"facts": self.scores["topics"]["facts"]}
        self.run_script("--save", self.write(new))
        self.assertIn("opus 38", self.count({"x": votes("A", "B", "C")}, models=NEXT))
        self.assertIn("opus 39", self.count({"x": votes("A", "B", "C")}, models=NEXT, topics=["facts"]))

    def far_ahead(self, topic="code"):
        new = copy.deepcopy(self.scores)
        new["models"] = {**NOW, "fable": "claude-fable-6"}
        new["topics"] = {topic: new["topics"][topic]}
        for b in new["topics"][topic]["benchmarks"].values():
            b.update(scale="percent", scores={"fable": 90, "opus": 70, "sonnet": 70})
        self.run_script("--save", self.write(new))
        return new["models"]

    def test_much_stronger_model_outvotes_two(self):
        models = self.far_ahead()
        out = self.count({"alone": votes("A", "B", "B"), "against": votes("A", "B", "A")}, models=models)
        self.assertIn("alone: [STRONGEST MODEL OUTVOTES TWO] A 1 vote, 66%", out)
        self.assertIn("against: [MAJORITY, DISSENT] A 2 votes", out)
        unsure = {"fable": ["A", "low"], "opus": ["B", "high"], "sonnet": ["B", "high"]}
        self.assertIn("x: [STRONG DISSENT] B 2 votes", self.count({"x": unsure}, models=models))

    def test_one_thin_benchmark_is_not_enough(self):
        out = self.count({"x": votes("A", "B", "B")}, models=self.far_ahead("security"), topics=["security"])
        self.assertIn("x: [STRONG DISSENT] B 2 votes", out)

    def test_new_model_without_scores(self):
        out = self.count({"new": votes("A", "B", "B"), "old": votes("B", "B", "A")},
                         models={**NOW, "fable": "claude-fable-6"})
        self.assertIn("new: [MAJORITY, DISSENT FROM A NEWER MODEL WITHOUT SCORES] B 2 votes", out)
        self.assertIn("old: [MAJORITY, DISSENT] B 2 votes", out)

    def test_bad_refresh_is_refused(self):
        for change in ({"fable": None}, {"fable": 640}):
            new = copy.deepcopy(self.scores)
            new["topics"]["code"]["benchmarks"]["ProgramBench"]["scores"].update(change)
            self.assertIn("not saved", self.run_script("--save", self.write(new), ok=False))
        self.assertFalse(os.path.exists(os.path.join(self.home, ".claude")))


if __name__ == "__main__":
    unittest.main()
