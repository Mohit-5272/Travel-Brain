/**
 * FlightPathAnimation Component
 * 
 * Displays an animated flight path that draws once on page load.
 * The animation uses SVG stroke-dasharray and stroke-dashoffset
 * to create a drawing effect along a curved bezier path.
 * Uses a thin dashed stroke style with --primary color.
 * 
 * @param {Object} props - Component props
 * @param {boolean} [props.reduced=false] - Disable animation for prefers-reduced-motion
 */
function FlightPathAnimation({ reduced = false }) {
  const pathLength = 800; // Approximate path length for animation
  
  return (
    <svg
      className="flight-path"
      viewBox="0 0 1200 600"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      <path
        className={`flight-path-line ${reduced ? 'no-animation' : ''}`}
        d="M200,300 Q600,150 1000,300"
        stroke="var(--primary)"
        strokeWidth="2"
        fill="none"
        strokeDasharray={reduced ? "8 4" : pathLength}
        strokeDashoffset={reduced ? 0 : pathLength}
        strokeLinecap="round"
      />
      
      <circle
        className="flight-path-marker"
        cx="1000"
        cy="300"
        r="4"
        fill="var(--primary)"
      />
    </svg>
  );
}

export default FlightPathAnimation;
