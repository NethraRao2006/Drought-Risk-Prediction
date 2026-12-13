import Navbar from "../components/Navbar";
import Footer from "../components/Footer";

const FEATURES = [
  {
    title: "District-wise drought risk visualization",
    copy: "Inspect clear, color-coded drought risk assessments tailored to individual districts across four Indian states.",
    icon: (
      <svg viewBox="0 0 24 24">
        <path d="M3 6.5 9 4l6 2.5L21 4v13.5L15 20l-6-2.5L3 20V6.5Z" />
        <path d="M9 4v13.5M15 6.5V20" />
      </svg>
    ),
  },
  {
    title: "Interactive district maps",
    copy: "Switch states, zoom into district boundaries, hover for quick risk status, and click any district for full projections.",
    icon: (
      <svg viewBox="0 0 24 24">
        <path d="M12 21s6-5.6 6-10.5a6 6 0 1 0-12 0C6 15.4 12 21 12 21Z" />
        <circle cx="12" cy="10.5" r="2.2" />
      </svg>
    ),
  },
  {
    title: "Low, Moderate, and High drought-risk categories",
    copy: "Consistent three-tier classification derived from seasonal district-level rainfall and root-zone soil wetness thresholds.",
    icon: (
      <svg viewBox="0 0 24 24">
        <circle cx="12" cy="12" r="9" />
        <path d="M12 7v5l3 2" />
      </svg>
    ),
  },
  {
    title: "Present-day drought-risk assessment",
    copy: "Review current-day proxy-risk estimates alongside the latest recorded NASA POWER daily weather observations.",
    icon: (
      <svg viewBox="0 0 24 24">
        <rect x="3" y="5" width="18" height="16" rx="2" />
        <path d="M16 3v4M8 3v4M3 10h18" />
      </svg>
    ),
  },
  {
    title: "7-day, 15-day, 30-day, and 60-day risk outlooks",
    copy: "Compare near-term and extended horizon estimates to anticipate emerging dry spells weeks ahead.",
    icon: (
      <svg viewBox="0 0 24 24">
        <path d="M3 17l6-6 4 4 8-8" />
        <path d="M17 7h4v4" />
      </svg>
    ),
  },
  {
    title: "Weather parameter visualization",
    copy: "Track daily rainfall (PRECTOTCORR), temperature (T2M), and root-zone soil moisture (GWETROOT) across forecast charts.",
    icon: (
      <svg viewBox="0 0 24 24">
        <path d="M7 15.5a4.5 4.5 0 1 1 .8-8.93A5.5 5.5 0 0 1 18.5 9a3.5 3.5 0 0 1-.2 7" />
        <path d="m9 18-1 2m6-2-1 2m6-2-1 2" />
      </svg>
    ),
  },
  {
    title: "Satellite vegetation insights using NDVI and EVI",
    copy: "Incorporates MODIS/Terra 16-day quality-screened NDVI and EVI vegetation indices to reflect crop and land stress.",
    icon: (
      <svg viewBox="0 0 24 24">
        <path d="M12 20V10" />
        <path d="M12 14c-4.5 0-7-2.2-7-6 4.5 0 7 2.2 7 6Z" />
        <path d="M12 11c0-4.2 2.4-7 6.8-7 0 4.2-2.4 7-6.8 7Z" />
      </svg>
    ),
  },
  {
    title: "Agricultural recommendations based on drought conditions",
    copy: "Generates practical, season-aware planning recommendations aligned with each district's predicted risk level.",
    icon: (
      <svg viewBox="0 0 24 24">
        <path d="M9 11l3 3L20 6" />
        <path d="M20 12v6a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h9" />
      </svg>
    ),
  },
];

export default function Features() {
  return (
    <div className="page-frame">
      <Navbar />

      <main className="inner-page">
        <section className="page-hero">
          <div className="page-container">
            <span className="section-kicker">Platform Capabilities</span>
            <h1>Everything You Need to Understand Drought Risk</h1>
            <p className="page-lead">
              DroughtLens brings weather observations, satellite vegetation
              health, machine-learning outlooks, and agricultural planning tips
              together in one cohesive interface.
            </p>
          </div>
        </section>

        <section className="page-section">
          <div className="page-container">
            <div className="features-grid">
              {FEATURES.map((feature) => (
                <article className="surface-card feature-item" key={feature.title}>
                  <div className="icon-badge" aria-hidden="true">
                    {feature.icon}
                  </div>
                  <h2>{feature.title}</h2>
                  <p>{feature.copy}</p>
                </article>
              ))}
            </div>
          </div>
        </section>
      </main>

      <Footer />
    </div>
  );
}
