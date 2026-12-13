from __future__ import annotations

import json
import logging
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from data_collection.enrich_drought_dataset import (
    CACHE_DIR,
    MODIS_API_ROOT,
    MODIS_PRODUCT,
    attach_vegetation_asof,
    filter_modis_schedule,
    normalize_modis_composite,
    safe_name,
    write_json_atomic,
)
from fetch import PARAMETERS, POWER_API_URL, get_districts
from machine_learning.drought_features import DROUGHT_PARAMETERS

BASE_CSV_PATH = ROOT / "india_drought_daily_4states_districts_2000_2026.csv"
ENRICHED_CSV_PATH = ROOT / "india_drought_daily_4states_districts_2000_2026_enriched.csv"
DISTRICTS_CACHE_PATH = ROOT / "backend" / "dataset" / "districts_cache.json"
ALL_POWER_PARAMETERS = list(dict.fromkeys(list(PARAMETERS) + ["RH2M"]))
MAX_WORKERS = 16

logger = logging.getLogger(__name__)


def _request_json_fast(
    session: requests.Session,
    url: str,
    params: dict,
    timeout: float = 20.0,
    retries: int = 3,
) -> dict:
    last_error = None
    for attempt in range(retries):
        try:
            response = session.get(url, params=params, timeout=timeout)
            if response.status_code == 429 or response.status_code >= 500:
                if attempt == retries - 1:
                    response.raise_for_status()
                time.sleep(1.5 * (attempt + 1))
                continue
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
            if attempt == retries - 1:
                break
            time.sleep(1.0 * (attempt + 1))
    raise RuntimeError(f"Data request failed for {url}: {last_error}") from last_error


def _load_districts_cached() -> list[dict]:
    if DISTRICTS_CACHE_PATH.exists():
        try:
            items = json.loads(DISTRICTS_CACHE_PATH.read_text(encoding="utf-8"))
            if isinstance(items, list) and len(items) >= 166:
                return items
        except (OSError, ValueError):
            pass
    items = get_districts()
    try:
        DISTRICTS_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        DISTRICTS_CACHE_PATH.write_text(
            json.dumps(items, separators=(",", ":")),
            encoding="utf-8",
        )
    except OSError:
        pass
    return items


def _latest_date_in_csv(path: Path) -> date | None:
    if not path.exists():
        return None
    required = ["YEAR", "MO", "DY", "State", "District"] + DROUGHT_PARAMETERS + ["VEG_AGE_DAYS"]
    district_max = {}
    for chunk in pd.read_csv(path, usecols=required, chunksize=250_000):
        valid = chunk.dropna(subset=DROUGHT_PARAMETERS + ["VEG_AGE_DAYS"]).copy()
        if valid.empty:
            continue
        valid["DATE"] = pd.to_datetime(
            dict(year=valid["YEAR"], month=valid["MO"], day=valid["DY"]),
            errors="coerce",
        )
        valid = valid.dropna(subset=["DATE"])
        for (st, dist), dt in valid.groupby(["State", "District"])["DATE"].max().items():
            prev = district_max.get((st, dist))
            if prev is None or dt > prev:
                district_max[(st, dist)] = dt
    if not district_max:
        return None
    return min(district_max.values()).date()


def _fetch_power_window(
    district: dict,
    start_date: date,
    end_date: date,
) -> list[dict]:
    with requests.Session() as session:
        payload = _request_json_fast(
            session,
            POWER_API_URL,
            {
                "parameters": ",".join(ALL_POWER_PARAMETERS),
                "community": "AG",
                "longitude": district["lon"],
                "latitude": district["lat"],
                "start": start_date.strftime("%Y%m%d"),
                "end": end_date.strftime("%Y%m%d"),
                "format": "JSON",
                "time-standard": "UTC",
            },
            timeout=20.0,
        )
    param_data = payload.get("properties", {}).get("parameter", {})
    if not param_data or any(p not in param_data for p in ALL_POWER_PARAMETERS):
        return []

    all_keys = sorted(param_data[ALL_POWER_PARAMETERS[0]].keys())
    rows = []
    for date_key in all_keys:
        values = {}
        valid = True
        for param in ALL_POWER_PARAMETERS:
            raw = param_data.get(param, {}).get(date_key)
            if raw is None or float(raw) == -999.0:
                valid = False
                break
            values[param] = float(raw)
        if not valid:
            continue
        dt = pd.to_datetime(date_key, format="%Y%m%d").date()
        rows.append(
            {
                "YEAR": dt.year,
                "MO": dt.month,
                "DY": dt.day,
                "DATE": pd.Timestamp(dt),
                "District": district["District"],
                "State": district["State"],
                "Latitude": district["lat"],
                "Longitude": district["lon"],
                **values,
            }
        )
    return rows


def _load_district_vegetation(
    district: dict,
    new_schedule: list[dict] | None,
) -> pd.DataFrame:
    key = safe_name(district["State"], district["District"])
    veg_path = CACHE_DIR / "vegetation" / f"{key}.json"
    if not veg_path.exists():
        raise FileNotFoundError(
            f"Vegetation cache missing for {district['State']}, {district['District']}"
        )

    cache = json.loads(veg_path.read_text(encoding="utf-8"))
    records = cache.setdefault("records", {})

    if new_schedule:
        missing = [item for item in new_schedule if item["modis_date"] not in records]
        if missing:
            try:
                with requests.Session() as session:
                    payload = _request_json_fast(
                        session,
                        f"{MODIS_API_ROOT}/{MODIS_PRODUCT}/subset",
                        {
                            "latitude": district["lat"],
                            "longitude": district["lon"],
                            "startDate": missing[0]["modis_date"],
                            "endDate": missing[-1]["modis_date"],
                            "kmAboveBelow": 0,
                            "kmLeftRight": 0,
                        },
                        timeout=6.0,
                        retries=2,
                    )
                band_map = {
                    "250m_16_days_NDVI": "NDVI",
                    "250m_16_days_EVI": "EVI",
                    "250m_16_days_pixel_reliability": "VEG_PIXEL_RELIABILITY",
                }
                batch_values = {}
                for item in payload.get("subset", []):
                    field = band_map.get(item.get("band"))
                    if field is None:
                        continue
                    vals = item.get("data") or []
                    batch_values.setdefault(item["modis_date"], {})[field] = (
                        vals[0] if vals else None
                    )
                for item in missing:
                    mdate = item["modis_date"]
                    records[mdate] = normalize_modis_composite(
                        mdate,
                        item["calendar_date"],
                        batch_values.get(mdate, {}),
                    )
                write_json_atomic(veg_path, cache)
            except Exception as exc:
                logger.debug("MODIS update skipped for %s: %s", key, exc)

    veg_df = pd.DataFrame(records.values())
    veg_df["VEG_COMPOSITE_DATE"] = pd.to_datetime(
        veg_df["VEG_COMPOSITE_DATE"], errors="coerce"
    ).astype("datetime64[ns]")
    veg_df["VEG_AVAILABLE_DATE"] = pd.to_datetime(
        veg_df["VEG_AVAILABLE_DATE"], errors="coerce"
    ).astype("datetime64[ns]")
    return veg_df


def _update_district_incremental(
    district: dict,
    start_date: date,
    end_date: date,
    new_schedule: list[dict] | None,
) -> pd.DataFrame:
    rows = _fetch_power_window(district, start_date, end_date)
    if not rows:
        return pd.DataFrame()
    daily = pd.DataFrame(rows)
    daily["DATE"] = pd.to_datetime(daily["DATE"]).astype("datetime64[ns]")
    veg = _load_district_vegetation(district, new_schedule)
    enriched = attach_vegetation_asof(daily, veg)
    for col in ("VEG_COMPOSITE_DATE", "VEG_AVAILABLE_DATE"):
        enriched[col] = pd.to_datetime(enriched[col], errors="coerce").dt.strftime("%Y-%m-%d")
    return enriched


def refresh_dataset_to_today(force: bool = False) -> date | None:
    """Incrementally fetch newly available NASA POWER / MODIS days up to today
    and append them cleanly to the base and enriched CSV datasets."""
    if not ENRICHED_CSV_PATH.exists():
        logger.warning("Enriched CSV not found at %s; skipping refresh.", ENRICHED_CSV_PATH)
        return None

    today = date.today()
    last_enriched_date = _latest_date_in_csv(ENRICHED_CSV_PATH)
    if last_enriched_date is None:
        return None
    if not force and last_enriched_date >= today:
        return last_enriched_date

    start_date = last_enriched_date + timedelta(days=1)
    if start_date > today:
        return last_enriched_date

    districts = _load_districts_cached()
    probe_rows = _fetch_power_window(districts[0], start_date, today)
    if not probe_rows:
        logger.info(
            "Dataset is current through %s; no newer NASA POWER daily records available up to %s yet.",
            last_enriched_date.isoformat(),
            today.isoformat(),
        )
        return last_enriched_date

    new_schedule = None
    try:
        with requests.Session() as session:
            payload = _request_json_fast(
                session,
                f"{MODIS_API_ROOT}/{MODIS_PRODUCT}/dates",
                {"latitude": districts[0]["lat"], "longitude": districts[0]["lon"]},
                timeout=6.0,
                retries=1,
            )
            new_schedule = filter_modis_schedule(
                payload.get("dates", []),
                pd.Timestamp(last_enriched_date - timedelta(days=30)),
                pd.Timestamp(today),
            )
    except Exception as exc:
        logger.info("MODIS schedule check skipped (%s); carrying forward cached vegetation.", exc)

    logger.info(
        "Incrementally refreshing %s districts from %s to %s...",
        len(districts),
        start_date.isoformat(),
        today.isoformat(),
    )
    parts = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [
            executor.submit(_update_district_incremental, d, start_date, today, new_schedule)
            for d in districts
        ]
        for fut in as_completed(futures):
            df_part = fut.result()
            if not df_part.empty:
                parts.append(df_part)

    if not parts:
        return last_enriched_date

    new_enriched = pd.concat(parts, ignore_index=True)
    new_max_date = pd.to_datetime(new_enriched["DATE"]).max().date()

    existing_cols = list(pd.read_csv(ENRICHED_CSV_PATH, nrows=0).columns)
    new_enriched_out = new_enriched[existing_cols].copy()
    existing_enriched = pd.read_csv(ENRICHED_CSV_PATH)
    combined_enriched = pd.concat([existing_enriched, new_enriched_out], ignore_index=True)
    combined_enriched = (
        combined_enriched.drop_duplicates(subset=["YEAR", "MO", "DY", "District", "State"], keep="last")
        .sort_values(["State", "District", "YEAR", "MO", "DY"])
        .reset_index(drop=True)
    )
    tmp_enriched = ENRICHED_CSV_PATH.with_suffix(".tmp")
    combined_enriched.to_csv(tmp_enriched, index=False)
    tmp_enriched.replace(ENRICHED_CSV_PATH)

    if BASE_CSV_PATH.exists():
        base_cols = list(pd.read_csv(BASE_CSV_PATH, nrows=0).columns)
        new_base_out = new_enriched[base_cols].copy()
        existing_base = pd.read_csv(BASE_CSV_PATH)
        combined_base = pd.concat([existing_base, new_base_out], ignore_index=True)
        combined_base = (
            combined_base.drop_duplicates(subset=["YEAR", "MO", "DY", "District", "State"], keep="last")
            .sort_values(["State", "District", "YEAR", "MO", "DY"])
            .reset_index(drop=True)
        )
        tmp_base = BASE_CSV_PATH.with_suffix(".tmp")
        combined_base.to_csv(tmp_base, index=False)
        tmp_base.replace(BASE_CSV_PATH)

    logger.info(
        "Dataset updated through %s (%s new district-day rows added).",
        new_max_date.isoformat(),
        len(new_enriched_out),
    )
    return new_max_date


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
    latest = refresh_dataset_to_today()
    print("Latest enriched dataset date:", latest)
