/**
 * WorldMapBackground Component
 * 
 * Renders a dotted world map as a decorative background layer.
 * Uses SVG with a dot pattern and simplified continent paths.
 * 
 * @param {Object} props
 * @param {string} [props.className] - Additional CSS classes
 */
export default function WorldMapBackground({ className = '' }) {
  return (
    <svg
      className={`world-map ${className}`}
      viewBox="0 0 1200 600"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      <defs>
        <pattern 
          id="dots" 
          x="0" 
          y="0" 
          width="20" 
          height="20" 
          patternUnits="userSpaceOnUse"
        >
          <circle cx="2" cy="2" r="1" fill="currentColor" />
        </pattern>
      </defs>
      
      {/* Simplified world continents as paths */}
      <g opacity="0.15" fill="url(#dots)">
        {/* North America */}
        <path d="M100,100 Q150,80 200,100 L240,140 Q260,180 240,220 L200,240 Q180,260 160,240 L120,200 Q90,160 100,100 Z" />
        
        {/* South America */}
        <path d="M220,280 Q240,280 250,300 L260,360 Q255,400 240,420 L220,440 Q200,450 190,430 L180,380 Q175,340 190,310 L220,280 Z" />
        
        {/* Europe */}
        <path d="M500,120 Q550,100 580,120 L600,140 Q610,160 590,180 L560,190 Q530,185 510,170 L490,150 Q485,135 500,120 Z" />
        
        {/* Africa */}
        <path d="M480,220 Q520,200 560,220 L590,280 Q600,340 580,400 L550,440 Q520,460 490,450 L460,400 Q450,350 460,300 L470,260 Q475,235 480,220 Z" />
        
        {/* Asia */}
        <path d="M620,100 Q700,80 780,100 L840,140 Q900,180 920,240 L940,300 Q935,350 900,380 L840,390 Q780,380 740,350 L680,300 Q640,250 620,200 L610,150 Q615,120 620,100 Z" />
        
        {/* Australia */}
        <path d="M860,400 Q900,390 940,410 L970,450 Q980,490 960,520 L920,540 Q880,545 850,530 L830,490 Q825,450 840,420 L860,400 Z" />
        
        {/* Additional landmass details */}
        <path d="M320,140 Q340,130 360,145 L375,165 Q380,185 365,195 L345,200 Q330,195 320,180 L315,160 Q315,150 320,140 Z" />
        
        <path d="M700,240 Q720,230 740,245 L760,270 Q765,290 750,305 L730,310 Q710,305 700,285 L695,260 Q695,250 700,240 Z" />
      </g>
    </svg>
  );
}
