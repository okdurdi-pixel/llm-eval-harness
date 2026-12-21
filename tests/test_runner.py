import json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]/"src"))
from eval_harness.dataset import load_dataset, DatasetError, EvalCase
from eval_harness.generators import MockGenerator
from eval_harness.report import to_json, to_markdown
from eval_harness.runner import run_dataset, EvalConfig
from eval_harness.cli import main as cli_main

ROOT=Path(__file__).parents[1]
GOOD=EvalCase("g","What is the refund window?",("The refund window is 30 days.",),
              "The refund window is 30 days [1].",("30 days",))
BAD=EvalCase("b","What is the refund window?",("The refund window is 30 days.",),
             "The refund window is 365 days with a free yacht [7].")

class DatasetTests(unittest.TestCase):
    def test_sample_loads(self):
        cases=load_dataset(ROOT/"data"/"sample.jsonl"); self.assertEqual(len(cases),4)
    def test_malformed_reports_line(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"x.jsonl"; p.write_text('{"id":"a"}\n')
            with self.assertRaises(DatasetError) as cm: load_dataset(p)
            self.assertIn("line 1", str(cm.exception))
    def test_duplicate_ids_rejected(self):
        row=json.dumps({"id":"a","question":"q","sources":["s"]})
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"x.jsonl"; p.write_text(row+"\n"+row+"\n")
            with self.assertRaises(DatasetError): load_dataset(p)

class GateTests(unittest.TestCase):
    def test_good_dataset_passes(self):
        self.assertTrue(run_dataset([GOOD]).passed)
    def test_hallucination_fails_gate(self):
        report=run_dataset([GOOD,BAD]); self.assertFalse(report.passed)
        self.assertTrue(any("case b" in f for f in report.failures))
    def test_thresholds_are_configurable(self):
        strict=run_dataset([GOOD], EvalConfig(min_relevance=0.99))
        self.assertFalse(strict.passed)
    def test_mock_generator_is_faithful_and_cited(self):
        case=EvalCase("m","When is support available?",
                      ("Support is available Monday to Friday.","Billing is monthly."))
        answer=MockGenerator().generate(case)
        report=run_dataset([EvalCase("m",case.question,case.sources,answer)])
        self.assertEqual(report.results[0].scores["faithfulness"],1.0)
        self.assertIn("[", answer)
    def test_reports_render(self):
        report=run_dataset([GOOD])
        self.assertTrue(json.loads(to_json(report))["passed"])
        self.assertIn("PASS", to_markdown(report))
    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            good=Path(d)/"g.jsonl"
            good.write_text(json.dumps({"id":"g","question":"What is the refund window?",
                "sources":["The refund window is 30 days."],
                "answer":"The refund window is 30 days [1]."})+"\n")
            self.assertEqual(cli_main(["run",str(good),"--out",d]),0)
            self.assertTrue((Path(d)/"report.md").exists())
            self.assertEqual(cli_main(["run",str(ROOT/"data"/"sample.jsonl")]),1)
            self.assertEqual(cli_main(["run",str(Path(d)/"missing.jsonl")]),2)

if __name__=="__main__":
    unittest.main()
