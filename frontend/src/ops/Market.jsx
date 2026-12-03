import { useEffect, useState } from "react";
import { L, api, getLang, num, pct, toman } from "../lib.jsx";
import { PillBars } from "../charts.jsx";
import { Card, Chip, DataSource, Empty, Icon, Kpi, Loading } from "../ui.jsx";

const QUERY_NAME = {
  "snapp-q-laundry": ["مایع لباسشویی", "laundry liquid"],
  "snapp-q-laundry-black": ["مایع لباسشویی مشکی", "black laundry liquid"],
  "snapp-q-active-black": ["اکتیو مشکی", "Active black"],
  "snapp-q-laundry-baby": ["مایع لباسشویی کودک", "baby laundry liquid"],
  "snapp-q-machine-baby": ["ماشین لباسشویی کودک", "baby machine wash"],
};
const fmtDate = (d) => new Date(d + "T12:00:00Z").toLocaleDateString(getLang() === "fa" ? "fa-IR-u-nu-latn" : "en-GB", { day: "numeric", month: "long", year: "numeric" });
const delta = (a, b, better = "lower") => {
  if (a == null || b == null || a === b) return null;
  const good = better === "lower" ? b < a : b > a;
  return { tone: good ? "green" : "red", text: `${b > a ? "+" : "−"}${num(Math.abs(b - a))}` };
};

const SCALE = [0.5, 1.5];        // price relative to the product's own median; the median sits in the middle
const SAME = 0.05, WIDE = 0.2;   // spread = (max - min) / median: up to 5% nearly equal, up to 20% moderate, above that wide
const spreadLevel = (s) => (s <= SAME ? { tone: "green", fa: "تقریباً یکسان", en: "Nearly equal" }
  : s <= WIDE ? { tone: "amber", fa: "متوسط", en: "Moderate" } : { tone: "red", fa: "زیاد", en: "Wide" });
const signed = (v) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${num(Math.abs(v) * 100, 0)}%`;
const short = (t) => t.replace(/مایع لباسشویی |اکتیو |مدل |حجم |وزن /g, "").trim();

function PriceRow({ name, p, spread }) {
  const lv = spreadLevel(spread);
  const X = (v) => Math.min(100, Math.max(0, ((v / p.median - SCALE[0]) / (SCALE[1] - SCALE[0])) * 100));
  const lo = X(p.min), hi = X(p.max), same = p.max === p.min, merged = hi - lo < 9;
  return (
    <tr>
      <td style={{ minWidth: 190 }}>{short(name)}<div className="sub">{L(`${num(p.stores)} فروشگاه`, `${num(p.stores)} stores`)}</div></td>
      <td style={{ whiteSpace: "nowrap" }}>
        <Chip tone={lv.tone}>{L(lv.fa, lv.en)}</Chip>
        <div className="sub">{same ? L("قیمت همه‌ی فروشگاه‌ها یکی است", "same price in every store") : L(`اختلاف ${pct(spread, 0)}`, `${pct(spread, 0)} apart`)}</div>
      </td>
      <td className="ps-cell" title={L(`ارزان‌ترین ${signed(p.min / p.median - 1)} و گران‌ترین ${signed(p.max / p.median - 1)} نسبت به قیمت معمول`, `cheapest ${signed(p.min / p.median - 1)}, priciest ${signed(p.max / p.median - 1)} vs the typical price`)}>
        <div className="ps-track" dir="ltr">
          <i className="ps-grid" style={{ left: "25%" }} /><i className="ps-grid" style={{ left: "75%" }} /><i className="ps-mid" />
          <b className={"ps-bar " + lv.tone} style={{ left: `${same ? 50 : lo}%`, width: same ? 0 : `${hi - lo}%`, ...(same ? { minWidth: 0, width: 10, height: 10, marginLeft: -5, borderRadius: "50%" } : {}) }} />
          {same ? <span className="ps-lbl" style={{ left: "50%" }}>{L("یکسان", "equal")}</span>
            : merged ? <span className="ps-lbl" style={{ left: `${(lo + hi) / 2}%` }}>{signed(p.min / p.median - 1)} / {signed(p.max / p.median - 1)}</span>
              : <><span className="ps-lbl" style={{ left: `${lo}%` }}>{signed(p.min / p.median - 1)}</span><span className="ps-lbl" style={{ left: `${hi}%` }}>{signed(p.max / p.median - 1)}</span></>}
        </div>
      </td>
      <td className="n">{toman(p.min)}</td><td className="n"><b>{toman(p.median)}</b></td><td className="n">{toman(p.max)}</td>
    </tr>
  );
}

function PriceSpread({ ok }) {
  const rows = Object.entries(ok.brand.prices).filter(([, p]) => p.stores >= 2 && p.median)
    .map(([name, p]) => ({ name, p, spread: (p.max - p.min) / p.median })).sort((a, b) => b.spread - a.spread);
  if (!rows.length) return null;
  const cnt = (t) => rows.filter((r) => spreadLevel(r.spread).tone === t).length;
  const top = rows[0];
  return (
    <Card pad={false} testid="market-okala-prices"
      title={L("قیمت اکتیو در فروشگاه‌های اکالا", "Active's price across Okala stores")}
      sub={L("هر محصول اکتیو در فروشگاه‌های مختلف اکالا چند تومان فروخته می‌شود و قیمت‌ها چقدر با هم فرق دارند. بیشترین اختلاف اول.",
        "What each Active product costs in different Okala stores and how far the prices differ. Widest spread first.")}>
      <div className="ps-guide">
        <div>{L("«قیمت معمول» میانه‌ی قیمت همه‌ی فروشگاه‌هایی است که آن محصول را دارند (خط عمودی وسط نمودار). نوار از ارزان‌ترین تا گران‌ترین فروشگاه کشیده شده و هر چه بلندتر باشد، قیمت آن محصول بین فروشگاه‌ها بیشتر فرق می‌کند. عدد زیر نوار می‌گوید ارزان‌ترین فروشگاه چند درصد زیر و گران‌ترین چند درصد بالای قیمت معمول است.",
          "The “typical price” is the median across the stores that carry the product (the vertical line in the middle). The bar runs from the cheapest to the priciest store; the longer it is, the more that product's price differs between stores. The numbers under the bar show how far the cheapest store sits below and the priciest above the typical price.")}</div>
        <div className="ps-sum">
          <span>{L(`از ${num(rows.length)} محصول:`, `Of ${num(rows.length)} products:`)}</span>
          <Chip tone="red">{L(`${num(cnt("red"))} اختلاف زیاد`, `${num(cnt("red"))} wide`)}</Chip>
          <Chip tone="amber">{L(`${num(cnt("amber"))} متوسط`, `${num(cnt("amber"))} moderate`)}</Chip>
          <Chip tone="green">{L(`${num(cnt("green"))} تقریباً یکسان`, `${num(cnt("green"))} nearly equal`)}</Chip>
          <span className="ps-rule">{L(`· بیشترین اختلاف: ${short(top.name)} (${pct(top.spread, 0)})`, `· widest: ${short(top.name)} (${pct(top.spread, 0)})`)}</span>
        </div>
        <div className="ps-rule">{L("اختلاف = (گران‌ترین − ارزان‌ترین) ÷ قیمت معمول. تا 5% تقریباً یکسان، تا 20% متوسط، بیشتر از 20% زیاد.",
          "Spread = (priciest − cheapest) ÷ typical price. Up to 5% nearly equal, up to 20% moderate, above 20% wide.")}</div>
      </div>
      <table className="tbl"><thead><tr>
        <th>{L("محصول", "Product")}</th>
        <th>{L("اختلاف بین فروشگاه‌ها", "Spread across stores")}</th>
        <th className="ps-cell"><div className="ps-axis" dir="ltr"><span>{L("ارزان‌تر", "cheaper")}</span><span>{L("قیمت معمول", "typical")}</span><span>{L("گران‌تر", "pricier")}</span></div></th>
        <th className="n">{L("ارزان‌ترین", "Cheapest")}</th><th className="n">{L("قیمت معمول", "Typical")}</th><th className="n">{L("گران‌ترین", "Priciest")}</th>
      </tr></thead>
        <tbody>{rows.map((r) => <PriceRow key={r.name} name={r.name} p={r.p} spread={r.spread} />)}</tbody></table>
    </Card>
  );
}

export default function Market({ notify }) {
  const [list, setList] = useState(null);
  const [day, setDay] = useState(null);
  const [base, setBase] = useState("");
  const [snap, setSnap] = useState(null);
  const [prev, setPrev] = useState(null);
  useEffect(() => { api("/api/v2/market/snapshots").then((l) => { setList(l); if (l.length) setDay(l[0].date); }).catch((e) => notify(e.message, true)); }, []);
  useEffect(() => { if (day) api(`/api/v2/market/snapshots/${day}`).then(setSnap).catch((e) => notify(e.message, true)); }, [day]);
  useEffect(() => { if (base) api(`/api/v2/market/snapshots/${base}`).then(setPrev).catch((e) => notify(e.message, true)); else setPrev(null); }, [base]);

  const head = (
    <div className="page-h">
      <div><h1>{L("بازار واقعی: اکالا و اسنپ‌مارکت", "Real market: Okala & Snapp Market")}</h1>
        <p className="desc">{L("نتیجه‌ی بررسی‌های عمومی و ثابتی که در تاریخ‌های مختلف تکرار می‌شوند: جایگاه اکتیو در قفسه و جست‌وجو، پیشنهادهای جست‌وجو، و قیمت اکتیو در فروشگاه‌های مختلف. با هر اجرای تازه می‌شود دو تاریخ را مقایسه کرد.",
          "Fixed public checks repeated on different dates: Active's shelf and search positions, search suggestions, and Active's price across stores. Each new run can be compared with an earlier one.")}</p></div>
      {list && list.length > 0 && <div className="row">
        <select className="sel" value={day || ""} onChange={(e) => setDay(e.target.value)} data-testid="market-day">{list.map((s) => <option key={s.date} value={s.date}>{fmtDate(s.date)}</option>)}</select>
        {list.length > 1 && <select className="sel" value={base} onChange={(e) => setBase(e.target.value)}>
          <option value="">{L("بدون مقایسه", "No comparison")}</option>
          {list.filter((s) => s.date !== day).map((s) => <option key={s.date} value={s.date}>{L("در برابر ", "vs ")}{fmtDate(s.date)}</option>)}</select>}
      </div>}
    </div>
  );
  if (!list) return <Loading />;
  const banner = <div className="banner info" data-testid="market-real"><Icon name="globe" size={16} />
    <span>{L("داده‌ی واقعی و عمومی سایت‌ها، بدون ورود به حساب. این صفحه بیرون از دموی ارزیابی است و هیچ بخش دیگری از سامانه از این داده‌ها استفاده نمی‌کند. برای اجرای دوباره: python -m app.connectors.market_snapshot run",
      "Real public data from the sites, without logging in. This page is outside the graded demo; nothing else in the system uses this data. To run again: python -m app.connectors.market_snapshot run")}</span></div>;
  if (!list.length) return <>{head}{banner}<Empty>{L("هنوز بررسی‌ای ذخیره نشده است.", "No snapshot saved yet.")}</Empty></>;
  if (!snap) return <>{head}<Loading /></>;

  const by = Object.fromEntries(snap.checks.map((c) => [c.id, c]));
  const pb = prev ? Object.fromEntries(prev.checks.map((c) => [c.id, c])) : {};
  const ok = by["okala-textile-detergent"], cat = by["snapp-cat-laundry"], sug = by["snapp-suggest-laundry"];
  const comp = cat ? Object.entries(cat.competitors_in_top30).sort((a, b) => b[1] - a[1]).slice(0, 7) : [];
  const searches = Object.keys(QUERY_NAME).filter((k) => by[k]);
  const okBrands = ok ? Object.entries(ok.offers_by_brand).filter(([k]) => k !== "?").concat([["اکتیو", ok.brand.offers]]).sort((a, b) => b[1] - a[1]).slice(0, 6) : [];

  return (
    <>
      {head}<DataSource origins={["LIVE"]} />{banner}
      <div className="muted" style={{ fontSize: 12.5, margin: "-6px 0 12px" }}>{L(`بررسی ${fmtDate(snap.date)} · ${num(snap.checks.length)} بررسی · نقطه‌ی پیش‌فرض هر سایت در تهران`, `Snapshot ${fmtDate(snap.date)} · ${num(snap.checks.length)} checks · each site's default point in Tehran`)}</div>
      <div className="grid g4">
        {cat && <Kpi label={L("اولین جایگاه اکتیو در قفسه‌ی اسنپ‌مارکت", "Active's first shelf position, Snapp Market")} value={num(cat.brand.first_position)} icon="accounts" testid="market-first"
          note={L(`دسته‌ی شستشوی لباس؛ ${num(cat.brand.offers)} کالا از ${num(cat.offers)} (${pct(cat.brand.share, 0)})`, `laundry category; ${num(cat.brand.offers)} of ${num(cat.offers)} (${pct(cat.brand.share, 0)})`)}
          delta={delta(pb["snapp-cat-laundry"]?.brand.first_position, cat.brand.first_position)} />}
        {ok && <Kpi label={L("فروشگاه‌های اکالا که اکتیو دارند", "Okala stores carrying Active")} value={`${num(ok.brand.stores_carrying)} / ${num(ok.stores)}`} icon="accounts"
          note={L(`${num(ok.brand.offers)} پیشنهاد، ${num(ok.brand.discounted_offers)} با تخفیف`, `${num(ok.brand.offers)} offers, ${num(ok.brand.discounted_offers)} discounted`)}
          delta={delta(pb["okala-textile-detergent"]?.brand.stores_carrying, ok.brand.stores_carrying, "higher")} />}
        {sug && <Kpi label={L("رتبه‌ی اکتیو در پیشنهادهای جست‌وجو", "Active in search suggestions")} value={sug.brand_keyword_rank ? num(sug.brand_keyword_rank) : "—"} icon="media"
          note={L("برای «مایع لباسشویی» (ترتیب، نه حجم جست‌وجو)", "for “laundry liquid” (order, not volume)")} delta={delta(pb["snapp-suggest-laundry"]?.brand_keyword_rank, sug.brand_keyword_rank)} />}
        {by["snapp-q-laundry-baby"] && <Kpi label={L("جایگاه در «مایع لباسشویی کودک»", "Position for “baby laundry liquid”")} value={num(by["snapp-q-laundry-baby"].brand.first_position)} icon="sig"
          note={L(`از ${num(by["snapp-q-laundry-baby"].total_items)} نتیجه`, `of ${num(by["snapp-q-laundry-baby"].total_items)} results`)}
          delta={delta(pb["snapp-q-laundry-baby"]?.brand.first_position, by["snapp-q-laundry-baby"].brand.first_position)} />}
      </div>

        {ok && <PriceSpread ok={ok} />}
      <div className="grid g2">
        <Card pad={false} title={L("جست‌وجو در اسنپ‌مارکت", "Snapp Market search")} sub={L("جایگاه‌های اکتیو؛ بعد از صفحه‌ی اول تقریبی", "Active's positions; approximate after page 1")} testid="market-search">
          <table className="tbl"><thead><tr><th>{L("عبارت", "Query")}</th><th className="n">{L("کل نتایج", "Results")}</th><th className="n">{L("اولین جایگاه", "First")}</th><th>{L("جایگاه‌ها", "Positions")}</th></tr></thead>
            <tbody>{searches.map((k) => { const c = by[k], p = pb[k]; const d = delta(p?.brand.first_position, c.brand.first_position); return (
              <tr key={k}><td>{L(...QUERY_NAME[k])}{c.brand.ambiguous?.length ? <div className="sub">{L(`${num(c.brand.ambiguous.length)} کالای «اکتیو امو» شمرده نشد`, `${num(c.brand.ambiguous.length)} “Active Emo” item(s) not counted`)}</div> : null}</td>
                <td className="n">{num(c.total_items)}</td>
                <td className="n"><b>{c.brand.first_position == null ? "—" : num(c.brand.first_position)}</b>{d && <span className={"delta " + d.tone} style={{ marginInlineStart: 6 }}>{d.text}</span>}</td>
                <td className="sub" style={{ maxWidth: 220 }}>{c.brand.positions.length > 12 ? `${c.brand.positions.slice(0, 12).map((x) => num(x)).join("، ")} … (${num(c.brand.positions.length)})` : c.brand.positions.map((x) => num(x)).join("، ")}</td></tr>); })}
            </tbody></table>
        </Card>
        {sug && <Card title={L("پیشنهادهای جست‌وجو", "Search suggestions")} sub={L("برای «مایع لباسشویی»، به همان ترتیب سایت", "For “laundry liquid”, in the site's order")} testid="market-suggest">
          <ol style={{ margin: 0, paddingInlineStart: 22, lineHeight: 2 }}>{sug.keywords.map((w) => <li key={w}>{w.includes("اکتیو") ? <Chip tone="brand">{w}</Chip> : w}
            {prev && pb["snapp-suggest-laundry"] && !pb["snapp-suggest-laundry"].keywords.includes(w) && <> <Chip tone="green">{L("تازه", "new")}</Chip></>}</li>)}</ol>
        </Card>}
      </div>
      <div className="grid g2">
        {cat && <Card title={L("رقیب‌ها در 30 کالای اول قفسه", "Competitors in the shelf's top 30")} sub={L("اسنپ‌مارکت، دسته‌ی شستشوی لباس", "Snapp Market, laundry category")} testid="market-competitors">
          <PillBars labels={comp.map(([k]) => k)} series={[{ values: comp.map(([, v]) => v), color: "#ff6a2b" }]} height={210} format={(v) => num(v)} />
          <div className="muted" style={{ fontSize: 12.5 }}>{L(`اکتیو در 30 کالای اول: ${num(cat.brand.positions.filter((x) => x <= 30).length)}`, `Active in the top 30: ${num(cat.brand.positions.filter((x) => x <= 30).length)}`)}</div>
        </Card>}
        {ok && <Card title={L("تعداد پیشنهاد هر برند در اکالا", "Offers per brand on Okala")} sub={L("همه‌ی فروشگاه‌ها، دسته‌ی شوینده‌ی لباس", "All stores, laundry category")}>
          <PillBars labels={okBrands.map(([k]) => k)} series={[{ values: okBrands.map(([, v]) => v), color: "#7c5cff" }]} height={210} format={(v) => num(v)} />
          <div className="muted" style={{ fontSize: 12.5 }}>{L(`پیشنهادهای تخفیف‌دار: پرسیل ${num(ok.discounted_offers_by_brand["پرسیل"] || 0)}، اکتیو ${num(ok.brand.discounted_offers)}`, `Discounted offers: Persil ${num(ok.discounted_offers_by_brand["پرسیل"] || 0)}, Active ${num(ok.brand.discounted_offers)}`)}</div>
        </Card>}
      </div>
      <Card title={L("یادداشت‌ها و محدودیت‌ها", "Notes and limits")}>
        <ul className="plain" style={{ fontSize: 13 }}>
          <li>{L("قیمت اسنپ‌مارکت کمترین پیشنهاد بین فروشگاه‌های نزدیک است و موجودی را اعلام نمی‌کند.", "Snapp Market's price is the lowest offer among nearby shops and stock is not shown.")}</li>
          <li>{L("فقط یک نقطه در تهران بررسی شده؛ در محله‌های دیگر نتیجه فرق می‌کند.", "Only one point in Tehran was checked; other areas differ.")}</li>
          <li>{L("برند در اسنپ‌مارکت از اسم کالا تشخیص داده می‌شود؛ کالایی که اسم برند رقیب هم دارد («اکتیو امو») شمرده نمی‌شود.", "On Snapp Market the brand is read from the product name; items that also name a competitor (“Active Emo”) are not counted.")}</li>
          <li>{L("قیمت تبلیغات، بازدید، نرخ کلیک و حجم جست‌وجو عمومی نیستند و فقط از پنل تبلیغات پلتفرم‌ها می‌آیند.", "Ad prices, views, click rates and search volumes are not public; they come only from the platforms' ad panels.")}</li>
          <li>{L(`گزارش کامل این روز: market_checks/${snap.date}/README.md`, `Full report for this day: market_checks/${snap.date}/README.md`)}</li>
        </ul>
      </Card>
    </>
  );
}
