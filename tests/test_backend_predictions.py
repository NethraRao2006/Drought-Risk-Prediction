import unittest
from unittest.mock import patch

import pandas as pd

from backend import app as service


class ConstantWeatherModel:
    def predict(self, frame):
        return [[1.0, 20.0, 25.0, 15.0, 0.5]]


class BackendPredictionTests(unittest.TestCase):
    def test_advisory_returns_the_requested_risk_guidance(self):
        expected = {
            "Low": (
                7,
                "Conditions are relatively favourable for farming.",
                "Continue normal agricultural activities and follow the recommended crop calendar.",
            ),
            "Moderate": (
                8,
                "Some signs of water stress may be developing. Take preventive measures.",
                "Adopt drip irrigation or sprinkler irrigation to reduce water wastage.",
            ),
            "High": (
                10,
                "Severe water stress may occur. Immediate water-conservation measures are recommended.",
                "Prioritize available water for critical crop growth stages.",
            ),
        }
        client = service.app.test_client()

        for risk, (count, description, first_action) in expected.items():
            with self.subTest(risk=risk):
                response = client.post(
                    "/api/advisory",
                    json={"risk": risk, "horizon": 7},
                )

                self.assertEqual(response.status_code, 200)
                payload = response.get_json()
                self.assertEqual(payload["risk_description"], description)
                self.assertEqual(len(payload["recommendations"]), count)
                self.assertEqual(payload["recommendations"][0], first_action)

    def test_district_api_returns_humidity_and_vegetation_indices(self):
        state = "Karnataka"
        district = "Bengaluru Urban"
        latest = pd.Series(
            {
                "DATE": pd.Timestamp("2026-12-11"),
                **{
                    parameter: 0.4
                    for parameter in service.PARAMETERS
                    + service.ENVIRONMENT_PARAMETERS
                },
            }
        )
        district_rows = pd.DataFrame(
            [{"State": state, "District": district}]
        )
        coordinates = [
            {"State": state, "District": district, "lat": 13.0, "lon": 77.0}
        ]
        service.prediction_cache.clear()

        with (
            patch.object(service, "dataset", district_rows),
            patch.object(
                service,
                "feature_row",
                return_value=({}, latest, pd.DataFrame()),
            ),
            patch.object(service, "classify_forecast", return_value="Low"),
            patch.object(
                service,
                "load_model",
                return_value=ConstantWeatherModel(),
            ),
            patch.object(service, "load_districts", return_value=coordinates),
            patch.object(service, "fetch_open_meteo", return_value=None),
        ):
            response = service.app.test_client().get(
                "/api/predictions/district",
                query_string={"state": state, "district": district},
            )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        present = payload["predictions"][0]
        self.assertEqual(
            {name: present["values"][name] for name in ("RH2M", "NDVI", "EVI")},
            {"RH2M": 0.4, "NDVI": 0.4, "EVI": 0.4},
        )
        self.assertEqual(payload["value_sources"]["RH2M"], "Recorded daily district observation")
        self.assertIn("MODIS/Terra", payload["value_sources"]["NDVI"])
        self.assertIn("MODIS/Terra", payload["value_sources"]["EVI"])
        service.prediction_cache.clear()


if __name__ == "__main__":
    unittest.main()
