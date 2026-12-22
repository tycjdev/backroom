import type { ReactNode } from "react";
import { Mark } from "./Brand";

// A quiet drawing of configuration items and the links between them.
const NODES: [number, number][] = [
  [80, 120], [210, 90], [330, 160], [150, 230], [290, 280], [420, 240], [110, 360], [240, 400], [380, 380], [470, 120],
];
const LINKS: [number, number][] = [
  [0, 1], [1, 2], [0, 3], [3, 4], [2, 4], [4, 5], [3, 6], [6, 7], [7, 8], [4, 8], [2, 9], [5, 9],
];

function Graph() {
  return (
    <svg className="auth__grid" viewBox="0 0 540 520" preserveAspectRatio="xMidYMin slice" aria-hidden>
      <defs>
        <pattern id="dots" width="18" height="18" patternUnits="userSpaceOnUse">
          <circle cx="1" cy="1" r="1" fill="currentColor" opacity="0.14" />
        </pattern>
      </defs>
      <rect width="540" height="520" fill="url(#dots)" />
      {LINKS.map(([a, b], i) => (
        <line
          key={i}
          x1={NODES[a][0]}
          y1={NODES[a][1]}
          x2={NODES[b][0]}
          y2={NODES[b][1]}
          stroke="currentColor"
          strokeOpacity={i === 4 || i === 9 ? 0.55 : 0.18}
          strokeWidth={i === 4 || i === 9 ? 1.4 : 1}
        />
      ))}
      {NODES.map(([x, y], i) => (
        <g key={i}>
          <rect x={x - 7} y={y - 7} width="14" height="14" rx="3.5" fill="#121311" stroke="currentColor" strokeOpacity={0.45} />
          {i === 4 ? <rect x={x - 7} y={y - 7} width="14" height="14" rx="3.5" fill="#3cc4a6" /> : null}
        </g>
      ))}
    </svg>
  );
}

export function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="auth">
      <div className="auth__form">
        <div className="auth__inner">
          <div className="row" style={{ gap: 10 }}>
            <span style={{ color: "var(--accent)", display: "inline-flex" }}>
              <Mark size={26} />
            </span>
            <span style={{ fontWeight: 600, fontSize: "var(--text-lg)" }}>Backroom</span>
          </div>
          {children}
        </div>
      </div>
      <div className="auth__art">
        <Graph />
        <p className="auth__quote">
          Every ticket, change and licence lands on the record of the thing it touches. When a server fails, you see
          the services behind it before the phones start ringing.
          <small>Service desk, problems, changes, CMDB and assets in one self-hosted app.</small>
        </p>
      </div>
    </div>
  );
}
