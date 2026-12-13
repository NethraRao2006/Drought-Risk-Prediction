import { useState } from "react";
import { NavLink } from "react-router-dom";
import BrandLogo from "./BrandLogo";

export const NAV_ITEMS = [
  { label: "Home", to: "/" },
  { label: "Features", to: "/features" },
  { label: "About Us", to: "/about" },
  { label: "How It Works", to: "/how-it-works" },
  { label: "Coverage", to: "/coverage" },
  { label: "Contact", to: "/contact" },
];

export default function Navbar() {
  const [menuOpen, setMenuOpen] = useState(false);

  return (
    <header className="site-navbar">
      <div className="navbar-inner">
        <NavLink
          className="brand"
          to="/"
          onClick={() => setMenuOpen(false)}
          aria-label="DroughtLens Home"
        >
          <BrandLogo />
        </NavLink>

        <button
          type="button"
          className="menu-toggle"
          aria-expanded={menuOpen}
          aria-controls="primary-navigation"
          aria-label={menuOpen ? "Close navigation menu" : "Open navigation menu"}
          onClick={() => setMenuOpen((prev) => !prev)}
        >
          <span />
          <span />
          <span />
        </button>

        <nav
          id="primary-navigation"
          className={menuOpen ? "site-nav open" : "site-nav"}
          aria-label="Main navigation"
        >
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === "/"}
              className={({ isActive }) =>
                isActive ? "nav-link active" : "nav-link"
              }
              onClick={() => setMenuOpen(false)}
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
      </div>
    </header>
  );
}
