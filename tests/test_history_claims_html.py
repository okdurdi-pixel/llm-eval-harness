import json, sys, tempfile, unittest
from dataclasses import replace
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
from eval_harness.cli import main as cli_main
from eval_harness.dataset import EvalCase, load_dataset
from eval_harness.history import RunHistory, dataset_hash
from eval_harness.metrics import numeric_claim_accuracy, numeric_claims
from eval_harness.report import to_html
from eval_harness.runner import run_dataset

ROOT = Path(__file__).parents[1]
GOOD = EvalCase("g", "What is the refund window?",
                ("The refund window is 30 calendar days.",),
                "The refund window is 30 calendar days [1].", ("30",))
BAD = replace(GOOD, answer="The refund window is 90 calendar days [1].")


class NumericClaimTests(unittest.TestCase):
    def test_supported_number_and_unit(self):
        claims = numeric_claims("Refunds within 30 days [1].",
                                "Refunds within 30 days of purchase.")
        self.assertEqual(len(claims), 1)  # citation [1] is not a claim
        self.assertTrue(claims[0].supported)
        self.assertEqual(claims[0].unit, "days")

    def test_invented_number(self):
        claims = numeric_claims("Uptime is 100 percent.",
                                "Uptime target is 99.9 percent.")
        self.assertFalse(claims[0].supported)
        self.assertEqual(claims[0].reason, "number not in sources")

    def test_unit_mismatch_even_when_number_matches(self):
        # 30 appears verbatim; the unit is what changed.
        claims = numeric_claims("Refunds within 30 business days.",
                                "Refunds within 30 calendar days.")
        self.assertFalse(claims[0].supported)
        self.assertEqual(claims[0].reason, "unit mismatch")

    def test_no_numbers_scores_one_and_mixed_claims_average(self):
        self.assertEqual(numeric_claim_accuracy("No figures here.", "x"), 1.0)
        acc = numeric_claim_accuracy(
            "30 days and 500 rupees.", "30 days. Fee is 200 rupees.")
        self.assertEqual(acc, 0.5)

    def test_unsupported_claim_fails_gate(self):
        report = run_dataset([GOOD, BAD])
        self.assertFalse(report.passed)
        self.assertTrue(any("unsupported numeric claims" in f
                            for f in report.failures))
        self.assertEqual(report.aggregates["numeric_claim_accuracy"], 0.5)


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.history = RunHistory(":memory:")
        self.good_id = self.history.record(
            run_dataset([GOOD]), label="prompt-v1",
            dataset_sha256=dataset_hash([GOOD]))
        self.bad_id = self.history.record(
            run_dataset([BAD]), label="prompt-v2",
            dataset_sha256=dataset_hash([BAD]))

    def tearDown(self):
        self.history.close()

    def test_record_and_list(self):
        runs = self.history.list_runs()
        self.assertEqual([r["label"] for r in runs],
                         ["prompt-v2", "prompt-v1"])
        self.assertTrue(runs[1]["passed"])
        self.assertFalse(runs[0]["passed"])

    def test_dataset_hash_ignores_stored_answers(self):
        # Same questions/sources, different answers: same dataset identity,
        # so the diff is a fair comparison.
        self.assertEqual(dataset_hash([GOOD]), dataset_hash([BAD]))
        other = replace(GOOD, question="Different question?")
        self.assertNotEqual(dataset_hash([GOOD]), dataset_hash([other]))

    def test_diff_reports_regression(self):
        diff = self.history.diff(self.good_id, self.bad_id)
        self.assertTrue(diff.same_dataset)
        self.assertTrue(diff.passed_before)
        self.assertFalse(diff.passed_after)
        self.assertEqual([c.id for c in diff.regressions], ["g"])
        self.assertLess(diff.metric_deltas["faithfulness"], 0)
        self.assertEqual(diff.to_dict()["regressions"][0]["id"], "g")

    def test_diff_unknown_run_raises(self):
        with self.assertRaises(KeyError):
            self.history.diff(self.good_id, 9999)

    def test_history_persists_to_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "runs.db")
            h = RunHistory(path)
            h.record(run_dataset([GOOD]), label="a")
            h.close()
            self.assertEqual(len(RunHistory(path).list_runs()), 1)


class HtmlReportTests(unittest.TestCase):
    def test_html_escapes_model_output(self):
        evil = EvalCase("x", "q?", ("Source text.",),
                        "<script>alert(1)</script> 42 days [1].")
        page = to_html(run_dataset([evil]))
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("FAIL", page)

    def test_html_is_self_contained(self):
        page = to_html(run_dataset([GOOD]))
        self.assertNotIn("http://", page)
        self.assertNotIn("https://", page)
        self.assertIn("PASS", page)


class CliHistoryTests(unittest.TestCase):
    def test_run_history_diff_flow(self):
        with tempfile.TemporaryDirectory() as d:
            db = str(Path(d) / "runs.db")
            sample = str(ROOT / "data" / "sample.jsonl")
            # Stored answers (one hallucinated) fail; recorded either way.
            self.assertEqual(cli_main(
                ["run", sample, "--history", db, "--label", "stored"]), 1)
            self.assertEqual(cli_main(["history", "--history", db]), 0)
            # Diffing a run against itself: no regression, exit 0.
            self.assertEqual(cli_main(
                ["diff", "1", "1", "--history", db]), 0)
            self.assertEqual(cli_main(
                ["diff", "1", "99", "--history", db]), 2)

    def test_cli_writes_html_report(self):
        with tempfile.TemporaryDirectory() as d:
            good = Path(d) / "g.jsonl"
            good.write_text(json.dumps({
                "id": "g", "question": "What is the refund window?",
                "sources": ["The refund window is 30 days."],
                "answer": "The refund window is 30 days [1]."}) + "\n")
            self.assertEqual(cli_main(["run", str(good), "--out", d]), 0)
            self.assertTrue((Path(d) / "report.html").exists())


if __name__ == "__main__":
    unittest.main()
