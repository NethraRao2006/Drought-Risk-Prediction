import logging
import os
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

logger = logging.getLogger(__name__)

LOCATIONS = {
    "Latur_Marathwada_High": {"lat": 18.40, "lon": 76.57, "drought_type": "High"},
    "Anantapur_Rayalaseema_High": {
        "lat": 14.68,
        "lon": 77.60,
        "drought_type": "High",
    },
    "Varanasi_UP_Moderate": {
        "lat": 25.33,
        "lon": 83.00,
        "drought_type": "Moderate",
    },
    "Bengaluru_KA_Moderate": {
        "lat": 12.97,
        "lon": 77.59,
        "drought_type": "Moderate",
    },
    "Dakshina_Kannada_Low": {
        "lat": 12.87,
        "lon": 74.88,
        "drought_type": "Low_Coastal",
    },
}

CSV_PATH = Path(__file__).with_name("india_drought_daily_5locations_2000_2026.csv")
PARAMETERS = ["PRECTOTCORR", "T2M", "T2M_MAX", "T2M_MIN", "GWETROOT"]
DATE_COLUMNS = ["YEAR", "MO", "DY"]
KEY_COLUMNS = ["YEAR", "MO", "DY", "Location"]
CSV_COLUMNS = DATE_COLUMNS + PARAMETERS + ["Location", "Drought_Risk_Category"]
REFRESH_LOOKBACK_DAYS = 180
POWER_API_URL = "https://power.larc.nasa.gov/api/temporal/daily/point"


class DatasetUpdateError(RuntimeError):
    """Raised when the weather provider cannot return usable dataset data."""


def _fetch_location_data(
    location_name: str,
    details: dict[str, float | str],
    start_date: date,
    end_date: date,
) -> pd.DataFrame:
    params = {
        "parameters": ",".join(PARAMETERS),
        "community": "AG",
        "longitude": details["lon"],
        "latitude": details["lat"],
        "start": start_date.strftime("%Y%m%d"),
        "end": end_date.strftime("%Y%m%d"),
        "format": "JSON",
    }

    try:
        response = requests.get(POWER_API_URL, params=params, timeout=60)
        response.raise_for_status()
        data = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise DatasetUpdateError(
            f"Could not fetch NASA POWER data for {location_name}: {exc}"
        ) from exc

    try:
        parameter_data = data["properties"]["parameter"]
    except (KeyError, TypeError) as exc:
        raise DatasetUpdateError(
            f"NASA POWER returned an unexpected response for {location_name}."
        ) from exc

    location_df = pd.DataFrame(parameter_data).rename_axis("DATE_STR").reset_index()
    missing_parameters = set(PARAMETERS).difference(location_df.columns)
    if missing_parameters:
        raise DatasetUpdateError(
            f"NASA POWER response for {location_name} is missing: "
            f"{', '.join(sorted(missing_parameters))}."
        )

    location_df["DATE"] = pd.to_datetime(
        location_df["DATE_STR"], format="%Y%m%d", errors="coerce"
    )
    for parameter in PARAMETERS:
        location_df[parameter] = pd.to_numeric(
            location_df[parameter], errors="coerce"
        )

    valid_values = location_df[PARAMETERS].notna().all(axis=1)
    valid_values &= location_df[PARAMETERS].ne(-999).all(axis=1)
    location_df = location_df.loc[valid_values & location_df["DATE"].notna()].copy()

    location_df["YEAR"] = location_df["DATE"].dt.year
    location_df["MO"] = location_df["DATE"].dt.month
    location_df["DY"] = location_df["DATE"].dt.day
    location_df["Location"] = location_name
    location_df["Drought_Risk_Category"] = details["drought_type"]
    return location_df[CSV_COLUMNS]


def update_dataset() -> int:
    """Fetch recent observations and upsert them into the historical CSV."""
    end_date = date.today()
    if CSV_PATH.exists():
        try:
            existing_df = pd.read_csv(CSV_PATH)
        except (OSError, UnicodeDecodeError, pd.errors.ParserError) as exc:
            raise DatasetUpdateError(
                f"Could not read the existing dataset at {CSV_PATH}: {exc}"
            ) from exc
        missing_columns = set(CSV_COLUMNS).difference(existing_df.columns)
        if missing_columns:
            raise DatasetUpdateError(
                f"Dataset is missing required columns: {', '.join(sorted(missing_columns))}."
            )

        for column in DATE_COLUMNS + PARAMETERS:
            existing_df[column] = pd.to_numeric(existing_df[column], errors="coerce")

        valid_values = existing_df[PARAMETERS].notna().all(axis=1)
        valid_values &= existing_df[PARAMETERS].ne(-999).all(axis=1)
        existing_df = existing_df.loc[valid_values].copy()
        start_date = end_date - timedelta(days=REFRESH_LOOKBACK_DAYS)
    else:
        existing_df = pd.DataFrame(columns=CSV_COLUMNS)
        start_date = date(2000, 1, 1)

    refreshed = [
        _fetch_location_data(name, details, start_date, end_date)
        for name, details in LOCATIONS.items()
    ]
    refreshed_df = pd.concat(refreshed, ignore_index=True)
    if refreshed_df.empty:
        raise DatasetUpdateError("NASA POWER returned no valid weather observations.")

    combined_df = pd.concat([existing_df, refreshed_df], ignore_index=True)
    combined_df = combined_df.drop_duplicates(subset=KEY_COLUMNS, keep="last")
    combined_df = combined_df.sort_values(
        by=["Location"] + DATE_COLUMNS
    ).reset_index(drop=True)
    for column in DATE_COLUMNS:
        combined_df[column] = combined_df[column].astype(int)

    temporary_path = CSV_PATH.with_suffix(".csv.tmp")
    try:
        combined_df[CSV_COLUMNS].to_csv(temporary_path, index=False)
        os.replace(temporary_path, CSV_PATH)
    except PermissionError as exc:
        raise DatasetUpdateError(
            f"Cannot replace {CSV_PATH}; close it in any spreadsheet or editor "
            f"and retry: {exc}"
        ) from exc
    except OSError as exc:
        raise DatasetUpdateError(
            f"Could not save the refreshed dataset at {CSV_PATH}: {exc}"
        ) from exc
    finally:
        if temporary_path.exists():
            try:
                temporary_path.unlink()
            except OSError:
                logger.warning("Could not remove temporary dataset file %s.", temporary_path)

    logger.info(
        "Dataset refreshed: %s now contains %s valid rows.",
        CSV_PATH.name,
        len(combined_df),
    )
    return len(refreshed_df)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    update_dataset()
