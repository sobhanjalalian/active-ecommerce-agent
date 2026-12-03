import { useEffect, useRef, useState } from "react";
import { L, num, pct, signedPct } from "./lib.jsx";

// Two soft, glassy dashboard charts. Both read only the data they are given; colours come from the design tokens.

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

const rad = (deg) => (deg * Math.PI) / 180;
const pt = (cx, r, deg) => [cx + r * Math.cos(rad(deg)), cx + r * Math.sin(rad(deg))];
const sector = (cx, r0, r1, a0, a1) => {
  const [x0, y0] = pt(cx, r1, a0), [x1, y1] = pt(cx, r1, a1), [x2, y2] = pt(cx, r0, a1), [x3, y3] = pt(cx, r0, a0);
  const big = a1 - a0 > 180 ? 1 : 0;
  return `M${x0} ${y0}A${r1} ${r1} 0 ${big} 1 ${x1} ${y1}L${x2} ${y2}A${r0} ${r0} 0 ${big} 0 ${x3} ${y3}Z`;
};

// Chunky ring with rounded, gradient petals, a floating label on the hovered petal and one tile per part below.
// parts: [{label, value, color}]
export function PetalDonut({ parts, centerLabel, format = (v) => num(v), testid }) {
  const [hov, setHov] = useState(null);
  const uid = useRef("pd" + Math.random().toString(36).slice(2, 7)).current;
  const S = 280, cx = S / 2, rOut = 124, rIn = 58, inset = 8, gapDeg = 8;
  const items = parts.filter((p) => p.value > 0);
  const total = items.reduce((a, p) => a + p.value, 0);
  const pctOf = (v) => (total ? Math.round((v / total) * 100) : 0);
  let acc = -90;
  const petals = items.map((p, i) => {
    const span = (p.value / total) * 360, a0 = acc; acc += span;
    const g = items.length > 1 ? gapDeg : 0;
    const s0 = a0 + g / 2, s1 = Math.max(s0 + 1, a0 + span - g / 2);
    const mid = (a0 + a0 + span) / 2;
    return { ...p, i, mid, d: sector(cx, rIn + inset, rOut - inset, s0, items.length === 1 ? s0 + 359.9 : s1) };
  });
  const h = hov != null ? petals[hov] : null;
  const [lx, ly] = h ? pt(cx, (rIn + rOut) / 2 + 4, h.mid) : [0, 0];
  return (
    <div className={"petal" + (h ? " hov" : "")} data-testid={testid}>
      <div className="petal-stage">
        <svg viewBox={`0 0 ${S} ${S}`} role="img" aria-label={items.map((p) => `${p.label}: ${format(p.value)}`).join("، ")}>
          <defs>
            {petals.map((p) => (
              <linearGradient key={p.i} id={`${uid}-${p.i}`} gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="0" y2={S}>
                <stop offset="0" style={{ stopColor: `color-mix(in srgb, ${p.color} 70%, #fff)` }} />
                <stop offset="1" style={{ stopColor: p.color }} />
              </linearGradient>
            ))}
          </defs>
          {petals.map((p) => {
            const [dx, dy] = [Math.cos(rad(p.mid)) * 5, Math.sin(rad(p.mid)) * 5];
            return (
              <path key={p.i} d={p.d} className="pt" fill={`url(#${uid}-${p.i})`} stroke={`url(#${uid}-${p.i})`} strokeWidth={inset * 2} strokeLinejoin="round"
                style={{ transform: hov === p.i ? `translate(${dx}px, ${dy}px)` : "none", opacity: hov == null || hov === p.i ? 1 : 0.35 }}
                onMouseEnter={() => setHov(p.i)} onMouseLeave={() => setHov(null)}>
                <title>{`${p.label}: ${format(p.value)} (${num(pctOf(p.value))}%)`}</title>
              </path>
            );
          })}
          <circle cx={cx} cy={cx} r={rIn - 6} className="hub" />
          <text x={cx} y={cx + 6} textAnchor="middle" className="hub-v">{num(items.length)}</text>
          <text x={cx} y={cx + 26} textAnchor="middle" className="hub-l">{centerLabel}</text>
        </svg>
        {h && (
          <div className="petal-tip" style={{ left: `${(lx / S) * 100}%`, top: `${(ly / S) * 100}%` }}>
            <i style={{ background: h.color }} />{h.label} · {num(pctOf(h.value))}%<b>{format(h.value)}</b>
          </div>
        )}
      </div>
      <div className="petal-tiles">
        {parts.map((p, i) => {
          const k = items.indexOf(p);
          return (
            <div key={i} className={"tile" + (k >= 0 && hov === k ? " on" : "")} onMouseEnter={() => k >= 0 && setHov(k)} onMouseLeave={() => setHov(null)}>
              <span className="tl"><i style={{ background: p.color }} />{p.label}</span>
              <span className="tv">{format(p.value)}</span>
              <span className="tp">{num(pctOf(p.value))}%</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// Cumulative line on a soft gradient area, a dashed target line and slim daily columns at the bottom.
// days: [{day, sales, target}] oldest first.
export function AreaTrend({ days, ranges = [7, 14], testid }) {
  const opts = ranges.filter((r) => r <= days.length);
  if (!opts.includes(days.length)) opts.push(days.length);
  const [range, setRange] = useState(days.length);
  const [hov, setHov] = useState(null);
  const [ref, W] = useWidth();
  const uid = useRef("at" + Math.random().toString(36).slice(2, 7)).current;
  const rtl = false; // time always runs left to right so a rising total rises to the right, in Persian too
  const win = days.slice(-range);
  const n = win.length;
  let cs = 0, ct = 0;
  const pts = win.map((d) => { cs += d.sales; ct += d.target; return { ...d, cs, ct }; });
  const totS = cs, totT = ct, gap = totT ? totS / totT - 1 : 0;

  const H = 300, padX = 14, top = 18, bot = 30, base = H - bot;
  const maxY = Math.max(1, ...pts.map((p) => Math.max(p.cs, p.ct))) * 1.12;
  const raw = maxY / 3, pw = Math.pow(10, Math.floor(Math.log10(raw))), nn = raw / pw;
  const step = (nn <= 1 ? 1 : nn <= 2 ? 2 : nn <= 2.5 ? 2.5 : nn <= 5 ? 5 : 10) * pw, topV = Math.ceil(maxY / step) * step;
  const y = (v) => top + (base - top) * (1 - v / topV);
  const inner = W - padX * 2;
  const x = (i) => (n === 1 ? W / 2 : rtl ? W - padX - (inner * i) / (n - 1) : padX + (inner * i) / (n - 1));
  const smooth = (key) => pts.map((p, i) => {
    if (i === 0) return `M${x(0)} ${y(p[key])}`;
    const xm = (x(i - 1) + x(i)) / 2;
    return `C${xm} ${y(pts[i - 1][key])} ${xm} ${y(p[key])} ${x(i)} ${y(p[key])}`;
  }).join("");
  const line = smooth("cs"), tline = smooth("ct");
  const area = `${line}L${x(n - 1)} ${base}L${x(0)} ${base}Z`;
  const maxDay = Math.max(1, ...pts.map((p) => Math.max(p.sales, p.target)));
  const bw = Math.max(4, Math.min(16, (inner / n) * 0.42));
  const bh = (v) => Math.max(2, (v / maxDay) * 64);
  const cur = hov != null && hov < n ? hov : n - 1;
  const c = pts[cur];
  const move = (e) => {
    const r = e.currentTarget.getBoundingClientRect();
    const px = e.clientX - r.left;
    let best = 0, bd = 1e9;
    for (let i = 0; i < n; i++) { const dd = Math.abs(x(i) - px); if (dd < bd) { bd = dd; best = i; } }
    setHov(best);
  };
  const tipX = Math.min(Math.max(x(cur), 96), W - 96);
  const ticks = [];
  for (let v = 0; v <= topV + 1e-9; v += step) ticks.push(v);
  const every = n > 10 ? 2 : 1;
  return (
    <div className="trend" data-testid={testid}>
      <div className="trend-head">
        <div className="trend-stats">
          <div><span className="k">{L("فروش انباشته", "Cumulative sales")}</span>
            <span className="v">{num(totS)}</span>
            <span className={"d " + (gap >= 0 ? "up" : "dn")}>{signedPct(gap, 0)} {L("نسبت به هدف", "vs target")}</span></div>
          <div><span className="k">{L("هدف انباشته", "Cumulative target")}</span>
            <span className="v">{num(totT)}</span>
            <span className="d mu">{L(`${num(n)} روز`, `${num(n)} days`)}</span></div>
        </div>
        <div className="seg-tabs" role="tablist">
          {opts.map((r) => (
            <button key={r} role="tab" aria-selected={range === r} className={range === r ? "on" : ""} onClick={() => { setRange(r); setHov(null); }}>
              {r === days.length && opts.length > 1 && r !== 7 && r !== 14 ? L("همه", "All") : L(`${num(r)} روز`, `${r} days`)}
            </button>
          ))}
        </div>
      </div>
      <div className="trend-stage" ref={ref}>
        <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} role="img" onMouseMove={move} onMouseLeave={() => setHov(null)}
          aria-label={L("فروش انباشته در برابر هدف انباشته", "Cumulative sales vs cumulative target")}>
          <defs>
            <linearGradient id={`${uid}-a`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" style={{ stopColor: "var(--brand-2)", stopOpacity: 0.34 }} />
              <stop offset="1" style={{ stopColor: "var(--brand-2)", stopOpacity: 0.02 }} />
            </linearGradient>
            <linearGradient id={`${uid}-ln`} gradientUnits="userSpaceOnUse" x1={padX} y1="0" x2={W - padX} y2="0">
              {[0, 1, 2, 3, 4].map((k) => <stop key={k} offset={k / 4} style={{ stopColor: `var(--ln-${k})` }} />)}
            </linearGradient>
            <linearGradient id={`${uid}-b`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" style={{ stopColor: "var(--brand-2)", stopOpacity: 0.9 }} />
              <stop offset="1" style={{ stopColor: "var(--brand-2)", stopOpacity: 0.35 }} />
            </linearGradient>
          </defs>
          {ticks.map((v) => (
            <g key={v}>
              <line x1={padX} x2={W - padX} y1={y(v)} y2={y(v)} className="gl" />
              {v > 0 && <text x={rtl ? W - padX : padX} y={y(v) - 5} textAnchor={rtl ? "end" : "start"} className="tk">{num(v)}</text>}
            </g>
          ))}
          <path d={area} fill={`url(#${uid}-a)`} />
          <path d={tline} className="tgt" />
          {pts.map((p, i) => (
            <rect key={i} x={x(i) - bw / 2} y={base - bh(p.sales)} width={bw} height={bh(p.sales)} rx={Math.min(5, bw / 2)}
              fill={`url(#${uid}-b)`} opacity={i === cur ? 1 : 0.45}><title>{`${L("روز", "Day")} ${num(p.day)}: ${num(p.sales)}`}</title></rect>
          ))}
          <path d={line} className="ln" stroke={`url(#${uid}-ln)`} />
          <line x1={x(cur)} x2={x(cur)} y1={top} y2={base} className="cross" />
          <circle cx={x(cur)} cy={y(c.cs)} r="13" className="halo" />
          <circle cx={x(cur)} cy={y(c.cs)} r="5.5" className="dot" />
          {pts.map((p, i) => (i % every === 0 || i === n - 1) && (
            <text key={i} x={x(i)} y={H - 9} textAnchor="middle" className="tk">{num(p.day)}</text>
          ))}
        </svg>
        <div className="trend-tip" style={{ left: tipX, top: Math.max(8, y(c.cs) - 96) }}>
          <span className="t">{L("روز", "Day")} {num(c.day)}</span>
          <span className="m"><i className="s" />{L("فروش انباشته", "Cumulative sales")}<b>{num(c.cs)}</b></span>
          <span className="m"><i className="g" />{L("هدف انباشته", "Cumulative target")}<b>{num(c.ct)}</b></span>
          <span className="m"><i className="b" />{L("فروش همان روز", "Sales that day")}<b>{num(c.sales)}</b></span>
        </div>
      </div>
      <div className="legend" style={{ marginTop: 6 }}>
        <span><i style={{ background: "var(--brand-2)" }} />{L("فروش انباشته (خط)", "Cumulative sales (line)")}</span>
        <span><i style={{ background: "transparent", border: "1.5px dashed var(--faint)" }} />{L("هدف انباشته (خط‌چین)", "Cumulative target (dashed)")}</span>
        <span><i style={{ background: "var(--brand-2)", opacity: 0.5 }} />{L("فروش هر روز (ستون)", "Sales per day (columns)")}</span>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------------------------
// Ring with flat or round-ended arcs and a percentage bubble on every arc.
// parts: [{label, value, color}]. cap: "round" | "flat". bubble: "dark" | "light".
export function BubbleDonut({ parts, centerLabel, centerValue, format = (v) => num(v), cap = "round", bubble = "dark", testid }) {
  const [hov, setHov] = useState(null);
  const S = 270, cx = S / 2, th = 28, r = cx - th / 2 - 26, C = 2 * Math.PI * r;
  const items = parts.filter((p) => p.value > 0);
  const total = items.reduce((a, p) => a + p.value, 0);
  const pctOf = (v) => (total ? Math.round((v / total) * 100) : 0);
  const gap = items.length > 1 ? (cap === "round" ? th + 7 : 9) : 0;
  let acc = 0;
  const segs = items.map((p, i) => {
    const len = (p.value / total) * C, start = acc; acc += len;
    const ang = -90 + ((start + len / 2) / C) * 360;
    return { ...p, i, dash: Math.max(0.01, len - gap), off: -(start + gap / 2), x: cx + r * Math.cos(rad(ang)), y: cx + r * Math.sin(rad(ang)), share: p.value / total };
  });
  const h = hov != null ? segs[hov] : null;
  const big = String(h ? format(h.value) : centerValue ?? format(total));
  return (
    <div className={"bdonut" + (h ? " hov" : "")} data-testid={testid}>
      <div className="bd-stage">
        <svg viewBox={`0 0 ${S} ${S}`} role="img" aria-label={items.map((p) => `${p.label}: ${format(p.value)}`).join("، ")}>
          <circle cx={cx} cy={cx} r={r} fill="none" stroke="var(--ghost)" strokeWidth={th} opacity={total ? 0.55 : 1} />
          <g transform={`rotate(-90 ${cx} ${cx})`}>
            {segs.map((s) => (
              <circle key={s.i} cx={cx} cy={cx} r={r} fill="none" stroke={s.color} strokeWidth={hov === s.i ? th + 4 : th}
                strokeLinecap={cap === "round" && items.length > 1 ? "round" : "butt"} strokeDasharray={`${s.dash} ${C}`} strokeDashoffset={s.off}
                className="bd-seg" style={{ opacity: hov == null || hov === s.i ? 1 : 0.4 }}
                onMouseEnter={() => setHov(s.i)} onMouseLeave={() => setHov(null)}>
                <title>{`${s.label}: ${format(s.value)} (${num(pctOf(s.value))}%)`}</title>
              </circle>
            ))}
          </g>
          <text x={cx} y={cx + 4} textAnchor="middle" className="bd-v" style={{ fontSize: big.length > 7 ? 22 : big.length > 5 ? 28 : 34 }}>{big}</text>
          <text x={cx} y={cx + 28} textAnchor="middle" className="bd-l">{h ? h.label : centerLabel}</text>
        </svg>
        {segs.filter((s) => s.share >= 0.04).map((s) => (
          <span key={s.i} className={"bd-bub " + bubble + (hov === s.i ? " on" : "")} style={{ left: `${(s.x / S) * 100}%`, top: `${(s.y / S) * 100}%` }}
            onMouseEnter={() => setHov(s.i)} onMouseLeave={() => setHov(null)}>{num(pctOf(s.value))}%</span>
        ))}
      </div>
      <div className="bd-legend">
        {parts.map((p, i) => (
          <span key={i} className={hov != null && items[hov] === p ? "on" : ""}><i style={{ background: p.color }} />{p.label}<b>{format(p.value)}</b></span>
        ))}
      </div>
    </div>
  );
}

// Capsule columns. Same props as BarChart: series [{values, color, ghost, colors, name}] (ghost = hatched capsule behind).
// variant "pill": fat capsules with value labels and light-grey label chips; "thin": slim paired bars.
export function PillBars({ labels, series, height = 230, ticks = 4, format = (v) => num(v), variant = "pill", testid }) {
  const [ref, W] = useWidth();
  const [hov, setHov] = useState(null);
  const uid = useRef("pb" + Math.random().toString(36).slice(2, 7)).current;
  const rtl = typeof document !== "undefined" && document.documentElement.dir === "rtl";
  const n = labels.length;
  const solid = series.filter((s) => !s.ghost), ghosts = series.filter((s) => s.ghost);
  const padL = rtl ? 8 : 46, padR = rtl ? 46 : 8, padT = 22, padB = 44;
  const H = height + 24;
  const max = Math.max(1, ...series.flatMap((s) => s.values)) * 1.1;
  const raw = max / ticks, pw = Math.pow(10, Math.floor(Math.log10(raw))), nn = raw / pw;
  const step = (nn <= 1 ? 1 : nn <= 2 ? 2 : nn <= 2.5 ? 2.5 : nn <= 5 ? 5 : 10) * pw, top = Math.ceil(max / step) * step;
  const y = (v) => padT + (H - padT - padB) * (1 - v / top);
  const cw = (W - padL - padR) / Math.max(1, n);
  const gapIn = 4;
  const bw = variant === "thin" ? Math.min(9, cw * 0.18) : Math.min(38, (cw * 0.62 - gapIn * (solid.length - 1)) / Math.max(1, solid.length));
  const groupW = bw * solid.length + gapIn * Math.max(0, solid.length - 1);
  const slotX = (i) => padL + cw * (rtl ? n - 1 - i : i);
  const showVals = variant === "pill" && solid.length === 1 && n <= 10;
  const wrap = (lab) => {
    const t = String(lab), fit = Math.max(4, Math.floor((cw - 8) / 6.4));
    if (t.length <= fit || !t.includes(" ")) return [t.length > fit * 2 ? t.slice(0, fit * 2 - 1) + "…" : t];
    const w = t.split(" "); let best = [t, ""], diff = 1e9;
    for (let k = 1; k < w.length; k++) { const a = w.slice(0, k).join(" "), b = w.slice(k).join(" "); if (Math.abs(a.length - b.length) < diff) { diff = Math.abs(a.length - b.length); best = [a, b]; } }
    return best;
  };
  const col = (s, i) => (s.colors ? s.colors[i] : s.color || "var(--brand)");
  const ticksV = [];
  for (let v = 0; v <= top + 1e-9; v += step) ticksV.push(v);
  const hx = hov != null ? slotX(hov) + cw / 2 : 0;
  return (
    <div ref={ref} className="pillbars" style={{ position: "relative", width: "100%" }} data-testid={testid}>
      <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} role="img" className="chart">
        <defs>
          <pattern id={`${uid}-h`} width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="7" height="7" className="hatch-bg" /><line x1="0" y1="0" x2="0" y2="7" className="hatch-ln" strokeWidth="2.4" />
          </pattern>
          {solid.map((s, k) => (
            <linearGradient key={k} id={`${uid}-g${k}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" style={{ stopColor: `color-mix(in srgb, ${s.color || "var(--brand)"} 86%, #fff)` }} />
              <stop offset="1" style={{ stopColor: `color-mix(in srgb, ${s.color || "var(--brand)"} 74%, #000)` }} />
            </linearGradient>
          ))}
        </defs>
        {ticksV.map((v) => (
          <g key={v}>
            <line x1={padL} x2={W - padR} y1={y(v)} y2={y(v)} className={v === 0 ? "axis" : "grid"} />
            <text x={rtl ? W - 2 : padL - 8} y={y(v) + 4} textAnchor="end" className="tick">{format(v)}</text>
          </g>
        ))}
        {labels.map((lab, i) => {
          const x0 = slotX(i), start = x0 + (cw - groupW) / 2, ln = wrap(lab);
          const base = y(0);
          return (
            <g key={i} onMouseEnter={() => setHov(i)} onMouseLeave={() => setHov(null)}>
              <rect x={x0 + 2} y={padT - 8} width={cw - 4} height={H - padT - padB + 22} rx="14" className={"pb-col" + (hov === i ? " on" : "")} />
              {ghosts.map((s, k) => {
                const hh = Math.max(8, base - y(s.values[i]));
                return <rect key={"g" + k} x={start - 1} y={base - hh} width={groupW + 2} height={hh} rx={Math.min((groupW + 2) / 2, 18)} fill={`url(#${uid}-h)`} />;
              })}
              {solid.map((s, k) => {
                const hh = Math.max(6, base - y(s.values[i]));
                return <rect key={k} x={start + k * (bw + gapIn)} y={base - hh} width={bw} height={hh} rx={Math.min(bw / 2, hh / 2)}
                  fill={s.colors ? col(s, i) : `url(#${uid}-g${k})`} />;
              })}
              {showVals && <text x={start + groupW / 2} y={y(solid[0].values[i]) - 8} textAnchor="middle" className="pb-val">{format(solid[0].values[i])}</text>}
              <rect x={x0 + cw / 2 - Math.min(cw / 2 - 2, Math.max(...ln.map((t) => t.length)) * 3.4 + 8)} y={base + 8}
                width={Math.min(cw - 4, Math.max(...ln.map((t) => t.length)) * 6.8 + 16)} height={ln.length > 1 ? 34 : 21} rx="10.5" className="pb-chip" />
              <text x={x0 + cw / 2} y={base + 23} textAnchor="middle" className="tick" style={{ fontSize: 11 }}>
                {ln.map((t, k) => <tspan key={k} x={x0 + cw / 2} dy={k ? 13 : 0}>{t}</tspan>)}</text>
            </g>
          );
        })}
      </svg>
      {hov != null && (
        <div className="pb-tip" style={{ left: Math.min(Math.max(hx, 80), W - 80), top: Math.max(0, y(Math.max(...series.map((s) => s.values[hov] || 0))) - 12 - 22 * (series.length)) }}>
          <b>{labels[hov]}</b>
          {series.map((s, k) => (
            <span key={k}><i style={{ background: s.ghost ? "var(--faint)" : s.color || "var(--brand)" }} />{s.name ? s.name + ": " : ""}{format(s.values[hov])}</span>
          ))}
        </div>
      )}
    </div>
  );
}
