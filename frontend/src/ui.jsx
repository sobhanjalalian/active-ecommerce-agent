// Small UI kit in the style of the reference: quiet cards, thin borders, dashed chart grids, pill chips.
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { L, num, tv } from "./lib.jsx";

// ---- icons (24px grid, 1.75 stroke, lucide-like) -------------------------------------------
const P = {
  dashboard: "M3.75 6A2.25 2.25 0 0 1 6 3.75h2.25A2.25 2.25 0 0 1 10.5 6v2.25a2.25 2.25 0 0 1-2.25 2.25H6a2.25 2.25 0 0 1-2.25-2.25V6ZM3.75 15.75A2.25 2.25 0 0 1 6 13.5h2.25a2.25 2.25 0 0 1 2.25 2.25V18a2.25 2.25 0 0 1-2.25 2.25H6A2.25 2.25 0 0 1 3.75 18v-2.25ZM13.5 6a2.25 2.25 0 0 1 2.25-2.25H18A2.25 2.25 0 0 1 20.25 6v2.25A2.25 2.25 0 0 1 18 10.5h-2.25a2.25 2.25 0 0 1-2.25-2.25V6ZM13.5 15.75a2.25 2.25 0 0 1 2.25-2.25H18a2.25 2.25 0 0 1 2.25 2.25V18A2.25 2.25 0 0 1 18 20.25h-2.25A2.25 2.25 0 0 1 13.5 18v-2.25Z",
  approvals: "M11.35 3.836c-.065.21-.1.433-.1.664 0 .414.336.75.75.75h4.5a.75.75 0 0 0 .75-.75 2.25 2.25 0 0 0-.1-.664m-5.8 0A2.251 2.251 0 0 1 13.5 2.25H15c1.012 0 1.867.668 2.15 1.586m-5.8 0c-.376.023-.75.05-1.124.08C9.095 4.01 8.25 4.973 8.25 6.108V8.25m8.9-4.414c.376.023.75.05 1.124.08 1.131.094 1.976 1.057 1.976 2.192V16.5A2.25 2.25 0 0 1 18 18.75h-2.25m-7.5-10.5H4.875c-.621 0-1.125.504-1.125 1.125v11.25c0 .621.504 1.125 1.125 1.125h9.75c.621 0 1.125-.504 1.125-1.125V18.75m-7.5-10.5h6.375c.621 0 1.125.504 1.125 1.125v9.375m-8.25-3 1.5 1.5 3-3.75",
  cases: "M3.75 9.776c.112-.017.227-.026.344-.026h15.812c.117 0 .232.009.344.026m-16.5 0a2.25 2.25 0 0 0-1.883 2.542l.857 6a2.25 2.25 0 0 0 2.227 1.932H19.05a2.25 2.25 0 0 0 2.227-1.932l.857-6a2.25 2.25 0 0 0-1.883-2.542m-16.5 0V6A2.25 2.25 0 0 1 6 3.75h3.879a1.5 1.5 0 0 1 1.06.44l2.122 2.12a1.5 1.5 0 0 0 1.06.44H18A2.25 2.25 0 0 1 20.25 9v.776",
  pipeline: "M7.5 21 3 16.5m0 0L7.5 12M3 16.5h13.5m0-13.5L21 7.5m0 0L16.5 12M21 7.5H7.5",
  agent: "M8.25 3v1.5M4.5 8.25H3m18 0h-1.5M4.5 12H3m18 0h-1.5m-15 3.75H3m18 0h-1.5M8.25 19.5V21M12 3v1.5m0 15V21m3.75-18v1.5m0 15V21m-9-1.5h10.5a2.25 2.25 0 0 0 2.25-2.25V6.75a2.25 2.25 0 0 0-2.25-2.25H6.75A2.25 2.25 0 0 0 4.5 6.75v10.5a2.25 2.25 0 0 0 2.25 2.25Zm.75-12h9v9h-9v-9Z",
  accounts: "M13.5 21v-7.5a.75.75 0 0 1 .75-.75h3a.75.75 0 0 1 .75.75V21m-4.5 0H2.36m11.14 0H18m0 0h3.64m-1.39 0V9.349M3.75 21V9.349m0 0a3.001 3.001 0 0 0 3.75-.615A2.993 2.993 0 0 0 9.75 9.75c.896 0 1.7-.393 2.25-1.016a2.993 2.993 0 0 0 2.25 1.016c.896 0 1.7-.393 2.25-1.015a3.001 3.001 0 0 0 3.75.614m-16.5 0a3.004 3.004 0 0 1-.621-4.72l1.189-1.19A1.5 1.5 0 0 1 5.378 3h13.243a1.5 1.5 0 0 1 1.06.44l1.19 1.189a3 3 0 0 1-.621 4.72M6.75 18h3.75a.75.75 0 0 0 .75-.75V13.5a.75.75 0 0 0-.75-.75H6.75a.75.75 0 0 0-.75.75v3.75c0 .414.336.75.75.75Z",
  budget: "M21 12a2.25 2.25 0 0 0-2.25-2.25H15a3 3 0 1 1-6 0H5.25A2.25 2.25 0 0 0 3 12m18 0v6a2.25 2.25 0 0 1-2.25 2.25H5.25A2.25 2.25 0 0 1 3 18v-6m18 0V9M3 12V9m18 0a2.25 2.25 0 0 0-2.25-2.25H5.25A2.25 2.25 0 0 0 3 9m18 0V6a2.25 2.25 0 0 0-2.25-2.25H5.25A2.25 2.25 0 0 0 3 6v3",
  matching: "M9.568 3H5.25A2.25 2.25 0 0 0 3 5.25v4.318c0 .597.237 1.17.659 1.591l9.581 9.581c.699.699 1.78.872 2.607.33a18.095 18.095 0 0 0 5.223-5.223c.542-.827.369-1.908-.33-2.607L11.16 3.66A2.25 2.25 0 0 0 9.568 3Z M6 6h.008v.008H6V6Z",
  tag: "M19 5 5 19M7.5 6a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3zM16.5 15a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3z",
  media: "M10.34 15.84c-.688-.06-1.386-.09-2.09-.09H7.5a4.5 4.5 0 1 1 0-9h.75c.704 0 1.402-.03 2.09-.09m0 9.18c.253.962.584 1.892.985 2.783.247.55.06 1.21-.463 1.511l-.657.38c-.551.318-1.26.117-1.527-.461a20.845 20.845 0 0 1-1.44-4.282m3.102.069a18.03 18.03 0 0 1-.59-4.59c0-1.586.205-3.124.59-4.59m0 9.18a23.848 23.848 0 0 1 8.835 2.535M10.34 6.66a23.847 23.847 0 0 0 8.835-2.535m0 0A23.74 23.74 0 0 0 18.795 3m.38 1.125a23.91 23.91 0 0 1 1.014 5.395m-1.014 8.855c-.118.38-.245.754-.38 1.125m.38-1.125a23.91 23.91 0 0 0 1.014-5.395m0-3.46c.495.413.811 1.035.811 1.73 0 .695-.316 1.317-.811 1.73m0-3.46a24.347 24.347 0 0 1 0 3.46",
  reports: "M6 3h9l4 4v13a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1zM9 17v-3M12 17v-6M15 17v-4",
  transfer: "M4 7h13l-3-3M20 17H7l3 3",
  bell: "M6 16V11a6 6 0 1 1 12 0v5l1.5 2h-15zM10 20a2 2 0 0 0 4 0",
  sun: "M12 4V2M12 22v-2M4 12H2M22 12h-2M5.6 5.6 4.2 4.2M19.8 19.8l-1.4-1.4M5.6 18.4l-1.4 1.4M19.8 4.2l-1.4 1.4M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z",
  moon: "M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z",
  globe: "M12 21a9.004 9.004 0 0 0 8.716-6.747M12 21a9.004 9.004 0 0 1-8.716-6.747M12 21c2.485 0 4.5-4.03 4.5-9S14.485 3 12 3m0 18c-2.485 0-4.5-4.03-4.5-9S9.515 3 12 3m0 0a8.997 8.997 0 0 1 7.843 4.582M12 3a8.997 8.997 0 0 0-7.843 4.582m15.686 0A11.953 11.953 0 0 1 12 10.5c-2.998 0-5.74-1.1-7.843-2.918m15.686 0A8.959 8.959 0 0 1 21 12c0 .778-.099 1.533-.284 2.253m0 0A17.919 17.919 0 0 1 12 16.5c-3.162 0-6.133-.815-8.716-2.247m0 0A9.015 9.015 0 0 1 3 12c0-1.605.42-3.113 1.157-4.418",
  logout: "M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3M10 16l4-4-4-4M14 12H4",
  panel: "M4 5h16v14H4zM9 5v14",
  chevron: "M6 9l6 6 6-6",
  play: "M7 5l12 7-12 7z",
  refresh: "M20 11a8 8 0 0 0-14.9-3M4 5v3h3M4 13a8 8 0 0 0 14.9 3M20 19v-3h-3",
  check: "M5 12l4.5 4.5L19 7",
  x: "M6 6l12 12M18 6 6 18",
  alert: "M12 9v4M12 17h.01M10.3 4.3 2.6 18a2 2 0 0 0 1.7 3h15.4a2 2 0 0 0 1.7-3L13.7 4.3a2 2 0 0 0-3.4 0z",
  clock: "M12 7v5l3 2M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z",
  arrow: "M5 12h14M13 6l6 6-6 6",
  demo: "M9 3h6M10 3v6L4.5 18.5A1.5 1.5 0 0 0 5.8 21h12.4a1.5 1.5 0 0 0 1.3-2.5L14 9V3M7 15h10",
  scale: "M12 3v17.25m0 0c-1.472 0-2.882.265-4.185.75M12 20.25c1.472 0 2.882.265 4.185.75M18.75 4.97A48.416 48.416 0 0 0 12 4.5c-2.291 0-4.545.16-6.75.47m13.5 0c1.01.143 2.01.317 3 .52m-3-.52 2.62 10.726c.122.499-.106 1.028-.589 1.202a5.988 5.988 0 0 1-2.031.352 5.988 5.988 0 0 1-2.031-.352c-.483-.174-.711-.703-.59-1.202L18.75 4.971Zm-16.5.52c.99-.203 1.99-.377 3-.52m0 0 2.62 10.726c.122.499-.106 1.028-.589 1.202a5.989 5.989 0 0 1-2.031.352 5.989 5.989 0 0 1-2.031-.352c-.483-.174-.711-.703-.59-1.202L5.25 4.971Z",
  acceptance: "M9 4h6v3H9zM8 5H6a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V6a1 1 0 0 0-1-1h-2M9 14l2 2 4-4",
  architecture: "M10 3h4v4h-4zM3 17h4v4H3zM17 17h4v4h-4zM12 7v5M5 17v-3h14v3",
  results: "M3 13.125C3 12.504 3.504 12 4.125 12h2.25c.621 0 1.125.504 1.125 1.125v6.75C7.5 20.496 6.996 21 6.375 21h-2.25A1.125 1.125 0 0 1 3 19.875v-6.75ZM9.75 8.625c0-.621.504-1.125 1.125-1.125h2.25c.621 0 1.125.504 1.125 1.125v11.25c0 .621-.504 1.125-1.125 1.125h-2.25a1.125 1.125 0 0 1-1.125-1.125V8.625ZM16.5 4.125c0-.621.504-1.125 1.125-1.125h2.25C20.496 3 21 3.504 21 4.125v15.75c0 .621-.504 1.125-1.125 1.125h-2.25a1.125 1.125 0 0 1-1.125-1.125V4.125Z",
  sig: "M3 17l5-5 4 4 8-9M14 7h6v6",
  domains: "M7 7a4 4 0 1 0 0 .01M17 7a4 4 0 1 0 0 .01M12 17a4 4 0 1 0 0 .01",
  cells: "M4 4h16v16H4zM4 10h16M4 15h16M10 4v16",
  method: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 11v5M12 8h.01",
  mail: "M4 6h16v12H4zM4 7l8 6 8-6",
  lock: "M6 11h12v9H6zM8 11V8a4 4 0 0 1 8 0v3",
  eye: "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
  inbox: "M4 13l2-8h12l2 8M4 13v6h16v-6M4 13h5l1 2h4l1-2h5",
};
// icons drawn as filled shapes on a 256 grid (Phosphor "light" weight); the rest above are strokes on a 24 grid
const F = {
  promo: "M230,208a6,6,0,0,1-6,6H32a6,6,0,0,1-6-6V48a6,6,0,0,1,12,0v98.78l54.05-47.3a6,6,0,0,1,7.55-.28l60.11,45.08,60.34-52.8a6,6,0,0,1,7.9,9l-64,56a6,6,0,0,1-7.55.28L96.29,111.72,38,162.72V202H224A6,6,0,0,1,230,208Z",
};
export function Icon({ name, size = 18, className, style }) {
  if (F[name]) {
    return (
      <svg width={size} height={size} viewBox="0 0 256 256" fill="currentColor" className={"icon " + (className || "")} style={style} aria-hidden="true">
        <path d={F[name]} />
      </svg>
    );
  }
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75"
      strokeLinecap="round" strokeLinejoin="round" className={"icon " + (className || "")} style={style} aria-hidden="true">
      <path d={P[name] || ""} />
    </svg>
  );
}

export function GoogleG({ size = 18 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" aria-hidden="true">
      <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z" />
      <path fill="#FF3D00" d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
      <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-7.9l-6.5 5C9.5 39.6 16.2 44 24 44z" />
      <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z" />
    </svg>
  );
}

// ---- primitives ------------------------------------------------------------------------------
export function Chip({ tone = "gray", children, testid }) {
  return <span className={"chip " + tone} data-testid={testid}>{children}</span>;
}
// a backend value rendered as a translated chip
export function VChip({ value, tones }) {
  return <Chip tone={(tones && tones[value]) || "gray"}>{tv(value)}</Chip>;
}

export function Card({ title, sub, actions, children, className = "", testid, pad = true }) {
  return (
    <section className={"card " + className} data-testid={testid}>
      {(title || actions) && (
        <header className="card-h">
          <div>
            {title && <h2>{title}</h2>}
            {sub && <p className="sub">{sub}</p>}
          </div>
          {actions && <div className="card-actions">{actions}</div>}
        </header>
      )}
      <div className={pad ? "card-b" : ""}>{children}</div>
    </section>
  );
}

export function Kpi({ label, value, note, icon, testid, delta, spark, tone = "brand" }) {
  return (
    <div className="kpi">
      {icon && <div className={"kpi-ic " + tone}><Icon name={icon} size={18} /></div>}
      <div className="kpi-body">
        <div className="kpi-top"><span>{label}</span></div>
        <div className="kpi-v" data-testid={testid}>{value}{delta && <span className={"delta " + delta.tone}>{delta.text}</span>}</div>
        {note && <div className="kpi-n">{note}</div>}
      </div>
      {spark && <Spark values={spark} stretch height={30} color={`var(--${tone === "brand" ? "brand-2" : tone})`} />}
    </div>
  );
}

// tiny bar chart inside a KPI card; the last bar is the strongest
export function Spark({ values, color = "var(--brand-2)", height = 34, stretch }) {
  const v = (values || []).map((x) => Number(x) || 0);
  if (!v.length) return null;
  const mx = Math.max(...v, 1), w = 5, g = 3, W = v.length * (w + g) - g;
  return (
    <svg className={"spark" + (stretch ? " stretch" : "")} width={W} height={height} viewBox={`0 0 ${W} ${height}`} preserveAspectRatio={stretch ? "none" : undefined} aria-hidden="true">
      {v.map((x, i) => {
        const h = Math.max(3, (x / mx) * (height - 2));
        return <rect key={i} x={i * (w + g)} y={height - h} width={w} height={h} rx={2} fill={color} opacity={i === v.length - 1 ? 1 : 0.32} />;
      })}
    </svg>
  );
}

// half-circle gauge made of ticks (value 0..1 fills the ticks; the number in the middle may be larger)
export function Gauge({ value, text, label, color = "var(--brand-2)", testid, size = 230, fs }) {
  const n = 44, cx = 110, cy = 108, r1 = 74, r2 = 94;
  const f = Math.max(0, Math.min(1, value || 0));
  const ticks = [...Array(n)].map((_, i) => {
    const a = Math.PI * (1 - i / (n - 1));
    const on = i / (n - 1) <= f + 1e-9 && f > 0;
    return <line key={i} x1={cx + r1 * Math.cos(a)} y1={cy - r1 * Math.sin(a)} x2={cx + r2 * Math.cos(a)} y2={cy - r2 * Math.sin(a)}
      stroke={on ? color : "var(--grid)"} strokeWidth={4} strokeLinecap="round" opacity={on ? 1 : 0.7} />;
  });
  return (
    <div className="gauge" style={{ width: size, maxWidth: "100%" }}>
      <svg viewBox="0 0 220 124" role="img" aria-label={`${label || ""} ${text}`}>
        {ticks}
        <text x={cx} y={cy - 14} textAnchor="middle" className="g-v" data-testid={testid} style={fs ? { fontSize: fs } : undefined}>{text}</text>
        {label && <text x={cx} y={cy + 6} textAnchor="middle" className="g-l">{label}</text>}
      </svg>
    </div>
  );
}

// small circular progress with a number inside
export function Ring({ value, text, color = "var(--brand-2)", size = 56, stroke = 6 }) {
  const r = (size - stroke) / 2, C = 2 * Math.PI * r, f = Math.max(0, Math.min(1, value || 0));
  return (
    <svg className="ring-svg" width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true">
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--ghost)" strokeWidth={stroke} />
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={color} strokeWidth={stroke} strokeLinecap="round"
        strokeDasharray={`${f * C} ${C}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
      <text x="50%" y="50%" textAnchor="middle" dominantBaseline="central" className="ring-t">{text}</text>
    </svg>
  );
}

// horizontal rounded bars: one row per item (label, bar, value)
export function PillRows({ rows, testid }) {
  return (
    <div className="pills" data-testid={testid}>
      {rows.map((r, i) => (
        <div className="pill-row" key={i}>
          <div className="pl">{r.label}{r.sub && <span className="ps">{r.sub}</span>}</div>
          <div className="pt"><div className="pf" style={{ width: Math.max(2, Math.min(1, (r.value || 0) / (r.max || 1)) * 100) + "%", background: r.color || "var(--brand-2)", boxShadow: `0 0 12px -2px ${r.color || "var(--brand-2)"}` }} /></div>
          <div className="pv">{r.text}</div>
        </div>
      ))}
    </div>
  );
}

// stacked bar with its legend underneath (counts per part)
export function Segments({ parts, format = (v) => num(v) }) {
  return (
    <div className="segs">
      <StackBar parts={parts} />
      <div className="segs-l">{parts.map((p, i) => (
        <span key={i}><i style={{ background: p.color }} />{p.label}<b>{format(p.value)}</b></span>))}</div>
    </div>
  );
}

// list of runs / steps: round status icon, title, small line, right-hand text
export function RunList({ items, testid }) {
  const IC = { green: "check", amber: "alert", red: "x", blue: "clock", gray: "clock" };
  return (
    <ul className="runs" data-testid={testid}>
      {items.map((it, i) => (
        <li key={i}>
          <span className={"ri " + (it.tone || "gray")}><Icon name={IC[it.tone] || "clock"} size={14} /></span>
          <span className="rt"><b>{it.title}</b>{it.sub && <span className="rs">{it.sub}</span>}</span>
          {it.right && <span className="rr">{it.right}</span>}
        </li>))}
    </ul>
  );
}

export function Btn({ kind = "ghost", icon, children, ...p }) {
  return (
    <button className={"btn " + kind} {...p}>
      {icon && <Icon name={icon} size={16} />}{children}
    </button>
  );
}

// Number field with − / + buttons (replaces the browser's tiny spinner). Accepts Persian digits.
const toLatin = (t) => String(t).replace(/[۰-۹]/g, (d) => "۰۱۲۳۴۵۶۷۸۹".indexOf(d)).replace(/[٫,]/g, ".");
export function Stepper({ value, onChange, step = 1, min = 0, max = Infinity, suffix, testid, decimals = 0 }) {
  const fix = (v) => Number(Math.min(max, Math.max(min, v)).toFixed(decimals));
  const bump = (d) => onChange(fix(Math.round(((Number(value) || 0) + d) / step) * step));
  return (
    <div className="stepper">
      <button type="button" onClick={() => bump(-step)} disabled={value <= min} aria-label="−">−</button>
      <input inputMode="decimal" value={value} data-testid={testid}
        onChange={(e) => { const t = toLatin(e.target.value); if (t === "") onChange(0); else if (!Number.isNaN(Number(t))) onChange(Number(t)); }}
        onBlur={() => onChange(fix(Number(value) || 0))} />
      {suffix && <span className="suffix">{suffix}</span>}
      <button type="button" onClick={() => bump(step)} disabled={value >= max} aria-label="+">+</button>
    </div>
  );
}

// Spinner while a read is pending. If a read fails while it is on screen, it becomes an error with a retry
// (the Shell re-mounts the current page on "ui-retry"), so a broken API never looks like an endless load.
export function Loading() {
  const [err, setErr] = useState(null);
  useEffect(() => {
    const f = (e) => setErr((e.detail && e.detail.message) || L("خطای ناشناخته", "Unknown error"));
    window.addEventListener("apierror", f);
    return () => window.removeEventListener("apierror", f);
  }, []);
  if (err) {
    return (
      <div className="state err" role="alert">
        <Icon name="alert" size={22} />
        <b>{L("بارگذاری انجام نشد", "Could not load this")}</b>
        <span className="sub">{err}</span>
        <button type="button" className="btn" onClick={() => window.dispatchEvent(new Event("ui-retry"))}>
          <Icon name="refresh" size={16} />{L("تلاش دوباره", "Try again")}
        </button>
      </div>
    );
  }
  return <div className="loading" role="status" aria-live="polite"><span className="spin" aria-hidden="true" />{L("در حال بارگذاری…", "Loading…")}</div>;
}

export function Empty({ children, icon = "inbox", hint }) {
  return (
    <div className="empty">
      <span className="empty-ic"><Icon name={icon} size={20} /></span>
      <div>{children}</div>
      {hint && <div className="sub">{hint}</div>}
    </div>
  );
}

// Platform logos: used where a platform is the axis of a comparison (account cards, comparison columns and tabs,
// multi-platform tables), not as decoration. Accepts an account id (ACC-DIGI) or a platform key (digikala).
const PLATFORM_LOGO = { digikala: "/brand/platform-digikala.png", okala: "/brand/platform-okala.png", snappmarket: "/brand/platform-snappmarket.png" };
const PLATFORM_OF = { "ACC-DIGI": "digikala", "ACC-OKALA": "okala", "ACC-SNAPP": "snappmarket" };
export const hasLogo = (id) => !!PLATFORM_LOGO[PLATFORM_OF[id] || id];
export function PlatformLogo({ id, size = 20 }) {
  const src = PLATFORM_LOGO[PLATFORM_OF[id] || id];
  if (!src) return null;
  return <img className="plogo" src={src} width={size} height={size} alt="" loading="lazy" />;
}
// class for a card that carries its platform's logo as a faint shape on the background (see .brand-card in styles.css)
export const brandClass = (id) => { const k = PLATFORM_OF[id] || id; return PLATFORM_LOGO[k] ? "brand-card brand-" + k : ""; };
// logo + name on one line; falls back to the plain name when there is no logo
export function Plat({ id, size = 18, children }) {
  return <span className="plat"><PlatformLogo id={id} size={size} />{children}</span>;
}

// Where the numbers on a page come from: the same three labels the database uses for every row.
const ORIGIN = {
  LIVE: ["green", "زنده", "Live", "جمع‌آوری‌شده از پلتفرم توسط رابط داده", "Collected from the platform by a connector"],
  IMPORTED: ["blue", "واردشده", "Imported", "گزارش داخلی که یک نفر بارگذاری کرده است", "Internal report uploaded by a person"],
  SIMULATED: ["amber", "شبیه‌سازی", "Simulated", "داده‌ی نمونه‌ی بوت‌کمپ؛ واقعی نیست", "Bootcamp sample data; not real"],
};
export function Origin({ value, testid }) {
  const o = ORIGIN[value];
  if (!o) return null;
  return <span className={"chip " + o[0]} title={L(o[3], o[4])} data-testid={testid}><i className="odot" />{L(o[1], o[2])}</span>;
}
export function DataSource({ origins }) {
  const list = [...new Set((origins || []).filter((o) => ORIGIN[o]))];
  if (!list.length) return null;
  return (
    <div className="source-line" data-testid="data-source">
      <span>{L("منبع داده:", "Data source:")}</span>{list.map((o) => <Origin key={o} value={o} />)}
    </div>
  );
}

// Keyboard support for a clickable row or card: focusable, Enter/Space activate it.
const keyActivate = (fn) => (e) => {
  if ((e.key === "Enter" || e.key === " ") && e.target === e.currentTarget) { e.preventDefault(); fn(e); }
};
export const pressable = (fn) => ({ role: "button", tabIndex: 0, onClick: fn, onKeyDown: keyActivate(fn) });
export const pressableRow = (fn) => ({ tabIndex: 0, onClick: fn, onKeyDown: keyActivate(fn) });

// ---- charts ------------------------------------------------------------------------------------
// Vertical bars on a dashed grid. series: [{values, color, ghost}] drawn side by side (ghost = behind).
function useWidth(fallback = 640) {
  const ref = useRef(null);
  const [w, setW] = useState(fallback);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => { const cw = Math.round(e.contentRect.width); if (cw > 0) setW(cw); });
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

export function BarChart({ labels, series, height = 200, ticks = 4, format = (v) => num(v), testid, barWidth = 0.42 }) {
  const [ref, W] = useWidth();
  const cw0 = (W - 54) / Math.max(1, labels.length);
  const wrap = (lab) => {
    const t = String(lab);
    if (t.length * 6.2 <= cw0 - 4 || !t.includes(" ")) return [t];
    const words = t.split(" "); let best = [t, ""], diff = 1e9;
    for (let i = 1; i < words.length; i++) {
      const a = words.slice(0, i).join(" "), b = words.slice(i).join(" ");
      if (Math.abs(a.length - b.length) < diff) { diff = Math.abs(a.length - b.length); best = [a, b]; }
    }
    return best;
  };
  const wrapped = labels.map(wrap);
  const two = wrapped.some((w) => w.length > 1);
  const H = height + (two ? 14 : 0), padL = 46, padB = two ? 42 : 28, padT = 8;
  const max = Math.max(1, ...series.flatMap((s) => s.values)) * 1.08;
  const step = niceStep(max / ticks);
  const top = Math.ceil(max / step) * step;
  const y = (v) => padT + (H - padT - padB) * (1 - v / top);
  const cw = (W - padL - 8) / labels.length;
  const solid = series.filter((s) => !s.ghost);
  const bw = Math.min(46, cw * barWidth / Math.max(1, solid.length));
  const rtl = document.documentElement.dir === "rtl";
  const xOf = (i) => (rtl ? W - 8 - cw * (i + 1) : padL + cw * i);
  return (
    <div ref={ref} style={{ width: "100%" }}>
    <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="chart" data-testid={testid} role="img">
      {Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step).map((v) => (
        <g key={v}>
          <line x1={rtl ? 8 : padL} x2={rtl ? W - padL : W - 8} y1={y(v)} y2={y(v)} className={v === 0 ? "axis" : "grid"} />
          <text x={rtl ? W - padL + 8 : padL - 8} y={y(v) + 4} textAnchor={rtl ? "start" : "end"} className="tick">{format(v)}</text>
        </g>
      ))}
      {labels.map((lab, i) => {
        const x0 = rtl ? 8 + cw * (labels.length - 1 - i) : padL + cw * i;
        const groupW = bw * solid.length;
        const start = x0 + (cw - groupW) / 2;
        return (
          <g key={i}>
            {series.filter((s) => s.ghost).map((s, k) => (
              <rect key={"g" + k} x={x0 + (cw - Math.max(groupW, bw) * 1.15) / 2} width={Math.max(groupW, bw) * 1.15}
                y={y(s.values[i])} height={y(0) - y(s.values[i])} rx="3" className="ghost" />
            ))}
            {solid.map((s, k) => (
              <rect key={k} x={start + bw * k} width={bw - 2} y={y(s.values[i])} height={Math.max(0, y(0) - y(s.values[i]))}
                rx="3" fill={s.colors ? s.colors[i] : s.color}>
                <title>{`${lab}: ${format(s.values[i])}`}</title>
              </rect>
            ))}
            <text x={x0 + cw / 2} y={H - (two ? 22 : 8)} textAnchor="middle" className="tick">
              {wrapped[i].map((ln, k) => <tspan key={k} x={x0 + cw / 2} dy={k ? 13 : 0}>{ln}</tspan>)}</text>
          </g>
        );
      })}
      {void xOf}
    </svg>
    </div>
  );
}

function niceStep(raw) {
  const p = Math.pow(10, Math.floor(Math.log10(raw)));
  const n = raw / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
}

// Thin segmented bar (like the invoice status bar of the reference)
export function StackBar({ parts }) {
  const total = parts.reduce((a, p) => a + p.value, 0) || 1;
  return (
    <div className="stackbar">
      {parts.filter((p) => p.value > 0).map((p, i) => (
        <span key={i} style={{ flexGrow: p.value / total, background: p.color }} title={`${p.label}: ${p.value}`} />
      ))}
    </div>
  );
}

export function Meter({ value, pace, color }) {
  const w = Math.max(0, Math.min(1, value || 0)) * 100;
  return (
    <div className="meter">
      <div className="f" style={{ width: w + "%", background: color }} />
      {pace != null && <div className="pace" style={{ insetInlineStart: pace * 100 + "%" }} />}
    </div>
  );
}

// ---- toast -----------------------------------------------------------------------------------
const ToastCtx = createContext(() => {});
export const useToast = () => useContext(ToastCtx);
export function ToastProvider({ children }) {
  const [t, setT] = useState(null);
  const notify = useCallback((text, isErr) => {
    setT({ text, isErr, id: Math.random() });
    setTimeout(() => setT(null), isErr ? 7000 : 4000);
  }, []);
  return (
    <ToastCtx.Provider value={notify}>
      {children}
      {t && (
        <div className={"toast" + (t.isErr ? " err" : "")} data-testid="toast" role={t.isErr ? "alert" : "status"}>
          <Icon name={t.isErr ? "alert" : "check"} size={16} />{t.text}
        </div>
      )}
    </ToastCtx.Provider>
  );
}

// Segmented ring chart (rounded segments with gaps, dotted outer ring, legend tiles).
// parts: [{label, value, color}]; hovering a segment or a legend tile shows it in the centre.
export function Donut({ parts, size = 210, thick = 16, centerLabel, format = (v) => num(v), testid }) {
  const [hov, setHov] = useState(null);
  const items = parts.filter((p) => p.value > 0);
  const total = items.reduce((a, p) => a + p.value, 0);
  const cx = size / 2, r = size / 2 - thick / 2 - 14, C = 2 * Math.PI * r;
  const gap = items.length > 1 ? thick + 6 : 0;
  const pctOf = (v) => (total ? Math.round((v / total) * 100) : 0);
  let acc = 0;
  const segs = items.map((p, i) => {
    const len = (p.value / total) * C, start = acc; acc += len;
    return { ...p, i, dash: Math.max(0.01, len - gap), off: -(start + gap / 2) };
  });
  const h = hov != null ? items[hov] : null;
  const ticks = 64, tr = r + thick / 2 + 9;
  const cv = String(format(h ? h.value : total));
  return (
    <div className={"donut" + (h ? " hov" : "")} data-testid={testid}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img"
        aria-label={items.map((p) => `${p.label}: ${format(p.value)}`).join("، ")}>
        {[...Array(ticks)].map((_, i) => {
          const a = (i / ticks) * 2 * Math.PI;
          return <circle key={i} className="tick" cx={cx + tr * Math.sin(a)} cy={cx - tr * Math.cos(a)} r={i % 8 === 0 ? 1.6 : 1} />;
        })}
        <circle cx={cx} cy={cx} r={r} fill="none" stroke="var(--ghost)" strokeWidth={thick} opacity={total ? 0 : 1} />
        <g transform={`rotate(-90 ${cx} ${cx})`}>
          {segs.map((s) => (
            <circle key={s.i} className={"seg" + (hov === s.i ? " on" : "")} cx={cx} cy={cx} r={r} fill="none"
              stroke={s.color} strokeWidth={hov === s.i ? thick + 3 : thick} strokeLinecap={items.length > 1 ? "round" : "butt"}
              strokeDasharray={`${s.dash} ${C}`} strokeDashoffset={s.off}
              onMouseEnter={() => setHov(s.i)} onMouseLeave={() => setHov(null)}>
              <title>{`${s.label}: ${format(s.value)} (${num(pctOf(s.value))}%)`}</title>
            </circle>
          ))}
        </g>
        <text x={cx} y={cx + 4} textAnchor="middle" className="c-v" style={{ fontSize: cv.length > 7 ? Math.max(15, Math.floor((2 * r - thick - 10) / (cv.length * 0.62))) : null }}>{cv}</text>
        <text x={cx} y={cx + 24} textAnchor="middle" className="c-l">{h ? `${h.label} · ${num(pctOf(h.value))}${L("%", "%")}` : centerLabel}</text>
      </svg>
      <div className="donut-legend">
        {parts.map((p, i) => {
          const k = items.indexOf(p);
          return (
            <div key={i} className={"lg" + (k >= 0 && hov === k ? " on" : "")} onMouseEnter={() => k >= 0 && setHov(k)} onMouseLeave={() => setHov(null)}>
              <i style={{ background: p.color }} /><span className="t" title={p.label}>{p.label}</span>
              <span className="v">{format(p.value)}</span><span className="p">{num(pctOf(p.value))}{L("%", "%")}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// Codes such as OBS-069 or OFFER-S-OK-01 inside Persian text: keep them left-to-right and unbroken.
const CODE = /([A-Z]{2,}(?:-[A-Z0-9]+)+)/g;
export function Txt({ children }) {
  if (typeof children !== "string") return children ?? null;
  return children.split(CODE).map((t, i) => (i % 2 ? <bdi key={i} className="code-inline">{t}</bdi> : t));
}

// The agent writes its reason as «مشکل: …» «شاهد: …» «اولویت: …»; show each part on its own line.
const REASON_PARTS = /(مشکل|شاهد|اولویت|ارتباط):\s*/g;
export function Reason({ text, style }) {
  if (!text) return null;
  const parts = []; let m, last = 0, label = null;
  while ((m = REASON_PARTS.exec(text)) !== null) {
    const before = text.slice(last, m.index).trim();
    if (before) parts.push([label, before]);
    label = m[1]; last = m.index + m[0].length;
  }
  const rest = text.slice(last).trim();
  if (rest) parts.push([label, rest]);
  if (parts.length < 2 && !parts[0]?.[0]) return <div className="reason" style={style}><Txt>{text}</Txt></div>;
  return <div className="reason" style={style}>{parts.map(([k, v], i) =>
    <div key={i}>{k && <b>{k}: </b>}<Txt>{v}</Txt></div>)}</div>;
}

// who wrote the draft: the model (passed the guard), the rules after the model was overruled, or the rules alone
export function Author({ r }) {
  if (!r.llm) return null;
  if (r.llm.used) return <div style={{ marginTop: 6 }}><Chip tone="blue">{L("نوشته‌ی مدل", "Written by model")}</Chip></div>;
  return (
    <div style={{ marginTop: 6 }}>
      <Chip tone="gray">{r.llm.error ? L("مدل در دسترس نبود", "Model unavailable") : L("مدل رد شد", "Model overruled")}</Chip>
      <div className="sub guard">{(r.llm.guard || []).join(" · ")}</div>
    </div>
  );
}

