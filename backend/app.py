from __future__ import annotations

import json
import logging
import math
import os
import sys
import threading
import time
from datetime import date, timedelta
from pathlib import Path

import joblib
import pandas as pd
import requests
from flask import Flask, jsonify, request
from flask_cors import CORS


ROOT = Path(__file__).resolve().parents[1]
DATASET_PATH = (
    ROOT / "india_drought_daily_4states_districts_2000_2026_enriched.csv"
)
MODEL_DIR = ROOT / "backend" / "models"
sys.path.insert(0, str(ROOT))

from fetch import STATE_GEOJSON_URLS, get_districts
from machine_learning.drought_features import (
    DROUGHT_PARAMETERS,
    ENVIRONMENT_PARAMETERS,
    HISTORICAL_FEATURE_COLUMNS,
    WEATHER_PARAMETERS as PARAMETERS,
    engineer_drought_features,
)


logger = logging.getLogger(__name__)

STATES = list(STATE_GEOJSON_URLS)
HORIZONS = (0, 7, 15, 30, 60)

STATE_GEOJSON = STATE_GEOJSON_URLS

RISK_COLORS = {
    "Low": "#2f7d32",
    "Moderate": "#ef8d32",
    "High": "#d64545",
}

ADVISORY_CONTENT = {
    "Low": {
        "description": "Conditions are relatively favourable for farming.",
        "recommendations": (
            "Continue normal agricultural activities and follow the recommended crop calendar.",
            "Maintain regular irrigation according to crop water requirements.",
            "Grow suitable seasonal crops based on local soil and climate conditions.",
            "Use organic manure and compost to maintain soil fertility.",
            "Store excess rainwater for future agricultural needs.",
            "Monitor rainfall and soil moisture regularly.",
            "Maintain drainage channels to prevent waterlogging during heavy rainfall.",
        ),
    },
    "Moderate": {
        "description": "Some signs of water stress may be developing. Take preventive measures.",
        "recommendations": (
            "Adopt drip irrigation or sprinkler irrigation to reduce water wastage.",
            "Grow drought-tolerant crops such as millets, pulses and sorghum.",
            "Apply mulching using dry leaves, straw or crop residues to conserve soil moisture.",
            "Reduce unnecessary water usage during irrigation.",
            "Harvest and store rainwater using farm ponds and small storage structures.",
            "Avoid excessive fertilizer application when soil moisture is low.",
            "Monitor crop health and soil moisture frequently.",
            "Consider short-duration crop varieties where suitable.",
        ),
    },
    "High": {
        "description": "Severe water stress may occur. Immediate water-conservation measures are recommended.",
        "recommendations": (
            "Prioritize available water for critical crop growth stages.",
            "Avoid water-intensive crops such as paddy and sugarcane where water availability is insufficient.",
            "Consider drought-resistant crops such as pearl millet, sorghum and certain pulses, depending on local conditions.",
            "Use mulching to minimize evaporation and retain soil moisture.",
            "Postpone sowing if adequate soil moisture is unavailable.",
            "Use farm ponds and available rainwater-storage facilities efficiently.",
            "Consult local agricultural officers before making major crop-related decisions.",
            "Explore crop insurance and government drought-relief schemes where eligible.",
            "Reduce additional cultivation expenses until water availability improves.",
            "Monitor official weather forecasts and drought advisories.",
        ),
    },
}

app = Flask(__name__)
CORS(app)

def load_dataset():
    if not DATASET_PATH.exists():
        raise FileNotFoundError(
            "The enriched drought dataset is required. Run "
            "data_collection\\enrich_drought_dataset.py first."
        )
    frame = pd.read_csv(DATASET_PATH)
    frame["DATE"] = pd.to_datetime(
        dict(year=frame["YEAR"], month=frame["MO"], day=frame["DY"]),
        errors="coerce",
    )
    frame = frame.dropna(
        subset=["DATE"] + DROUGHT_PARAMETERS + ["VEG_AGE_DAYS"]
    )
    return frame.sort_values(["State", "District", "DATE"])


dataset = load_dataset()

district_cache = None
geojson_cache = {}
model_cache = {}
prediction_cache = {}
state_prediction_cache = {}
current_weather_cache = {}
CURRENT_WEATHER_TTL_SECONDS = 15 * 60
state_prediction_locks = {
    state: threading.Lock()
    for state in STATES
}


def load_districts():
    global district_cache
    if district_cache is not None:
        return district_cache
    district_cache = get_districts()
    return district_cache


def load_geojson(state):
    if state not in geojson_cache:
        response = requests.get(STATE_GEOJSON[state], timeout=30)
        response.raise_for_status()
        geojson_cache[state] = response.json()
    return geojson_cache[state]


def load_model(horizon):
    if horizon not in model_cache:
        model_cache[horizon] = joblib.load(
            MODEL_DIR / f"weather_regressor_h{horizon}.joblib"
        )
    return model_cache[horizon]


def load_drought_model(horizon):
    key = f"drought_classifier_{horizon}"
    if key not in model_cache:
        tuned_path = MODEL_DIR / f"drought_forecast_env_h{horizon}.joblib"
        legacy_path = MODEL_DIR / f"drought_forecast_h{horizon}.joblib"
        model_cache[key] = joblib.load(
            tuned_path if tuned_path.exists() else legacy_path
        )
    return model_cache[key]


def load_drought_feature_columns():
    if "drought_forecast_feature_columns" not in model_cache:
        tuned_path = MODEL_DIR / "drought_forecast_env_feature_columns.joblib"
        legacy_path = MODEL_DIR / "drought_forecast_feature_columns.joblib"
        model_cache["drought_forecast_feature_columns"] = joblib.load(
            tuned_path if tuned_path.exists() else legacy_path
        )
    return model_cache["drought_forecast_feature_columns"]


def feature_row(state, district, as_of=None):
    district_history = dataset[
        (dataset["State"] == state)
        & (dataset["District"] == district)
    ]
    if as_of is not None:
        district_history = district_history[
            district_history["DATE"] <= pd.Timestamp(as_of)
        ]
    history = district_history.copy()
    if history.empty:
        raise ValueError("District has no valid historical observations")
    if len(history) < 61:
        raise ValueError(
            "District needs at least 61 historical observations for drought forecasts"
        )

    history = engineer_drought_features(history)
    latest = history.iloc[-1]
    row = latest[HISTORICAL_FEATURE_COLUMNS].to_dict()

    return row, latest, history


def classify_forecast(row, horizon, target_date):
    target_day = target_date.timetuple().tm_yday
    model_input = dict(row)
    model_input.update(
        {
            "TARGET_MONTH": target_date.month,
            "TARGET_SIN_DOY": math.sin(2 * math.pi * target_day / 365.25),
            "TARGET_COS_DOY": math.cos(2 * math.pi * target_day / 365.25),
        }
    )
    columns = load_drought_feature_columns()
    frame = pd.DataFrame(
        [{column: model_input.get(column) for column in columns}]
    )
    return str(load_drought_model(horizon).predict(frame)[0])


def fetch_open_meteo(lat, lon):
    cache_key = (round(float(lat), 5), round(float(lon), 5))
    cached = current_weather_cache.get(cache_key)
    if cached and time.monotonic() - cached[0] < CURRENT_WEATHER_TTL_SECONDS:
        return cached[1]

    try:
        response = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lon,
                "current": (
                    "temperature_2m,relative_humidity_2m,"
                    "apparent_temperature,precipitation,rain,"
                    "weather_code,cloud_cover,wind_speed_10m,"
                    "wind_direction_10m"
                ),
                "daily": (
                    "temperature_2m_max,temperature_2m_min,"
                    "precipitation_sum,rain_sum,"
                    "relative_humidity_2m_max,"
                    "relative_humidity_2m_min,"
                    "wind_speed_10m_max,"
                    "wind_direction_10m_dominant,"
                    "cloud_cover_mean"
                ),
                "forecast_days": 1,
                "timezone": "Asia/Kolkata",
            },
            timeout=20,
        )
        response.raise_for_status()
        data = response.json()
        current = data.get("current", {})
        daily = data.get("daily", {})
        daily_date = (
            daily.get("time", [None])[0]
            if daily.get("time")
            else None
        )
        result = {
            "PRECTOTCORR": current.get("precipitation"),
            "T2M": current.get("temperature_2m"),
            "RH2M": current.get("relative_humidity_2m"),
            "APPARENT_T2M": current.get("apparent_temperature"),
            "RAIN": current.get("rain"),
            "WEATHER_CODE": current.get("weather_code"),
            "CLOUD_COVER": current.get("cloud_cover"),
            "WIND_SPEED": current.get("wind_speed_10m"),
            "WIND_DIRECTION": current.get("wind_direction_10m"),
            "_time": current.get("time"),
            "TODAY_DATE": daily_date,
            "TODAY_T2M_MAX": (
                daily.get("temperature_2m_max", [None])[0]
            ),
            "TODAY_T2M_MIN": (
                daily.get("temperature_2m_min", [None])[0]
            ),
            "TODAY_PRECIPITATION": (
                daily.get("precipitation_sum", [None])[0]
            ),
            "TODAY_RAIN": daily.get("rain_sum", [None])[0],
            "TODAY_RH_MAX": (
                daily.get("relative_humidity_2m_max", [None])[0]
            ),
            "TODAY_RH_MIN": (
                daily.get("relative_humidity_2m_min", [None])[0]
            ),
            "TODAY_WIND_MAX": (
                daily.get("wind_speed_10m_max", [None])[0]
            ),
            "TODAY_WIND_DIRECTION": (
                daily.get("wind_direction_10m_dominant", [None])[0]
            ),
            "TODAY_CLOUD_COVER": (
                daily.get("cloud_cover_mean", [None])[0]
            ),
        }
        current_weather_cache[cache_key] = (time.monotonic(), result)
        return result
    except (requests.RequestException, ValueError) as exc:
        logger.warning("Current weather lookup failed: %s", exc)
        return {}


def format_current_observations(live_values):
    return {
        "temperature_2m": live_values.get("T2M"),
        "apparent_temperature_2m": live_values.get("APPARENT_T2M"),
        "precipitation_mm": live_values.get("PRECTOTCORR"),
        "rain_mm": live_values.get("RAIN"),
        "relative_humidity_percent": live_values.get("RH2M"),
        "cloud_cover_percent": live_values.get("CLOUD_COVER"),
        "wind_speed_kmh": live_values.get("WIND_SPEED"),
        "wind_direction_degrees": live_values.get("WIND_DIRECTION"),
        "weather_code": live_values.get("WEATHER_CODE"),
        "time": live_values.get("_time"),
        "source": "Open-Meteo current observation",
        "today": {
            "date": live_values.get("TODAY_DATE"),
            "temperature_max_c": live_values.get("TODAY_T2M_MAX"),
            "temperature_min_c": live_values.get("TODAY_T2M_MIN"),
            "precipitation_mm": live_values.get("TODAY_PRECIPITATION"),
            "rain_mm": live_values.get("TODAY_RAIN"),
            "relative_humidity_max_percent": live_values.get("TODAY_RH_MAX"),
            "relative_humidity_min_percent": live_values.get("TODAY_RH_MIN"),
            "wind_speed_max_kmh": live_values.get("TODAY_WIND_MAX"),
            "wind_direction_dominant_degrees": live_values.get(
                "TODAY_WIND_DIRECTION"
            ),
            "cloud_cover_mean_percent": live_values.get("TODAY_CLOUD_COVER"),
        },
    }


def district_prediction(state, district, include_live=True):
    cache_key = (state, district, date.today().isoformat(), include_live)
    if cache_key in prediction_cache:
        result = prediction_cache[cache_key]
        if include_live:
            coordinates = next(
                (
                    item
                    for item in load_districts()
                    if item["State"] == state and item["District"] == district
                ),
                None,
            )
            if coordinates:
                live_values = fetch_open_meteo(
                    coordinates["lat"],
                    coordinates["lon"],
                )
                if live_values:
                    result["current_observations"] = format_current_observations(
                        live_values
                    )
        return result

    row, latest, _ = feature_row(state, district)
    latest_date = latest["DATE"].date()
    present_origin, _, _ = feature_row(
        state,
        district,
        as_of=latest_date - timedelta(days=1),
    )
    coordinates = next(
        (
            item
            for item in load_districts()
            if item["State"] == state and item["District"] == district
        ),
        None,
    )

    present_values = {
        parameter: float(latest[parameter])
        for parameter in PARAMETERS + ENVIRONMENT_PARAMETERS
    }
    value_sources = {
        parameter: "Recorded daily district observation"
        for parameter in PARAMETERS
    }
    value_sources.update(
        {
            "RH2M": "Recorded daily district observation",
            "NDVI": "Latest available MODIS/Terra vegetation composite",
            "EVI": "Latest available MODIS/Terra vegetation composite",
        }
    )
    current_observation_time = None
    current_observations = {}

    if coordinates and include_live:
        live_values = fetch_open_meteo(coordinates["lat"], coordinates["lon"])
        if live_values:
            current_observations = format_current_observations(live_values)
            current_observation_time = live_values.get("_time") or date.today().isoformat()

    present_risk = classify_forecast(present_origin, 0, latest_date)
    predictions = [
        {
            "horizon": 0,
            "date": latest_date.isoformat(),
            "values": present_values,
            "risk": present_risk,
            "color": RISK_COLORS[present_risk],
            "risk_basis": (
                "Predicted for the latest historical date using historical weather "
                "through the previous day; live observations are displayed separately."
            ),
            "uncertainty": "Latest-date proxy-label forecast",
        }
    ]

    for horizon in (7, 15, 30, 60):
        model = load_model(horizon)
        weather_columns = [
            "State",
            "District",
            "RAIN_7",
            "RAIN_30",
            "RAIN_60",
            "TEMP_7",
            "SOIL_30",
        ] + [
            f"{parameter}_lag_{lag}"
            for lag in (1, 7, 15, 30, 60)
            for parameter in PARAMETERS
        ] + [
            f"MONTH_H{horizon}",
            f"SIN_DOY_H{horizon}",
            f"COS_DOY_H{horizon}",
        ]
        model_input = dict(row)
        future_date = latest_date + timedelta(days=horizon)
        future_day = future_date.timetuple().tm_yday
        model_input[f"MONTH_H{horizon}"] = future_date.month
        model_input[f"SIN_DOY_H{horizon}"] = math.sin(2 * math.pi * future_day / 365.25)
        model_input[f"COS_DOY_H{horizon}"] = math.cos(2 * math.pi * future_day / 365.25)
        frame = pd.DataFrame([{column: model_input.get(column) for column in weather_columns}])
        predicted = model.predict(frame)[0]
        values = {
            parameter: float(max(0, value))
            if parameter in ("PRECTOTCORR", "GWETROOT")
            else float(value)
            for parameter, value in zip(PARAMETERS, predicted)
        }
        values["GWETROOT"] = float(min(1.0, max(0.0, values["GWETROOT"])))

        risk = classify_forecast(row, horizon, future_date)
        predictions.append(
            {
                "horizon": horizon,
                "date": future_date.isoformat(),
                "values": values,
                "risk": risk,
                "color": RISK_COLORS[risk],
                "risk_basis": (
                    "Horizon-specific classifier uses historical weather through "
                    f"{latest_date.isoformat()} and the target-date calendar only; "
                    "no target-period weather observations are used."
                ),
                "uncertainty": (
                    "Short-range model estimate"
                    if horizon <= 15
                    else "Long-range estimate: uncertainty increases"
                ),
            }
        )

    result = {
        "state": state,
        "district": district,
        "lat": coordinates["lat"] if coordinates else None,
        "lon": coordinates["lon"] if coordinates else None,
        "latest_historical_date": latest["DATE"].date().isoformat(),
        "current_observations": current_observations,
        "value_sources": value_sources,
        "present_source": (
            "Present-day risk uses the horizon-0 model with recent historical "
            "weather and vegetation signals. Live observations are tracked separately."
            if current_observation_time
            else (
                "Present-day risk uses the horizon-0 model with recent historical "
                "weather and vegetation signals."
            )
        ),
        "predictions": predictions,
    }
    prediction_cache[cache_key] = result
    return result


@app.get("/api/health")
def health():
    return jsonify(
        {
            "status": "ok",
            "dataset_rows": int(len(dataset)),
            "district_count": int(dataset["District"].nunique()),
        }
    )


@app.get("/api/states")
def states():
    available = [
        state
        for state in STATES
        if state in set(dataset["State"].dropna())
    ]
    return jsonify(available)


@app.get("/api/districts")
def districts():
    state = request.args.get("state")
    if state not in STATES:
        return jsonify({"error": "Invalid state"}), 400
    names = sorted(dataset.loc[dataset["State"] == state, "District"].dropna().unique())
    locations = {
        item["District"]: item
        for item in load_districts()
        if item["State"] == state
    }
    return jsonify(
        [
            {
                "name": name,
                "state": state,
                "lat": locations.get(name, {}).get("lat"),
                "lon": locations.get(name, {}).get("lon"),
            }
            for name in names
        ]
    )


@app.get("/api/predictions/district")
def district_predictions():
    state = request.args.get("state")
    district = request.args.get("district")
    if state not in STATES:
        return jsonify({"error": "Invalid state"}), 400
    if district not in set(
        dataset.loc[dataset["State"] == state, "District"].dropna()
    ):
        return jsonify({"error": "District not found"}), 404
    try:
        return jsonify(district_prediction(state, district))
    except (ValueError, FileNotFoundError) as exc:
        return jsonify({"error": str(exc)}), 503


def build_state_predictions(state):
    if state in state_prediction_cache:
        return state_prediction_cache[state]

    with state_prediction_locks[state]:
        if state in state_prediction_cache:
            return state_prediction_cache[state]
        state_history = dataset.loc[dataset["State"] == state].copy()
        history = engineer_drought_features(state_history)
        latest_rows = history.groupby("District", sort=False).tail(1)
        origin_rows = history.groupby("District", sort=False).tail(2).groupby(
            "District",
            sort=False,
        ).head(1)
        origins = origin_rows.set_index("District", drop=False)
        results = []

        for _, latest in latest_rows.iterrows():
            district = latest["District"]
            latest_date = latest["DATE"].date()
            risk = classify_forecast(origins.loc[district], 0, latest_date)
            results.append(
                {
                    "district": district,
                    "prediction": {
                        "horizon": 0,
                        "date": latest["DATE"].date().isoformat(),
                        "risk": risk,
                        "color": RISK_COLORS[risk],
                        "values": {
                            parameter: float(latest[parameter])
                            for parameter in PARAMETERS
                        },
                    },
                }
            )
        results.sort(key=lambda item: item["district"])
        state_prediction_cache[state] = results
        return results


def warm_state_predictions():
    for state in STATES:
        try:
            build_state_predictions(state)
        except (ValueError, FileNotFoundError):
            logger.exception("Could not warm predictions for %s", state)


@app.get("/api/predictions/state")
def state_predictions():
    state = request.args.get("state")
    if state not in STATES:
        return jsonify({"error": "Invalid state"}), 400
    try:
        return jsonify(build_state_predictions(state))
    except (ValueError, FileNotFoundError) as exc:
        return jsonify({"error": str(exc)}), 503


@app.get("/api/evaluation")
def evaluation():
    path = ROOT / "backend" / "dataset" / "model_evaluation.json"
    if not path.exists():
        return jsonify({"error": "Model evaluation report is not available"}), 503
    return jsonify(json.loads(path.read_text(encoding="utf-8")))


@app.get("/api/geojson")
def geojson():
    state = request.args.get("state")
    if state not in STATE_GEOJSON:
        return jsonify({"error": "Invalid state"}), 400
    try:
        return jsonify(load_geojson(state))
    except (requests.RequestException, ValueError) as exc:
        logger.error("Could not load %s district boundaries: %s", state, exc)
        return jsonify({"error": f"Could not load district boundaries for {state}"}), 502


@app.errorhandler(Exception)
def handle_unexpected_error(exc):
    logger.exception("Unhandled API error")
    return jsonify({"error": "The server could not complete this request"}), 500


@app.post("/api/advisory")
def advisory():
    payload = request.get_json(silent=True) or {}
    risk = payload.get("risk", "Low")
    if risk not in RISK_COLORS:
        return jsonify({"error": "risk must be Low, Moderate, or High"}), 400

    rainfall = payload.get("rainfall")
    soil = payload.get("soil")
    state = payload.get("state")
    district = payload.get("district")
    raw_horizon = payload.get("horizon", 0)
    if isinstance(raw_horizon, bool) or not (
        isinstance(raw_horizon, int)
        or isinstance(raw_horizon, str) and raw_horizon.strip().isdigit()
    ):
        return jsonify({"error": "horizon must be 0, 7, 15, 30, or 60"}), 400
    horizon = int(raw_horizon)
    if horizon not in HORIZONS:
        return jsonify({"error": "horizon must be 0, 7, 15, 30, or 60"}), 400
    for field, value in (("rainfall", rainfall), ("soil", soil)):
        if value is not None:
            try:
                valid_number = math.isfinite(float(value))
            except (TypeError, ValueError):
                valid_number = False
            if not valid_number:
                return jsonify({"error": f"{field} must be a finite number or null"}), 400
    if state is not None and state not in STATES:
        return jsonify({"error": "Invalid state"}), 400
    if district is not None and (
        state is None
        or district not in set(
            dataset.loc[dataset["State"] == state, "District"].dropna()
        )
    ):
        return jsonify({"error": "District does not belong to the selected state"}), 404
    advice_date = date.today() + timedelta(days=horizon)
    month = advice_date.month
    season = (
        "Kharif" if 6 <= month <= 10
        else "Rabi" if month in (11, 12, 1, 2, 3)
        else "Zaid"
    )
    period = "Present Day" if horizon == 0 else f"After {horizon} Days"

    guidance = ADVISORY_CONTENT[risk]

    observed_rain = (
        f"{float(rainfall):.2f} mm"
        if isinstance(rainfall, (int, float))
        else "not available"
    )
    observed_soil = (
        f"{float(soil):.2f}"
        if isinstance(soil, (int, float))
        else "not available"
    )
    rainfall_description = (
        "Latest daily rainfall"
        if horizon == 0
        else "Predicted daily rainfall"
    )
    return jsonify(
        {
            "risk": risk,
            "horizon": horizon,
            "period": period,
            "state": state,
            "district": district,
            "season": season,
            "risk_description": guidance["description"],
            "recommendations": guidance["recommendations"],
            "summary": (
                f"{period} advisory for {district or 'this district'}, {state or 'India'}, "
                f"during {season}. {rainfall_description}: {observed_rain}; root-zone wetness: "
                f"{observed_soil}. Check locally applicable crop guidance with your district "
                "agriculture office or state agricultural university."
            ),
        }
    )


def startup_refresh_and_warm():
    global dataset
    try:
        from data_collection.incremental_update import refresh_dataset_to_today

        updated_date = refresh_dataset_to_today()
        if updated_date is not None:
            current_max = dataset["DATE"].max().date()
            if updated_date > current_max:
                dataset = load_dataset()
                prediction_cache.clear()
                state_prediction_cache.clear()
    except Exception:
        logger.exception("Incremental dataset refresh failed; continuing with existing dataset.")
    warm_state_predictions()


if __name__ == "__main__":
    if os.environ.get("WERKZEUG_RUN_MAIN") == "true":
        threading.Thread(target=startup_refresh_and_warm, daemon=True).start()
    app.run(host="127.0.0.1", port=5000, debug=True)
