import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import L from "leaflet";
import Navbar from "../components/Navbar";
import {
  getDistricts,
  getGeoJson,
  getStatePredictions,
  getStates,
} from "../services/api";

const COLORS = {
  Low: "#2f7d32",
  Moderate: "#ef8d32",
  High: "#d64545",
};

function normalize(value) {
  return String(value || "")
    .toLowerCase()
    .replace(/[^a-z0-9]/g, "");
}

export default function Dashboard({ Brand }) {
  const navigate = useNavigate();
  const mapElement = useRef(null);
  const map = useRef(null);
  const boundaryLayer = useRef(null);
  const resetBounds = useRef(null);
  const [states, setStates] = useState([]);
  const [selectedState, setSelectedState] = useState("");
  const [districts, setDistricts] = useState([]);
  const [risks, setRisks] = useState({});
  const [error, setError] = useState("");

  useEffect(() => {
    getStates()
      .then((items) => {
        setStates(items);
        setSelectedState(items[0] || "");
      })
      .catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    if (!selectedState) return;
    let cancelled = false;
    getDistricts(selectedState)
      .then((districtItems) => {
        if (cancelled) return;
        setDistricts(districtItems);
      })
      .catch((err) => {
        if (!cancelled) setError(err.message);
      });
    getStatePredictions(selectedState)
      .then((predictions) => {
        if (cancelled) return;
        setRisks(
          Object.fromEntries(
            predictions.map((item) => [
              normalize(item.district),
              item.prediction,
            ]),
          ),
        );
        setError("");
      })
      .catch((err) => {
        if (!cancelled) setError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedState]);

  useEffect(() => {
    if (!mapElement.current) return;
    if (!map.current) {
      map.current = L.map(mapElement.current, {
        zoomControl: true,
        scrollWheelZoom: true,
      }).setView([20.5937, 78.9629], 5);
      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: "&copy; OpenStreetMap",
      }).addTo(map.current);
    }
    return () => {
      map.current?.remove();
      map.current = null;
    };
  }, []);

  useEffect(() => {
    if (!map.current || !selectedState) return;
    let cancelled = false;
    if (boundaryLayer.current) {
      map.current.removeLayer(boundaryLayer.current);
      boundaryLayer.current = null;
    }

    getGeoJson(selectedState)
      .then((geoJson) => {
        if (cancelled) return;
        if (boundaryLayer.current) map.current.removeLayer(boundaryLayer.current);
        boundaryLayer.current = L.geoJSON(geoJson, {
          style(feature) {
            const props = feature.properties || {};
            const name =
              props.district ||
              props.district_name ||
              props.dtname ||
              props.dist_name ||
              props.name_2 ||
              props.name;
            const prediction = risks[normalize(name)];
            return {
              color: "#ffffff",
              weight: 1,
              fillColor: prediction ? COLORS[prediction.risk] : "#a7b9aa",
              fillOpacity: 0.78,
            };
          },
          onEachFeature(feature, layer) {
            const props = feature.properties || {};
            const name =
              props.district ||
              props.district_name ||
              props.dtname ||
              props.dist_name ||
              props.name_2 ||
              props.name ||
              "District";
            const prediction = risks[normalize(name)];
            const tooltip = document.createElement("span");
            tooltip.textContent = prediction
              ? `${name} - ${prediction.risk} drought risk`
              : name;
            layer.bindTooltip(tooltip, { sticky: true });
            layer.on({
              mouseover: (event) => {
                event.target.setStyle({ weight: 2, fillOpacity: 0.92 });
              },
              mouseout: (event) => boundaryLayer.current?.resetStyle(event.target),
              click: () =>
                navigate(
                  `/district/${encodeURIComponent(selectedState)}/${encodeURIComponent(name)}`,
                ),
            });
          },
        }).addTo(map.current);
        resetBounds.current = boundaryLayer.current.getBounds();
        map.current.fitBounds(resetBounds.current, { padding: [24, 24] });
      })
      .catch((err) => {
        if (!cancelled) setError(err.message);
      });

    return () => {
      cancelled = true;
    };
  }, [selectedState, risks, navigate]);

  const stateSummary = useMemo(() => {
    const values = Object.values(risks);
    return {
      low: values.filter((item) => item.risk === "Low").length,
      moderate: values.filter((item) => item.risk === "Moderate").length,
      high: values.filter((item) => item.risk === "High").length,
    };
  }, [risks]);

  return (
    <main className="dashboard-page">
      <Navbar />

      <section className="dashboard-layout">
        <aside className="dashboard-panel">
          <div className="header-status panel-status">
            <i /> Latest recorded district risk
          </div>
          <span className="section-kicker">Regional overview</span>
          <h1>Drought risk map</h1>
          <label htmlFor="state-select">Select state</label>
          <select
            id="state-select"
            value={selectedState}
            onChange={(event) => setSelectedState(event.target.value)}
          >
            {states.map((state) => (
              <option value={state} key={state}>{state}</option>
            ))}
          </select>

          <div className="summary-row">
            <article><strong>{districts.length}</strong><span>Districts</span></article>
            <article><strong>{stateSummary.high}</strong><span>High risk</span></article>
          </div>

          <div className="risk-summary">
            <div className="risk-row low-row"><i className="low" /><span>Low risk</span><strong>{stateSummary.low}</strong></div>
            <div className="risk-row moderate-row"><i className="moderate" /><span>Moderate risk</span><strong>{stateSummary.moderate}</strong></div>
            <div className="risk-row high-row"><i className="high" /><span>High risk</span><strong>{stateSummary.high}</strong></div>
          </div>

          <p className="panel-hint">
            Click any district on the map to explore its 60-day forecast, weather
            trends, and agricultural advisory.
          </p>

          <button
            className="text-button reset-map-button"
            onClick={() => {
              if (map.current && resetBounds.current) {
                map.current.fitBounds(resetBounds.current, { padding: [24, 24] });
              }
            }}
          >
            Reset map view
          </button>
          {error && <p className="error-message">{error}</p>}
        </aside>

        <section className="map-wrap">
          <div ref={mapElement} className="leaflet-map" />
          <div className="map-legend">
            <span><i className="low" />Low</span>
            <span><i className="moderate" />Moderate</span>
            <span><i className="high" />High</span>
          </div>
        </section>
      </section>
    </main>
  );
}
