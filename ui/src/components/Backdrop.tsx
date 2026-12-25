import { ROLES } from '../agents/roles';

/** One lane per role, like a git graph: each leaves its line, runs beside another, and merges back. */
const LANES = [
  'M0 90H220C300 90 300 170 380 170H760C840 170 840 90 920 90H1600',
  'M0 290H480C560 290 560 210 640 210H1040C1120 210 1120 290 1200 290H1600',
  'M0 470H120C200 470 200 550 280 550H620C700 550 700 470 780 470H1600',
  'M0 680H700C780 680 780 600 860 600H1240C1320 600 1320 680 1400 680H1600',
  'M0 860H340C420 860 420 780 500 780H980C1060 780 1060 860 1140 860H1600',
];

const COMMITS = [
  [110, 90, 560, 170, 1240, 90],
  [260, 290, 860, 210, 1420, 290],
  [60, 470, 450, 550, 1120, 470],
  [380, 680, 1060, 600, 1500, 680],
  [180, 860, 740, 780, 1340, 860],
];

function Tile({ x }: { x: number }) {
  return (
    <g transform={`translate(${x} 0)`}>
      {ROLES.map((role, i) => (
        <g key={role.id} data-agent={role.id}>
          <path d={LANES[i]} />
          {[0, 2, 4].map((k) => (
            <circle key={k} cx={COMMITS[i][k]} cy={COMMITS[i][k + 1]} r="4.5" />
          ))}
        </g>
      ))}
    </g>
  );
}

export function Backdrop() {
  return (
    <span className="site-backdrop" aria-hidden="true">
      <svg viewBox="0 0 3200 960" width="3200" height="960">
        <Tile x={0} />
        <Tile x={1600} />
      </svg>
    </span>
  );
}
