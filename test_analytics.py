"""analytics.py 的單元測試：在專案根目錄執行 python -m unittest test_analytics -v"""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from analytics import (
    analyze_ballots,
    calculate_accuracy,
    parse_review_label,
    plot_accuracy,
    plot_statistics,
    summarize_results,
)

RESULTS = [
    {"status": "valid", "winner": "1"},
    {"status": "valid", "winner": "1"},
    {"status": "valid", "winner": "2"},
    {"status": "valid", "winner": "3"},
    {"status": "valid", "winner": "2"},
    {"status": "invalid", "winner": None},
    {"status": "uncertain", "winner": None},
    {"status": "valid", "winner": "3"},
    {"status": "invalid", "winner": None},
    {"status": "valid", "winner": "1"},
]
TRUTH = ["1", "1", "2", "3", "3",
         "invalid", "uncertain", "3", "invalid", "2"]


class TestSummarize(unittest.TestCase):
    def test_counts(self):
        summary = summarize_results(RESULTS)
        self.assertEqual(summary["total"], 10)
        self.assertEqual(summary["candidate_1"], 3)
        self.assertEqual(summary["candidate_2"], 2)
        self.assertEqual(summary["candidate_3"], 2)
        self.assertEqual(summary["invalid"], 2)
        self.assertEqual(summary["uncertain"], 1)
        self.assertEqual(summary["valid"], 7)
        self.assertAlmostEqual(summary["valid_rate"], 0.7)

    def test_empty_and_skipped(self):
        self.assertEqual(summarize_results([])["total"], 0)
        summary = summarize_results([None, {"status": "valid", "winner": "9"}])
        self.assertEqual(summary["total"], 0)
        self.assertEqual(summary["skipped"], 2)


class TestAccuracy(unittest.TestCase):
    def test_accuracy(self):
        report = calculate_accuracy(RESULTS, TRUTH)
        self.assertEqual(report["correct"], 8)
        self.assertEqual(report["total"], 10)
        self.assertAlmostEqual(report["accuracy"], 0.8)

    def test_length_mismatch_raises(self):
        with self.assertRaises(ValueError):
            calculate_accuracy(RESULTS, TRUTH[:5])

    def test_review_labels(self):
        self.assertEqual(parse_review_label("有效票 · 1號 候選人A"), "1")
        self.assertEqual(parse_review_label("無效票"), "invalid")
        self.assertEqual(parse_review_label("不確定票"), "uncertain")
        self.assertIsNone(parse_review_label("尚未複檢"))


class TestChartsAndBallots(unittest.TestCase):
    def test_charts_created(self):
        with tempfile.TemporaryDirectory() as tmp:
            stats = plot_statistics(RESULTS, Path(tmp) / "stats.png")
            acc = plot_accuracy(RESULTS, TRUTH, Path(tmp) / "acc.png")
            self.assertTrue(Path(stats).is_file())
            self.assertTrue(Path(acc).is_file())

    def test_analyze_ballots(self):
        ballots = [
            SimpleNamespace(result=RESULTS[0], review="有效票 · 1號 候選人A"),
            SimpleNamespace(result=RESULTS[5], review="尚未複檢"),
            SimpleNamespace(result=None, review="無效票"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            report = analyze_ballots(ballots, tmp)
        # 統計只算已辨識的 2 張；準確率只算已複檢的 1 張
        self.assertEqual(report["summary"]["total"], 2)
        self.assertEqual(report["accuracy"]["total"], 1)
        self.assertEqual(report["accuracy"]["correct"], 1)


if __name__ == "__main__":
    unittest.main()
