export const API_BASE =
  import.meta.env.VITE_API_URL || "http://127.0.0.1:5000";

async function request(path) {
  const response = await fetch(`${API_BASE}${path}`);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.error || `Request failed (${response.status})`);
  }
  return response.json();
}

export const getStates = () => request("/api/states");
export const getDistricts = (state) =>
  request(`/api/districts?state=${encodeURIComponent(state)}`);
export const getGeoJson = (state) =>
  request(`/api/geojson?state=${encodeURIComponent(state)}`);
export const getStatePredictions = (state) =>
  request(`/api/predictions/state?state=${encodeURIComponent(state)}`);
export const getDistrictPrediction = (state, district) =>
  request(
    `/api/predictions/district?state=${encodeURIComponent(state)}&district=${encodeURIComponent(district)}`,
  );

