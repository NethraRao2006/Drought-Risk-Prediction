import { useNavigate } from "react-router-dom";
import Navbar from "../components/Navbar";
import Footer from "../components/Footer";

const HOME_CARDS = [
  {
    variant: "climate",
    image: "/thumb-climate.jpg",
    alt: "Rainfall and green leaf representing climate insights",
    title: "Climate Insights",
    copy: "Understand rainfall, temperature, and soil moisture patterns through historical weather data.",
  },
  {
    variant: "monitoring",
    image: "/district.png",
    alt: "District map representing district monitoring",
    title: "District Monitoring",
    copy: "Explore district-wise drought risk through interactive maps and visual insights.",
  },
  {
    variant: "agriculture",
    image: "/agriculture.png",
    alt: "Agricultural crop representing smart agriculture",
    title: "Smart Agriculture",
    copy: "Discover useful agricultural recommendations based on estimated drought conditions.",
  },
];

const PROJECT_STATS = [
  { value: "4", label: "Indian States" },
  { value: "166", label: "Districts" },
  { value: "5", label: "Risk Outlook Periods" },
  { value: "2010–2026", label: "Historical Data Period" },
];

export default function Landing() {
  const navigate = useNavigate();

  return (
    <div className="page-frame">
      <Navbar />

      <main className="home-main">
        <section className="hero-stage" aria-labelledby="home-hero-title">
          <div className="hero-reference-bg" aria-hidden="true" />
          <div className="hero-left-blend" aria-hidden="true" />

          <div className="hero-content-wrap">
            <div className="hero-copy">
              <p className="hero-tagline">
                See Beyond the Weather. Predict the Risk.
              </p>
              <h1 id="home-hero-title">
                See the Risk.
                <br />
                <span>Prepare for Tomorrow.</span>
              </h1>
              <p className="hero-subtitle">
                Explore district-wise drought risk through historical weather
                patterns, satellite insights, and machine learning. Turn complex
                climate data into meaningful insights for smarter agricultural
                decisions.
              </p>

              <button
                type="button"
                className="primary-cta"
                onClick={() => navigate("/dashboard")}
              >
                Explore Drought Risk <span aria-hidden="true">→</span>
              </button>
            </div>
          </div>

          <div className="home-cards-wrap">
            <div className="home-feature-cards" aria-label="Core capabilities">
              {HOME_CARDS.map((card) => (
                <article
                  className={`home-feature-card ${card.variant}`}
                  key={card.title}
                >
                  <div className="home-card-thumb">
                    <img src={card.image} alt={card.alt} />
                  </div>
                  <h2>{card.title}</h2>
                  <p>{card.copy}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section className="stats-section" aria-label="Project statistics">
          <div className="stats-grid">
            {PROJECT_STATS.map((stat) => (
              <article className="stat-card" key={stat.label}>
                <strong>{stat.value}</strong>
                <span>{stat.label}</span>
              </article>
            ))}
          </div>
        </section>
      </main>

      <Footer />
    </div>
  );
}
