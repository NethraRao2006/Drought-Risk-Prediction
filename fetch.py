
import logging
import os
import time
from datetime import date, timedelta
from pathlib import Path
from io import BytesIO

import pandas as pd
import requests
import geopandas as gpd

logger = logging.getLogger(__name__)

# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent

CSV_PATH = BASE_DIR / "india_drought_daily_4states_districts_2000_2026.csv"

PARAMETERS = [
    "PRECTOTCORR",
    "T2M",
    "T2M_MAX",
    "T2M_MIN",
    "GWETROOT",
    "RH2M",
]

DATE_COLUMNS = ["YEAR", "MO", "DY"]

CSV_COLUMNS = (
    DATE_COLUMNS
    + PARAMETERS
    + ["District", "State"]
    + ["Latitude", "Longitude"]
)

KEY_COLUMNS = [
    "YEAR",
    "MO",
    "DY",
    "District",
    "State"
]

START_DATE = date(2010, 1, 1)

REFRESH_LOOKBACK_DAYS = 180

POWER_API_URL = (
    "https://power.larc.nasa.gov/api/temporal/daily/point"
)

# --------------------------------------------------
# FOUR STATES
# --------------------------------------------------

STATE_GEOJSON_URLS = {
    "Andhra Pradesh":
        "https://cdn.jsdelivr.net/gh/udit-001/india-maps-data@2884453/geojson/states/andhra-pradesh.geojson",

    "Maharashtra":
        "https://cdn.jsdelivr.net/gh/udit-001/india-maps-data@2884453/geojson/states/maharashtra.geojson",

    "Karnataka":
        "https://cdn.jsdelivr.net/gh/udit-001/india-maps-data@2884453/geojson/states/karnataka.geojson",

    "Uttar Pradesh":
        "https://cdn.jsdelivr.net/gh/udit-001/india-maps-data@2884453/geojson/states/uttar-pradesh.geojson",
}


class DatasetUpdateError(RuntimeError):
    pass


# --------------------------------------------------
# GET DISTRICT COORDINATES AUTOMATICALLY
# --------------------------------------------------

def get_districts():

    districts = []

    for state, url in STATE_GEOJSON_URLS.items():

        logger.info("Loading districts of %s", state)

        try:
            response = requests.get(url, timeout=60)
            response.raise_for_status()

            geo_df = gpd.read_file(
                BytesIO(response.content)
            )

        except Exception as exc:
            raise DatasetUpdateError(
                f"Could not load district boundaries for {state}: {exc}"
            ) from exc

        # Identify district name column
        candidates = [
            "district",
            "district_name",
            "dtname",
            "dist_name",
            "name_2",
            "name"
        ]

        column_lookup = {
            col.lower().replace("_", "").replace(" ", ""): col
            for col in geo_df.columns
        }

        district_column = None

        for candidate in candidates:

            normalized = candidate.replace("_", "")

            if normalized in column_lookup:
                district_column = column_lookup[normalized]
                break

        if district_column is None:

            raise DatasetUpdateError(
                f"District name column not identified for {state}. "
                f"Available columns: {list(geo_df.columns)}"
            )

        # Use representative points inside district boundaries
        if geo_df.crs is None:
            raise DatasetUpdateError(
                f"Missing coordinate reference system for {state}"
            )

        geo_df = geo_df.to_crs("EPSG:4326")

        for _, row in geo_df.iterrows():

            if row.geometry is None or row.geometry.is_empty:
                continue

            point = row.geometry.representative_point()

            district_name = str(
                row[district_column]
            ).strip()

            if not district_name or district_name.lower() == "nan":
                continue

            districts.append({

                "District": district_name,

                "State": state,

                "lat": point.y,

                "lon": point.x

            })

        logger.info(
            "%s districts loaded for %s",
            len([
                d for d in districts
                if d["State"] == state
            ]),
            state
        )

    if not districts:
        raise DatasetUpdateError(
            "No districts were found."
        )

    return districts


# --------------------------------------------------
# FETCH NASA POWER WEATHER DATA
# --------------------------------------------------

def fetch_district_data(
    district,
    start_date,
    end_date
):

    params = {

        "parameters": ",".join(PARAMETERS),

        "community": "AG",

        "longitude": district["lon"],

        "latitude": district["lat"],

        "start": start_date.strftime("%Y%m%d"),

        "end": end_date.strftime("%Y%m%d"),

        "format": "JSON",

        "time-standard": "UTC"

    }

    for attempt in range(3):

        try:

            response = requests.get(
                POWER_API_URL,
                params=params,
                timeout=120
            )

            response.raise_for_status()

            data = response.json()

            parameter_data = (
                data["properties"]["parameter"]
            )

            df = pd.DataFrame(parameter_data)

            df.index.name = "DATE_STR"

            df = df.reset_index()

            # Validate parameters
            missing = (
                set(PARAMETERS)
                - set(df.columns)
            )

            if missing:

                raise DatasetUpdateError(
                    f"Missing parameters: {missing}"
                )

            df["DATE"] = pd.to_datetime(
                df["DATE_STR"],
                format="%Y%m%d",
                errors="coerce"
            )

            for parameter in PARAMETERS:

                df[parameter] = pd.to_numeric(
                    df[parameter],
                    errors="coerce"
                )

            # Keep each daily observation; NASA POWER marks unavailable values as -999.
            for parameter in PARAMETERS:
                df[parameter] = df[parameter].mask(df[parameter].eq(-999))

            df = df.loc[df["DATE"].notna()].copy()

            # Extract date information
            df["YEAR"] = df["DATE"].dt.year

            df["MO"] = df["DATE"].dt.month

            df["DY"] = df["DATE"].dt.day

            df["District"] = district["District"]

            df["State"] = district["State"]

            df["Latitude"] = district["lat"]

            df["Longitude"] = district["lon"]

            return df[CSV_COLUMNS]

        except DatasetUpdateError:
            raise

        except (
            requests.RequestException,
            ValueError,
            KeyError,
            TypeError
        ) as exc:

            logger.warning(
                "Attempt %s failed for %s, %s: %s",
                attempt + 1,
                district["District"],
                district["State"],
                exc
            )

            if attempt == 2:

                raise DatasetUpdateError(
                    f"Failed to fetch data for "
                    f"{district['District']}, "
                    f"{district['State']}: {exc}"
                ) from exc

            time.sleep(5 * (attempt + 1))


# --------------------------------------------------
# UPDATE COMPLETE DATASET
# --------------------------------------------------

def update_dataset():

    end_date = date.today()

    districts = get_districts()

    # Load existing dataset
    if CSV_PATH.exists():

        logger.info("Loading existing dataset")

        existing_df = pd.read_csv(CSV_PATH)

        required_columns = (
            set(DATE_COLUMNS)
            | set(PARAMETERS)
            | {"District", "State"}
        )
        missing = required_columns - set(existing_df.columns)

        if missing:
            logger.info(
                "Existing CSV lacks required columns %s; rebuilding from %s",
                sorted(missing),
                START_DATE,
            )
            existing_df = pd.DataFrame(columns=CSV_COLUMNS)
            start_date = START_DATE
        else:
            coordinates = {
                (district["State"], district["District"]): (
                    district["lat"],
                    district["lon"]
                )
                for district in districts
            }
            current_districts = set(coordinates)

            date_parts = existing_df[DATE_COLUMNS].apply(
                pd.to_numeric,
                errors="coerce"
            ).rename(
                columns={"YEAR": "year", "MO": "month", "DY": "day"}
            )
            existing_dates = pd.to_datetime(date_parts, errors="coerce")
            district_keys = list(
                zip(existing_df["State"], existing_df["District"])
            )
            keep = pd.Series(
                [
                    key in current_districts
                    for key in district_keys
                ],
                index=existing_df.index,
            )
            keep &= existing_dates.ge(pd.Timestamp(START_DATE))
            keep &= existing_dates.le(pd.Timestamp(end_date))
            existing_df = existing_df.loc[keep].copy()

            for column, coordinate_index in (
                ("Latitude", 0),
                ("Longitude", 1)
            ):
                existing_df[column] = [
                    coordinates[(state, district)][coordinate_index]
                    for state, district in zip(
                        existing_df["State"],
                        existing_df["District"]
                    )
                ]

            for column in DATE_COLUMNS + PARAMETERS:
                existing_df[column] = pd.to_numeric(
                    existing_df[column],
                    errors="coerce"
                ).replace(-999, float("nan"))

            start_date = max(
                START_DATE,
                end_date - timedelta(days=REFRESH_LOOKBACK_DAYS)
            )

    else:

        existing_df = pd.DataFrame(
            columns=CSV_COLUMNS
        )

        start_date = START_DATE

    refreshed_data = []

    total = len(districts)

    # Fetch data district by district
    for index, district in enumerate(districts, start=1):

        logger.info(
            "[%s/%s] Fetching %s - %s",
            index,
            total,
            district["District"],
            district["State"]
        )

        district_df = fetch_district_data(
            district,
            start_date,
            end_date
        )

        refreshed_data.append(district_df)

        logger.info(
            "Received %s records",
            len(district_df)
        )

        # Avoid sending requests too rapidly
        time.sleep(1)

    if not refreshed_data:

        raise DatasetUpdateError(
            "No district data was received."
        )

    refreshed_df = pd.concat(
        refreshed_data,
        ignore_index=True
    )

    if refreshed_df.empty:

        raise DatasetUpdateError(
            "NASA POWER returned no valid observations."
        )

    # Combine old and new records
    combined_df = pd.concat(
        [existing_df, refreshed_df],
        ignore_index=True
    )

    # Remove duplicate observations
    combined_df = combined_df.drop_duplicates(
        subset=KEY_COLUMNS,
        keep="last"
    )

    # Sort dataset
    combined_df = combined_df.sort_values(
        by=["State", "District"] + DATE_COLUMNS
    ).reset_index(drop=True)

    for column in DATE_COLUMNS:

        combined_df[column] = (
            combined_df[column].astype(int)
        )

    # Save safely
    temporary_path = CSV_PATH.with_suffix(".tmp")

    try:

        combined_df[CSV_COLUMNS].to_csv(
            temporary_path,
            index=False
        )

        os.replace(
            temporary_path,
            CSV_PATH
        )

    except OSError as exc:

        raise DatasetUpdateError(
            f"Could not save dataset: {exc}"
        ) from exc

    finally:

        if temporary_path.exists():

            temporary_path.unlink()

    logger.info("--------------------------------")

    logger.info("DATASET GENERATED SUCCESSFULLY")

    logger.info(
        "Total districts: %s",
        len(districts)
    )

    logger.info(
        "Total records: %s",
        len(combined_df)
    )

    logger.info(
        "New records fetched: %s",
        len(refreshed_df)
    )

    logger.info(
        "Saved file: %s",
        CSV_PATH
    )

    logger.info("--------------------------------")

    return len(combined_df)


# --------------------------------------------------
# MAIN
# --------------------------------------------------

if __name__ == "__main__":

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s"
    )

    update_dataset()
