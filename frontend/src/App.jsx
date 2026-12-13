import { lazy, Suspense } from "react";
import { NavLink, Route, Routes } from "react-router-dom";
import BrandLogo from "./components/BrandLogo";

const Landing = lazy(() => import("./pages/Landing"));
const Features = lazy(() => import("./pages/Features"));
const AboutUs = lazy(() => import("./pages/AboutUs"));
const HowItWorks = lazy(() => import("./pages/HowItWorks"));
const Coverage = lazy(() => import("./pages/Coverage"));
const Contact = lazy(() => import("./pages/Contact"));
const Dashboard = lazy(() => import("./pages/Dashboard"));
const DistrictDetails = lazy(() => import("./pages/DistrictDetails"));

function Brand() {
  return (
    <NavLink className="brand" to="/" aria-label="DroughtLens Home">
      <BrandLogo />
    </NavLink>
  );
}

export default function App() {
  return (
    <Suspense
      fallback={<div className="loading-card">Loading DroughtLens...</div>}
    >
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/features" element={<Features />} />
        <Route path="/about" element={<AboutUs />} />
        <Route path="/how-it-works" element={<HowItWorks />} />
        <Route path="/coverage" element={<Coverage />} />
        <Route path="/contact" element={<Contact />} />
        <Route path="/dashboard" element={<Dashboard Brand={Brand} />} />
        <Route
          path="/district/:state/:district"
          element={<DistrictDetails Brand={Brand} />}
        />
      </Routes>
    </Suspense>
  );
}
