import Navbar from "../components/Navbar";
import Footer from "../components/Footer";

const STEPS = [
  {
    number: "01",
    title: "Collect Data",
    copy: "Gather historical weather observations and satellite-based vegetation information.",
    details: [
      "Daily NASA POWER rainfall, temperature, humidity, and soil moisture (2010–2026)",
      "MODIS/Terra 16-day NDVI and EVI vegetation health indices",
      "Representative district coordinates across 166 Indian districts",
    ],
  },
  {
    number: "02",
    title: "Predict Risk",
    copy: "Use Random Forest machine learning models to estimate drought risk for different time horizons.",
    details: [
      "Horizon-specific classifiers for Present Day and 7, 15, 30, and 60 days ahead",
      "District- and calendar-month-specific seasonal drought thresholds",
      "Random Forest weather regressors for rainfall, temperature, and soil wetness",
    ],
  },
  {
    number: "03",
    title: "Explore Insights",
    copy: "Visualize district-wise risk, understand weather patterns, and explore agricultural recommendations.",
    details: [
      "Interactive state and district risk maps with Low, Moderate, and High status",
      "Interactive horizon tabs, rainfall & soil moisture trend charts, and validation metrics",
      "Season-aware agricultural recommendations tailored to predicted conditions",
    ],
  },
];

export default function HowItWorks() {
  return (
    <div className="page-frame">
      <Navbar />

      <main className="inner-page">
        <section className="page-hero">
          <div className="page-container">
            <span className="section-kicker">Methodology</span>
            <h1>From Climate Data to Drought Insights</h1>
            <p className="page-lead">
              A structured three-stage pipeline converts multi-year climate and
              satellite observations into district-level risk outlooks.
            </p>
          </div>
        </section>

        <section className="page-section">
          <div className="page-container">
            <div className="steps-horizontal">
              {STEPS.map((step, index) => (
                <div className="step-flow-item" key={step.number}>
                  <article className="surface-card step-card">
                    <span className="step-badge">{step.number}</span>
                    <h2>
                      {step.number} – {step.title}
                    </h2>
                    <p className="step-summary">{step.copy}</p>
                    <ul className="step-details">
                      {step.details.map((detail) => (
                        <li key={detail}>{detail}</li>
                      ))}
                    </ul>
                  </article>
                  {index < STEPS.length - 1 && (
                    <div className="step-connector" aria-hidden="true">
                      <span>→</span>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        </section>
      </main>

      <Footer />
    </div>
  );
}
