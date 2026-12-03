import { useEffect, useState } from "react";
import { L, api, getLang, num } from "../lib.jsx";
import { Card, Chip, DataSource, Empty, Icon, Kpi, Loading, Plat, RunList, pressableRow } from "../ui.jsx";
import BrandAgent from "./BrandAgent.jsx";

const fmtDate = (d) => new Date(d + "T12:00:00Z").toLocaleDateString(getLang() === "fa" ? "fa-IR-u-nu-latn" : "en-GB", { day: "numeric", month: "long", year: "numeric" });
const PLAT = { okala: ["اکالا", "Okala"], snappmarket: ["اسنپ‌مارکت", "Snapp Market"], digikala: ["دیجی‌کالا", "Digikala"] };
const KIND = {
  all: ["همه‌ی محصولات", "All products"], liquid: ["مایع لباسشویی", "Laundry liquid"], liquid_baby: ["مایع لباسشویی کودک", "Baby laundry liquid"],
  powder: ["پودر لباسشویی", "Laundry powder"], softener: ["نرم‌کننده لباس", "Fabric softener"], pods: ["قرص و کپسول لباسشویی", "Laundry pods"],
  stain: ["لکه‌بر", "Stain remover"], dish: ["شوینده‌ی ظرف", "Dish soap"], hand_wash: ["مایع و فوم دستشویی", "Hand wash"],
  surface: ["پاک‌کننده‌ی سطوح و شیشه", "Surface and glass cleaner"], toilet: ["جرم‌گیر، سفیدکننده و توالت", "Toilet, descaler and bleach"],
  body_shampoo: ["شامپو بدن", "Body wash"], hair_shampoo: ["شامپو مو", "Hair shampoo"], baby_shampoo: ["شامپو کودک", "Baby shampoo"],
  tissue: ["دستمال کاغذی", "Tissues"], hair_conditioner: ["نرم‌کننده‌ی مو", "Hair conditioner"], sanitiser: ["ضدعفونی‌کننده", "Sanitiser"], soap: ["صابون", "Soap"], other: ["سایر", "Other"],
};
const TONE = { warn: "amber", good: "green", info: "blue" };
const QTONE = { high: "green", medium: "amber", low: "red" };
const QLABEL = { high: ["اعتماد بالا", "High trust"], medium: ["اعتماد متوسط", "Medium trust"], low: ["اعتماد پایین", "Low trust"] };
const OTHER = "سایر/نامشخص";
const pl = (p) => L(...PLAT[p]);
const brandName = (b) => (b === OTHER ? L("برند نامشخص", "Unknown brand") : b);
const arrow = (a, b) => (a == null || b == null ? "—" : `${num(a, a % 1 ? 1 : 0)} ${getLang() === "fa" ? "←" : "→"} ${num(b, b % 1 ? 1 : 0)}`);

function Mini({ value, max = 100 }) {
  return <span className="mini"><i style={{ width: Math.max(2, Math.min(100, (value / max) * 100)) + "%" }} /></span>;
}

export default function Brands({ notify }) {
  const [days, setDays] = useState(null);
  const [day, setDay] = useState(null);
  const [rep, setRep] = useState(null);
  const [plat, setPlat] = useState("okala");
  const [kind, setKind] = useState("liquid");
  const [allIns, setAllIns] = useState(false);
  const [allProd, setAllProd] = useState(false);
  useEffect(() => { api("/api/v2/market/brands").then((l) => { setDays(l); if (l.length) setDay(l[0]); }).catch((e) => notify(e.message, true)); }, []);
  useEffect(() => { if (day) api(`/api/v2/market/brands/${day}`).then(setRep).catch((e) => notify(e.message, true)); }, [day]);

  const head = (
    <div className="page-h">
      <div><h1>{L("وضعیت برند و بازار", "Brand and market status")}</h1>
        <p className="desc">{L("اکتیو در همه‌ی دسته‌هایش، در کنار برندهای دیگر در اکالا، اسنپ‌مارکت و دیجی‌کالا: حضور، قیمت هر کیلو یا لیتر، تخفیف، موجودی و جایگاه در جست‌وجو.",
          "Active in all its categories, next to the other brands on Okala, Snapp Market and Digikala: presence, price per kilo or litre, discounts, stock and search position.")}</p></div>
      {days && days.length > 0 && <div className="row">
        <select className="sel" value={day || ""} onChange={(e) => setDay(e.target.value)} data-testid="brands-day">{days.map((d) => <option key={d} value={d}>{fmtDate(d)}</option>)}</select>
      </div>}
    </div>
  );
  const banner = (
    <div className="banner info" data-testid="brands-real"><Icon name="globe" size={16} />
      <span>{L("داده‌ی واقعی و عمومی سایت‌ها، بدون ورود به حساب، با فاصله‌ی 5 ثانیه بین درخواست‌ها. این صفحه بیرون از دموی ارزیابی است. هر روز جمع‌آوری تازه: run_daily.bat",
        "Real public data from the sites, no login, 5 s between requests. This page is outside the graded demo. Fresh collection each day: run_daily.bat")}</span>
    </div>
  );
  if (!days) return <Loading />;
  if (!days.length) return <>{head}{banner}<BrandAgent notify={notify} /><Empty>{L("هنوز جمع‌آوری‌ای ذخیره نشده است. دستور: python -m app.connectors.daily_collect run", "Nothing collected yet. Run: python -m app.connectors.daily_collect run")}</Empty></>;
  if (!rep) return <>{head}<BrandAgent notify={notify} /><Loading /></>;

  const platforms = rep.platforms.map((p) => p.platform);
  const curPlat = platforms.includes(plat) ? plat : platforms[0];
  const lg = (rep.league[curPlat] || {})[kind] || (rep.league[curPlat] || {}).all;
  const kindShown = (rep.league[curPlat] || {})[kind] ? kind : "all";
  const ins = allIns ? rep.insights : rep.insights.slice(0, 8);
  const prods = (rep.products[curPlat] || []);
  const prodShown = allProd ? prods : prods.slice(0, 12);
  const pinfo = rep.platforms.find((p) => p.platform === curPlat);

  return (
    <>
      {head}<DataSource origins={["LIVE"]} />{banner}
      <BrandAgent notify={notify} />
      <h2 className="sec-h" style={{ margin: "22px 0 8px", fontSize: 17 }}>{L("جزئیات روز", "The day in detail")}</h2>
      <div className="muted" style={{ fontSize: 12.5, margin: "-6px 0 12px" }}>
        {L(`جمع‌آوری ${fmtDate(rep.date)}${rep.previous ? ` · روز قبل: ${fmtDate(rep.previous)}` : " · روز قبلی برای مقایسه نیست"}`,
          `Collected ${fmtDate(rep.date)}${rep.previous ? ` · previous day: ${fmtDate(rep.previous)}` : " · no earlier day to compare"}`)}
      </div>

      <div className="grid g3">
        {rep.platforms.map((p) => {
          const rows = (rep.overview || []).map((o) => o.platforms[p.platform]).filter((x) => x && x.place != null);
          const first = rows.filter((x) => x.place === 1).length;
          const top3 = rows.filter((x) => x.place <= 3).length;
          return <Kpi key={p.platform} label={L(`حضور اکتیو در ${pl(p.platform)}`, `Active on ${pl(p.platform)}`)} icon="accounts" testid={`brands-kpi-${p.platform}`}
            value={L(`${num(rows.length)} از ${num((rep.overview || []).filter((o) => o.platforms[p.platform]).length)} دسته`, `${num(rows.length)} of ${num((rep.overview || []).filter((o) => o.platforms[p.platform]).length)} categories`)}
            note={L(`رتبه‌ی اول در ${num(first)} دسته · سه‌ی اول در ${num(top3)} دسته`, `#1 in ${num(first)} · top 3 in ${num(top3)}`)} />;
        })}
      </div>

      <Card pad={false} testid="brands-overview" title={L("همه‌ی دسته‌های اکتیو در یک نگاه", "All Active categories at a glance")}
        sub={L("هر سطر یک دسته است. در هر خانه: رتبه‌ی اکتیو بین برندها و سهم آن از پیشنهادها. زیرش: برند اول و قیمت پرتعدادترین رقیب نسبت به اکتیو. روی سطر بزنید تا جدول کامل همان دسته باز شود.",
          "One row per category. Each cell: Active's rank among brands and its share of offers. Below: the leading brand and the main rival's price against Active. Click a row to open that category's full table.")}>
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>{L("دسته", "Category")}</th>{platforms.map((p) => <th key={p}><Plat id={p} size={16}>{pl(p)}</Plat></th>)}</tr></thead>
          <tbody>{(rep.overview || []).map((o) => (
            <tr key={o.kind} style={{ cursor: "pointer" }} {...pressableRow(() => { setKind(o.kind); const first = platforms.find((p) => o.platforms[p]); if (first) setPlat(first); })}>
              <td><b>{L(...KIND[o.kind])}</b></td>
              {platforms.map((p) => { const x = o.platforms[p];
                if (!x) return <td key={p} className="muted">—</td>;
                if (x.place == null) return <td key={p}><span className="muted">{L("اکتیو دیده نشد", "Active not seen")}</span><div className="sub">{L(`برند اول: ${brandName(x.leader)} · ${num(x.leader_share, 1)}%`, `leader: ${brandName(x.leader)} · ${num(x.leader_share, 1)}%`)}</div></td>;
                return <td key={p}>
                  <b>{L(`رتبه‌ی ${num(x.place)} از ${num(x.brands_total)}`, `#${num(x.place)} of ${num(x.brands_total)}`)}</b> <span className="muted">· {num(x.share, 1)}%</span>
                  <div className="sub">{x.place === 1 ? L("اکتیو اول است", "Active leads") : L(`اول: ${brandName(x.leader)} · ${num(x.leader_share, 1)}%`, `leader: ${brandName(x.leader)} · ${num(x.leader_share, 1)}%`)}</div>
                  {x.rival && x.rival_index != null && <div className="sub">{L(`${brandName(x.rival)}: `, `${brandName(x.rival)}: `)}<span className={x.rival_index > 100 ? "pos" : "neg"}><bdi dir="ltr">{x.rival_index >= 100 ? "+" : "−"}{num(Math.abs(x.rival_index - 100))}%</bdi></span>{L(" قیمت", " price")}</div>}
                </td>; })}
            </tr>))}</tbody></table></div>
        <div className="notes">
          <div>{L("قیمت رقیب: +30% یعنی هر کیلو یا لیتر آن رقیب 30% گران‌تر از اکتیو است (سبز برای اکتیو خوب است).", "Rival price: +30% means the rival costs 30% more per kg/L than Active (green is good for Active).")}</div>
          <div>{L("اگر در یک دسته فقط چند برند دیده شده، رتبه فقط بین همان‌ها حساب می‌شود.", "When a category shows only a few brands, rank is among those only.")}</div>
        </div>
      </Card>

      {rep.catalog && <Card pad={false} testid="brands-catalog" title={L("اکتیو از زبان سایت خودش", "Active in its own words (active.ir)")}
        sub={L(`فهرست محصولات سایت اکتیو در ${fmtDate(rep.catalog.day)}: ${num(rep.catalog.products)} محصول (ممکن است قدیمی باشد). جدول زیر نشان می‌دهد هر دسته‌ی اکتیو در هر فروشگاه آنلاین با چند محصول دیده شد.`,
          `Product list on active.ir, ${fmtDate(rep.catalog.day)}: ${num(rep.catalog.products)} products (may be out of date). The table shows how many Active products each shop shows per category.`)}>
        <div className="tbl-wrap"><table className="tbl"><tbody>
          {[[L("تولیدکننده", "Producer"), rep.catalog.company.producer], [L("کارخانه", "Factory"), `${rep.catalog.company.factory}؛ ${rep.catalog.company.second_factory || ""}`],
            [L("برندها", "Brands"), (rep.catalog.company.brands || []).join(L("، ", ", "))],
            [L("خط‌های محصول", "Product lines"), Object.entries(rep.catalog.company.lines || {}).map(([k, v]) => `${k}: ${v}`).join(" — ")],
            [L("پخش", "Distribution"), rep.catalog.company.distributor],
            [L("فروش در", "Sold at"), (rep.catalog.company.sold_at || []).join(L("، ", ", "))],
          ].map(([k, v]) => <tr key={k}><td style={{ width: 140 }}><b>{k}</b></td><td>{v}</td></tr>)}
        </tbody></table></div>
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>{L("دسته", "Category")}</th><th className="n">{L("در سایت اکتیو", "On active.ir")}</th>{platforms.map((p) => <th key={p} className="n"><Plat id={p} size={16}>{pl(p)}</Plat></th>)}</tr></thead>
          <tbody>{rep.catalog.rows.map((r) => (
            <tr key={r.kind}><td><b>{L(...KIND[r.kind])}</b>{r.not_official && <div className="sub neg">{L("در فهرست سایت اکتیو نیست؛ فهرست ممکن است قدیمی باشد", "Not in active.ir's list; the list may be out of date")}</div>}
              {r.kind === "other" && <div className="sub">{L("نرم‌کننده مو، ضدعفونی‌کننده و صابون: هنوز بخش مقایسه ندارند", "Hair conditioner, sanitiser and soap: no comparison league yet")}</div>}</td>
              <td className="n">{num(r.official)}</td>
              {platforms.map((p) => { const v = r.platforms[p];
                if (!v) return <td key={p} className="n muted">—</td>;
                return <td key={p} className="n">{v.seen ? num(v.seen) : <span className="neg">{L("دیده نشد", "not seen")}</span>}</td>; })}</tr>))}</tbody></table></div>
        <div className="notes">
          <div>{L("عدد هر خانه: چند محصول متفاوت اکتیو در آن سایت دیده شد. اندازه و بسته‌ی متفاوت جدا شمرده می‌شود، پس عدد می‌تواند از «محصول رسمی» بیشتر باشد.", "Each cell: distinct Active products seen on that site. Sizes and packs count separately, so it can exceed the official number.")}</div>
          <div>{L("«دیده نشد» یعنی در صفحه‌های خوانده‌شده نبود؛ لزوماً یعنی ناموجود نیست.", "“not seen” means absent from the pages read; not necessarily out of stock.")}</div>
        </div>
      </Card>}

      {rep.quality && <Card testid="brands-quality" title={L("چقدر می‌شود به داده‌ی امروز تکیه کرد", "How far today's data can be trusted")}
        sub={L("پیش از ساختن گزارش، داده‌ی هر فروشگاه وارسی شد. عددها دست‌کاری نمی‌شوند؛ فقط می‌گوییم تا چه حد به آن‌ها تکیه شود.", "Each shop's data was checked before the report. Numbers are not changed; this only says how far to rely on them.")}>
        <div className="tbl-wrap"><table><tbody>
          {rep.quality.platforms.map((p) => <tr key={p.platform} data-testid={`brands-quality-${p.platform}`}>
            <td style={{ width: 150 }}><b>{pl(p.platform)}</b></td>
            <td style={{ width: 130 }}><Chip tone={QTONE[p.level]}>{L(...QLABEL[p.level])}</Chip></td>
            <td>{(p.checks.filter((c) => c.level === "warn" || c.level === "bad").length
              ? p.checks.filter((c) => c.level === "warn" || c.level === "bad").map((c) => <div key={c.key} className={c.level === "bad" ? "neg" : ""}>{c.text}</div>)
              : <span className="muted">{L("مشکلی دیده نشد.", "No problem found.")}</span>)}
              {p.checks.filter((c) => c.key === "brand_kinds").map((c) => <div key={c.key} className="sub">{c.text}</div>)}</td>
          </tr>)}
        </tbody></table></div>
        {rep.quality.rules && <div className="sub" style={{ marginTop: 8 }} data-testid="brands-quality-rules">{rep.quality.rules.text}{rep.quality.rules.gaps.n ? ` ${L(`از ${num(rep.quality.rules.gaps.n)} برند خارج از فهرست، ${num(rep.quality.rules.gaps.found)} شناخته شد.`, `Of ${num(rep.quality.rules.gaps.n)} brands outside our list, ${num(rep.quality.rules.gaps.found)} are known.`)}` : ""}</div>}
      </Card>}

      <Card title={L("خلاصه برای مدیر", "Summary for the manager")} sub={L("جمله‌ها از روی عددهای همین روز و با قاعده‌های ثابت ساخته می‌شوند. اول موردهایی که نیاز به توجه دارند.", "Sentences are built from the day's numbers by fixed rules. Items that need attention come first.")} testid="brands-insights">
        <RunList items={ins.map((i) => ({ tone: TONE[i.tone], title: i.text, sub: i.caution || undefined, right: <Chip tone="gray">{pl(i.platform)}</Chip> }))} />
        {rep.insights.length > 8 && <button className="btn ghost sm" style={{ marginTop: 8 }} onClick={() => setAllIns(!allIns)}>{allIns ? L("نمایش کمتر", "Show less") : L(`نمایش همه (${num(rep.insights.length)})`, `Show all (${num(rep.insights.length)})`)}</button>}
      </Card>

      <Card pad={false} testid="brands-league" title={L("برندها در کنار هم", "Brands side by side")}
        sub={L("هر سطر یک برند است. «پیشنهاد» یعنی یک محصول در یک فروشگاه یا یک نتیجه. اکتیو با رنگ مشخص شده است.", "One row per brand. An “offer” is one product in one shop, or one result. Active is highlighted.")}
        actions={<div className="row">
          <div className="seg">{platforms.map((p) => <button key={p} className={p === curPlat ? "active" : ""} onClick={() => setPlat(p)}><Plat id={p} size={16}>{pl(p)}</Plat></button>)}</div>
          <select className="sel" value={kindShown} onChange={(e) => setKind(e.target.value)} data-testid="brands-kind">{rep.kinds.filter((k) => rep.league[curPlat]?.[k.key]).map((k) => <option key={k.key} value={k.key}>{L(...KIND[k.key])}</option>)}</select>
        </div>}>
        {curPlat === "snappmarket" && <div className="banner info" data-testid="brands-snapp-note" style={{ margin: 10 }}><Icon name="globe" size={16} /><span>{L("اسنپ‌مارکت فیلد برند ندارد؛ برند از روی نام کالا خوانده شده است. «برند نامشخص» یعنی در نام کالا برند شناخته‌شده‌ای نبود. این جدول جدا از دو سایت دیگر خوانده شود.", "Snapp Market has no brand field; the brand is read from the product name. “Unknown brand” means no known brand appeared in the name. Read this table apart from the other two sites.")}</span></div>}
        {lg ? <div className="tbl-wrap"><table className="tbl">
          <thead><tr>
            <th>{L("برند", "Brand")}</th><th>{L("پیشنهاد", "Offers")}</th><th>{L("سهم", "Share")}</th>
            {curPlat === "okala" && <th className="n">{L("فروشگاه", "Shops")}</th>}
            <th className="n">{L("تخفیف‌دار", "Discounted")}</th><th className="n">{L("عمق تخفیف", "Depth")}</th>
            <th className="n">{L("قیمت هر کیلو یا لیتر (تومان)", "Price per kg/L (IRT)")}</th><th className="n">{L("نسبت به اکتیو", "vs Active")}</th>
            {curPlat !== "snappmarket" && <th className="n">{L("موجود", "In stock")}</th>}
            <th className="n">{L("جایگاه میانه", "Median position")}</th>
          </tr></thead>
          <tbody>{lg.rows.map((r) => (
            <tr key={r.brand} className={r.own ? "own" : ""}>
              <td><b>{brandName(r.brand)}</b>{r.own && <> <Chip tone="brand">{L("ما", "us")}</Chip></>}<div className="sub">{L(`${num(r.products)} محصول`, `${num(r.products)} products`)}</div></td>
              <td className="n">{num(r.offers)}</td>
              <td style={{ minWidth: 110 }}><Mini value={r.share} max={Math.max(...lg.rows.map((x) => x.share), 1)} /> <span className="muted">{num(r.share, 1)}%</span></td>
              {curPlat === "okala" && <td className="n">{num(r.stores)}</td>}
              <td className="n">{r.disc_share == null ? "—" : `${num(r.disc_share)}%`}</td>
              <td className="n">{r.disc_pct == null ? "—" : `${num(r.disc_pct, 1)}%`}</td>
              <td className="n">{r.unit == null ? "—" : num(r.unit)}{r.unit_n < 3 && r.unit != null && <span className="sub"> {L("(کم‌داده)", "(few)")}</span>}</td>
              <td className="n">{r.own ? <span className="muted">{L("مبنا", "base")}</span> : r.price_index == null ? "—"
                : <span className={r.price_doubt ? "muted" : r.price_index > 100 ? "neg" : "pos"} title={r.price_doubt ? L("عدد مشکوک است: احتمالاً اندازه‌ی بسته درست خوانده نشده", "Doubtful: pack size probably misread") : ""}>
                  <bdi dir="ltr">{r.price_index >= 100 ? "+" : "−"}{num(Math.abs(r.price_index - 100))}%</bdi>{r.price_doubt ? " ؟" : ""}</span>}</td>
              {curPlat !== "snappmarket" && <td className="n">{r.in_stock == null ? "—" : `${num(r.in_stock)}%`}</td>}
              <td className="n">{r.rank_med == null ? "—" : num(r.rank_med, 1)}</td>
            </tr>))}</tbody></table></div> : <Empty>{L("برای این سایت داده‌ای نیست.", "No data for this site.")}</Empty>}
        <div className="notes">
          <div>{L("«نسبت به اکتیو»: قیمت هر کیلو یا لیتر آن برند نسبت به اکتیو. +28% یعنی آن برند 28% گران‌تر از اکتیو است. علامت ؟ یعنی عدد مشکوک است.", "“vs Active”: that brand's price per kg/L compared with Active. +28% means 28% dearer than Active. “?” marks a doubtful number.")}</div>
          <div>{L("«عمق تخفیف»: میانه‌ی درصد تخفیف، فقط در پیشنهادهای تخفیف‌دار. «جایگاه میانه»: هر چه کمتر، بالاتر در قفسه یا نتیجه‌ها.", "“Depth”: median discount among discounted offers only. “Median position”: lower is higher on the shelf or results.")}</div>
          {pinfo && <div>{L(`این جدول ${num(lg?.offers || 0)} پیشنهاد را می‌بیند${pinfo.listing_total ? ` (دسته در سایت ${num(pinfo.listing_total)} کالا دارد)` : ""}.`, `This table covers ${num(lg?.offers || 0)} offers${pinfo.listing_total ? ` (the site's category has ${num(pinfo.listing_total)} items)` : ""}.`)}</div>}
        </div>
      </Card>

      <Card pad={false} testid="brands-keywords" title={L("وقتی مشتری جست‌وجو می‌کند", "When a shopper searches")}
        sub={L("عدد درشت: جایگاه اولین محصول اکتیو. زیرش: چند محصول اکتیو در نتیجه‌های بررسی‌شده است و کدام برندها بالاتر آمده‌اند. اکالا جست‌وجوی عمومی ندارد.", "Big number: position of Active's first product. Below: how many Active products are among the results checked and which brands rank above.")}>
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>{L("عبارت جست‌وجو", "Search phrase")}</th>{platforms.filter((p) => p !== "okala").map((p) => <th key={p}>{pl(p)}</th>)}</tr></thead>
          <tbody>{rep.keywords.map((k) => (
            <tr key={k.keyword}><td><b>{k.keyword}</b></td>
              {platforms.filter((p) => p !== "okala").map((p) => { const v = k.platforms[p];
                if (!v) return <td key={p} className="muted">—</td>;
                return <td key={p}>
                  <b style={{ fontSize: 18 }}>{v.own_first == null ? "—" : num(v.own_first)}</b>
                  <span className="sub"> {L(`${num(v.own_count)} محصول اکتیو از ${num(v.looked_at)} نتیجه`, `${num(v.own_count)} Active of ${num(v.looked_at)} results`)}</span>
                  {v.above.length > 0 && <div className="sub">{L("بالاتر: ", "above: ")}{v.above.slice(0, 4).map(brandName).join(L("، ", ", "))}</div>}
                  {v.sponsored && <div className="sub">{L("تبلیغ: ", "sponsored: ")}{v.sponsored}</div>}
                </td>; })}</tr>))}</tbody></table></div>
      </Card>

        <Card pad={false} testid="brands-products" title={L(`محصولات اکتیو در ${pl(curPlat)}`, `Active products on ${pl(curPlat)}`)}
          sub={L("پرتعدادترین‌ها اول. جایگاه: بهترین جایگاه همان محصول در قفسه یا نتیجه‌ها.", "Most widespread first. Position: that product's best place on the shelf or results.")}>
          {prods.length ? <><div className="tbl-wrap"><table className="tbl"><thead><tr>
            <th>{L("محصول", "Product")}</th>{curPlat === "okala" && <th className="n">{L("فروشگاه", "Shops")}</th>}
            <th className="n">{L("قیمت (تومان)", "Price (IRT)")}</th><th className="n">{L("هر کیلو یا لیتر", "Per kg/L")}</th><th className="n">{L("تخفیف‌دار", "Disc.")}</th><th className="n">{L("جایگاه", "Pos.")}</th></tr></thead>
            <tbody>{prodShown.map((p) => (
              <tr key={p.title}><td style={{ minWidth: 220 }}>{p.title}</td>
                {curPlat === "okala" && <td className="n">{num(p.stores)}</td>}
                <td className="n">{num(p.sale_med)}{p.sale_min !== p.sale_max && <div className="sub"><bdi dir="ltr">{num(p.sale_min)} – {num(p.sale_max)}</bdi></div>}</td>
                <td className="n">{p.unit == null ? "—" : num(p.unit)}</td>
                <td className="n">{p.disc ? num(p.disc) : "—"}</td><td className="n">{num(p.rank_best)}</td></tr>))}</tbody></table></div>
            {prods.length > 12 && <div style={{ padding: 10 }}><button className="btn ghost sm" onClick={() => setAllProd(!allProd)}>{allProd ? L("نمایش کمتر", "Show less") : L(`نمایش همه (${num(prods.length)})`, `Show all (${num(prods.length)})`)}</button></div>}</>
            : <Empty>{L("محصولی دیده نشد.", "No product seen.")}</Empty>}
        </Card>
      <div className="grid g2">
          <Card testid="brands-suggest" title={L("پیشنهادهای جست‌وجوی اسنپ‌مارکت", "Snapp Market search suggestions")} sub={L("به همان ترتیب سایت؛ نشان‌دهنده‌ی حجم جست‌وجو نیست.", "In the site's order; not search volume.")}>
            {(rep.platforms.find((p) => p.platform === "snappmarket")?.suggestions || []).map((s) => (
              <div key={s.q} style={{ marginBottom: 10 }}><div className="sub">{L("برای «", "for “")}{s.q}{L("»", "”")}</div>
                <div>{s.words.map((w) => <span key={w} style={{ display: "inline-block", margin: "2px 4px 2px 0" }}>{w.includes("اکتیو") ? <Chip tone="brand">{w}</Chip> : <Chip tone="gray">{w}</Chip>}</span>)}</div></div>))}
          </Card>
          <Card testid="brands-limits" title={L("چه چیزی را نباید از این صفحه برداشت کرد", "What not to read into this page")}>
            <ul className="plain">
              <li>{L("فقط یک نقطه در تهران دیده شده است. هر سایت با چند دسته و چند صفحه‌ی اول بررسی می‌شود، نه همه‌ی کالاها.", "One point in Tehran only. Each site is read through several categories and their first pages, not every item.")}</li>
              <li>{L("اکالا از هر فروشگاه در هر دسته حدود 12 کالا می‌دهد؛ بخش‌های کم‌کالا (دستشویی، شامپو کودک) در آن کم‌داده‌اند.", "Okala gives about 12 items per shop per category, so thin segments (hand wash, baby shampoo) have few rows there.")}</li>
              <li>{L("قیمت هر کیلو یا لیتر از روی اندازه‌ی نوشته‌شده در عنوان محاسبه می‌شود و برای بسته‌های چندتایی تقریبی است.", "Price per kg/L comes from the size written in the title; for multi-packs it is approximate.")}</li>
              <li>{L("اسنپ‌مارکت برند را جدا نمی‌دهد؛ برند از نام کالا خوانده می‌شود و موجودی نمایش داده نمی‌شود.", "Snapp Market gives no brand field (read from the name) and no stock.")}</li>
              <li>{L("این‌ها پیشنهادهای نمایش‌داده‌شده‌اند، نه فروش. سهم بالا یعنی حضور زیاد، نه فروش زیاد.", "These are offers shown, not sales. A high share means presence, not sales.")}</li>
            </ul>
          </Card>
      </div>

      <Card pad={false} testid="brands-sources" title={L("از کجا جمع شد", "Where the data came from")}
        sub={L("هر سایت از چند دسته‌ی خودش خوانده شد. عدد اول: کالاهای خوانده‌شده، عدد دوم: کل کالاهای آن دسته در سایت.", "Each site was read through several of its own categories. First number: items read; second: all items in that category on the site.")}>
        <div className="tbl-wrap"><table className="tbl"><thead><tr><th>{L("سایت", "Site")}</th><th>{L("دسته‌های خوانده‌شده", "Categories read")}</th></tr></thead>
          <tbody>{rep.platforms.map((p) => <tr key={p.platform}><td><b>{pl(p.platform)}</b><div className="sub">{L(`${num(p.offers)} پیشنهاد · ${num(p.brands_total)} برند`, `${num(p.offers)} offers · ${num(p.brands_total)} brands`)}</div></td>
            <td>{(p.sources || []).map((x) => <span key={x.name} style={{ display: "inline-block", margin: "2px 6px 2px 0" }}><Chip tone="gray"><bdi dir="ltr">{x.name.replace("search:", "")}</bdi>{" "}{num(x.offers)}{x.total ? ` / ${num(x.total)}` : ""}</Chip></span>)}</td></tr>)}</tbody></table></div>
      </Card>

      <Card pad={false} testid="brands-changes" title={L("تغییر نسبت به روز قبل", "Change since the previous day")}
        sub={rep.previous ? L(`برای اکتیو؛ مقایسه با ${fmtDate(rep.previous)}. هر خانه: دیروز ← امروز`, `For Active; compared with ${fmtDate(rep.previous)}. Each cell: before ← now`) : L("بعد از جمع‌آوری روز بعد این جدول پر می‌شود.", "This table fills in after the next day's collection.")}>
        {rep.changes.length ? <div className="tbl-wrap"><table className="tbl"><thead><tr>
          <th>{L("سایت", "Site")}</th><th>{L("بخش", "Segment")}</th><th className="n">{L("سهم (%)", "Share (%)")}</th><th className="n">{L("تخفیف‌دار (%)", "Discounted (%)")}</th>
          <th className="n">{L("هر کیلو یا لیتر", "Per kg/L")}</th><th className="n">{L("جایگاه میانه", "Median pos.")}</th><th className="n">{L("رتبه بین برندها", "Brand rank")}</th></tr></thead>
          <tbody>{rep.changes.map((c) => <tr key={c.platform + c.kind}><td>{pl(c.platform)}</td><td>{c.kind === "all" ? L("همه", "All") : L(...KIND[c.kind])}</td>
            <td className="n">{arrow(...c.share)}</td><td className="n">{arrow(...c.disc_share)}</td><td className="n">{arrow(...c.unit)}</td><td className="n">{arrow(...c.rank_med)}</td><td className="n">{arrow(...c.place)}</td></tr>)}</tbody></table></div>
          : <Empty>{L("هنوز روز قبلی برای مقایسه نیست.", "No earlier day to compare yet.")}</Empty>}
      </Card>
    </>
  );
}
