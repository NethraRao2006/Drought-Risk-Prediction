import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  Area,
  AreaChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import Navbar from "../components/Navbar";
import Footer from "../components/Footer";
import {
  API_BASE,
  getDistrictPrediction,
} from "../services/api";

const PERIOD_NAMES = {
  0: "Present Day",
  7: "After 7 Days",
  15: "After 15 Days",
  30: "After 30 Days",
  60: "After 60 Days",
};

export default function DistrictDetails({ Brand }) {
  const { state, district } = useParams();
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [advisory, setAdvisory] = useState(null);
  const [error, setError] = useState("");
  const [advisoryError, setAdvisoryError] = useState("");
  const [selectedHorizon, setSelectedHorizon] = useState(0);

  const selectedPrediction = data?.predictions.find(
    (item) => item.horizon === selectedHorizon,
  );

  useEffect(() => {
    const controller = new AbortController();
    setData(null);
    setError("");
    getDistrictPrediction(state, district)
      .then((result) => {
        if (!controller.signal.aborted) {
          setData(result);
          setSelectedHorizon(0);
        }
      })
      .catch((err) => {
        if (!controller.signal.aborted) setError(err.message);
      });
    return () => controller.abort();
  }, [state, district]);

  useEffect(() => {
    if (
      !data
      || data.state !== state
      || data.district !== district
      || !selectedPrediction
    ) return;
    const controller = new AbortController();
    setAdvisory(null);
    setAdvisoryError("");
    fetch(`${API_BASE}/api/advisory`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        risk: selectedPrediction.risk,
        rainfall: selectedPrediction.values.PRECTOTCORR,
        soil: selectedPrediction.values.GWETROOT,
        horizon: selectedPrediction.horizon,
        state,
        district,
      }),
      signal: controller.signal,
    })
      .then(async (response) => {
        const body = await response.json();
        if (!response.ok) throw new Error(body.error || "Could not load advisory");
        return body;
      })
      .then(setAdvisory)
      .catch((err) => {
        if (!controller.signal.aborted) setAdvisoryError(err.message);
      });
    return () => controller.abort();
  }, [data, district, selectedHorizon, selectedPrediction, state]);

  const chartData = useMemo(
    () =>
      data?.predictions.map((item) => ({
        period: PERIOD_NAMES[item.horizon],
        rainfall: Number(item.values.PRECTOTCORR.toFixed(2)),
        minTemp: Number(item.values.T2M_MIN.toFixed(1)),
        maxTemp: Number(item.values.T2M_MAX.toFixed(1)),
        soil: Number(item.values.GWETROOT.toFixed(3)),
      })) || [],
    [data],
  );
  if (error) {
    return (
      <div className="page-frame">
        <Navbar />
        <main className="details-page">
          <div className="loading-card">
            <h1>Prediction unavailable</h1>
            <p>{error}</p>
            <button className="text-button" onClick={() => navigate("/dashboard")}>
              Back to map
            </button>
          </div>
        </main>
        <Footer />
      </div>
    );
  }

  if (!data) {
    return (
      <div className="page-frame">
        <Navbar />
        <main className="details-page">
          <div className="loading-card">
            <div className="loader" />
            <p>Preparing district prediction...</p>
          </div>
        </main>
        <Footer />
      </div>
    );
  }

  const present = data.predictions.find((item) => item.horizon === 0);
  const activePrediction = selectedPrediction || present;

  return (
    <div className="page-frame">
      <Navbar />
      <main className="details-page">
        <section className="details-heading">
          <div>
            <button
              type="button"
              className="text-button details-back-btn"
              onClick={() => navigate("/dashboard")}
            >
              ← District map
            </button>
            <span className="section-kicker">{state}</span>
            <h1>{district}</h1>
            <p>
              Prediction generated {new Date().toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" })}
            </p>
          </div>
          <div className="present-risk" style={{ "--risk": present.color }}>
            <span>Present drought risk</span>
            <strong>{present.risk}</strong>
          </div>
        </section>

      <section className="weather-overview" aria-label="District weather and vegetation conditions">
        <div className="weather-section-heading">
          <div>
            <span className="section-kicker">District conditions</span>
            <h2>Weather, soil, humidity, and vegetation indicators</h2>
          </div>
          <p>Latest recorded district observations</p>
        </div>
        <div className="details-grid">
          <article className="weather-card">
            <div className="metric-icon rain" aria-hidden="true">
              <svg viewBox="0 0 24 24"><path d="M7 15.5a4.5 4.5 0 1 1 .8-8.93A5.5 5.5 0 0 1 18.5 9a3.5 3.5 0 0 1-.2 7" /><path d="m9 18-1 2m6-2-1 2m6-2-1 2" /></svg>
            </div>
            <h2>Daily rainfall</h2>
            <strong>{present.values.PRECTOTCORR.toFixed(1)} <small>mm/day</small></strong>
            <span>{data.value_sources.PRECTOTCORR}</span>
          </article>
          <article className="weather-card">
            <div className="metric-icon temperature" aria-hidden="true">
              <svg viewBox="0 0 24 24"><path d="M14 14.8V5a3 3 0 0 0-6 0v9.8a5 5 0 1 0 6 0Z" /><path d="M11 12v6" /></svg>
            </div>
            <h2>Mean temperature</h2>
            <strong>{present.values.T2M.toFixed(1)} <small>°C</small></strong>
            <span>{data.value_sources.T2M}</span>
          </article>
          <article className="weather-card">
            <div className="metric-icon soil" aria-hidden="true">
              <svg viewBox="0 0 24 24"><path d="M12 3s6 6.4 6 11a6 6 0 0 1-12 0c0-4.6 6-11 6-11Z" /><path d="M9 15a3 3 0 0 0 3 3" /></svg>
            </div>
            <h2>Soil moisture</h2>
            <strong>{present.values.GWETROOT.toFixed(2)} <small>index</small></strong>
            <span>{data.value_sources.GWETROOT}</span>
          </article>
          <article className="weather-card">
            <div className="metric-icon humidity" aria-hidden="true">
              <svg viewBox="0 0 24 24"><path d="M12 3s6 6.4 6 11a6 6 0 0 1-12 0c0-4.6 6-11 6-11Z" /><path d="M9 15a3 3 0 0 0 3 3" /></svg>
            </div>
            <h2>Relative humidity</h2>
            <strong>{present.values.RH2M.toFixed(1)} <small>%</small></strong>
            <span>{data.value_sources.RH2M}</span>
          </article>
          <article className="weather-card">
            <div className="metric-icon vegetation" aria-hidden="true">
              <svg viewBox="0 0 24 24"><path d="M20 4C11 4 5 7.5 5 13a6 6 0 0 0 6 6c5.5 0 9-6 9-15Z" /><path d="M4 20c3-4 7-7 12-10" /></svg>
            </div>
            <h2>NDVI</h2>
            <strong>{present.values.NDVI.toFixed(3)}</strong>
            <span>Normalized Difference Vegetation Index · {data.value_sources.NDVI}</span>
          </article>
          <article className="weather-card">
            <div className="metric-icon vegetation" aria-hidden="true">
              <svg viewBox="0 0 24 24"><path d="M20 4C11 4 5 7.5 5 13a6 6 0 0 0 6 6c5.5 0 9-6 9-15Z" /><path d="M4 20c3-4 7-7 12-10" /></svg>
            </div>
            <h2>EVI</h2>
            <strong>{present.values.EVI.toFixed(3)}</strong>
            <span>Enhanced Vegetation Index · {data.value_sources.EVI}</span>
          </article>
        </div>
      </section>

      <section className="prediction-section">
        <div className="section-title-row">
          <div>
            <span className="section-kicker">Machine learning outlook</span>
            <h2>District outlook</h2>
          </div>
          <p>{data.present_source}</p>
        </div>
        <div className="horizon-tabs" aria-label="Prediction period">
          {data.predictions.map((item) => (
            <button
              aria-pressed={selectedHorizon === item.horizon}
              className={selectedHorizon === item.horizon ? "horizon-tab active" : "horizon-tab"}
              key={item.horizon}
              onClick={() => setSelectedHorizon(item.horizon)}
              type="button"
            >
              {PERIOD_NAMES[item.horizon]}
            </button>
          ))}
        </div>
        <article className="selected-prediction">
          <div className="selected-prediction-heading">
            <div>
              <span>{PERIOD_NAMES[activePrediction.horizon]}</span>
              <h3>{activePrediction.date}</h3>
            </div>
            <strong
              className="selected-risk"
              style={{ "--risk": activePrediction.color }}
            >
              {activePrediction.risk} risk
            </strong>
          </div>
          <div
            className={
              activePrediction.horizon === 0
                ? "selected-weather-grid"
                : "selected-weather-grid forecast-range-grid"
            }
          >
            <article>
              <span>{activePrediction.horizon === 0 ? "Latest daily rainfall" : "Predicted daily rainfall"}</span>
              <strong>{activePrediction.values.PRECTOTCORR.toFixed(1)} <small>mm/day</small></strong>
            </article>
            {activePrediction.horizon === 0 ? (
              <article>
                <span>Latest mean temperature</span>
                <strong>{activePrediction.values.T2M.toFixed(1)} <small>°C</small></strong>
              </article>
            ) : (
              <>
                <article>
                  <span>Predicted minimum temperature</span>
                  <strong>{activePrediction.values.T2M_MIN.toFixed(1)} <small>°C</small></strong>
                </article>
                <article>
                  <span>Predicted maximum temperature</span>
                  <strong>{activePrediction.values.T2M_MAX.toFixed(1)} <small>°C</small></strong>
                </article>
              </>
            )}
            <article>
              <span>Soil moisture</span>
              <strong>{activePrediction.values.GWETROOT.toFixed(2)} <small>index</small></strong>
            </article>
          </div>
          <p className="uncertainty">{activePrediction.uncertainty}</p>
          {activePrediction.risk_basis && (
            <p className="risk-basis">{activePrediction.risk_basis}</p>
          )}
        </article>
      </section>

      <section className="charts-section">
        <article className="chart-card">
          <h3>Daily rainfall estimates · mm/day</h3>
          <ResponsiveContainer width="100%" height={240}>
            <AreaChart data={chartData}>
              <defs>
                <linearGradient id="rainFill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#3f8062" stopOpacity={0.35} />
                  <stop offset="95%" stopColor="#3f8062" stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#e7eadf" />
              <XAxis dataKey="period" tick={{ fontSize: 10 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip />
              <Area type="monotone" dataKey="rainfall" stroke="#3f8062" fill="url(#rainFill)" />
            </AreaChart>
          </ResponsiveContainer>
        </article>
        <article className="chart-card">
          <h3>Daily min/max temperature and soil moisture</h3>
          <ResponsiveContainer width="100%" height={240}>
            <LineChart data={chartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e7eadf" />
              <XAxis dataKey="period" tick={{ fontSize: 10 }} />
              <YAxis yAxisId="temp" tick={{ fontSize: 11 }} />
              <YAxis yAxisId="soil" orientation="right" domain={[0, 1]} tick={{ fontSize: 11 }} />
              <Tooltip />
              <Line yAxisId="temp" type="monotone" dataKey="minTemp" stroke="#4387a5" name="Minimum °C" />
              <Line yAxisId="temp" type="monotone" dataKey="maxTemp" stroke="#d06a3d" name="Maximum °C" />
              <Line yAxisId="soil" type="monotone" dataKey="soil" stroke="#5a9f78" name="Soil wetness" />
            </LineChart>
          </ResponsiveContainer>
        </article>
      </section>
      {advisory && (
        <section
          className={`advisory advisory-${activePrediction.risk.toLowerCase()}`}
          aria-labelledby="advisory-title"
        >
          <div className="advisory-header">
            <div className="advisory-art" aria-hidden="true">
              <img src="/thumb-agriculture.svg" alt="" />
            </div>
            <div className="advisory-intro">
              <span className="section-kicker">Agricultural advisory</span>
              <h2 id="advisory-title">
                {PERIOD_NAMES[activePrediction.horizon]} · {activePrediction.risk} drought risk · {advisory.season}
              </h2>
              <p className="advisory-description">{advisory.risk_description}</p>
              <p className="advisory-context">{advisory.summary}</p>
            </div>
          </div>
          <div className="advisory-actions">
            <div className="advisory-actions-heading">
              <span className="section-kicker">Recommended actions</span>
              <h3>Practical steps for your farm</h3>
            </div>
            <ol className="advisory-list">
              {advisory.recommendations.map((item, index) => (
                <li key={item}>
                  <span className="advisory-number" aria-hidden="true">
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  <span>{item}</span>
                </li>
              ))}
            </ol>
          </div>
          <p className="advisory-note">
            General planning guidance only. Confirm crop-specific decisions with
            current soil testing, local crop calendars, and your district
            agriculture office or state agricultural university.
          </p>
        </section>
      )}
      {advisoryError && <p className="error-message advisory-error">{advisoryError}</p>}
      </main>
      <Footer />
    </div>
  );
}
