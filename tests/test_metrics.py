import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]/"src"))
from eval_harness.metrics import faithfulness, answer_relevance, citation_coverage, score_case

class FaithfulnessTests(unittest.TestCase):
    def test_supported_answer_scores_one(self):
        score, bad = faithfulness("Refunds are allowed within 30 days [1].",
                                  "Refunds are allowed within 30 days of purchase.")
        self.assertEqual(score, 1.0); self.assertEqual(bad, ())
    def test_invented_number_is_unsupported_despite_overlap(self):
        score, bad = faithfulness("Refunds are allowed within 90 days.",
                                  "Refunds are allowed within 30 days of purchase.")
        self.assertEqual(score, 0.0); self.assertEqual(len(bad), 1)
    def test_partial_support(self):
        score, bad = faithfulness(
            "Refunds are allowed within 30 days. We also give free flights to Mars.",
            "Refunds are allowed within 30 days of purchase.")
        self.assertEqual(score, 0.5)
    def test_empty_answer(self):
        self.assertEqual(faithfulness("", "anything"), (0.0, ()))

class RelevanceTests(unittest.TestCase):
    def test_on_topic_beats_off_topic(self):
        q="How long do customers have to request a refund?"
        on=answer_relevance("Customers have 30 days to request a refund.", q)
        off=answer_relevance("The office plants are watered weekly.", q)
        self.assertGreater(on, off); self.assertGreater(on, 0.4)
    def test_empty(self):
        self.assertEqual(answer_relevance("", "q?"), 0.0)

class CitationTests(unittest.TestCase):
    def test_full_coverage(self):
        self.assertEqual(citation_coverage("A fact [1]. Another [2].", 2), (1.0, ()))
    def test_missing_and_invalid(self):
        cov, invalid = citation_coverage("A fact [1]. No cite here. Bad [9].", 2)
        self.assertAlmostEqual(cov, 1/3, places=4); self.assertEqual(invalid, (9,))
    def test_score_case_shape(self):
        s=score_case("What is the refund window?", "The refund window is 30 days [1].",
                     ["The refund window is 30 days."])
        self.assertEqual(s.faithfulness, 1.0); self.assertEqual(s.citation_coverage, 1.0)

if __name__=="__main__":
    unittest.main()
