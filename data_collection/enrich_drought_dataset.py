from __future__ import annotations

import json
import logging
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import timedelta
from pathlib import Path

import pandas as pd
import requests


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fetch import get_districts


SOURCE_PATH = ROOT / "india_drought_daily_4states_districts_2000_2026.csv"
OUTPUT_PATH = (
    ROOT
    / "india_drought_daily_4states_districts_2000_2026_enriched.csv"
)
CACHE_DIR = ROOT / "backend" / "dataset" / "environmental_cache"
POWER_URL = "https://power.larc.nasa.gov/api/temporal/daily/point"
MODIS_API_ROOT = "https://modis.ornl.gov/rst/api/v1"
MODIS_PRODUCT = "MOD13Q1"
MODIS_DATES_PER_REQUEST = 10
VEGETATION_START_DATE = pd.Timestamp("2010-01-01")
MAX_WORKERS = 32
REQUEST_DELAY_SECONDS = 0.1

BASE_COLUMNS = [
    "YEAR",
    "MO",
    "DY",
    "PRECTOTCORR",
    "T2M",
    "T2M_MAX",
    "T2M_MIN",
    "GWETROOT",
    "District",
    "State",
]
OUTPUT_FEATURE_COLUMNS = [
    "RH2M",
    "NDVI",
    "EVI",
    "VEG_COMPOSITE_DATE",
    "VEG_AVAILABLE_DATE",
    "VEG_PIXEL_RELIABILITY",
    "VEG_AGE_DAYS",
]
INDEX_BANDS = {
    "250m_16_days_NDVI": "NDVI",
    "250m_16_days_EVI": "EVI",
    "250m_16_days_pixel_reliability": "VEG_PIXEL_RELIABILITY",
}

logger = logging.getLogger(__name__)


def safe_name(state: str, district: str) -> str:
    return re.sub(
        r"[^A-Za-z0-9_.-]+",
        "_",
        f"{state}_{district}",
    ).strip("_")


def write_json_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(".tmp")
    temporary_path.write_text(
        json.dumps(payload, separators=(",", ":")),
        encoding="utf-8",
    )
    temporary_path.replace(path)


def request_json(
    session: requests.Session,
    url: str,
    params: dict,
) -> dict:
    last_error = None
    for attempt in range(5):
        try:
            response = session.get(url, params=params, timeout=120)
            if response.status_code == 429 or response.status_code >= 500:
                retry_after = response.headers.get("Retry-After")
                delay = float(retry_after) if retry_after else 2 ** (attempt + 1)
                if attempt == 4:
                    response.raise_for_status()
                time.sleep(delay)
                continue
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
            if attempt == 4:
                break
            time.sleep(2 ** (attempt + 1))

    raise RuntimeError(f"Data request failed for {url}: {last_error}") from last_error


def fetch_humidity(
    session: requests.Session,
    district: dict,
    start_date: pd.Timestamp,
    end_date: pd.Timestamp,
    cache_path: Path,
) -> list[dict]:
    if cache_path.exists():
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        if (
            cached.get("start") == start_date.strftime("%Y%m%d")
            and cached.get("end") == end_date.strftime("%Y%m%d")
        ):
            return cached["records"]

    payload = request_json(
        session,
        POWER_URL,
        {
            "parameters": "RH2M",
            "community": "AG",
            "longitude": district["lon"],
            "latitude": district["lat"],
            "start": start_date.strftime("%Y%m%d"),
            "end": end_date.strftime("%Y%m%d"),
            "format": "JSON",
            "time-standard": "UTC",
        },
    )
    values = payload.get("properties", {}).get("parameter", {}).get("RH2M")
    if not values:
        raise ValueError(
            f"NASA POWER returned no RH2M values for "
            f"{district['State']}, {district['District']}"
        )
    records = [
        {
            "DATE": pd.to_datetime(date_key, format="%Y%m%d").date().isoformat(),
            "RH2M": None if float(value) == -999 else float(value),
        }
        for date_key, value in values.items()
    ]
    write_json_atomic(
        cache_path,
        {
            "start": start_date.strftime("%Y%m%d"),
            "end": end_date.strftime("%Y%m%d"),
            "records": records,
        },
    )
    return records


def scaled_modis_index(raw_value) -> float | None:
    if raw_value is None:
        return None
    value = float(raw_value)
    if value < -2000 or value > 10000:
        return None
    return value * 0.0001


def normalize_modis_composite(
    modis_date: str,
    calendar_date: str,
    band_values: dict,
) -> dict:
    reliability = band_values.get("VEG_PIXEL_RELIABILITY")
    if reliability is not None:
        reliability = int(reliability)
    quality_ok = reliability in (0, 1)
    composite_date = pd.Timestamp(calendar_date)
    available_date = composite_date + timedelta(days=15)
    return {
        "MODIS_DATE": modis_date,
        "VEG_COMPOSITE_DATE": composite_date.date().isoformat(),
        "VEG_AVAILABLE_DATE": available_date.date().isoformat(),
        "NDVI": (
            scaled_modis_index(band_values.get("NDVI"))
            if quality_ok
            else None
        ),
        "EVI": (
            scaled_modis_index(band_values.get("EVI"))
            if quality_ok
            else None
        ),
        "VEG_PIXEL_RELIABILITY": reliability,
    }


def attach_vegetation_asof(
    daily: pd.DataFrame,
    vegetation: pd.DataFrame,
) -> pd.DataFrame:
    usable = vegetation.dropna(
        subset=[
            "VEG_AVAILABLE_DATE",
            "NDVI",
            "EVI",
            "VEG_PIXEL_RELIABILITY",
        ]
    )
    merged = pd.merge_asof(
        daily.sort_values("DATE"),
        usable.sort_values("VEG_AVAILABLE_DATE"),
        left_on="DATE",
        right_on="VEG_AVAILABLE_DATE",
        direction="backward",
    )
    merged["VEG_AGE_DAYS"] = (
        merged["DATE"] - merged["VEG_AVAILABLE_DATE"]
    ).dt.days
    return merged


def fetch_vegetation(
    session: requests.Session,
    district: dict,
    modis_dates: list[dict],
    cache_path: Path,
) -> list[dict]:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    if cache_path.exists():
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    else:
        cache = {"records": {}}
    records = cache.setdefault("records", {})

    for offset in range(0, len(modis_dates), MODIS_DATES_PER_REQUEST):
        date_batch = modis_dates[
            offset : offset + MODIS_DATES_PER_REQUEST
        ]
        if all(item["modis_date"] in records for item in date_batch):
            continue

        payload = request_json(
            session,
            f"{MODIS_API_ROOT}/{MODIS_PRODUCT}/subset",
            {
                "latitude": district["lat"],
                "longitude": district["lon"],
                "startDate": date_batch[0]["modis_date"],
                "endDate": date_batch[-1]["modis_date"],
                "kmAboveBelow": 0,
                "kmLeftRight": 0,
            },
        )
        batch_values = {}
        for item in payload.get("subset", []):
            field_name = INDEX_BANDS.get(item.get("band"))
            if field_name is None:
                continue
            data_values = item.get("data") or []
            raw_value = data_values[0] if data_values else None
            batch_values.setdefault(item["modis_date"], {})[
                field_name
            ] = raw_value

        for item in date_batch:
            modis_date = item["modis_date"]
            values = batch_values.get(modis_date, {})
            records[modis_date] = normalize_modis_composite(
                modis_date,
                item["calendar_date"],
                values,
            )
        write_json_atomic(cache_path, cache)
        time.sleep(REQUEST_DELAY_SECONDS)

    return [records[item["modis_date"]] for item in modis_dates]


def filter_modis_schedule(
    dates: list[dict],
    start_date: pd.Timestamp,
    end_date: pd.Timestamp,
) -> list[dict]:
    schedule = []
    for item in dates:
        composite_date = pd.Timestamp(item["calendar_date"]).normalize()
        available_date = (
            composite_date + timedelta(days=15)
        ).normalize()
        if (
            start_date.normalize() <= available_date <= end_date.normalize()
            and composite_date <= end_date.normalize()
        ):
            schedule.append(item)
    return schedule


def get_modis_schedule(
    session: requests.Session,
    district: dict,
    start_date: pd.Timestamp,
    end_date: pd.Timestamp,
) -> list[dict]:
    payload = request_json(
        session,
        f"{MODIS_API_ROOT}/{MODIS_PRODUCT}/dates",
        {
            "latitude": district["lat"],
            "longitude": district["lon"],
        },
    )
    schedule = filter_modis_schedule(
        payload.get("dates", []),
        start_date,
        end_date,
    )
    if not schedule:
        raise ValueError(
            f"No MODIS dates returned for {district['State']}, "
            f"{district['District']}"
        )
    return schedule


def collect_district_sources(
    district: dict,
    schedule: list[dict],
    start_date: pd.Timestamp,
    end_date: pd.Timestamp,
) -> tuple[str, str]:
    key = safe_name(district["State"], district["District"])
    humidity_cache = CACHE_DIR / "humidity" / f"{key}.json"
    vegetation_cache = CACHE_DIR / "vegetation" / f"{key}.json"
    with requests.Session() as session:
        humidity_records = fetch_humidity(
            session,
            district,
            start_date,
            end_date,
            humidity_cache,
        )
        vegetation_records = fetch_vegetation(
            session,
            district,
            schedule,
            vegetation_cache,
        )
    if not humidity_records or not vegetation_records:
        raise ValueError(
            f"Environmental data is incomplete for "
            f"{district['State']}, {district['District']}"
        )
    return district["State"], district["District"]


def write_enriched_dataset(
    source: pd.DataFrame,
    districts: list[dict],
) -> None:
    temporary_path = OUTPUT_PATH.with_suffix(".tmp")
    if temporary_path.exists():
        temporary_path.unlink()
    output_columns = list(source.columns) + OUTPUT_FEATURE_COLUMNS
    first_write = True

    try:
        for district in sorted(
            districts,
            key=lambda item: (item["State"], item["District"]),
        ):
            state = district["State"]
            name = district["District"]
            key = safe_name(state, name)
            humidity_path = CACHE_DIR / "humidity" / f"{key}.json"
            vegetation_path = CACHE_DIR / "vegetation" / f"{key}.json"
            if not humidity_path.exists() or not vegetation_path.exists():
                raise FileNotFoundError(
                    f"Environmental cache missing for {state}, {name}"
                )

            group = source.loc[
                (source["State"] == state)
                & (source["District"] == name)
            ].copy()
            if group.empty:
                continue
            group["DATE"] = pd.to_datetime(
                dict(year=group["YEAR"], month=group["MO"], day=group["DY"]),
                errors="coerce",
            )
            group = group.dropna(subset=["DATE"]).sort_values("DATE")

            humidity = pd.DataFrame(
                json.loads(humidity_path.read_text(encoding="utf-8"))["records"]
            )
            humidity["DATE"] = pd.to_datetime(humidity["DATE"], errors="coerce")
            group = group.merge(
                humidity[["DATE", "RH2M"]],
                on="DATE",
                how="left",
                validate="one_to_one",
            )

            vegetation = pd.DataFrame(
                json.loads(vegetation_path.read_text(encoding="utf-8"))[
                    "records"
                ].values()
            )
            if vegetation.empty:
                raise ValueError(f"No MODIS records for {state}, {name}")
            vegetation["VEG_COMPOSITE_DATE"] = pd.to_datetime(
                vegetation["VEG_COMPOSITE_DATE"],
                errors="coerce",
            )
            vegetation["VEG_AVAILABLE_DATE"] = pd.to_datetime(
                vegetation["VEG_AVAILABLE_DATE"],
                errors="coerce",
            )
            if vegetation.dropna(
                subset=[
                    "VEG_AVAILABLE_DATE",
                    "NDVI",
                    "EVI",
                    "VEG_PIXEL_RELIABILITY",
                ]
            ).empty:
                raise ValueError(
                    f"No quality-screened MODIS vegetation values for "
                    f"{state}, {name}"
                )
            group = attach_vegetation_asof(group, vegetation)

            humidity_coverage = group.loc[
                group["YEAR"] >= 2010, "RH2M"
            ].notna().mean()
            vegetation_coverage = group.loc[
                group["YEAR"] >= 2010, "NDVI"
            ].notna().mean()
            if humidity_coverage < 0.98 or vegetation_coverage < 0.80:
                raise ValueError(
                    f"Insufficient environmental data for {state}, {name}: "
                    f"RH2M={humidity_coverage:.1%}, "
                    f"NDVI={vegetation_coverage:.1%}"
                )

            for column in ("VEG_COMPOSITE_DATE", "VEG_AVAILABLE_DATE"):
                group[column] = group[column].dt.strftime("%Y-%m-%d")
            group = group.drop(columns=["DATE", "MODIS_DATE"])
            group = group[output_columns].sort_values(
                ["YEAR", "MO", "DY"]
            )
            group.to_csv(
                temporary_path,
                mode="w" if first_write else "a",
                header=first_write,
                index=False,
            )
            first_write = False

        if first_write:
            raise ValueError("No rows were written to the enriched dataset")
        temporary_path.replace(OUTPUT_PATH)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def enrich_dataset() -> int:
    if not SOURCE_PATH.exists():
        raise FileNotFoundError(f"Source dataset not found: {SOURCE_PATH}")

    source = pd.read_csv(
        SOURCE_PATH,
        usecols=BASE_COLUMNS,
        dtype={"State": "category", "District": "category"},
    )
    source["YEAR"] = pd.to_numeric(source["YEAR"], errors="coerce")
    source["MO"] = pd.to_numeric(source["MO"], errors="coerce")
    source["DY"] = pd.to_numeric(source["DY"], errors="coerce")
    source = source.dropna(subset=["YEAR", "MO", "DY", "State", "District"])
    source["DATE"] = pd.to_datetime(
        dict(year=source["YEAR"], month=source["MO"], day=source["DY"]),
        errors="coerce",
    )
    source = source.dropna(subset=["DATE"])
    source_start = source["DATE"].min().normalize()
    source_end = source["DATE"].max().normalize()

    districts = get_districts()
    expected = set(zip(source["State"].astype(str), source["District"].astype(str)))
    provided = {(item["State"], item["District"]) for item in districts}
    missing = expected - provided
    if missing:
        raise ValueError(
            f"Boundary data is missing {len(missing)} dataset districts: "
            f"{sorted(missing)[:10]}"
        )

    with requests.Session() as session:
        schedule = get_modis_schedule(
            session,
            districts[0],
            max(source_start, VEGETATION_START_DATE),
            source_end,
        )
    logger.info(
        "Fetching RH2M for source dates and MODIS NDVI/EVI from %s for %s districts; "
        "%s MODIS composites per district.",
        max(source_start, VEGETATION_START_DATE).date(),
        len(districts),
        len(schedule),
    )
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [
            executor.submit(
                collect_district_sources,
                district,
                schedule,
                source_start,
                source_end,
            )
            for district in districts
        ]
        for index, future in enumerate(as_completed(futures), start=1):
            state, name = future.result()
            logger.info(
                "Environmental data ready for %s, %s (%s/%s)",
                state,
                name,
                index,
                len(futures),
            )

    source = source.drop(columns=["DATE"])
    write_enriched_dataset(source, districts)
    logger.info("Wrote enriched dataset: %s", OUTPUT_PATH)
    return len(source)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
    )
    print(f"Enriched {enrich_dataset():,} source records")
