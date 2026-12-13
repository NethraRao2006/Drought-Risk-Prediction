from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any


ThresholdLookup = Mapping[tuple[str, str, int], Mapping[str, float]]


def classify_drought_risk(
    row: Mapping[str, Any],
    thresholds: ThresholdLookup,
) -> str:
    key = (str(row["State"]), str(row["District"]), int(row["MONTH"]))
    district_thresholds = thresholds.get(key)
    if district_thresholds is None:
        raise ValueError(f"No drought thresholds are available for {key}")

    rainfall = float(row["RAIN_30"])
    soil_wetness = float(row["GWETROOT"])
    rain_p20 = float(district_thresholds["RAIN_P20"])
    rain_p40 = float(district_thresholds["RAIN_P40"])
    soil_p40 = float(district_thresholds["SOIL_P40"])
    if not all(
        math.isfinite(value)
        for value in (rainfall, soil_wetness, rain_p20, rain_p40, soil_p40)
    ):
        raise ValueError("Drought classification inputs and thresholds must be finite")

    if rainfall <= rain_p20 and soil_wetness <= soil_p40:
        return "High"
    if rainfall <= rain_p40 or soil_wetness <= soil_p40:
        return "Moderate"
    return "Low"
