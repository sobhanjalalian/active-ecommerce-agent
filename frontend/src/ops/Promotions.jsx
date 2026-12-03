import { BubbleDonut } from "../charts.jsx";
import { useEffect, useMemo, useState } from "react";
import { ACCOUNT_COLOR, L, accName, api, getLang, num, pct, post, toman } from "../lib.jsx";
import { Btn, Card, Chip, DataSource, Empty, Icon, Kpi, Loading, Plat, pressableRow } from "../ui.jsx";

const ACC = { digikala: "ACC-DIGI", snappmarket: "ACC-SNAPP", okala: "ACC-OKALA" };
const PLATFORMS = ["digikala", "okala", "snappmarket"];
const pf = (p) => accName(ACC[p] || p);
const color = (p) => ACCOUNT_COLOR[ACC[p]] || "var(--faint)";
const PRODUCT = {
  "PRD-CLEAR-450G": ["مایع دستشویی شفاف 450 گرمی", "Clear hand wash 450 g"],
  "PRD-PEARL-450G": ["مایع دستشویی صدفی 450 گرمی", "Pearl hand wash 450 g"],
  "PRD-CREAM-2000G": ["مایع دستشویی کرمی 2000 گرمی", "Cream hand wash 2000 g"],
};
const prodName = (id, title) => (PRODUCT[id] ? L(...PRODUCT[id]) : title || id || L("کالای تطبیق‌نشده", "Unmatched product"));
const COMPLIANCE = {
  BREACH: ["red", "بیش از سقف", "Above cap"], COMPLIANT: ["green", "مجاز", "Within cap"],
  UNKNOWN_NO_POLICY: ["gray", "بدون سیاست", "No policy"],
};
const EVENT = {
  STARTED: ["blue", "شروع تخفیف", "Discount started"], DISCOUNT_CHANGED: ["amber", "تغییر تخفیف", "Discount changed"],
  ENDED: ["gray", "پایان تخفیف", "Discount ended"], SUSPICIOUS_PRICE: ["red", "قیمت مشکوک", "Suspicious price"],
};
const day = (ts) => (ts ? new Date(ts).toLocaleDateString(getLang() === "fa" ? "fa-IR-u-nu-latn" : "en-GB", { day: "numeric", month: "short", year: "numeric" }) : "—");
const stamp = (ts) => (ts ? new Date(ts).toLocaleString(getLang() === "fa" ? "fa-IR-u-nu-latn" : "en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "—");

export function SampleLoader({ notify, onLoaded, what }) {
  const [busy, setBusy] = useState(false);
  const load = async () => {
    setBusy(true);
    try {
      const r = await post("/api/v2/sample/load", {});
      const n = r.status;
      notify(L(`داده‌ی نمونه بارگذاری شد: ${num(n.product_observations)} مشاهده‌ی قیمت، ${num(n.promotions)} پروموشن، ${num(n.media_performance)} ردیف هزینه‌ی رسانه`,
        `Sample loaded: ${num(n.product_observations)} price observations, ${num(n.promotions)} promotions, ${num(n.media_performance)} media rows`));
      onLoaded();
    } catch (e) { notify(e.message, true); } finally { setBusy(false); }
  };
  return (
    <Card title={L("هنوز داده‌ای وارد نشده", "No data yet")} testid="sample-loader">
      <p style={{ marginTop: 0 }}>{what}</p>
      <p className="muted" style={{ fontSize: 13 }}>{L(
        "داده‌ی نمونه از فایل بوت‌کمپ خوانده می‌شود («پایش عرضه»، «سیاست تخفیف» و «اجرای رسانه») و با برچسب «شبیه‌سازی» ذخیره می‌شود. «مرجع محاسبات» و «ورودی آزمون» خوانده نمی‌شوند. ردیف‌های خراب فایل به قرنطینه می‌روند.",
        "The sample is read from the bootcamp workbook (observations, discount policies, media execution) and stored as SIMULATED. Reference calculations and test inputs are not read. Broken rows go to quarantine.")}</p>
      <Btn kind="primary" icon="play" onClick={load} disabled={busy} data-testid="sample-load">{busy ? L("در حال بارگذاری…", "Loading…") : L("بارگذاری داده‌ی نمونه", "Load the sample data")}</Btn>
    </Card>
  );
}

function PriceLine({ points, cap, height = 190 }) {
  const w = 640, padL = 8, padR = 8, padT = 12, padB = 26;
  if (!points.length) return <Empty>{L("مشاهده‌ای نیست", "No observations")}</Empty>;
  const xs = points.map((p) => new Date(p.at).getTime());
  const ys = points.flatMap((p) => [p.sale_price, p.list_price].filter((v) => v != null));
  const x0 = Math.min(...xs), x1 = Math.max(...xs) || x0 + 1;
  const lo = Math.min(...ys) * 0.96, hi = Math.max(...ys) * 1.02;
  const X = (t) => padL + ((t - x0) / (x1 - x0 || 1)) * (w - padL - padR);
  const Y = (v) => padT + (1 - (v - lo) / (hi - lo || 1)) * (height - padT - padB);
  const path = (k) => points.filter((p) => p[k] != null).map((p, i) => `${i ? "L" : "M"}${X(new Date(p.at).getTime()).toFixed(1)},${Y(p[k]).toFixed(1)}`).join(" ");
  const ref = points.find((p) => p.list_price)?.list_price;
  return (
    <svg viewBox={`0 0 ${w} ${height}`} style={{ width: "100%", height, direction: "ltr" }} data-testid="promo-price-line" role="img"
      aria-label={L("قیمت فروش و قیمت مرجع در طول زمان", "Sale and reference price over time")}>
      {[0, 1, 2, 3].map((i) => <line key={i} x1={padL} x2={w - padR} y1={padT + (i * (height - padT - padB)) / 3} y2={padT + (i * (height - padT - padB)) / 3} stroke="var(--line)" strokeDasharray="3 4" />)}
      {cap != null && ref && <><line x1={padL} x2={w - padR} y1={Y(ref * (1 - cap))} y2={Y(ref * (1 - cap))} stroke="var(--red)" strokeDasharray="6 4" strokeWidth="1.2" />
</>}
      <path d={path("list_price")} fill="none" stroke="var(--faint)" strokeWidth="1.6" strokeDasharray="4 3" />
      <path d={path("sale_price")} fill="none" stroke="var(--brand)" strokeWidth="2.2" />
      {points.map((p, i) => p.sale_price != null && <circle key={i} cx={X(new Date(p.at).getTime())} cy={Y(p.sale_price)} r="3"
        fill={p.availability === "out_of_stock" ? "var(--red)" : "var(--brand)"}><title>{`${stamp(p.at)} — ${toman(p.sale_price)}${p.discount_pct != null ? " (" + pct(p.discount_pct, 0) + ")" : ""}`}</title></circle>)}
      <text x={padL} y={height - 6} fontSize="11" fill="var(--muted)">{day(points[0].at)}</text>
      <text x={w - padR} y={height - 6} fontSize="11" fill="var(--muted)" textAnchor="end">{day(points[points.length - 1].at)}</text>
    </svg>
  );
}

function Detail({ promo, notify }) {
  const [h, setH] = useState(null);
  const [cross, setCross] = useState(null);
  useEffect(() => {
    setH(null); setCross(null);
    api(`/api/v2/promotions/${promo.promotion_id}/history`).then(setH).catch((e) => notify(e.message, true));
    if (promo.product_id) api(`/api/v2/products/${encodeURIComponent(promo.product_id)}/cross-platform`).then(setCross).catch(() => {});
  }, [promo.promotion_id]);
  if (!h) return <Loading />;
  const byPf = {};
  (cross || []).forEach((c) => { (byPf[c.platform] = byPf[c.platform] || []).push(c.discount_pct); });
  return (
    <div className="grid g2" style={{ marginTop: 16 }} data-testid="promo-detail">
      <Card title={L(`تاریخچه قیمت: ${prodName(promo.product_id, promo.title)}`, `Price history: ${prodName(promo.product_id, promo.title)}`)}
        sub={L(`${pf(promo.platform)} · عرضه ${promo.platform_product_id} · ${num(h.observations.length)} مشاهده`, `${pf(promo.platform)} · offer ${promo.platform_product_id} · ${num(h.observations.length)} observations`)}
        actions={<div className="legend"><span><i style={{ background: "var(--brand)" }} />{L("قیمت فروش", "Sale price")}</span><span><i style={{ background: "var(--faint)" }} />{L("قیمت مرجع", "Reference")}</span>
          {promo.policy_cap != null && <span><i style={{ background: "var(--red)" }} />{L(`کف مجاز (سقف ${pct(promo.policy_cap, 0)})`, `Lowest allowed (cap ${pct(promo.policy_cap, 0)})`)}</span>}</div>}>
        <PriceLine points={h.observations} cap={promo.policy_cap} />
        {h.observations.some((o) => o.availability === "out_of_stock") && <div className="muted" style={{ fontSize: 12 }}>{L("نقطه‌ی قرمز = ناموجود در آن مشاهده", "Red dot = out of stock at that observation")}</div>}
      </Card>
      <Card title={L("رویدادها", "Events")} sub={L("تغییرهایی که خط لوله در مشاهده‌ها تشخیص داده", "Changes the pipeline detected between observations")} pad={false}>
        <table className="tbl"><thead><tr><th>{L("زمان", "When")}</th><th>{L("رویداد", "Event")}</th><th className="n">{L("قبل", "Before")}</th><th className="n">{L("بعد", "After")}</th></tr></thead>
          <tbody>{h.events.map((e) => { const t = EVENT[e.event_type] || ["gray", e.event_type, e.event_type]; return (
            <tr key={e.event_id}><td>{stamp(e.at)}</td><td><Chip tone={t[0]}>{L(t[1], t[2])}</Chip></td>
              <td className="n">{e.old_value == null ? "—" : pct(e.old_value, 0)}</td><td className="n">{e.new_value == null ? "—" : pct(e.new_value, 0)}</td></tr>); })}
          </tbody></table>
        {cross && cross.length > 0 && <div className="card-b" style={{ borderTop: "1px solid var(--line-2)" }}>
          <div className="muted" style={{ fontSize: 12.5, marginBottom: 6 }}>{L("همین کالا در پلتفرم‌های دیگر (تخفیف فعال)", "Same product on the platforms (active discounts)")}</div>
          <div className="row">{PLATFORMS.filter((p) => byPf[p]).map((p) => <Chip key={p} tone={p === promo.platform ? "brand" : "gray"}>
            {pf(p)}: {byPf[p].length > 1 ? `${pct(Math.min(...byPf[p]), 0)}–${pct(Math.max(...byPf[p]), 0)}` : pct(byPf[p][0], 0)}</Chip>)}</div>
        </div>}
      </Card>
    </div>
  );
}

export default function Promotions({ notify }) {
  const [st, setSt] = useState(null);
  const [rows, setRows] = useState(null);
  const [f, setF] = useState({ platform: "", only: "all", status: "ACTIVE" });
  const [sel, setSel] = useState(null);
  const [all, setAll] = useState(false);
  const load = () => {
    api("/api/v2/sample/status").then(setSt).catch((e) => notify(e.message, true));
    api("/api/v2/promotions?limit=200&sort=-discount_pct").then((r) => setRows(r.items)).catch((e) => notify(e.message, true));
  };
  useEffect(load, []);
  const shown = useMemo(() => (rows || []).filter((r) => (!f.platform || r.platform === f.platform) && (!f.status || r.status === f.status)
    && (f.only === "all" || r.compliance === "BREACH")), [rows, f]);
  if (!st || !rows) return <Loading />;

  const head = (
    <div className="page-h">
      <div><h1>{L("پیگیری پروموشن‌ها", "Promotion tracking")}</h1>
        <p className="desc">{L("همه‌ی تخفیف‌های اکتیو در دیجی‌کالا، اکالا و اسنپ‌مارکت: از کی شروع شده، چقدر است، با سقف مصوب می‌خواند یا نه، و چطور تغییر کرده. هر رویداد از مقایسه‌ی دو مشاهده‌ی پشت‌سرهم تشخیص داده می‌شود.",
          "Every Active discount on Digikala, Okala and Snapp Market: when it started, how deep it is, whether it is within the approved cap, and how it changed. Each event is detected by comparing consecutive observations.")}</p></div>
    </div>
  );
  if (!st.product_observations) return <>{head}<SampleLoader notify={notify} onLoaded={load}
    what={L("برای پیگیری پروموشن‌ها باید مشاهده‌ی قیمت (از فایل یا اتصال به پلتفرم) و سیاست تخفیف وارد شود.", "Tracking promotions needs price observations (from a file or a platform connection) and discount policies.")} /></>;

  const active = rows.filter((r) => r.status === "ACTIVE");
  const breaches = active.filter((r) => r.compliance === "BREACH");
  const withPct = active.filter((r) => r.discount_pct != null);
  const avg = withPct.length ? withPct.reduce((a, r) => a + r.discount_pct, 0) / withPct.length : null;
  const simulated = rows.some((r) => r.origin === "SIMULATED");
  const stale = active.filter((r) => r.freshness === "STALE" && r.origin !== "SIMULATED").length;

  return (
    <>
      {head}
      <DataSource origins={rows.map((r) => r.origin)} />
      {simulated && <div className="banner warn" data-testid="promo-simulated"><Icon name="alert" size={16} />
        <span>{L("این پروموشن‌ها از فایل نمونه‌ی بوت‌کمپ‌اند (شبیه‌سازی)، نه از پلتفرم‌ها. تاریخ‌ها هم تقویم واقعی نیستند: روز 1 سناریو روی 1 مهر 1404 گذاشته شده.",
          "These promotions come from the bootcamp sample workbook (SIMULATED), not from the platforms. Dates are a convention: scenario day 1 is placed on 1 Mehr 1404.")}</span></div>}

      <div className="grid g4">
        <Kpi label={L("پروموشن فعال", "Active promotions")} value={num(active.length)} note={L(`${num(rows.length - active.length)} تمام‌شده`, `${num(rows.length - active.length)} ended`)} icon="media" testid="promo-active" />
        <Kpi label={L("بیش از سقف مصوب", "Above the approved cap")} value={num(breaches.length)} icon="alert" testid="promo-breaches"
          delta={breaches.length ? { tone: "red", text: L("نیاز به پیگیری", "needs follow-up") } : { tone: "green", text: L("همه مجاز", "all within cap") }} />
        <Kpi label={L("میانگین تخفیف", "Average discount")} value={avg == null ? "—" : pct(avg, 1)} icon="scale" />
        {simulated ? <Kpi label={L("مشاهده‌ی قیمت", "Price observations")} value={num(st.product_observations)} icon="clock" note={L(`در ${num(new Set(rows.map((r) => r.platform_product_id)).size)} عرضه؛ ردیف‌های خراب در قرنطینه`, `across ${num(new Set(rows.map((r) => r.platform_product_id)).size)} offers; broken rows quarantined`)} />
          : <Kpi label={L("مشاهده‌ی قدیمی", "Stale observations")} value={num(stale)} icon="clock" note={L("آخرین مشاهده قدیمی‌تر از حد تازگی", "last seen longer ago than the freshness limit")} />}
      </div>

      <div className="grid g2">
        <Card title={L("پروموشن‌های فعال به تفکیک پلتفرم", "Active promotions by platform")} testid="promo-donut">
          <BubbleDonut cap="round" bubble="dark" parts={PLATFORMS.map((p) => ({ label: pf(p), value: active.filter((r) => r.platform === p).length, color: color(p) }))}
            centerLabel={L("پروموشن فعال", "active")} />
        </Card>
        <Card title={L("تخلف از سقف تخفیف", "Cap breaches")} sub={L("تخفیف نمایش‌داده‌شده بیشتر از سقف سیاست معتبر در آن روز", "Displayed discount above the policy cap valid on that day")} pad={false} testid="promo-breach-list">
          {breaches.length === 0 ? <Empty>{L("موردی نیست", "None")}</Empty> :
            <table className="tbl"><thead><tr><th>{L("کالا", "Product")}</th><th>{L("پلتفرم", "Platform")}</th><th className="n">{L("تخفیف", "Discount")}</th><th className="n">{L("سقف", "Cap")}</th></tr></thead>
              <tbody>{breaches.map((r) => <tr key={r.promotion_id} className="click" {...pressableRow(() => setSel(r))}>
                <td>{prodName(r.product_id, r.title)}<div className="sub">{r.platform_product_id} · {r.policy_id}</div></td><td><Plat id={r.platform} size={16}>{pf(r.platform)}</Plat></td>
                <td className="n" style={{ color: "var(--red)", fontWeight: 600 }}>{pct(r.discount_pct, 0)}</td><td className="n">{pct(r.policy_cap, 0)}</td></tr>)}</tbody></table>}
        </Card>
      </div>

      <Card pad={false} title={L("همه‌ی پروموشن‌ها", "All promotions")} sub={L("روی هر ردیف بزنید تا تاریخچه‌ی قیمت و رویدادها را ببینید", "Click a row for its price history and events")} testid="promo-table"
        actions={<div className="row">
          <div className="seg">{["", ...PLATFORMS].map((p) => <button key={p || "all"} className={f.platform === p ? "active" : ""} onClick={() => setF({ ...f, platform: p })}>{p ? <Plat id={p} size={16}>{pf(p)}</Plat> : L("همه", "All")}</button>)}</div>
          <div className="seg">{[["ACTIVE", "فعال", "Active"], ["ENDED", "تمام‌شده", "Ended"], ["", "همه", "All"]].map(([k, fa, en]) => <button key={k || "x"} className={f.status === k ? "active" : ""} onClick={() => setF({ ...f, status: k })}>{L(fa, en)}</button>)}</div>
          <div className="seg"><button className={f.only === "all" ? "active" : ""} onClick={() => setF({ ...f, only: "all" })}>{L("همه", "All")}</button>
            <button className={f.only === "breach" ? "active" : ""} onClick={() => setF({ ...f, only: "breach" })} data-testid="promo-filter-breach">{L("فقط تخلف", "Breaches")}</button></div>
        </div>}>
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>{L("کالا", "Product")}</th><th>{L("پلتفرم", "Platform")}</th><th className="n">{L("قیمت", "Price")}</th><th className="n">{L("تخفیف", "Discount")}</th>
            <th className="n">{L("سقف", "Cap")}</th><th>{L("وضعیت", "Status")}</th><th>{L("از", "Since")}</th><th>{L("آخرین مشاهده", "Last seen")}</th></tr></thead>
          <tbody>{(all ? shown : shown.slice(0, 15)).map((r) => { const c = COMPLIANCE[r.compliance] || ["gray", r.compliance, r.compliance]; return (
            <tr key={r.promotion_id} className={"click" + (sel?.promotion_id === r.promotion_id ? " best" : "")} {...pressableRow(() => setSel(r))} data-testid="promo-row">
              <td>{prodName(r.product_id, r.title)}<div className="sub">{r.platform_product_id}</div></td>
              <td><Plat id={r.platform} size={18}>{pf(r.platform)}</Plat></td>
              <td className="n">{toman(r.displayed_price)}{r.original_price ? <div className="sub" style={{ textDecoration: "line-through" }}>{toman(r.original_price)}</div> : null}</td>
              <td className="n">{r.discount_pct == null ? "—" : pct(r.discount_pct, 0)}</td>
              <td className="n">{r.policy_cap == null ? "—" : pct(r.policy_cap, 0)}</td>
              <td><Chip tone={c[0]}>{L(c[1], c[2])}</Chip>{r.status === "ENDED" && <> <Chip>{L("تمام‌شده", "Ended")}</Chip></>}</td>
              <td>{day(r.first_seen_at)}</td>
              <td>{day(r.last_seen_at)}{r.freshness === "STALE" && <div className="sub">{L("قدیمی", "stale")}</div>}</td>
            </tr>); })}
            {shown.length === 0 && <tr><td colSpan={8}><Empty>{L("با این فیلتر موردی نیست", "Nothing with this filter")}</Empty></td></tr>}
          </tbody></table></div>
        {shown.length > 15 && <div className="card-b" style={{ borderTop: "1px solid var(--line-2)", textAlign: "center" }}>
          <Btn onClick={() => setAll(!all)} data-testid="promo-more">{all ? L("نمایش کمتر", "Show fewer") : L(`نمایش همه (${num(shown.length)})`, `Show all (${num(shown.length)})`)}</Btn></div>}
      </Card>
      {sel && <Detail promo={sel} notify={notify} />}
    </>
  );
}
