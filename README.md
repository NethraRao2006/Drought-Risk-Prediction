# Amrit Jal - District Drought Intelligence

Amrit Jal is a district-wise drought prediction and agricultural advisory application for Andhra Pradesh, Karnataka, Maharashtra, and Uttar Pradesh.

## Features

- Daily NASA POWER weather data from 2010 through the current date for 166 districts across four states
- District-level interactive Leaflet map
- Random Forest weather regressors for 7-, 15-, 30-, and 60-day horizons
- Horizon-specific Random Forest drought-risk forecasts for present day and 7, 15, 30, and 60 days
- Present-day observations with Open-Meteo supplementation
- State- and district-specific drought thresholds
- Agricultural recommendations for Low, Moderate, and High drought risk

## Live weather

The district page separates two data sources:

- **Open-Meteo** supplies current observations and today's forecast range.
- **NASA POWER** supplies the latest historical daily values used by the
  drought model.

The live weather cache refreshes every 15 minutes. A current Open-Meteo reading
is not substituted for a historical NASA POWER value, and live observations are
not used as model inputs.

## Weather parameters

The historical weather dataset and weather-regression models use these six parameters:

- `PRECTOTCORR`
- `T2M`
- `T2M_MAX`
- `T2M_MIN`
- `GWETROOT`
- `RH2M` (relative humidity at 2 meters, percent)

Drought classifiers also use MODIS/Terra MOD13Q1 `NDVI` and `EVI` vegetation
indices. These vegetation variables are added to a separate enriched CSV; the
original dataset is preserved. MODIS
indices are collected from 2010 onward, quality-screened, and made available
only after the 16-day composite period has ended.

## Setup

Backend:

```powershell
python -m pip install -r backend\requirements.txt
python data_collection\enrich_drought_dataset.py
python machine_learning\train_models.py
python backend\app.py
```

Frontend:

```powershell
cd frontend
npm install
npm run dev
```

Open the Vite URL shown by npm, normally `http://localhost:5173`.

## Data update

```powershell
python data_collection\update_district_dataset.py
python data_collection\enrich_drought_dataset.py
```

The data collector downloads district boundaries as GeoJSON and historical NASA POWER point observations for one representative point inside each district. The representative-point method is documented; averaging multiple points would require a more detailed district-zone pipeline.

The enrichment step writes `india_drought_daily_4states_districts_2000_2026_enriched.csv`
and caches source responses under `backend\dataset\environmental_cache` so an
interrupted collection can resume. It does not modify the original CSV.

## Drought labels

Drought thresholds are estimated from the training period only and are specific to each district and calendar month. Labels use:

- Moderate: 30-day rainfall or root-zone soil wetness at or below its seasonal 40th percentile.
- High: 30-day rainfall at or below its seasonal 20th percentile and root-zone soil wetness at or below its seasonal 40th percentile.

Labels are data-derived, not permanently assigned to districts. Evaluation reports per-class support because the High category may be rare in some chronological test windows.

The drought models do not receive target-date rainfall, target-date soil wetness, or threshold-margin features for future horizons. Each model uses weather, humidity, and vegetation history available at the forecast origin and target-date calendar features. For h0, the target and feature row are both on day t; this is a same-day nowcast whose inputs overlap with the proxy-label definition. Models for 7, 15, 30, and 60 days use history through the forecast origin and do not use observed weather from their prediction periods. The serving API constructs the same lagged and rolling environmental features used during training.

To compare Random Forest with HistGradientBoosting on the same chronological
training, one-year validation, and final 60-day test windows, run:

```powershell
python machine_learning\train_models.py --compare-drought-classifiers
```

The comparison reports Low/Moderate/High class proportions and classification
reports for each split and horizon, and writes the results to
`backend\dataset\model_evaluation.json` without replacing serving models. The
h0 benchmark is a same-day nowcast and its weather/soil inputs overlap with the
proxy-label definition; interpret it separately from forward horizons.

The original full-feature Random Forest remains saved as a benchmark. It is not overwritten by drought horizon training.

## Model limitations

Drought model settings are selected on a one-year chronological validation window immediately before the previously reviewed 60-day period. Candidate settings are compared by macro F1, with High-class F1 and recall as tie-breakers; the selected models are then refit with a larger pre-period training sample. The report includes per-class validation results and the candidate scores. These validation metrics informed model selection and are not an unbiased final-test score. The earlier models' holdout results are retained as a historical reference, but the tuned models are not scored on that already-reviewed period. Fresh dates or independent drought labels are needed for a new final evaluation.

Most importantly, the source dataset has no independent drought observations: its Low, Moderate, and High labels are generated from rainfall and root-zone soil-wetness thresholds. The new evaluation therefore measures forecasting of these project-generated proxy labels, not real-world drought prediction accuracy. Independent drought-impact or official drought-index labels are needed to validate actual predictive performance. The prior threshold-margin classifier and its model file are preserved but are no longer used for forecasts. Evaluation metrics are written to `backend/dataset/model_evaluation.json`.

The drought models use the 2010 onward portion of the enriched dataset for
Andhra Pradesh, Karnataka, Maharashtra, and Uttar Pradesh.
Training uses chronological validation and bounded calendar-stratified samples
to retain district and seasonal coverage while limiting memory use.
