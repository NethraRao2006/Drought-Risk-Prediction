import unittest

from machine_learning.train_models import select_drought_candidate


class DroughtModelSelectionTests(unittest.TestCase):
    def test_selects_macro_f1_over_accuracy(self):
        metrics = {
            "accuracy_focused": {
                "accuracy": 0.8,
                "f1_macro": 0.5,
                "class_metrics": {
                    "High": {"f1": 0.2, "recall": 0.1},
                },
            },
            "balanced": {
                "accuracy": 0.65,
                "f1_macro": 0.6,
                "class_metrics": {
                    "High": {"f1": 0.4, "recall": 0.3},
                },
            },
        }

        self.assertEqual(select_drought_candidate(metrics), "balanced")

    def test_uses_high_class_f1_and_recall_to_break_macro_f1_ties(self):
        metrics = {
            "high_precision": {
                "f1_macro": 0.6,
                "class_metrics": {
                    "High": {"f1": 0.35, "recall": 0.3},
                },
            },
            "high_recall": {
                "f1_macro": 0.6,
                "class_metrics": {
                    "High": {"f1": 0.4, "recall": 0.5},
                },
            },
        }

        self.assertEqual(select_drought_candidate(metrics), "high_recall")

    def test_rejects_empty_candidate_metrics(self):
        with self.assertRaisesRegex(ValueError, "At least one candidate"):
            select_drought_candidate({})


if __name__ == "__main__":
    unittest.main()
