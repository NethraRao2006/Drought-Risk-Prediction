export default function BrandLogo({ showTagline = false, tone = "dark" }) {
  return (
    <span className={`brand-lockup ${tone}`}>
      <svg
        className="brand-logo-svg"
        viewBox="0 0 44 44"
        fill="none"
        aria-hidden="true"
      >
        <circle
          cx="20"
          cy="20"
          r="13.5"
          stroke="#1b5e36"
          strokeWidth="3.2"
          fill="#edf6eb"
        />
        <path
          d="M29.8 29.8L38 38"
          stroke="#1b5e36"
          strokeWidth="3.8"
          strokeLinecap="round"
        />
        <path
          d="M20 11.8C20 11.8 14.5 17.8 14.5 21.4C14.5 24.4 17 26.8 20 26.8C23 26.8 25.5 24.4 25.5 21.4C25.5 17.8 20 11.8 20 11.8Z"
          fill="#2d8652"
        />
        <path
          d="M21.2 17.6C23.8 17.8 25.8 19.8 25.6 22.4C23 22.2 21 20.2 21.2 17.6Z"
          fill="#9bd682"
        />
        <path
          d="M12.5 13.8C14.4 11.2 17.3 9.7 20.4 9.6"
          stroke="#ffffff"
          strokeWidth="1.6"
          strokeLinecap="round"
        />
      </svg>
      <span className="brand-text">
        <strong>DroughtLens</strong>
        <small>
          {showTagline
            ? "Turning Climate Data into Smarter Decisions."
            : "District Drought Intelligence"}
        </small>
      </span>
    </span>
  );
}
