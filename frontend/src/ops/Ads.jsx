import { useEffect, useState } from "react";
import { L, api, getLang, num } from "../lib.jsx";
import { Card, Chip, DataSource, Empty, Icon, Kpi, Loading, Plat, RunList } from "../ui.jsx";
import MarketAgent from "./MarketAgent.jsx";

// Banners, sponsored places and search ranks of every brand, today next to the day before.
// Reads /api/v2/market/ads/{day}; the files come from run_daily.bat (python -m app.connectors.daily_all).

const fmtDate = (d) => new Date(d + "T12:00:00Z").toLocaleDateString(getLang() === "fa" ? "fa-IR-u-nu-latn" : "en-GB", { day: "numeric", month: "long", year: "numeric" });
const PLAT = { okala: ["اکالا", "Okala"], snappmarket: ["اسنپ‌مارکت", "Snapp Market"], digikala: ["دیجی‌کالا", "Digikala"] };
const PAGE = { home: ["صفحه‌ی اصلی", "Home page"], store: ["صفحه‌ی فروشگاه", "Store page"], search: ["صفحه‌ی جست‌وجو", "Search page"] };
const TYPE = {
  slider_a: ["بنر A", "Banner A"], slider_b: ["بنر B", "Banner B"], slider_c: ["بنر C", "Banner C"], carousel: ["ردیف برندها", "Brand row"],
  store_banner: ["بنر فروشگاه", "Store banner"], keyword: ["کلمه‌ی جست‌وجو", "Search word"], other: ["سایر", "Other"],
};
const OPP = {
  free_and_weak: ["آزاد؛ اکتیو پایین است", "Free; Active is low", "amber"],
  free_and_strong: ["آزاد؛ اکتیو بالاست", "Free; Active is high", "green"],
  rival_sponsor: ["رقیب خریده", "A rival bought it", "red"],
  own_sponsor: ["اکتیو خریده", "Active bought it", "brand"],
  absent: ["اکتیو نیست", "Active absent", "red"],
};
const STEP = { brands: ["قفسه و قیمت برندها", "Brand shelves and prices"], banners: ["بنرها", "Banners"], active_site: ["سایت اکتیو", "active.ir"], compare: ["مقایسه با دیروز", "Compare with yesterday"] };
const TONE = { warn: "amber", good: "green", info: "blue" };
const OTHER = "سایر/نامشخص";
const pl = (p) => L(...(PLAT[p] || [p, p]));
const pg = (p) => (PAGE[p] ? L(...PAGE[p]) : p);
const ty = (t) => (TYPE[t] ? L(...TYPE[t]) : t);
const brandName = (b) => (!b || b === OTHER ? L("نامشخص", "Unknown") : b);
const pct = (x) => (x == null ? "—" : `${num(x, 1)}%`);
// styles.css colours .tbl .pos red and .tbl .neg green (made for price gaps); name them by meaning here
const GOOD = "neg", BAD = "pos";

function Delta({ now, before, unit = "", upIsGood = true }) {
  if (now == null || before == null) return <span className="muted">—</span>;
  const d = now - before;
  if (Math.abs(d) < 0.05) return <span className="muted">{L("بدون تغییر", "same")}</span>;
  return <span className={(d > 0) === upIsGood ? GOOD : BAD}><bdi dir="ltr">{d > 0 ? "+" : "−"}{num(Math.abs(d), d % 1 ? 1 : 0)}{unit}</bdi></span>;
}

function BannerRows({ list }) {
  return (
    <div className="tbl-wrap"><table className="tbl">
      <thead><tr><th>{L("برند", "Brand")}</th><th>{L("کجا", "Where")}</th><th>{L("عنوان در سایت", "Title on the site")}</th><th className="n">{L("دیده شد", "Seen")}</th><th>{L("تا تاریخ", "Until")}</th></tr></thead>
      <tbody>{list.map((b, i) => (
        <tr key={(b.key || b.title) + i} className={b.advertiser === "اکتیو" ? "own" : ""}>
          <td>{b.house ? <span className="muted">{L("تبلیغ خود سایت", "The site's own")}</span> : <b>{brandName(b.advertiser)}</b>}
            {b.brand_source && !b.house && b.advertiser && <div className="sub">{b.brand_source === "label, unsure" ? L("از روی نام بنر؛ مطمئن نیست", "From the banner name; not sure") : b.brand_source === "advertiser id" ? L("از روی شناسه‌ی تبلیغ‌دهنده", "From the advertiser id") : L("از روی نام بنر", "From the banner name")}</div>}</td>
          <td>{ty(b.placement_type)}<div className="sub">{pg(b.page)}</div></td>
          <td style={{ minWidth: 180 }}>{b.target_url ? <a href={b.target_url.startsWith("http") ? b.target_url : undefined} target="_blank" rel="noreferrer"><bdi>{b.title || "—"}</bdi></a> : <bdi>{b.title || "—"}</bdi>}</td>
          <td className="n" style={{ whiteSpace: "nowrap" }}>{b.loads ? L(`${num(b.seen || 0)} از ${num(b.loads)} بار`, `${num(b.seen || 0)} of ${num(b.loads)}`) : "—"}</td>
          <td style={{ whiteSpace: "nowrap" }}><bdi dir="ltr">{b.end ? String(b.end).slice(0, 10) : "—"}</bdi></td>
        </tr>))}</tbody></table></div>
  );
}

export default function Ads({ notify }) {
  const [days, setDays] = useState(null);
  const [day, setDay] = useState(null);
  const [rep, setRep] = useState(null);
  const [plat, setPlat] = useState(null);
  const [kwPlat, setKwPlat] = useState(null);
  const [allIns, setAllIns] = useState(false);
  const [showAll, setShowAll] = useState(false);
  useEffect(() => { api("/api/v2/market/ads").then((l) => { setDays(l); if (l.length) setDay(l[0]); }).catch((e) => notify(e.message, true)); }, []);
  useEffect(() => { if (day) { setRep(null); api(`/api/v2/market/ads/${day}`).then(setRep).catch((e) => notify(e.message, true)); } }, [day]);

  const head = (
    <div className="page-h">
      <div><h1>{L("بنرها و کلمات جست‌وجو", "Banners and search words")}</h1>
        <p className="desc">{L("هر روز: کدام برند در اکالا، دیجی‌کالا و اسنپ‌مارکت بنر دارد، کدام کلمه را خریده، و اکتیو در جست‌وجوها کجاست. همه در کنار دیروز.",
          "Each day: which brand has banners on Okala, Digikala and Snapp Market, which search words are bought, and where Active ranks. All next to yesterday.")}</p></div>
      {days && days.length > 0 && <div className="row">
        <select className="sel" value={day || ""} onChange={(e) => setDay(e.target.value)} data-testid="ads-day">{days.map((d) => <option key={d} value={d}>{fmtDate(d)}</option>)}</select>
      </div>}
    </div>
  );
  const info = (
    <div className="banner info" data-testid="ads-real"><Icon name="globe" size={16} />
      <span>{L("داده‌ی واقعی صفحه‌های عمومی، بدون ورود به حساب. این‌ها «دیده‌شده» هستند، نه قیمت یا قرارداد تبلیغ. هر روز جمع‌آوری تازه: run_daily.bat",
        "Real data from public pages, no login. These are what was seen, not ad prices or contracts. Fresh collection each day: run_daily.bat")}</span>
    </div>
  );
  if (!days) return <Loading />;
  if (!days.length) return <>{head}{info}<MarketAgent notify={notify} /><Empty>{L("هنوز چیزی جمع نشده است. دستور: run_daily.bat", "Nothing collected yet. Run: run_daily.bat")}</Empty></>;
  if (!rep) return <>{head}<MarketAgent notify={notify} /><Loading /></>;

  const k = rep.kpi;
  const bPlats = Object.keys(rep.banners);
  const curB = bPlats.includes(plat) ? plat : bPlats.find((p) => rep.banners[p].status === "ok") || bPlats[0];
  const bx = curB ? rep.banners[curB] : null;
  const kPlats = Object.keys(rep.keywords);
  const curK = kPlats.includes(kwPlat) ? kwPlat : kPlats[0];
  const kx = curK ? rep.keywords[curK] : null;
  const ins = allIns ? rep.insights : rep.insights.slice(0, 10);
  const maxShare = bx && bx.status === "ok" ? Math.max(1, ...bx.brands.map((r) => r.share || 0)) : 1;
  const listShown = bx && bx.status === "ok" ? (showAll ? bx.list : bx.list.filter((b) => !b.house)) : [];

  return (
    <>
      {head}<DataSource origins={["LIVE"]} />{info}
      <MarketAgent notify={notify} />
      <h2 className="sec-h" style={{ margin: "22px 0 8px", fontSize: 17 }}>{L("جزئیات روز", "The day in detail")}</h2>
      <div className="muted" style={{ fontSize: 12.5, margin: "-6px 0 12px" }}>
        {L(`جمع‌آوری ${fmtDate(rep.date)} · مقایسه با: ${rep.previous.banners ? fmtDate(rep.previous.banners) : "روز قبلی نیست"}`,
          `Collected ${fmtDate(rep.date)} · compared with: ${rep.previous.banners ? fmtDate(rep.previous.banners) : "no earlier day"}`)}
      </div>

      <div className="grid g4">
        <Kpi label={L("بنرهای اکتیو", "Active banners")} icon="media" testid="ads-kpi-own" value={num(k.own_banners)}
          note={L(`از ${num(k.brand_banners)} بنر برندها در همه‌ی سایت‌ها`, `of ${num(k.brand_banners)} brand banners on all sites`)} />
        <Kpi label={L("بنر تازه‌ی رقبا", "New rival banners")} icon="alert" tone={k.new_rival_banners ? "amber" : "brand"} testid="ads-kpi-new" value={num(k.new_rival_banners)}
          note={L("نسبت به روز قبل", "since the day before")} />
        <Kpi label={L("اکتیو در 3 تای اول جست‌وجو", "Active in the top 3")} icon="sig" testid="ads-kpi-top3" value={L(`${num(k.own_top3)} از ${num(k.keyword_checks)}`, `${num(k.own_top3)} of ${num(k.keyword_checks)}`)}
          note={L(`در ${num(k.own_absent)} جست‌وجو اکتیو اصلاً نیست`, `absent in ${num(k.own_absent)} searches`)} />
        <Kpi label={L("کلمه‌ی آزاد برای خرید", "Free words to buy")} icon="tag" testid="ads-kpi-opp" value={num(k.opportunities)}
          note={L(`${num(k.rival_sponsored)} کلمه را رقیب خریده`, `${num(k.rival_sponsored)} bought by a rival`)} />
      </div>

      <Card title={L("خلاصه برای مدیر", "Summary for the manager")} testid="ads-insights"
        sub={L("جمله‌ها با قاعده‌های ثابت از عددهای همین روز ساخته می‌شوند. اول موردهایی که نیاز به توجه دارند.", "Sentences are built from the day's numbers by fixed rules. Items that need attention come first.")}>
        {rep.insights.length ? <RunList items={ins.map((i) => ({ tone: TONE[i.tone], title: i.text, right: <Chip tone="gray">{pl(i.platform)}</Chip> }))} />
          : <Empty>{L("امروز نکته‌ی خاصی نیست.", "Nothing special today.")}</Empty>}
        {rep.insights.length > 10 && <button className="btn ghost sm" style={{ marginTop: 8 }} onClick={() => setAllIns(!allIns)}>{allIns ? L("نمایش کمتر", "Show less") : L(`نمایش همه (${num(rep.insights.length)})`, `Show all (${num(rep.insights.length)})`)}</button>}
      </Card>

      <Card pad={false} testid="ads-banners" title={L("سهم بنر هر برند", "Banner share by brand")}
        sub={L("هر سطر یک برند. «سهم نمایش» یعنی از هر 100 بار که صفحه باز می‌شود، بنر آن برند چند بار دیده می‌شود (A همیشه، B نصف بارها، C یک‌چهارم).",
          "One row per brand. “View share”: out of every 100 page loads, how often that brand's banner shows (A always, B half, C a quarter).")}
        actions={<div className="seg">{bPlats.map((p) => <button key={p} className={p === curB ? "active" : ""} onClick={() => setPlat(p)}><Plat id={p} size={16}>{pl(p)}</Plat></button>)}</div>}>
        {!bx ? <Empty>{L("بنری جمع نشده است.", "No banners collected.")}</Empty>
          : bx.status !== "ok" ? <div className="banner info" style={{ margin: 10 }} data-testid="ads-banner-status"><Icon name="lock" size={16} />
            <span>{curB === "snappmarket"
              ? L("بنرهای صفحه‌ی اصلی اسنپ‌مارکت بدون ورود به حساب نشان داده نمی‌شوند (پاسخ سایت: 401). اگر لازم است، از روی عکس صفحه به‌صورت دستی وارد شوند.",
                "Snapp Market's home banners need a signed-in session (site answered 401). If needed, enter them by hand from a screenshot.")
              : L(`این سایت امروز جواب درست نداد: ${bx.status}`, `This site gave no usable answer today: ${bx.status}`)}</span></div>
          : <>
            <div className="tbl-wrap"><table className="tbl">
              <thead><tr><th>{L("برند", "Brand")}</th><th className="n">{L("بنر", "Banners")}</th><th className="n">A</th><th className="n">B</th><th className="n">C</th>
                <th className="n">{L("ردیف برندها", "Brand row")}</th><th className="n">{L("بنر فروشگاه", "Store")}</th><th>{L("سهم نمایش امروز", "View share today")}</th>
                <th className="n">{L("دیروز", "Yesterday")}</th><th className="n">{L("تغییر", "Change")}</th></tr></thead>
              <tbody>{bx.brands.map((r) => (
                <tr key={r.brand} className={r.own ? "own" : ""}>
                  <td><b>{brandName(r.brand)}</b>{r.own && <> <Chip tone="brand">{L("ما", "us")}</Chip></>}
                    {r.pages && r.pages.length > 0 && <div className="sub">{r.pages.map(pg).join(L("، ", ", "))}</div>}</td>
                  <td className="n">{num(r.banners)}</td><td className="n">{num(r.A)}</td><td className="n">{num(r.B)}</td><td className="n">{num(r.C)}</td>
                  <td className="n">{num(r.carousel)}</td><td className="n">{num(r.store)}</td>
                  <td style={{ minWidth: 120 }}><span className="mini"><i style={{ width: Math.max(2, ((r.share || 0) / maxShare) * 100) + "%" }} /></span> <span className="muted">{pct(r.share)}</span></td>
                  <td className="n">{r.banners_before == null ? "—" : <>{pct(r.share_before)}<div className="sub">{L(`${num(r.banners_before)} بنر`, `${num(r.banners_before)} banners`)}</div></>}</td>
                  <td className="n"><Delta now={r.share} before={r.share_before} unit="%" upIsGood={r.own} /></td>
                </tr>))}</tbody></table></div>
            <div className="notes">
              <div>{L(`بنرهای خود سایت (تبلیغ تخفیف یا خدمت خودش) جدا شمرده شدند: ${num(bx.house)} بنر.`, `The site's own promotions are counted apart: ${num(bx.house)} banners.`)}</div>
              {curB === "digikala" && <div>{L("در دیجی‌کالا برند بنر از عنوان «پارتنرشیپ-نام برند» خوانده می‌شود. «ردیف برندها» همان ردیف «محبوب‌ترین برندها»ی صفحه‌ی اصلی است و در سهم نمایش حساب نمی‌شود.",
                "On Digikala the banner's brand is read from the «پارتنرشیپ-brand» title. The “brand row” is the home page's popular-brands row and is left out of the view share.")}</div>}
              {curB === "okala" && <div>{L(`در اکالا هر صفحه ${num(bx.pages?.home?.loads || 0)} بار باز شد، چون بنرها در هر بار عوض می‌شوند. ستون «دیده شد» در فهرست زیر یعنی در چند بار از آن‌ها دیده شد.`,
                `On Okala each page was opened ${num(bx.pages?.home?.loads || 0)} times, because banners rotate. “Seen” in the list below says in how many of those loads.`)}</div>}
              {bx.empty_slots.length > 0 && <div>{L(`${num(bx.empty_slots.length)} جای بنر امروز خالی بود (کسی آن را نگرفته): `, `${num(bx.empty_slots.length)} banner slots were empty today: `)}{bx.empty_slots.map((s) => s.zone).join("، ")}</div>}
            </div>
          </>}
      </Card>

      {bx && bx.status === "ok" && <div className="grid g2">
        <Card pad={false} testid="ads-new" title={L("بنرهای تازه نسبت به دیروز", "New since yesterday")}>
          {!bx.compared ? <Empty>{L("بعد از جمع‌آوری روز بعد پر می‌شود.", "Fills in after the next day's collection.")}</Empty>
            : bx.new.length ? <BannerRows list={bx.new} /> : <Empty>{L("بنر تازه‌ای نیست.", "No new banner.")}</Empty>}
        </Card>
        <Card pad={false} testid="ads-gone" title={L("بنرهایی که دیگر نیستند", "Gone since yesterday")}>
          {!bx.compared ? <Empty>{L("بعد از جمع‌آوری روز بعد پر می‌شود.", "Fills in after the next day's collection.")}</Empty>
            : bx.gone.length ? <BannerRows list={bx.gone} /> : <Empty>{L("بنری حذف نشده است.", "None gone.")}</Empty>}
        </Card>
      </div>}

      {bx && bx.status === "ok" && <Card pad={false} testid="ads-list" title={L(`همه‌ی بنرهای ${pl(curB)} امروز`, `All ${pl(curB)} banners today`)}
        actions={<button className="btn ghost sm" onClick={() => setShowAll(!showAll)}>{showAll ? L("فقط بنرهای برندها", "Brand banners only") : L("با تبلیغ‌های خود سایت", "Include the site's own")}</button>}>
        {listShown.length ? <BannerRows list={listShown} /> : <Empty>{L("بنری از برندها دیده نشد.", "No brand banner seen.")}</Empty>}
      </Card>}

      {bx && bx.status === "ok" && bx.sponsored.length > 0 && <Card pad={false} testid="ads-sponsored" title={L("ردیف «برند ویژه» در دسته‌ها و جست‌وجوها", "“Featured brand” row in categories and searches")}
        sub={L("بالای نتیجه‌ها، یک برند جای ویژه خریده است.", "Above the results, one brand has bought a featured place.")}>
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>{L("صفحه", "Page")}</th><th>{L("امروز", "Today")}</th><th>{L("دیروز", "Yesterday")}</th></tr></thead>
          <tbody>{bx.sponsored.map((s) => (
            <tr key={s.page} className={s.brand === "اکتیو" ? "own" : ""}>
              <td>{s.page.startsWith("search:") ? L(`جست‌وجوی «${s.page.slice(7)}»`, `Search “${s.page.slice(7)}”`) : L(`دسته‌ی ${s.page.slice(9)}`, `Category ${s.page.slice(9)}`)}</td>
              <td><b>{s.brand || L("هیچ‌کس", "Nobody")}</b>{s.changed && <> <Chip tone="amber">{L("عوض شد", "changed")}</Chip></>}</td>
              <td>{s.before || "—"}</td></tr>))}</tbody></table></div>
      </Card>}

      <Card pad={false} testid="ads-keywords" title={L("اکتیو در جست‌وجوی مشتری", "Active in shopper searches")}
        sub={L("«جایگاه» = جای اولین محصول اکتیو در نتیجه‌ها (1 یعنی اول). «—» یعنی در نتیجه‌های خوانده‌شده نبود. ستون آخر می‌گوید خریدن آن کلمه ارزش بررسی دارد یا نه.",
          "“Position” = place of Active's first product in the results (1 is first). “—” means not among the results read. The last column says whether buying the word is worth a look.")}
        actions={kPlats.length > 1 && <div className="seg">{kPlats.map((p) => <button key={p} className={p === curK ? "active" : ""} onClick={() => setKwPlat(p)}><Plat id={p} size={16}>{pl(p)}</Plat></button>)}</div>}>
        {!kx ? <Empty>{L("جست‌وجویی ذخیره نشده است.", "No search saved.")}</Empty> : <>
          <div className="tbl-wrap"><table className="tbl">
            <thead><tr><th>{L("کلمه", "Word")}</th><th className="n">{L("جایگاه امروز", "Today")}</th><th className="n">{L("دیروز", "Yesterday")}</th><th className="n">{L("تغییر", "Change")}</th>
              <th className="n">{L("اکتیو در 10 تای اول", "Active in top 10")}</th><th>{L("نفر اول", "Leader")}</th><th>{L("بالاتر از اکتیو", "Above Active")}</th>
              <th>{L("برند ویژه", "Featured")}</th><th>{L("خرید کلمه", "Buy the word")}</th></tr></thead>
            <tbody>{kx.rows.map((r) => {
              const o = OPP[r.opportunity] || [r.opportunity, r.opportunity, "gray"];
              return <tr key={r.keyword}>
                <td><b>{r.keyword}</b><div className="sub">{L(`${num(r.now.results)} نتیجه خوانده شد`, `${num(r.now.results)} results read`)}</div></td>
                <td className="n"><b style={{ fontSize: 16 }}>{r.now.own_best == null ? "—" : num(r.now.own_best)}</b></td>
                <td className="n">{r.before ? (r.before.own_best == null ? "—" : num(r.before.own_best)) : <span className="muted">—</span>}</td>
                <td className="n">{r.move == null ? <span className="muted">—</span> : r.move === 0 ? <span className="muted">{L("بدون تغییر", "same")}</span>
                  : <span className={r.move > 0 ? GOOD : BAD}>{r.move > 0 ? L(`${num(r.move)} پله بالا`, `up ${num(r.move)}`) : L(`${num(-r.move)} پله پایین`, `down ${num(-r.move)}`)}</span>}</td>
                <td className="n">{num(r.now.own_top10)}</td>
                <td>{r.now.leader === "اکتیو" ? <Chip tone="brand">{L("اکتیو", "Active")}</Chip> : brandName(r.now.leader)}</td>
                <td>{r.now.above.length ? r.now.above.slice(0, 4).join(L("، ", ", ")) : <span className="muted">—</span>}</td>
                <td>{r.now.sponsored || <span className="muted">{L("ندارد", "none")}</span>}</td>
                <td><Chip tone={o[2]}>{L(o[0], o[1])}</Chip></td>
              </tr>; })}</tbody></table></div>
          <div className="notes">
            <div>{L("«آزاد؛ اکتیو پایین است» یعنی هیچ برندی آن کلمه را نخریده و اکتیو بالای نتیجه‌ها نیست؛ ارزش دارد قیمت خریدش از سایت پرسیده شود. قیمت تبلیغ در این صفحه نیست.",
              "“Free; Active is low”: nobody bought the word and Active is not near the top; worth asking the site for its price. Ad prices are not on this page.")}</div>
            {curK === "snappmarket" && <div>{L("اسنپ‌مارکت ردیف «برند ویژه» ندارد؛ پس ستون آن همیشه «ندارد» است.", "Snapp Market has no featured-brand row, so that column is always “none”.")}</div>}
          </div>
        </>}
      </Card>

      {kx && kx.suggestions.length > 0 && <Card testid="ads-suggest" title={L(`پیشنهادهای جست‌وجوی ${pl(curK)}`, `${pl(curK)} search suggestions`)}
        sub={L("کلمه‌هایی که سایت هنگام تایپ پیشنهاد می‌دهد، به همان ترتیب. سبز = تازه نسبت به دیروز. این عددِ حجم جست‌وجو نیست.", "Words the site suggests while typing, in its order. Green = new since yesterday. Not search volume.")}>
        {kx.suggestions.map((s) => (
          <div key={s.q} style={{ marginBottom: 12 }}>
            <div className="sub">{L(`برای «${s.q}»`, `for “${s.q}”`)}</div>
            <div>{s.words.map((w) => <span key={w} style={{ display: "inline-block", margin: "2px 4px 2px 0" }}>
              <Chip tone={w.includes("اکتیو") ? "brand" : s.new.includes(w) ? "green" : "gray"}>{w}</Chip></span>)}</div>
            {s.gone.length > 0 && <div className="sub">{L("دیگر پیشنهاد نمی‌شود: ", "No longer suggested: ")}{s.gone.join(L("، ", ", "))}</div>}
          </div>))}
      </Card>}

      <div className="grid g2">
        <Card testid="ads-run" title={L("آخرین اجرای روزانه", "Last daily run")}>
          {rep.run ? <div className="tbl-wrap"><table className="tbl"><tbody>
            {rep.run.steps.map((s) => <tr key={s.step}><td><b>{STEP[s.step] ? L(...STEP[s.step]) : s.step}</b></td>
              <td>{s.ok ? <Chip tone="green">{L("انجام شد", "done")}</Chip> : <Chip tone="red">{L("خطا", "failed")}</Chip>}</td>
              <td className="n">{s.seconds != null ? L(`${num(s.seconds)} ثانیه`, `${num(s.seconds)} s`) : ""}</td>
              <td className="sub"><bdi dir="ltr">{s.error || ""}</bdi></td></tr>)}
          </tbody></table></div> : <Empty>{L("برای این روز گزارش اجرا نیست.", "No run record for this day.")}</Empty>}
        </Card>
        <Card testid="ads-limits" title={L("چه چیزی را نباید از این صفحه برداشت کرد", "What not to read into this page")}>
          <ul className="plain">
            <li>{L("بنرها از یک نقطه در تهران و در یک ساعت از روز دیده شده‌اند؛ ساعت یا محله‌ی دیگر می‌تواند بنر دیگری نشان دهد.", "Banners were seen from one point in Tehran at one time of day; other hours or areas can show others.")}</li>
            <li>{L("قیمت بنر و کلمه در سایت‌ها عمومی نیست؛ این صفحه فقط می‌گوید چه کسی چه جایی را گرفته است.", "Banner and word prices are not public; this page only says who holds which place.")}</li>
            <li>{L("نام برند بنر از عنوان یا نام فایل بنر خوانده می‌شود؛ جایی که مطمئن نیست، همان‌جا نوشته شده است.", "A banner's brand is read from its title or name; where unsure, the row says so.")}</li>
            <li>{L("جایگاه جست‌وجو از صفحه‌های اول نتیجه‌ها حساب می‌شود، نه همه‌ی نتیجه‌ها.", "Search position counts the first result pages only.")}</li>
          </ul>
        </Card>
      </div>
    </>
  );
}
