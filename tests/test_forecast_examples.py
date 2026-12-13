import unittest

import pandas as pd

from machine_learning.drought_features import engineer_drought_features
from machine_learning.train_models import (
    FORECAST_FEATURE_COLUMNS,
    HISTORICAL_FEATURE_COLUMNS,
    make_horizon_examples,
)


class ForecastExampleTests(unittest.TestCase):
    def setUp(self):
        dates = pd.date_range("2024-01-01", periods=10)
        rows = []
        for index, target_date in enumerate(dates):
            row = {
                "State": "Karnataka",
                "District": "Bengaluru Urban",
                "DATE": target_date,
                "DROUGHT_RISK": ("Low", "Moderate", "High")[index % 3],
            }
            for column in HISTORICAL_FEATURE_COLUMNS:
                if column not in ("State", "District"):
                    row[column] = float(index)
            rows.append(row)
        self.labeled = pd.DataFrame(rows)

    def test_present_target_uses_same_day_features_and_label(self):
        present = make_horizon_examples(self.labeled, 0)
        self.assertEqual(
            present.iloc[0]["ORIGIN_DATE"],
            present.iloc[0]["TARGET_DATE"],
        )
        self.assertEqual(present.iloc[0]["PRECTOTCORR_lag_1"], 0.0)
        self.assertEqual(present.iloc[0]["DROUGHT_RISK"], "Low")

    def test_future_target_is_shifted_within_district_from_origin_features(self):
        seven_day = make_horizon_examples(self.labeled, 7)
        row = seven_day[seven_day["TARGET_DATE"] == pd.Timestamp("2024-01-09")].iloc[0]
        self.assertEqual(row["ORIGIN_DATE"], pd.Timestamp("2024-01-02"))
        self.assertEqual(row["PRECTOTCORR_lag_1"], 1.0)
        self.assertEqual(row["DROUGHT_RISK"], "High")

    def test_horizon_requires_exact_calendar_day_when_a_date_is_missing(self):
        incomplete = self.labeled.drop(index=2)
        one_day = make_horizon_examples(incomplete, 1)
        self.assertNotIn(
            pd.Timestamp("2024-01-02"),
            one_day["ORIGIN_DATE"].tolist(),
        )
        self.assertTrue(
            (one_day["TARGET_DATE"] - one_day["ORIGIN_DATE"])
            .eq(pd.Timedelta(days=1))
            .all()
        )

    def test_forecast_features_exclude_target_weather_and_threshold_margins(self):
        self.assertNotIn("RAIN_P20_MARGIN", FORECAST_FEATURE_COLUMNS)
        self.assertNotIn("RAIN_P40_MARGIN", FORECAST_FEATURE_COLUMNS)
        self.assertNotIn("SOIL_P40_MARGIN", FORECAST_FEATURE_COLUMNS)
        self.assertNotIn("TARGET_RAIN_30", FORECAST_FEATURE_COLUMNS)
        self.assertNotIn("TARGET_GWETROOT", FORECAST_FEATURE_COLUMNS)
        self.assertIn("RAIN_30", FORECAST_FEATURE_COLUMNS)
        self.assertIn("GWETROOT", FORECAST_FEATURE_COLUMNS)

    def test_environmental_inputs_are_historical_features(self):
        for column in (
            "RH2M",
            "RH2M_lag_1",
            "RH_30",
            "NDVI",
            "NDVI_lag_60",
            "NDVI_30",
            "EVI",
            "EVI_lag_15",
            "EVI_30",
            "VEG_AGE_DAYS",
        ):
            self.assertIn(column, FORECAST_FEATURE_COLUMNS)

    def test_serving_history_matches_training_origin_features(self):
        rows = []
        for index, day in enumerate(pd.date_range("2020-01-01", periods=65)):
            row = {
                "State": "Karnataka",
                "District": "Bengaluru Urban",
                "DATE": day,
                "VEG_AGE_DAYS": index % 16,
            }
            for parameter in (
                "PRECTOTCORR",
                "T2M",
                "T2M_MAX",
                "T2M_MIN",
                "GWETROOT",
                "RH2M",
                "NDVI",
                "EVI",
            ):
                row[parameter] = float(index)
            rows.append(row)
        observations = pd.DataFrame(rows)

        training_features = engineer_drought_features(observations.copy())
        serving_features = engineer_drought_features(
            observations.tail(61).copy()
        )
        training_origin = training_features.iloc[-1]
        serving_origin = serving_features.iloc[-1]

        for column in HISTORICAL_FEATURE_COLUMNS:
            if column in ("State", "District"):
                self.assertEqual(serving_origin[column], training_origin[column])
            else:
                self.assertAlmostEqual(
                    serving_origin[column],
                    training_origin[column],
                )


if __name__ == "__main__":
    unittest.main()
