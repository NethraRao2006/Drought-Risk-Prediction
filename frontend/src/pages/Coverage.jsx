import { useEffect, useState } from "react";
import Navbar from "../components/Navbar";
import Footer from "../components/Footer";
import { getDistricts } from "../services/api";

const STATES = [
  {
    name: "Andhra Pradesh",
    region: "Southern Coastal & Rayalaseema",
    focus: "Monitors monsoon variability, dryland rainfall anomalies, and root-zone soil wetness across coastal and semi-arid districts.",
  },
  {
    name: "Karnataka",
    region: "Deccan Plateau & Malnad",
    focus: "Tracks seasonal moisture stress across interior plateau and agricultural districts using combined weather and MODIS vegetation signals.",
  },
  {
    name: "Maharashtra",
    region: "Western & Central India",
    focus: "Evaluates district-level rainfall deficits and soil moisture shifts across drought-prone Marathwada, Vidarbha, and western basins.",
  },
  {
    name: "Uttar Pradesh",
    region: "Indo-Gangetic Plains",
    focus: "Captures wide-area temperature, rainfall, and vegetation trends across northern agricultural districts.",
  },
];

export default function Coverage() {
  const [districtCounts, setDistrictCounts] = useState({});

  useEffect(() => {
    let cancelled = false;
    Promise.all(
      STATES.map(async (state) => {
        try {
          const list = await getDistricts(state.name);
          return [state.name, Array.isArray(list) ? list.length : null];
        } catch {
          return [state.name, null];
        }
      }),
    ).then((entries) => {
      if (!cancelled) {
        setDistrictCounts(Object.fromEntries(entries));
      }
    });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="page-frame">
      <Navbar />

      <main className="inner-page">
        <section className="page-hero">
          <div className="page-container">
            <span className="section-kicker">Geographic Scope</span>
            <h1>Monitoring Drought Across Four Indian States</h1>
            <p className="page-lead">
              DroughtLens covers <strong>166 districts</strong> across four
              major Indian states, providing district-specific seasonal
              thresholds and multi-horizon drought outlooks.
            </p>
          </div>
        </section>

        <section className="page-section">
          <div className="page-container">
            <div className="coverage-banner surface-card">
              <div>
                <span className="coverage-pill">4 States · 166 Districts</span>
                <h2>Regional District Network</h2>
                <p>
                  Each district is modeled using representative geographic
                  coordinates, historical NASA POWER weather series from
                  2010–2026, and MODIS/Terra vegetation composites.
                </p>
              </div>
              <div className="coverage-metrics">
                <div>
                  <strong>4</strong>
                  <span>States</span>
                </div>
                <div>
                  <strong>166</strong>
                  <span>Districts</span>
                </div>
                <div>
                  <strong>5</strong>
                  <span>Forecast Horizons</span>
                </div>
              </div>
            </div>

            <div className="coverage-grid">
              {STATES.map((state) => {
                const count = districtCounts[state.name];
                return (
                  <article className="surface-card state-card" key={state.name}>
                    <div className="state-card-head">
                      <span className="state-region">{state.region}</span>
                      {Number.isFinite(count) && (
                        <span className="state-count">{count} Districts</span>
                      )}
                    </div>
                    <h3>{state.name}</h3>
                    <p>{state.focus}</p>
                  </article>
                );
              })}
            </div>
          </div>
        </section>
      </main>

      <Footer />
    </div>
  );
}
