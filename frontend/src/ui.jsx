// Small UI kit in the style of the reference: quiet cards, thin borders, dashed chart grids, pill chips.
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { L, num, tv } from "./lib.jsx";

// ---- icons (24px grid, 1.75 stroke, lucide-like) -------------------------------------------
const P = {
  dashboard: "M4 4h7v7H4zM13 4h7v4h-7zM13 10h7v10h-7zM4 13h7v7H4z",
  approvals: "M9 11l2 2 4-4M5 4h14a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1z",
  cases: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM8 13h8",
  pipeline: "M5 6a2 2 0 1 0 0-.01M19 6a2 2 0 1 0 0-.01M12 18a2 2 0 1 0 0-.01M7 6h10M6 8l5 8M18 8l-5 8",
  agent: "M12 4v3M8 7h8a3 3 0 0 1 3 3v6a3 3 0 0 1-3 3H8a3 3 0 0 1-3-3v-6a3 3 0 0 1 3-3zM9.5 12.5v1M14.5 12.5v1M3 12v3M21 12v3",
  accounts: "M4 9l1.5-4h13L20 9M4 9h16v10a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1zM4 9a2.7 2.7 0 0 0 5.3 0 2.7 2.7 0 0 0 5.4 0 2.7 2.7 0 0 0 5.3 0M10 20v-5h4v5",
  budget: "M19 7V5a1 1 0 0 0-1-1H5a2 2 0 0 0 0 4h14a1 1 0 0 1 1 1v3M20 12h-4a2 2 0 0 0 0 4h4v-4zM3 6v12a2 2 0 0 0 2 2h14a1 1 0 0 0 1-1v-3",
  matching: "M4 5h7l9 9-6 6-9-9zM8 8.5h.01",
  reports: "M6 3h9l4 4v13a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1zM9 17v-3M12 17v-6M15 17v-4",
  transfer: "M4 7h13l-3-3M20 17H7l3 3",
  bell: "M6 16V11a6 6 0 1 1 12 0v5l1.5 2h-15zM10 20a2 2 0 0 0 4 0",
  sun: "M12 4V2M12 22v-2M4 12H2M22 12h-2M5.6 5.6 4.2 4.2M19.8 19.8l-1.4-1.4M5.6 18.4l-1.4 1.4M19.8 4.2l-1.4 1.4M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z",
  moon: "M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z",
  globe: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c2.5 2.7 3.8 5.7 3.8 9s-1.3 6.3-3.8 9c-2.5-2.7-3.8-5.7-3.8-9S9.5 5.7 12 3z",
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
  scale: "M12 3v18M7 21h10M5 7h14M5 7l-3 7a3.5 3.5 0 0 0 6 0zM19 7l-3 7a3.5 3.5 0 0 0 6 0zM12 3l-1 2h2z",
  acceptance: "M9 4h6v3H9zM8 5H6a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V6a1 1 0 0 0-1-1h-2M9 14l2 2 4-4",
  architecture: "M10 3h4v4h-4zM3 17h4v4H3zM17 17h4v4h-4zM12 7v5M5 17v-3h14v3",
  results: "M4 20V10M10 20V4M16 20v-7M22 20H2",
  sig: "M3 17l5-5 4 4 8-9M14 7h6v6",
  domains: "M7 7a4 4 0 1 0 0 .01M17 7a4 4 0 1 0 0 .01M12 17a4 4 0 1 0 0 .01",
  cells: "M4 4h16v16H4zM4 10h16M4 15h16M10 4v16",
  method: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 11v5M12 8h.01",
  mail: "M4 6h16v12H4zM4 7l8 6 8-6",
  lock: "M6 11h12v9H6zM8 11V8a4 4 0 0 1 8 0v3",
  eye: "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
};
export function Icon({ name, size = 18, className, style }) {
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

export function Kpi({ label, value, note, icon, testid, delta }) {
  return (
    <div className="kpi">
      <div className="kpi-top"><span>{label}</span>{icon && <Icon name={icon} size={16} />}</div>
      <div className="kpi-v" data-testid={testid}>{value}{delta && <span className={"delta " + delta.tone}>{delta.text}</span>}</div>
      {note && <div className="kpi-n">{note}</div>}
    </div>
  );
}

export function Btn({ kind = "ghost", icon, children, ...p }) {
  return (
    <button className={"btn " + kind} {...p}>
      {icon && <Icon name={icon} size={16} />}{children}
    </button>
  );
}

export function Loading() {
  return <div className="loading"><span className="spin" />{L("در حال بارگذاری…", "Loading…")}</div>;
}

export function Empty({ children }) {
  return <div className="empty">{children}</div>;
}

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
        <div className={"toast" + (t.isErr ? " err" : "")} data-testid="toast" role="status">
          <Icon name={t.isErr ? "alert" : "check"} size={16} />{t.text}
        </div>
      )}
    </ToastCtx.Provider>
  );
}
