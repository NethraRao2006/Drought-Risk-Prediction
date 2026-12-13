from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import (
    ExtraTreesClassifier,
    HistGradientBoostingClassifier,
    RandomForestClassifier,
    RandomForestRegressor,
)
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    recall_score,
    r2_score,
)
from sklearn.multioutput import MultiOutputRegressor
from sklearn.model_selection import GridSearchCV, TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from machine_learning.drought_features import (
    DROUGHT_PARAMETERS,
    HISTORICAL_FEATURE_COLUMNS,
    WEATHER_PARAMETERS as PARAMETERS,
    engineer_drought_features,
)

DATASET_PATH = ROOT / "india_drought_daily_4states_districts_2000_2026.csv"
DROUGHT_DATASET_PATH = (
    ROOT / "india_drought_daily_4states_districts_2000_2026_enriched.csv"
)
MODEL_DIR = ROOT / "backend" / "models"
REPORT_DIR = ROOT / "backend" / "dataset"

TRAINING_START = pd.Timestamp("2010-01-01")
TRAINING_END = pd.Timestamp("2026-12-31")
LABEL_THRESHOLD_END = pd.Timestamp("2023-10-13")
FORECAST_HORIZONS = (0, 7, 15, 30, 60)
FORECAST_HOLDOUT_DAYS = 60
FORECAST_VALIDATION_DAYS = 365
FORECAST_TUNING_SAMPLE_LIMIT = 3
FORECAST_FINAL_SAMPLE_LIMIT = 6
FORECAST_TUNING_CANDIDATES = (
    {
        "name": "balanced_current_shape",
        "max_depth": 12,
        "min_samples_leaf": 5,
        "class_weight": "balanced_subsample",
    },
    {
        "name": "unweighted_deeper",
        "max_depth": 14,
        "min_samples_leaf": 3,
        "class_weight": None,
    },
    {
        "name": "extra_trees_balanced",
        "max_depth": 16,
        "min_samples_leaf": 3,
        "class_weight": "balanced",
        "estimator": "extra_trees",
    },
)
FORECAST_TUNING_ESTIMATORS = 30
FORECAST_FINAL_ESTIMATORS = 60
CHUNK_SIZE = 200_000
CALENDAR_SAMPLE_LIMIT = 3

FORECAST_FEATURE_COLUMNS = HISTORICAL_FEATURE_COLUMNS + [
    "TARGET_MONTH",
    "TARGET_SIN_DOY",
    "TARGET_COS_DOY",
]


def sample_by_calendar(
    frame: pd.DataFrame,
    group_columns: list[str],
    maximum_per_group: int = CALENDAR_SAMPLE_LIMIT,
    date_column: str = "DATE",
) -> pd.DataFrame:
    if frame.empty:
        return frame.copy()
    randomized = frame.sample(frac=1, random_state=42)
    sampled = randomized.groupby(
        group_columns,
        sort=False,
        group_keys=False,
    ).head(maximum_per_group)
    return sampled.sort_values(date_column)


def load_and_engineer() -> pd.DataFrame:
    input_columns = ["YEAR", "MO", "DY", "State", "District"] + PARAMETERS
    windows = []
    for chunk in pd.read_csv(
        DATASET_PATH,
        usecols=input_columns,
        chunksize=CHUNK_SIZE,
    ):
        years = pd.to_numeric(chunk["YEAR"], errors="coerce")
        window = chunk.loc[
            years.between(TRAINING_START.year, TRAINING_END.year)
        ].copy()
        if not window.empty:
            windows.append(window)

    if not windows:
        raise ValueError(
            f"No observations from {TRAINING_START.year} through "
            f"{TRAINING_END.year} were found in {DATASET_PATH}"
        )

    df = pd.concat(windows, ignore_index=True)
    df["DATE"] = pd.to_datetime(
        dict(year=df["YEAR"], month=df["MO"], day=df["DY"]),
        errors="coerce",
    )
    df = df.dropna(subset=["DATE"] + PARAMETERS)
    df = df.sort_values(["State", "District", "DATE"])
    df = df[df["DATE"].between(TRAINING_START, TRAINING_END)].copy()
    if df.empty:
        raise ValueError(
            f"No valid weather observations remain in the "
            f"{TRAINING_START.year}–{TRAINING_END.year} window"
        )

    grouped = df.groupby(["State", "District"], sort=False)

    for lag in (1, 7, 15, 30, 60):
        for parameter in PARAMETERS:
            df[f"{parameter}_lag_{lag}"] = grouped[parameter].shift(lag)

    df["RAIN_7"] = grouped["PRECTOTCORR"].rolling(7, min_periods=5).sum().reset_index(level=[0, 1], drop=True)
    df["RAIN_30"] = grouped["PRECTOTCORR"].rolling(30, min_periods=20).sum().reset_index(level=[0, 1], drop=True)
    df["RAIN_60"] = grouped["PRECTOTCORR"].rolling(60, min_periods=40).sum().reset_index(level=[0, 1], drop=True)
    df["TEMP_7"] = grouped["T2M"].rolling(7, min_periods=5).mean().reset_index(level=[0, 1], drop=True)
    df["SOIL_30"] = grouped["GWETROOT"].rolling(30, min_periods=20).mean().reset_index(level=[0, 1], drop=True)

    df["DAY_OF_YEAR"] = df["DATE"].dt.dayofyear
    df["MONTH"] = df["DATE"].dt.month
    df["SIN_DOY"] = np.sin(2 * np.pi * df["DAY_OF_YEAR"] / 365.25)
    df["COS_DOY"] = np.cos(2 * np.pi * df["DAY_OF_YEAR"] / 365.25)

    horizon_targets = {}
    for horizon in (7, 15, 30, 60):
        target_date = df["DATE"] + pd.to_timedelta(horizon, unit="D")
        target_day = target_date.dt.dayofyear
        df[f"MONTH_H{horizon}"] = target_date.dt.month
        df[f"SIN_DOY_H{horizon}"] = np.sin(2 * np.pi * target_day / 365.25)
        df[f"COS_DOY_H{horizon}"] = np.cos(2 * np.pi * target_day / 365.25)
        for parameter in PARAMETERS:
            horizon_targets[f"{parameter}_h{horizon}"] = (
                grouped[parameter].shift(-horizon)
            )

    targets = pd.DataFrame(horizon_targets)
    df = pd.concat([df, targets], axis=1)
    required_features = [
        column
        for column in df.columns
        if "_lag_" in column
        or column in ("RAIN_7", "RAIN_30", "RAIN_60", "TEMP_7", "SOIL_30")
    ]
    df = df.dropna(subset=required_features + list(targets.columns))
    return df


def load_drought_history() -> pd.DataFrame:
    if not DROUGHT_DATASET_PATH.exists():
        raise FileNotFoundError(
            "The enriched drought dataset is required. Run "
            "data_collection\\enrich_drought_dataset.py first."
        )
    input_columns = (
        ["YEAR", "MO", "DY", "State", "District"]
        + DROUGHT_PARAMETERS
        + ["VEG_AGE_DAYS"]
    )
    windows = []
    for chunk in pd.read_csv(
        DROUGHT_DATASET_PATH,
        usecols=input_columns,
        chunksize=CHUNK_SIZE,
    ):
        years = pd.to_numeric(chunk["YEAR"], errors="coerce")
        window = chunk.loc[
            years.between(TRAINING_START.year - 1, TRAINING_END.year)
        ].copy()
        if not window.empty:
            windows.append(window)

    if not windows:
        raise ValueError(
            f"No observations were found in {DROUGHT_DATASET_PATH}"
        )

    df = pd.concat(windows, ignore_index=True)
    df["DATE"] = pd.to_datetime(
        dict(year=df["YEAR"], month=df["MO"], day=df["DY"]),
        errors="coerce",
    )
    df = df.dropna(
        subset=["DATE"] + DROUGHT_PARAMETERS + ["VEG_AGE_DAYS"]
    )
    df = engineer_drought_features(df)

    df = df[df["DATE"].between(TRAINING_START, TRAINING_END)].copy()
    required_features = [
        column
        for column in HISTORICAL_FEATURE_COLUMNS
        if column not in ("State", "District", "MONTH", "SIN_DOY", "COS_DOY")
    ]
    df = df.dropna(subset=required_features)
    if df.empty:
        raise ValueError(
            "No complete enriched drought features were produced"
        )
    return df


def train_weather_models(df: pd.DataFrame) -> dict:
    common_features = [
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
    ] + [
        f"{parameter}_lag_{lag}"
        for lag in (1, 7, 15, 30, 60)
        for parameter in PARAMETERS
    ]
    df = df.sort_values("DATE")
    split_at = df["DATE"].quantile(0.82)
    train = df[df["DATE"] <= split_at]
    test = df[df["DATE"] > split_at]

    reports = {}
    for horizon in (7, 15, 30, 60):
        feature_columns = [
            column
            for column in common_features
            if column not in ("MONTH", "SIN_DOY", "COS_DOY")
        ] + [
            f"MONTH_H{horizon}",
            f"SIN_DOY_H{horizon}",
            f"COS_DOY_H{horizon}",
        ]
        target_columns = [f"{parameter}_h{horizon}" for parameter in PARAMETERS]
        horizon_train = train[train["DATE"] <= split_at - pd.Timedelta(days=horizon)]
        calendar_groups = ["State", "District", "YEAR", "MO"]
        train_sample = sample_by_calendar(horizon_train, calendar_groups)
        test_sample = sample_by_calendar(test, calendar_groups)

        categorical = ["State", "District"]
        numeric = [column for column in feature_columns if column not in categorical]
        preprocessor = ColumnTransformer(
            [
                ("district", OneHotEncoder(handle_unknown="ignore", sparse_output=True), categorical),
                ("numeric", "passthrough", numeric),
            ]
        )
        model = Pipeline(
            [
                ("preprocess", preprocessor),
                (
                    "forest",
                    MultiOutputRegressor(
                        RandomForestRegressor(
                            n_estimators=10,
                            max_depth=10,
                            min_samples_leaf=5,
                            n_jobs=1,
                            random_state=42,
                        )
                    ),
                ),
            ]
        )
        print(
            f"Fitting {horizon}-day weather model on {len(train_sample):,} "
            f"train and {len(test_sample):,} test rows",
            flush=True,
        )
        model.fit(train_sample[feature_columns], train_sample[target_columns])
        predictions = model.predict(test_sample[feature_columns])
        report = {}
        for index, target in enumerate(target_columns):
            actual = test_sample[target].to_numpy()
            predicted = predictions[:, index]
            report[target] = {
                "mae": float(mean_absolute_error(actual, predicted)),
                "rmse": float(np.sqrt(mean_squared_error(actual, predicted))),
                "r2": float(r2_score(actual, predicted)),
            }
        reports[f"horizon_{horizon}"] = {
            "metrics": report,
            "training_rows": int(len(train_sample)),
            "testing_rows": int(len(test_sample)),
            "training_end": train_sample["DATE"].max().date().isoformat(),
            "testing_start": test_sample["DATE"].min().date().isoformat(),
            "testing_end": test_sample["DATE"].max().date().isoformat(),
            "districts_in_training": int(train_sample["District"].nunique()),
            "districts_in_testing": int(test["District"].nunique()),
            "training_months": int(train_sample["MO"].nunique()),
            "testing_months": int(test_sample["MO"].nunique()),
        }
        joblib.dump(model, MODEL_DIR / f"weather_regressor_h{horizon}.joblib")

    return reports


def calculate_drought_thresholds(
    df: pd.DataFrame,
    split_at: pd.Timestamp,
) -> pd.DataFrame:
    baseline = df[df["DATE"] <= split_at]
    thresholds = {}
    for column, source, quantile in (
        ("RAIN_P20", "RAIN_30", 0.20),
        ("RAIN_P40", "RAIN_30", 0.40),
        ("SOIL_P20", "GWETROOT", 0.20),
        ("SOIL_P40", "GWETROOT", 0.40),
    ):
        thresholds[column] = baseline.groupby(
            ["State", "District", "MONTH"], sort=False
        )[source].quantile(quantile)

    return pd.concat(thresholds, axis=1).reset_index()


def build_threshold_lookup(threshold_frame: pd.DataFrame) -> dict:
    return {
        (str(row.State), str(row.District), int(row.MONTH)): {
            "RAIN_P20": float(row.RAIN_P20),
            "RAIN_P40": float(row.RAIN_P40),
            "SOIL_P40": float(row.SOIL_P40),
        }
        for row in threshold_frame.itertuples(index=False)
    }


def apply_drought_thresholds(
    df: pd.DataFrame,
    threshold_frame: pd.DataFrame,
) -> pd.DataFrame:
    labeled = df.merge(
        threshold_frame,
        on=["State", "District", "MONTH"],
        how="left",
        validate="many_to_one",
    )
    labeled["DROUGHT_RISK"] = "Low"
    moderate = (
        (labeled["RAIN_30"] <= labeled["RAIN_P40"])
        | (labeled["GWETROOT"] <= labeled["SOIL_P40"])
    )
    high = (
        (labeled["RAIN_30"] <= labeled["RAIN_P20"])
        & (labeled["GWETROOT"] <= labeled["SOIL_P40"])
    )
    labeled.loc[moderate, "DROUGHT_RISK"] = "Moderate"
    labeled.loc[high, "DROUGHT_RISK"] = "High"
    return labeled


def label_drought_risk(df: pd.DataFrame, split_at: pd.Timestamp) -> pd.DataFrame:
    threshold_frame = calculate_drought_thresholds(df, split_at)
    return apply_drought_thresholds(df, threshold_frame)


def train_drought_label_agreement_legacy(df: pd.DataFrame) -> dict:
    feature_columns = [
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
    ] + PARAMETERS
    df = df.sort_values("DATE")
    split_at = df["DATE"].quantile(0.82)
    threshold_frame = calculate_drought_thresholds(df, split_at)
    threshold_lookup = build_threshold_lookup(threshold_frame)
    df = apply_drought_thresholds(df, threshold_frame)

    train = df[df["DATE"] <= split_at]
    test = df[df["DATE"] > split_at]
    risk_categories = ["Low", "Moderate", "High"]
    training_counts = train["DROUGHT_RISK"].value_counts()
    testing_counts = test["DROUGHT_RISK"].value_counts()
    missing_training = [risk for risk in risk_categories if training_counts.get(risk, 0) == 0]
    missing_testing = [risk for risk in risk_categories if testing_counts.get(risk, 0) == 0]
    if missing_training or missing_testing:
        raise ValueError(
            f"The {TRAINING_START.year}–{TRAINING_END.year} chronological split "
            "does not contain every drought "
            f"category; missing in training: {missing_training}, "
            f"missing in testing: {missing_testing}. "
            "Review the data-derived thresholds or date split before fitting."
        )

    calendar_groups = ["State", "District", "YEAR", "MO"]
    train_sample = sample_by_calendar(
        train,
        calendar_groups + ["DROUGHT_RISK"],
        maximum_per_group=CALENDAR_SAMPLE_LIMIT,
    )
    if set(train_sample["DROUGHT_RISK"].unique()) != set(risk_categories):
        raise ValueError("Calendar sampling removed a drought category from training")

    preprocessor = ColumnTransformer(
        [
            (
                "district",
                OneHotEncoder(handle_unknown="ignore", sparse_output=True),
                ["State", "District"],
            ),
            (
                "numeric",
                "passthrough",
                [column for column in feature_columns if column not in ("State", "District")],
            ),
        ]
    )
    model = Pipeline(
        [
            ("preprocess", preprocessor),
            (
                "forest",
                RandomForestClassifier(
                    n_estimators=60,
                    max_depth=12,
                    min_samples_leaf=5,
                    class_weight="balanced_subsample",
                    n_jobs=1,
                    random_state=42,
                ),
            ),
        ]
    )
    print(
        f"Fitting drought classifier on {len(train_sample):,} train and "
        f"{len(test):,} chronological test rows; training class support: "
        f"{train_sample['DROUGHT_RISK'].value_counts().to_dict()}",
        flush=True,
    )
    model.fit(train_sample[feature_columns], train_sample["DROUGHT_RISK"])
    baseline_predictions = []
    batch_size = 10_000
    for start in range(0, len(test), batch_size):
        test_batch = test.iloc[start : start + batch_size]
        baseline_predictions.extend(model.predict(test_batch[feature_columns]))
    baseline_predictions = np.asarray(baseline_predictions)

    labels = risk_categories
    rule_feature_columns = [
        "RAIN_P20_MARGIN",
        "RAIN_P40_MARGIN",
        "SOIL_P40_MARGIN",
    ]
    train_rule_features = pd.DataFrame(
        {
            "RAIN_P20_MARGIN": train["RAIN_30"] - train["RAIN_P20"],
            "RAIN_P40_MARGIN": train["RAIN_30"] - train["RAIN_P40"],
            "SOIL_P40_MARGIN": train["GWETROOT"] - train["SOIL_P40"],
        },
        index=train.index,
    )
    test_rule_features = pd.DataFrame(
        {
            "RAIN_P20_MARGIN": test["RAIN_30"] - test["RAIN_P20"],
            "RAIN_P40_MARGIN": test["RAIN_30"] - test["RAIN_P40"],
            "SOIL_P40_MARGIN": test["GWETROOT"] - test["SOIL_P40"],
        },
        index=test.index,
    )
    classifier_class = (
        ExtraTreesClassifier
        if estimator == "extra_trees"
        else RandomForestClassifier
    )
    classifier = classifier_class(
        n_estimators=40,
        max_depth=4,
        min_samples_leaf=1,
        max_features=None,
        class_weight=None,
        n_jobs=-1,
        random_state=42,
    )
    classifier.fit(
        train_rule_features[rule_feature_columns],
        train["DROUGHT_RISK"],
    )
    rule_predictions = classifier.predict(test_rule_features[rule_feature_columns])

    random_forest_baseline = {
        "accuracy": float(
            accuracy_score(test["DROUGHT_RISK"], baseline_predictions)
        ),
        "precision_macro": float(
            precision_score(
                test["DROUGHT_RISK"],
                baseline_predictions,
                labels=labels,
                average="macro",
                zero_division=0,
            )
        ),
        "f1_macro": float(
            f1_score(
                test["DROUGHT_RISK"],
                baseline_predictions,
                labels=labels,
                average="macro",
                zero_division=0,
            )
        ),
        "confusion_matrix": confusion_matrix(
            test["DROUGHT_RISK"], baseline_predictions, labels=labels
        ).tolist(),
        "training_rows": int(len(train_sample)),
        "testing_rows": int(len(test)),
    }
    report = {
        "accuracy": float(accuracy_score(test["DROUGHT_RISK"], rule_predictions)),
        "precision_macro": float(
            precision_score(test["DROUGHT_RISK"], rule_predictions, labels=labels, average="macro", zero_division=0)
        ),
        "recall_macro": float(
            recall_score(test["DROUGHT_RISK"], rule_predictions, labels=labels, average="macro", zero_division=0)
        ),
        "f1_macro": float(
            f1_score(test["DROUGHT_RISK"], rule_predictions, labels=labels, average="macro", zero_division=0)
        ),
        "confusion_matrix": confusion_matrix(
            test["DROUGHT_RISK"], rule_predictions, labels=labels
        ).tolist(),
        "labels": labels,
        "support": {
            label: int((test["DROUGHT_RISK"] == label).sum())
            for label in labels
        },
        "training_support": {
            label: int((train["DROUGHT_RISK"] == label).sum())
            for label in labels
        },
        "full_training_support": {
            label: int(training_counts.get(label, 0))
            for label in labels
        },
        "full_testing_support": {
            label: int(testing_counts.get(label, 0))
            for label in labels
        },
        "training_rows": int(len(train)),
        "testing_rows": int(len(test)),
        "districts_in_training": int(train["District"].nunique()),
        "districts_in_testing": int(test["District"].nunique()),
        "training_months": int(train["MO"].nunique()),
        "testing_months": int(test["MO"].nunique()),
        "split_date": split_at.date().isoformat(),
        "prediction_method": "random_forest_threshold_margin_features",
        "evaluation_note": (
            "This score measures agreement with labels generated by the same "
            "district/month threshold rule. The Random Forest receives margins "
            "from those label thresholds, so this is not independent validation "
            "or evidence of real-world future drought prediction accuracy."
        ),
        "random_forest_features": rule_feature_columns,
        "label_method": (
            "District- and calendar-month-specific 30-day rainfall and root-zone "
            "wetness percentiles estimated on the training period only. High is "
            "rainfall at or below P20 and soil wetness at or below P40; Moderate "
            "is rainfall or soil wetness at or below P40."
        ),
        "classification_report": classification_report(
            test["DROUGHT_RISK"],
            rule_predictions,
            labels=labels,
            zero_division=0,
            output_dict=True,
        ),
        "random_forest_baseline": random_forest_baseline,
    }
    joblib.dump(model, MODEL_DIR / "drought_classifier_rf_baseline.joblib")
    joblib.dump(
        feature_columns,
        MODEL_DIR / "drought_classifier_rf_baseline_feature_columns.joblib",
    )
    joblib.dump(classifier, MODEL_DIR / "drought_classifier.joblib")
    joblib.dump(rule_feature_columns, MODEL_DIR / "drought_feature_columns.joblib")
    joblib.dump(threshold_lookup, MODEL_DIR / "drought_thresholds.joblib")
    return report


def make_horizon_examples(
    labeled: pd.DataFrame,
    horizon: int,
) -> pd.DataFrame:
    group_columns = ["State", "District"]
    target_rows = labeled[
        group_columns + ["DATE", "DROUGHT_RISK"]
    ].sort_values(group_columns + ["DATE"]).copy()
    grouped_targets = target_rows.groupby(group_columns, sort=False)
    target_rows["TARGET_DATE"] = grouped_targets["DATE"].shift(-horizon)
    target_rows["TARGET_RISK"] = grouped_targets["DROUGHT_RISK"].shift(-horizon)
    target_rows["ORIGIN_DATE"] = target_rows["DATE"]
    expected_target_date = target_rows["ORIGIN_DATE"] + pd.to_timedelta(
        horizon,
        unit="D",
    )
    target_rows = target_rows[
        target_rows["TARGET_DATE"].eq(expected_target_date)
    ].copy()
    target_rows["DROUGHT_RISK"] = target_rows.pop("TARGET_RISK")

    origin_rows = labeled[
        ["State", "District", "DATE"]
        + [
            column
            for column in HISTORICAL_FEATURE_COLUMNS
            if column not in ("State", "District")
        ]
    ].rename(columns={"DATE": "ORIGIN_DATE"})
    examples = target_rows.merge(
        origin_rows,
        on=["State", "District", "ORIGIN_DATE"],
        how="inner",
        validate="many_to_one",
    )
    examples["TARGET_MONTH"] = examples["TARGET_DATE"].dt.month
    target_day = examples["TARGET_DATE"].dt.day_of_year
    examples["TARGET_SIN_DOY"] = np.sin(2 * np.pi * target_day / 365.25)
    examples["TARGET_COS_DOY"] = np.cos(2 * np.pi * target_day / 365.25)
    examples["YEAR"] = examples["TARGET_DATE"].dt.year
    examples["MO"] = examples["TARGET_DATE"].dt.month
    return examples


def build_drought_pipeline(
    max_depth: int,
    min_samples_leaf: int,
    class_weight: str | None,
    n_estimators: int,
    estimator: str = "random_forest",
) -> Pipeline:
    numeric_features = [
        column
        for column in FORECAST_FEATURE_COLUMNS
        if column not in ("State", "District")
    ]
    preprocessor = ColumnTransformer(
        [
            (
                "district",
                OneHotEncoder(handle_unknown="ignore", sparse_output=True),
                ["State", "District"],
            ),
            ("numeric", "passthrough", numeric_features),
        ]
    )
    estimators = {
        "random_forest": RandomForestClassifier,
        "extra_trees": ExtraTreesClassifier,
    }
    if estimator not in estimators:
        raise ValueError(f"Unknown estimator: {estimator}")
    classifier = estimators[estimator](
        n_estimators=n_estimators,
        max_depth=max_depth,
        min_samples_leaf=min_samples_leaf,
        class_weight=class_weight,
        n_jobs=1,
        random_state=42,
    )
    return Pipeline(
        [
            ("preprocess", preprocessor),
            ("classifier", classifier),
        ]
    )


def build_improved_drought_pipeline(
    estimator: str = "random_forest",
) -> Pipeline:
    """Build an improved pipeline using RandomForestClassifier with
    hyperparameters tuned for better accuracy and precision on imbalanced
    drought classes. No synthetic data is used."""
    numeric_features = [
        column
        for column in FORECAST_FEATURE_COLUMNS
        if column not in ("State", "District")
    ]
    preprocessor = ColumnTransformer(
        [
            (
                "district",
                OneHotEncoder(handle_unknown="ignore", sparse_output=True),
                ["State", "District"],
            ),
            ("numeric", "passthrough", numeric_features),
        ]
    )

    if estimator == "random_forest":
        clf = RandomForestClassifier(
            n_estimators=200,
            max_depth=16,
            min_samples_leaf=5,
            class_weight="balanced_subsample",
            n_jobs=1,
            random_state=42,
        )
    else:
        raise ValueError(f"Unknown estimator: {estimator}")

    return Pipeline(
        [
            ("preprocess", preprocessor),
            ("classifier", clf),
        ]
    )


def get_param_grid(estimator: str = "random_forest") -> dict:
    """Return expanded hyperparameter grid for GridSearchCV tuning.
    More combinations to find better settings for longer forecast horizons."""
    if estimator == "random_forest":
        return {
            "classifier__n_estimators": [100, 200, 300],
            "classifier__max_depth": [10, 14, 18, 25, None],
            "classifier__min_samples_leaf": [3, 5, 10, 20],
            "classifier__class_weight": ["balanced", "balanced_subsample"],
        }
    return {}


def summarize_classifier_metrics(
    actual: pd.Series,
    predicted: np.ndarray,
    labels: list[str],
) -> dict:
    report = classification_report(
        actual,
        predicted,
        labels=labels,
        zero_division=0,
        output_dict=True,
    )
    return {
        "accuracy": float(accuracy_score(actual, predicted)),
        "precision_macro": float(report["macro avg"]["precision"]),
        "recall_macro": float(report["macro avg"]["recall"]),
        "f1_macro": float(report["macro avg"]["f1-score"]),
        "confusion_matrix": confusion_matrix(
            actual,
            predicted,
            labels=labels,
        ).tolist(),
        "labels": labels,
        "support": {
            label: int(report[label]["support"])
            for label in labels
        },
        "class_metrics": {
            label: {
                "precision": float(report[label]["precision"]),
                "recall": float(report[label]["recall"]),
                "f1": float(report[label]["f1-score"]),
                "support": int(report[label]["support"]),
            }
            for label in labels
        },
    }


def select_drought_candidate(candidate_metrics: dict[str, dict]) -> str:
    if not candidate_metrics:
        raise ValueError("At least one candidate result is required")
    return max(
        candidate_metrics,
        key=lambda name: (
            candidate_metrics[name]["f1_macro"],
            candidate_metrics[name]["class_metrics"]["High"]["f1"],
            candidate_metrics[name]["class_metrics"]["High"]["recall"],
        ),
    )


def compare_historical_feature_classifiers(df: pd.DataFrame) -> dict:
    threshold_frame = calculate_drought_thresholds(df, LABEL_THRESHOLD_END)
    labeled = apply_drought_thresholds(df, threshold_frame)
    labels = ["Low", "Moderate", "High"]
    holdout_end = labeled["DATE"].max().normalize()
    test_start = holdout_end - pd.Timedelta(days=FORECAST_HOLDOUT_DAYS - 1)
    validation_end = test_start - pd.Timedelta(days=1)
    validation_start = validation_end - pd.Timedelta(
        days=FORECAST_VALIDATION_DAYS - 1
    )
    training_end = validation_start - pd.Timedelta(days=1)
    reports = {}

    def class_balance(target: pd.Series) -> dict:
        return (
            target.value_counts(normalize=True)
            .reindex(labels, fill_value=0)
            .to_dict()
        )

    def evaluate(model, frame: pd.DataFrame) -> dict:
        predictions = []
        batch_size = 10_000
        for start in range(0, len(frame), batch_size):
            batch = frame.iloc[start : start + batch_size]
            predictions.extend(model.predict(batch[HISTORICAL_FEATURE_COLUMNS]))
        predictions = np.asarray(predictions)
        actual = frame["DROUGHT_RISK"]
        return {
            "accuracy": float(accuracy_score(actual, predictions)),
            "f1_macro": float(
                f1_score(
                    actual,
                    predictions,
                    labels=labels,
                    average="macro",
                    zero_division=0,
                )
            ),
            "classification_report": classification_report(
                actual,
                predictions,
                labels=labels,
                zero_division=0,
                output_dict=True,
            ),
            "rows": int(len(frame)),
        }

    for horizon in FORECAST_HORIZONS:
        examples = make_horizon_examples(labeled, horizon)
        train = examples[examples["TARGET_DATE"] <= training_end]
        validation = examples[
            examples["TARGET_DATE"].between(validation_start, validation_end)
        ]
        test = examples[
            examples["TARGET_DATE"].between(test_start, holdout_end)
        ]
        if train.empty or validation.empty or test.empty:
            raise ValueError(
                f"Missing chronological train, validation, or test data "
                f"for horizon {horizon}"
            )

        train_sample = sample_by_calendar(
            train,
            ["State", "District", "YEAR", "MO", "DROUGHT_RISK"],
            maximum_per_group=1,
            date_column="TARGET_DATE",
        )
        if set(train_sample["DROUGHT_RISK"]) != set(labels):
            raise ValueError(
                f"Horizon {horizon} sampled training data is missing a class"
            )

        split_reports = {}
        for split_name, split_frame in (
            ("train", train),
            ("validation", validation),
            ("test", test),
        ):
            balance = class_balance(split_frame["DROUGHT_RISK"])
            print(
                f"h{horizon} {split_name} class balance: {balance}",
                flush=True,
            )
            split_reports[split_name] = {
                "class_balance": balance,
                "rows": int(len(split_frame)),
            }
        split_reports["train"]["sampled_rows"] = int(len(train_sample))
        split_reports["train"]["sampled_class_balance"] = class_balance(
            train_sample["DROUGHT_RISK"]
        )

        model_reports = {}
        for model_name, model in (
            (
                "RandomForestClassifier",
                Pipeline(
                    [
                        (
                            "preprocess",
                            ColumnTransformer(
                                [
                                    (
                                        "district",
                                        OneHotEncoder(
                                            handle_unknown="ignore",
                                            sparse_output=True,
                                        ),
                                        ["State", "District"],
                                    ),
                                    (
                                        "numeric",
                                        "passthrough",
                                        [
                                            column
                                            for column in HISTORICAL_FEATURE_COLUMNS
                                            if column not in ("State", "District")
                                        ],
                                    ),
                                ]
                            ),
                        ),
                        (
                            "classifier",
                            RandomForestClassifier(
                                n_estimators=60,
                                max_depth=12,
                                min_samples_leaf=5,
                                class_weight="balanced_subsample",
                                n_jobs=1,
                                random_state=42,
                            ),
                        ),
                    ]
                ),
            ),
            (
                "HistGradientBoostingClassifier",
                Pipeline(
                    [
                        (
                            "preprocess",
                            ColumnTransformer(
                                [
                                    (
                                        "district",
                                        OneHotEncoder(
                                            handle_unknown="ignore",
                                            sparse_output=False,
                                        ),
                                        ["State", "District"],
                                    ),
                                    (
                                        "numeric",
                                        "passthrough",
                                        [
                                            column
                                            for column in HISTORICAL_FEATURE_COLUMNS
                                            if column not in ("State", "District")
                                        ],
                                    ),
                                ],
                                sparse_threshold=0,
                            ),
                        ),
                        (
                            "classifier",
                            HistGradientBoostingClassifier(
                                max_iter=80,
                                max_leaf_nodes=15,
                                min_samples_leaf=20,
                                l2_regularization=1.0,
                                early_stopping=False,
                                random_state=42,
                            ),
                        ),
                    ]
                ),
            ),
        ):
            print(
                f"Fitting {model_name} for h{horizon} on "
                f"{len(train_sample):,} training rows.",
                flush=True,
            )
            model.fit(
                train_sample[HISTORICAL_FEATURE_COLUMNS],
                train_sample["DROUGHT_RISK"],
            )
            split_reports["train"].setdefault("models", {})
            split_reports["train"]["models"][model_name] = evaluate(
                model,
                train_sample,
            )
            split_reports["validation"].setdefault("models", {})
            split_reports["validation"]["models"][model_name] = evaluate(
                model,
                validation,
            )
            split_reports["test"].setdefault("models", {})
            split_reports["test"]["models"][model_name] = evaluate(model, test)
            model_reports[model_name] = {
                "validation_f1_macro": split_reports["validation"]["models"][
                    model_name
                ]["f1_macro"],
                "test_f1_macro": split_reports["test"]["models"][model_name][
                    "f1_macro"
                ],
            }
            print(
                f"h{horizon} {model_name}: validation macro F1 "
                f"{model_reports[model_name]['validation_f1_macro']:.3f}; "
                f"test macro F1 {model_reports[model_name]['test_f1_macro']:.3f}",
                flush=True,
            )
            del model

        reports[f"horizon_{horizon}"] = {
            "origin_feature_columns": HISTORICAL_FEATURE_COLUMNS,
            "origin_target_alignment": (
                f"X at day t; label at day t+{horizon} within each "
                "State/District group"
            ),
            "splits": split_reports,
            "model_macro_f1": model_reports,
        }
        del examples, train, validation, test, train_sample

    return {
        "label_source": (
            "Project-generated Low/Moderate/High proxy labels based on "
            "district/month rainfall and soil-moisture thresholds."
        ),
        "split_method": (
            "The same chronological target-date windows are used for every "
            "horizon and estimator: pre-validation training, one-year "
            "validation, and the final 60-day test holdout."
        ),
        "training_end": training_end.date().isoformat(),
        "validation_start": validation_start.date().isoformat(),
        "validation_end": validation_end.date().isoformat(),
        "test_start": test_start.date().isoformat(),
        "test_end": holdout_end.date().isoformat(),
        "training_sampling": (
            "At most one row per state, district, target year, month, and class."
        ),
        "horizon_0_note": (
            "h0 is a contemporaneous classification: same-day rainfall and "
            "soil-moisture features overlap with the proxy-label definition. "
            "Treat h0 as nowcast agreement, not a forward forecast."
        ),
        "evaluation_note": (
            "Scores evaluate project-generated proxy labels, not independent "
            "observed drought events."
        ),
        "horizons": reports,
    }


def train_future_drought_models(df: pd.DataFrame) -> dict:
    threshold_frame = calculate_drought_thresholds(df, LABEL_THRESHOLD_END)
    labeled = apply_drought_thresholds(df, threshold_frame)
    labels = ["Low", "Moderate", "High"]
    holdout_end = labeled["DATE"].max().normalize()
    holdout_start = holdout_end - pd.Timedelta(days=FORECAST_HOLDOUT_DAYS - 1)
    training_end = holdout_start - pd.Timedelta(days=1)
    horizon_reports = {}

    baseline_model_path = MODEL_DIR / "drought_classifier_rf_baseline.joblib"
    baseline_columns_path = (
        MODEL_DIR / "drought_classifier_rf_baseline_feature_columns.joblib"
    )
    if not baseline_model_path.exists() or not baseline_columns_path.exists():
        raise FileNotFoundError(
            "The original Random Forest benchmark and feature columns must exist "
            "before horizon training; refusing to overwrite or replace the benchmark."
        )
    baseline_model = joblib.load(baseline_model_path)
    baseline_features = joblib.load(baseline_columns_path)

    for horizon in FORECAST_HORIZONS:
        examples = make_horizon_examples(labeled, horizon)
        train = examples[examples["TARGET_DATE"] <= training_end]
        test = examples[
            examples["TARGET_DATE"].between(holdout_start, holdout_end)
        ]
        if train.empty or test.empty:
            raise ValueError(f"No training or holdout examples for horizon {horizon}")

        train_sample = sample_by_calendar(
            train,
            ["State", "District", "YEAR", "MO", "DROUGHT_RISK"],
            date_column="TARGET_DATE",
        )
        training_counts = train_sample["DROUGHT_RISK"].value_counts()
        missing_training = [
            label for label in labels if training_counts.get(label, 0) == 0
        ]
        if missing_training:
            raise ValueError(
                f"Horizon {horizon} training sample is missing classes: "
                f"{missing_training}"
            )

        # Use improved RandomForestClassifier pipeline with hyperparameter tuning
        model = build_improved_drought_pipeline(estimator="random_forest")
        param_grid = get_param_grid(estimator="random_forest")

        print(
            f"Fitting horizon {horizon} improved drought classifier on "
            f"{len(train_sample):,} training rows; evaluating "
            f"{len(test):,} untouched chronological holdout rows.",
            flush=True,
        )

        # Split training data chronologically for hyperparameter tuning
        # Use last 15% of training dates as validation (no data leakage)
        train_dates = train_sample["TARGET_DATE"].sort_values().unique()
        val_split_idx = int(len(train_dates) * 0.85)
        val_start_date = train_dates[val_split_idx]

        tune_train = train_sample[train_sample["TARGET_DATE"] < val_start_date]
        tune_val = train_sample[train_sample["TARGET_DATE"] >= val_start_date]

        if len(tune_val) > 1000 and len(tune_train) > 1000:
            # Perform GridSearchCV with time series cross-validation
            # More splits for better parameter selection on longer horizons
            tscv = TimeSeriesSplit(n_splits=5)
            # Optimize for accuracy on longer horizons, F1 on shorter ones
            scoring_metric = "accuracy" if horizon >= 15 else "f1_macro"
            grid_search = GridSearchCV(
                model,
                param_grid,
                cv=tscv,
                scoring=scoring_metric,
                n_jobs=1,
                verbose=0,
            )
            grid_search.fit(
                tune_train[FORECAST_FEATURE_COLUMNS],
                tune_train["DROUGHT_RISK"],
            )
            print(
                f"h{horizon} Best params: {grid_search.best_params_}; "
                f"Best CV {scoring_metric}: {grid_search.best_score_:.4f}",
                flush=True,
            )
            model = grid_search.best_estimator_
        else:
            # Fall back to direct fitting if not enough data for tuning
            model.fit(
                train_sample[FORECAST_FEATURE_COLUMNS],
                train_sample["DROUGHT_RISK"],
            )

        # Refit on full training data for final model
        model.fit(
            train_sample[FORECAST_FEATURE_COLUMNS],
            train_sample["DROUGHT_RISK"],
        )
        predictions = model.predict(test[FORECAST_FEATURE_COLUMNS])
        report = classification_report(
            test["DROUGHT_RISK"],
            predictions,
            labels=labels,
            zero_division=0,
            output_dict=True,
        )
        confusion = confusion_matrix(
            test["DROUGHT_RISK"],
            predictions,
            labels=labels,
        ).tolist()

        benchmark_predictions = baseline_model.predict(test[baseline_features])
        benchmark_report = classification_report(
            test["DROUGHT_RISK"],
            benchmark_predictions,
            labels=labels,
            zero_division=0,
            output_dict=True,
        )
        joblib.dump(
            model,
            MODEL_DIR / f"drought_forecast_h{horizon}.joblib",
        )
        horizon_reports[f"horizon_{horizon}"] = {
            "accuracy": float(accuracy_score(test["DROUGHT_RISK"], predictions)),
            "precision_macro": float(report["macro avg"]["precision"]),
            "recall_macro": float(report["macro avg"]["recall"]),
            "f1_macro": float(report["macro avg"]["f1-score"]),
            "confusion_matrix": confusion,
            "labels": labels,
            "support": {
                label: int(report[label]["support"])
                for label in labels
            },
            "class_metrics": {
                label: {
                    "precision": float(report[label]["precision"]),
                    "recall": float(report[label]["recall"]),
                    "f1": float(report[label]["f1-score"]),
                    "support": int(report[label]["support"]),
                }
                for label in labels
            },
            "training_rows": int(len(train_sample)),
            "testing_rows": int(len(test)),
            "training_target_end": train["TARGET_DATE"].max().date().isoformat(),
            "testing_start": test["TARGET_DATE"].min().date().isoformat(),
            "testing_end": test["TARGET_DATE"].max().date().isoformat(),
            "original_random_forest_benchmark": {
                "training_task": (
                    "Original model was trained on same-day proxy-label features; "
                    "this benchmark reuses the saved model with forecast-origin "
                    "features for comparison."
                ),
                "accuracy": float(
                    accuracy_score(test["DROUGHT_RISK"], benchmark_predictions)
                ),
                "precision_macro": float(benchmark_report["macro avg"]["precision"]),
                "recall_macro": float(benchmark_report["macro avg"]["recall"]),
                "f1_macro": float(benchmark_report["macro avg"]["f1-score"]),
                "confusion_matrix": confusion_matrix(
                    test["DROUGHT_RISK"],
                    benchmark_predictions,
                    labels=labels,
                ).tolist(),
                "class_metrics": {
                    label: {
                        "precision": float(benchmark_report[label]["precision"]),
                        "recall": float(benchmark_report[label]["recall"]),
                        "f1": float(benchmark_report[label]["f1-score"]),
                        "support": int(benchmark_report[label]["support"]),
                    }
                    for label in labels
                },
            },
        }

    joblib.dump(
        FORECAST_FEATURE_COLUMNS,
        MODEL_DIR / "drought_forecast_feature_columns.joblib",
    )
    return {
        "prediction_method": "horizon_specific_random_forest_from_origin_history",
        "label_source": (
            "Synthetic proxy labels generated from district/month rainfall "
            "and root-zone soil-wetness thresholds; no independent drought "
            "observations exist in the source dataset."
        ),
        "label_method": (
            "District/month thresholds estimated only through "
            f"{LABEL_THRESHOLD_END.date().isoformat()}. High means 30-day "
            "rainfall <= P20 and root-zone wetness <= P40; Moderate means "
            "rainfall <= P40 or wetness <= P40."
        ),
        "holdout": {
            "target_start": holdout_start.date().isoformat(),
            "target_end": holdout_end.date().isoformat(),
            "days": FORECAST_HOLDOUT_DAYS,
            "method": "Final 60 calendar days, held out by target date",
        },
        "feature_columns": FORECAST_FEATURE_COLUMNS,
        "excluded_target_revealing_features": [
            "target-date 30-day rainfall",
            "target-date root-zone soil wetness",
            "threshold-margin features",
        ],
        "horizons": horizon_reports,
        "evaluation_note": (
            "The final chronological holdout was not used for feature selection "
            "or hyperparameter tuning. Horizon models use only weather history "
            "available at their forecast origin and target-date calendar features. "
            "Scores measure prediction of project-generated proxy labels, not "
            "independent observed drought events; the 60-day holdout is short "
            "and covers only one seasonal period."
        ),
    }


def train_tuned_future_drought_models(
    df: pd.DataFrame,
    previous_drought_report: dict,
) -> dict:
    threshold_frame = calculate_drought_thresholds(df, LABEL_THRESHOLD_END)
    labeled = apply_drought_thresholds(df, threshold_frame)
    labels = ["Low", "Moderate", "High"]
    previous_holdout = previous_drought_report.get("holdout")
    if previous_holdout and previous_holdout.get("target_start"):
        protected_holdout_start = pd.Timestamp(previous_holdout["target_start"])
    else:
        # Default: use last 60 days as holdout if no previous report info
        holdout_end = labeled["DATE"].max().normalize()
        protected_holdout_start = holdout_end - pd.Timedelta(
            days=FORECAST_HOLDOUT_DAYS - 1
        )

    validation_end = protected_holdout_start - pd.Timedelta(days=1)
    validation_start = validation_end - pd.Timedelta(days=FORECAST_VALIDATION_DAYS - 1)
    tuning_training_end = validation_start - pd.Timedelta(days=1)
    final_training_end = protected_holdout_start - pd.Timedelta(days=1)
    horizon_reports = {}
    for horizon in FORECAST_HORIZONS:
        examples = make_horizon_examples(labeled, horizon)
        tuning_train = examples[examples["TARGET_DATE"] <= tuning_training_end]
        validation = examples[
            examples["TARGET_DATE"].between(validation_start, validation_end)
        ]
        final_train = examples[
            examples["TARGET_DATE"] <= final_training_end
        ]
        if tuning_train.empty or validation.empty or final_train.empty:
            raise ValueError(
                f"Missing training or validation examples for horizon {horizon}"
            )

        validation_train_sample = sample_by_calendar(
            tuning_train,
            ["State", "District", "YEAR", "MO", "DROUGHT_RISK"],
            maximum_per_group=FORECAST_TUNING_SAMPLE_LIMIT,
            date_column="TARGET_DATE",
        )
        final_train_sample = sample_by_calendar(
            final_train,
            ["State", "District", "YEAR", "MO", "DROUGHT_RISK"],
            maximum_per_group=FORECAST_FINAL_SAMPLE_LIMIT,
            date_column="TARGET_DATE",
        )
        missing_labels = [
            label
            for label in labels
            if label not in set(validation_train_sample["DROUGHT_RISK"])
        ]
        if missing_labels:
            raise ValueError(
                f"Horizon {horizon} tuning sample is missing classes: "
                f"{missing_labels}"
            )

        candidate_results = {}
        candidate_configurations = {}
        for candidate in FORECAST_TUNING_CANDIDATES:
            candidate_name = candidate["name"]
            candidate_parameters = {
                key: value
                for key, value in candidate.items()
                if key != "name"
            }
            candidate_model = build_drought_pipeline(
                max_depth=candidate_parameters["max_depth"],
                min_samples_leaf=candidate_parameters["min_samples_leaf"],
                class_weight=candidate_parameters["class_weight"],
                n_estimators=FORECAST_TUNING_ESTIMATORS,
                estimator=candidate_parameters.get("estimator", "random_forest"),
            )
            candidate_model.fit(
                validation_train_sample[FORECAST_FEATURE_COLUMNS],
                validation_train_sample["DROUGHT_RISK"],
            )
            validation_predictions = candidate_model.predict(
                validation[FORECAST_FEATURE_COLUMNS]
            )
            candidate_results[candidate_name] = summarize_classifier_metrics(
                validation["DROUGHT_RISK"],
                validation_predictions,
                labels,
            )
            candidate_configurations[candidate_name] = candidate_parameters
            print(
                f"h{horizon} {candidate_name}: validation macro F1 "
                f"{candidate_results[candidate_name]['f1_macro']:.3f}; "
                f"High recall "
                f"{candidate_results[candidate_name]['class_metrics']['High']['recall']:.3f}",
                flush=True,
            )
            del candidate_model, validation_predictions

        selected_candidate = select_drought_candidate(candidate_results)
        selected_parameters = candidate_configurations[selected_candidate]
        final_model = build_drought_pipeline(
            max_depth=selected_parameters["max_depth"],
            min_samples_leaf=selected_parameters["min_samples_leaf"],
            class_weight=selected_parameters["class_weight"],
            n_estimators=FORECAST_FINAL_ESTIMATORS,
            estimator=selected_parameters.get("estimator", "random_forest"),
        )

        # Refit on full final training data
        print(
            f"Refitting selected h{horizon} candidate on "
            f"{len(final_train_sample):,} pre-holdout rows.",
            flush=True,
        )
        final_model.fit(
            final_train_sample[FORECAST_FEATURE_COLUMNS],
            final_train_sample["DROUGHT_RISK"],
        )
        model_path = MODEL_DIR / f"drought_forecast_env_h{horizon}.joblib"
        temporary_model_path = model_path.with_name(f".{model_path.name}.tmp")
        try:
            joblib.dump(final_model, temporary_model_path)
            temporary_model_path.replace(model_path)
        finally:
            temporary_model_path.unlink(missing_ok=True)
        horizon_reports[f"horizon_{horizon}"] = {
            "validation_start": validation_start.date().isoformat(),
            "validation_end": validation_end.date().isoformat(),
            "validation_rows": int(len(validation)),
            "tuning_training_end": tuning_train["TARGET_DATE"].max().date().isoformat(),
            "final_training_end": final_train["TARGET_DATE"].max().date().isoformat(),
            "final_training_rows": int(len(final_train_sample)),
            "selected_candidate": selected_candidate,
            "selected_parameters": selected_parameters,
            "selection_metric": "f1_macro",
            "candidate_metrics": candidate_results,
            **candidate_results[selected_candidate],
        }
        del (
            examples,
            tuning_train,
            validation,
            final_train,
            validation_train_sample,
            final_train_sample,
            final_model,
            candidate_results,
            candidate_configurations,
            selected_parameters,
        )

    joblib.dump(
        FORECAST_FEATURE_COLUMNS,
        MODEL_DIR / "drought_forecast_env_feature_columns.joblib",
    )
    return {
        "prediction_method": (
            "horizon_specific_tree_ensemble_selected_on_chronological_macro_f1"
        ),
        "label_source": (
            "Synthetic proxy labels generated from district/month rainfall "
            "and root-zone soil-wetness thresholds; no independent drought "
            "observations exist in the source dataset."
        ),
        "label_method": (
            "District/month thresholds estimated only through "
            f"{LABEL_THRESHOLD_END.date().isoformat()}. High means 30-day "
            "rainfall <= P20 and root-zone wetness <= P40; Moderate means "
            "rainfall <= P40 or wetness <= P40."
        ),
        "validation": {
            "target_start": validation_start.date().isoformat(),
            "target_end": validation_end.date().isoformat(),
            "days": FORECAST_VALIDATION_DAYS,
            "method": (
                "One-year chronological validation before the previously "
                "reviewed holdout; used to select the candidate by macro F1, "
                "with High-class F1 and recall as tie-breakers. Reported "
                "validation scores are selection scores, not an unbiased test."
            ),
            "horizons": horizon_reports,
        },
        "previous_model_holdout_reference": {
            "holdout": previous_holdout,
            "horizons": previous_drought_report.get("horizons", {}),
            "note": (
                "These scores belong to the previous horizon models. The tuned "
                "models were not scored on this already-reviewed holdout."
            ),
        },
        "feature_columns": FORECAST_FEATURE_COLUMNS,
        "feature_sources": {
            "RH2M": "NASA POWER daily relative humidity at 2 meters, percent",
            "NDVI": "MODIS/Terra MOD13Q1 250 m, 16-day composite",
            "EVI": "MODIS/Terra MOD13Q1 250 m, 16-day composite",
            "vegetation_collection_start": "2010-01-01",
            "vegetation_quality": (
                "Only MODIS pixel reliability 0 (good) or 1 (marginal) "
                "is retained."
            ),
            "vegetation_availability": (
                "Each composite is used from 15 days after its composite date; "
                "daily values are carried forward from the latest available "
                "quality-screened composite."
            ),
        },
        "excluded_target_revealing_features": [
            "target-date 30-day rainfall",
            "target-date root-zone soil wetness",
            "threshold-margin features",
        ],
        "evaluation_note": (
            "Candidate settings were selected using only the preceding "
            "time-ordered validation window. Validation scores informed model "
            "selection and are not an unbiased final test. The previously "
            "reviewed final holdout was not rescored; new dates or independent "
            "drought observations are needed for a fresh final evaluation."
        ),
    }


def main() -> None:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    df = load_drought_history()
    print(
        f"Training rows: {len(df):,}; date range: "
        f"{df['DATE'].min().date()} to {df['DATE'].max().date()}; "
        f"districts: {df['District'].nunique()}",
        flush=True,
    )

    report_path = REPORT_DIR / "model_evaluation.json"
    report = (
        json.loads(report_path.read_text(encoding="utf-8"))
        if report_path.exists()
        else {}
    )
    previous_drought_report = report.get("drought", {})
    drought_report = train_tuned_future_drought_models(
        df,
        previous_drought_report,
    )
    report.update(
        {
            "drought": drought_report,
            "drought_training_rows": int(len(df)),
            "drought_training_window": {
                "start": df["DATE"].min().date().isoformat(),
                "end": df["DATE"].max().date().isoformat(),
                "configured_start": TRAINING_START.date().isoformat(),
                "configured_end": TRAINING_END.date().isoformat(),
            },
            "drought_districts": int(df["District"].nunique()),
            "drought_states": sorted(df["State"].dropna().unique().tolist()),
            "drought_split": (
                "Candidate settings selected on a one-year chronological "
                "validation window; the previously reviewed final holdout was "
                "not rescored, and existing model artifacts were preserved."
            ),
        }
    )
    report_path.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )
    metadata_path = MODEL_DIR / "model_metadata.json"
    metadata = (
        json.loads(metadata_path.read_text(encoding="utf-8"))
        if metadata_path.exists()
        else {}
    )
    metadata.update(
        {
            "dataset": DATASET_PATH.name,
            "drought_training_window": report["drought_training_window"],
            "drought_training_rows": int(len(df)),
            "drought_districts": int(df["District"].nunique()),
            "drought_states": report["drought_states"],
            "drought_prediction_method": (
                "horizon_specific_tree_ensemble_selected_on_chronological_macro_f1"
            ),
            "drought_models": [
                f"drought_forecast_env_h{horizon}.joblib"
                for horizon in FORECAST_HORIZONS
            ],
            "previous_drought_models": [
                f"drought_forecast_h{horizon}.joblib"
                for horizon in FORECAST_HORIZONS
            ],
            "drought_dataset": DROUGHT_DATASET_PATH.name,
            "drought_feature_columns": "drought_forecast_env_feature_columns.joblib",
            "original_random_forest_benchmark": (
                "drought_classifier_rf_baseline.joblib"
            ),
        }
    )
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


def run_classifier_comparison() -> None:
    df = load_drought_history()
    comparison = compare_historical_feature_classifiers(df)
    report_path = REPORT_DIR / "model_evaluation.json"
    report = (
        json.loads(report_path.read_text(encoding="utf-8"))
        if report_path.exists()
        else {}
    )
    report["drought_classifier_comparison"] = comparison
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(comparison, indent=2))


if __name__ == "__main__":
    if sys.argv[1:] == ["--compare-drought-classifiers"]:
        run_classifier_comparison()
    else:
        main()
