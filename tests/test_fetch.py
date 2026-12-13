import unittest
from unittest.mock import patch

import pandas as pd
from fetch import fetch_district_data, get_districts


class FetchDatasetTests(unittest.TestCase):
    @patch("fetch.requests.get")
    def test_requests_humidity_and_keeps_daily_rows_with_fill_values(
        self,
        mock_get,
    ):
        dates = ["20100101", "20100102"]
        parameters = {
            "PRECTOTCORR": {dates[0]: 1, dates[1]: 2},
            "T2M": {dates[0]: 10, dates[1]: 11},
            "T2M_MAX": {dates[0]: 12, dates[1]: 13},
            "T2M_MIN": {dates[0]: 8, dates[1]: 9},
            "GWETROOT": {dates[0]: 0.3, dates[1]: 0.4},
            "RH2M": {dates[0]: 50, dates[1]: -999},
        }
        response = mock_get.return_value
        response.json.return_value = {
            "properties": {"parameter": parameters}
        }
        district = {
            "District": "Test District",
            "State": "Karnataka",
            "lat": 12.0,
            "lon": 77.0,
        }

        result = fetch_district_data(
            district,
            pd.Timestamp("2010-01-01").date(),
            pd.Timestamp("2010-01-02").date(),
        )

        self.assertIn("RH2M", mock_get.call_args.kwargs["params"]["parameters"])
        self.assertEqual(len(result), 2)
        self.assertEqual(result.loc[0, "RH2M"], 50)
        self.assertTrue(pd.isna(result.loc[1, "RH2M"]))

    @patch("backend.app.requests.get")
    def test_current_weather_requests_complete_fields_and_caches_results(
        self,
        mock_get,
    ):
        from backend.app import current_weather_cache, fetch_open_meteo

        current_weather_cache.clear()
        response = mock_get.return_value
        response.json.return_value = {
            "current": {
                "time": "2026-12-11T06:15",
                "temperature_2m": 18.3,
                "relative_humidity_2m": 54,
                "apparent_temperature": 17.1,
                "precipitation": 0,
                "rain": 0,
                "weather_code": 0,
                "cloud_cover": 2,
                "wind_speed_10m": 6,
                "wind_direction_10m": 107,
            },
            "daily": {
                "time": ["2026-12-11"],
                "temperature_2m_max": [24.8],
                "temperature_2m_min": [14.2],
                "precipitation_sum": [0.0],
                "rain_sum": [0.0],
                "relative_humidity_2m_max": [72],
                "relative_humidity_2m_min": [41],
                "wind_speed_10m_max": [14.5],
                "wind_direction_10m_dominant": [120],
                "cloud_cover_mean": [18],
            },
        }

        first = fetch_open_meteo(16.289874, 75.593841)
        second = fetch_open_meteo(16.289874, 75.593841)

        self.assertEqual(first, second)
        self.assertEqual(mock_get.call_count, 1)
        self.assertIn("relative_humidity_2m", mock_get.call_args.kwargs["params"]["current"])
        self.assertIn("wind_speed_10m", mock_get.call_args.kwargs["params"]["current"])
        self.assertIn("temperature_2m_max", mock_get.call_args.kwargs["params"]["daily"])
        self.assertEqual(mock_get.call_args.kwargs["params"]["forecast_days"], 1)
        self.assertEqual(first["RH2M"], 54)
        self.assertEqual(first["WIND_SPEED"], 6)
        self.assertEqual(first["TODAY_DATE"], "2026-12-11")
        self.assertEqual(first["TODAY_T2M_MAX"], 24.8)
        self.assertEqual(first["TODAY_T2M_MIN"], 14.2)

    def test_every_district_has_coordinates_for_current_weather(self):
        invalid = []
        for district in get_districts():
            if (
                district["lat"] is None
                or district["lon"] is None
                or not -90 <= district["lat"] <= 90
                or not -180 <= district["lon"] <= 180
            ):
                invalid.append(
                    f"{district['State']} - {district['District']}"
                )

        self.assertEqual(invalid, [])


if __name__ == "__main__":
    unittest.main()
