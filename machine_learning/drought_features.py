import numpy as np
import pandas as pd


WEATHER_PARAMETERS = ["PRECTOTCORR", "T2M", "T2M_MAX", "T2M_MIN", "GWETROOT"]
ENVIRONMENT_PARAMETERS = ["RH2M", "NDVI", "EVI"]
DROUGHT_PARAMETERS = WEATHER_PARAMETERS + ENVIRONMENT_PARAMETERS

HISTORICAL_FEATURE_COLUMNS = [
    "State",
    "District",
    "MONTH",
    "SIN_DOY",
    "COS_DOY",
    "RAIN_7",
    "RAIN_30",
    "RAIN_60",
    "TEMP_7",
    "SOIL_30",
    "RH_7",
    "RH_30",
    "NDVI_30",
    "EVI_30",
    "VEG_AGE_DAYS",
    "RAIN_30_ANOMALY",
    "SOIL_30_ANOMALY",
    "TEMP_7_ANOMALY",
    "NDVI_30_ANOMALY",
    "RAIN_7_30_RATIO",
    "SOIL_RAIN_INTERACTION",
] + [
    f"{parameter}_lag_{lag}"
    for lag in (1, 7, 15, 30, 60)
    for parameter in DROUGHT_PARAMETERS
] + DROUGHT_PARAMETERS


def engineer_drought_features(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.sort_values(["State", "District", "DATE"])
    day_of_year = frame["DATE"].dt.day_of_year
    frame["MONTH"] = frame["DATE"].dt.month
    frame["SIN_DOY"] = np.sin(2 * np.pi * day_of_year / 365.25)
    frame["COS_DOY"] = np.cos(2 * np.pi * day_of_year / 365.25)
    grouped = frame.groupby(["State", "District"], sort=False)

    for lag in (1, 7, 15, 30, 60):
        for parameter in DROUGHT_PARAMETERS:
            frame[f"{parameter}_lag_{lag}"] = grouped[parameter].shift(lag)

    for column, source, window, minimum, operation in (
        ("RAIN_7", "PRECTOTCORR", 7, 5, "sum"),
        ("RAIN_30", "PRECTOTCORR", 30, 20, "sum"),
        ("RAIN_60", "PRECTOTCORR", 60, 40, "sum"),
        ("TEMP_7", "T2M", 7, 5, "mean"),
        ("SOIL_30", "GWETROOT", 30, 20, "mean"),
        ("RH_7", "RH2M", 7, 5, "mean"),
        ("RH_30", "RH2M", 30, 20, "mean"),
        ("NDVI_30", "NDVI", 30, 5, "mean"),
        ("EVI_30", "EVI", 30, 5, "mean"),
    ):
        rolling = grouped[source].rolling(window, min_periods=minimum)
        values = (
            rolling.sum()
            if operation == "sum"
            else rolling.mean()
        )
        frame[column] = values.reset_index(
            level=[0, 1],
            drop=True,
        )

    for column, source in (
        ("RAIN_30_ANOMALY", "RAIN_30"),
        ("SOIL_30_ANOMALY", "SOIL_30"),
        ("TEMP_7_ANOMALY", "TEMP_7"),
        ("NDVI_30_ANOMALY", "NDVI_30"),
    ):
        seasonal_baseline = (
            frame.groupby(["State", "District", "MONTH"], sort=False)[source]
            .shift(1)
            .groupby([frame["State"], frame["District"], frame["MONTH"]])
            .expanding()
            .mean()
            .reset_index(level=[0, 1, 2], drop=True)
        )
        frame[column] = frame[source] - seasonal_baseline

    frame["RAIN_7_30_RATIO"] = frame["RAIN_7"] / frame["RAIN_30"].clip(
        lower=0.01
    )
    frame["SOIL_RAIN_INTERACTION"] = frame["SOIL_30"] * frame["RAIN_30"]

    return frame
