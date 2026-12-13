import { NavLink } from "react-router-dom";
import BrandLogo from "./BrandLogo";

export default function Footer() {
  return (
    <footer className="site-footer">
      <div className="footer-inner">
        <div className="footer-top">
          <div className="footer-brand">
            <NavLink className="brand" to="/" aria-label="DroughtLens Home">
              <BrandLogo showTagline />
            </NavLink>
          </div>
        </div>

        <div className="footer-bottom">
          <p className="footer-note">
            DroughtLens provides estimated drought-risk insights for planning and
            awareness. It is a decision-support platform and does not replace
            official drought alerts or expert agricultural advice.
          </p>
        </div>
      </div>
    </footer>
  );
}
