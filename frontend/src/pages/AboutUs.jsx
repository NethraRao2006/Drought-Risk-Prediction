import Navbar from "../components/Navbar";
import Footer from "../components/Footer";

const PILLARS = [
  {
    title: "Historical Weather Context",
    copy: "Built on daily NASA POWER weather records from 2010 through 2026, capturing rainfall, temperature extremes, humidity, and root-zone soil moisture.",
  },
  {
    title: "Satellite Vegetation Signals",
    copy: "Enriched with quality-screened MODIS/Terra NDVI and EVI composites to reflect vegetation vigor and moisture stress across agricultural seasons.",
  },
  {
    title: "Decision-Support Clarity",
    copy: "Designed to translate model outputs and seasonal thresholds into accessible district maps, charts, and practical guidance for local awareness.",
  },
];

export default function AboutUs() {
  return (
    <div className="page-frame">
      <Navbar />

      <main className="inner-page">
        <section className="page-hero">
          <div className="page-container">
            <span className="section-kicker">About DroughtLens</span>
            <h1>Understanding Drought, One District at a Time.</h1>
          </div>
        </section>

        <section className="page-section">
          <div className="page-container about-layout">
            <article className="surface-card about-main-card">
              <p>
                DroughtLens is a district-level drought intelligence platform
                designed to help users understand and monitor drought
                conditions. By combining historical weather observations,
                satellite-based vegetation information, and machine learning,
                the platform estimates drought risk across districts.
              </p>
              <p>
                It transforms complex environmental data into
                easy-to-understand maps, visual insights, and agricultural
                guidance.
              </p>
            </article>

            <div className="pillars-grid">
              {PILLARS.map((pillar) => (
                <article className="surface-card pillar-card" key={pillar.title}>
                  <h2>{pillar.title}</h2>
                  <p>{pillar.copy}</p>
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
