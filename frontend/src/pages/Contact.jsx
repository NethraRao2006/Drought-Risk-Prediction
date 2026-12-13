import Navbar from "../components/Navbar";
import Footer from "../components/Footer";

export default function Contact() {
  return (
    <div className="page-frame">
      <Navbar />

      <main className="inner-page">
        <section className="page-hero">
          <div className="page-container">
            <span className="section-kicker">Project Information</span>
            <h1>Get in Touch</h1>
            <p className="page-lead">
              Information about the DroughtLens platform, data attribution, and
              how to verify local agricultural guidance.
            </p>
          </div>
        </section>

        <section className="page-section">
          <div className="page-container contact-grid">
            <article className="surface-card contact-card">
              <h2>Platform Overview</h2>
              <dl className="contact-list">
                <div>
                  <dt>Platform</dt>
                  <dd>DroughtLens — District Drought Intelligence</dd>
                </div>
                <div>
                  <dt>Coverage</dt>
                  <dd>
                    166 districts across Andhra Pradesh, Karnataka, Maharashtra,
                    and Uttar Pradesh
                  </dd>
                </div>
                <div>
                  <dt>Data Sources</dt>
                  <dd>
                    NASA POWER daily weather, MODIS/Terra MOD13Q1 NDVI &amp;
                    EVI, and Open-Meteo current observations
                  </dd>
                </div>
              </dl>
            </article>

            <article className="surface-card contact-card">
              <h2>Local Agricultural Guidance</h2>
              <p>
                DroughtLens is a decision-support and awareness platform built
                around historical weather patterns and project-defined proxy
                drought thresholds.
              </p>
              <p>
                For official drought declarations, crop-specific decisions, or
                district-level field advisories, please consult your local
                district agriculture office or state agricultural university.
              </p>
            </article>
          </div>
        </section>
      </main>

      <Footer />
    </div>
  );
}
