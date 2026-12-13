import unittest

import pandas as pd

from data_collection.enrich_drought_dataset import (
    attach_vegetation_asof,
    filter_modis_schedule,
    normalize_modis_composite,
)


class EnvironmentalEnrichmentTests(unittest.TestCase):
    def test_scales_indices_and_delays_availability_until_composite_end(self):
        composite = normalize_modis_composite(
            "A2020001",
            "2020-01-01",
            {
                "NDVI": 6507,
                "EVI": 3499,
                "VEG_PIXEL_RELIABILITY": 0,
            },
        )
        self.assertAlmostEqual(composite["NDVI"], 0.6507)
        self.assertAlmostEqual(composite["EVI"], 0.3499)
        self.assertEqual(composite["VEG_AVAILABLE_DATE"], "2020-01-16")

    def test_rejects_bad_quality_and_fill_indices(self):
        bad_quality = normalize_modis_composite(
            "A2020001",
            "2020-01-01",
            {
                "NDVI": 6507,
                "EVI": 3499,
                "VEG_PIXEL_RELIABILITY": 3,
            },
        )
        fill_value = normalize_modis_composite(
            "A2020017",
            "2020-01-17",
            {
                "NDVI": -3000,
                "EVI": 3000,
                "VEG_PIXEL_RELIABILITY": 0,
            },
        )
        self.assertIsNone(bad_quality["NDVI"])
        self.assertIsNone(fill_value["NDVI"])

    def test_asof_merge_never_uses_an_incomplete_future_composite(self):
        daily = pd.DataFrame(
            {
                "DATE": pd.to_datetime(
                    ["2020-01-15", "2020-01-16", "2020-01-31", "2020-02-01"]
                )
            }
        )
        vegetation = pd.DataFrame(
            [
                normalize_modis_composite(
                    "A2020001",
                    "2020-01-01",
                    {
                        "NDVI": 6000,
                        "EVI": 3000,
                        "VEG_PIXEL_RELIABILITY": 0,
                    },
                ),
                normalize_modis_composite(
                    "A2020017",
                    "2020-01-17",
                    {
                        "NDVI": 4000,
                        "EVI": 2000,
                        "VEG_PIXEL_RELIABILITY": 0,
                    },
                ),
            ]
        )
        vegetation["VEG_COMPOSITE_DATE"] = pd.to_datetime(
            vegetation["VEG_COMPOSITE_DATE"]
        )
        vegetation["VEG_AVAILABLE_DATE"] = pd.to_datetime(
            vegetation["VEG_AVAILABLE_DATE"]
        )
        merged = attach_vegetation_asof(daily, vegetation)
        self.assertTrue(pd.isna(merged.iloc[0]["NDVI"]))
        self.assertEqual(merged.iloc[1]["NDVI"], 0.6)
        self.assertEqual(merged.iloc[2]["NDVI"], 0.6)
        self.assertEqual(merged.iloc[3]["NDVI"], 0.4)

    def test_schedule_limits_composites_to_selected_training_period(self):
        dates = [
            {"modis_date": "A2009345", "calendar_date": "2009-12-11"},
            {"modis_date": "A2009361", "calendar_date": "2009-12-27"},
            {"modis_date": "A2010001", "calendar_date": "2010-01-01"},
            {"modis_date": "A2026361", "calendar_date": "2026-12-27"},
        ]
        schedule = filter_modis_schedule(
            dates,
            pd.Timestamp("2010-01-01"),
            pd.Timestamp("2026-12-07"),
        )
        self.assertEqual(
            [item["modis_date"] for item in schedule],
            ["A2009361", "A2010001"],
        )


if __name__ == "__main__":
    unittest.main()
