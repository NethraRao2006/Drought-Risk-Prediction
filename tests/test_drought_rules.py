import unittest

from drought_rules import classify_drought_risk


class ClassifyDroughtRiskTests(unittest.TestCase):
    def setUp(self):
        self.thresholds = {
            ("Karnataka", "Bengaluru Urban", 6): {
                "RAIN_P20": 5.0,
                "RAIN_P40": 10.0,
                "SOIL_P40": 0.4,
            }
        }

    def row(self, rainfall, soil):
        return {
            "State": "Karnataka",
            "District": "Bengaluru Urban",
            "MONTH": 6,
            "RAIN_30": rainfall,
            "GWETROOT": soil,
        }

    def test_matches_low_moderate_and_high_label_rules(self):
        self.assertEqual(
            classify_drought_risk(self.row(11.0, 0.41), self.thresholds),
            "Low",
        )
        self.assertEqual(
            classify_drought_risk(self.row(8.0, 0.5), self.thresholds),
            "Moderate",
        )
        self.assertEqual(
            classify_drought_risk(self.row(11.0, 0.4), self.thresholds),
            "Moderate",
        )
        self.assertEqual(
            classify_drought_risk(self.row(5.0, 0.4), self.thresholds),
            "High",
        )

    def test_threshold_boundaries_are_inclusive(self):
        self.assertEqual(
            classify_drought_risk(self.row(10.0, 0.41), self.thresholds),
            "Moderate",
        )
        self.assertEqual(
            classify_drought_risk(self.row(5.0, 0.4), self.thresholds),
            "High",
        )

    def test_missing_district_month_thresholds_raise(self):
        row = self.row(5.0, 0.4)
        row["MONTH"] = 7
        with self.assertRaises(ValueError):
            classify_drought_risk(row, self.thresholds)


if __name__ == "__main__":
    unittest.main()
