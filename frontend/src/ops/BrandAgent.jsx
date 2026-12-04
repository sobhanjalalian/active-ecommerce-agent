import { useEffect, useState } from "react";
import { L, api, num, post } from "../lib.jsx";
import { Btn, Card, Chip, Empty, Icon, RunList } from "../ui.jsx";
import { Collect, Item, SEV, ago, when } from "./MarketAgent.jsx";

// The brand agent's part of the «brand and market status» page: Active against its rivals on every shop, every gap
// (also the small ones) with its likely cause and what to do, the plan to get ahead, the scorecard, Okala's stores,
// and the items waiting for the manager's decision. Reads /api/v2/market/brand-agent.

const SITE = { okala: ["اکالا", "Okala"], snappmarket: ["اسنپ‌مارکت", "Snapp Market"], digikala: ["دیجی‌کالا", "Digikala"] };
const KIND = { all: ["همه‌ی محصولات", "All products"], liquid: ["مایع لباسشویی", "Laundry liquid"], powder: ["پودر لباسشویی", "Laundry powder"] };
const FACTOR = {
  presence: ["حضور", "Presence"], share: ["سهم از قفسه", "Shelf share"], assortment: ["تنوع محصول", "Range"], price: ["قیمت", "Price"],
  discount: ["تخفیف", "Discount"], stock: ["موجودی", "Stock"], shelf: ["جای محصول در فهرست", "List position"], store: ["شعبه‌ها", "Stores"],
  trend: ["تغییر نسبت به روز قبل", "Change since the day before"], search: ["جست‌وجو", "Search"], data: ["کیفیت داده", "Data quality"],
};
const REC_KIND = { brand: ["کمبود نسبت به رقبا", "Gap to rivals"], store: ["شعبه", "Store"], brand_small: ["کمبودهای کوچک", "Small gaps"], brand_data: ["کیفیت داده", "Data quality"] };
const VERDICT = { ahead: ["جلوتر", "Ahead", "green"], behind: ["عقب‌تر", "Behind", "red"], even: ["برابر", "Even", "gray"] };
const STATUS = { APPROVED: ["تأیید شد", "Approved", "green"], EDITED: ["ویرایش و تأیید شد", "Edited and approved", "green"], REJECTED: ["رد شد", "Rejected", "red"] };
const site = (p) => (SITE[p] ? L(...SITE[p]) : p || "—");
const fac = (f) => (FACTOR[f] ? L(...FACTOR[f]) : f);
const val = (r, v) => (v == null ? "—" : r.factor === "price" ? num(v) : r.unit === "%" ? `${num(v, v % 1 ? 1 : 0)}%` : num(v, v % 1 ? 1 : 0));

function Findings({ items }) {
  const [factor, setFactor] = useState("all");
  const [sev, setSev] = useState("all");
  const [all, setAll] = useState(false);
  const factors = [...new Set(items.map((f) => f.factor))];
  const shown = items.filter((f) => (factor === "all" || f.factor === factor) && (sev === "all" || f.severity === sev));
  const list = all ? shown : shown.slice(0, 15);
  return (
    <Card pad={false} testid="brand-findings" title={L(`همه‌ی کمبودها نسبت به رقبا (${num(items.length)})`, `Every gap to the rivals (${num(items.length)})`)}
      sub={L("حتی کوچک‌ترین‌ها. برای هر کدام: چه دیده شد، علت احتمالی و کاری که باید کرد.", "Even the smallest. For each: what was seen, the likely cause and what to do.")}
      actions={<div className="row" style={{ gap: 6 }}>
        <select className="sel" value={factor} onChange={(e) => setFactor(e.target.value)} data-testid="brand-factor">
          <option value="all">{L("همه‌ی عامل‌ها", "All factors")}</option>{factors.map((f) => <option key={f} value={f}>{fac(f)}</option>)}</select>
        <select className="sel" value={sev} onChange={(e) => setSev(e.target.value)}>
          <option value="all">{L("همه‌ی اهمیت‌ها", "Any importance")}</option>{["high", "medium", "low"].map((s) => <option key={s} value={s}>{L(SEV[s][0], SEV[s][1])}</option>)}</select>
      </div>}>
      <div className="tbl-wrap"><table className="tbl">
        <thead><tr><th>{L("اهمیت", "Importance")}</th><th>{L("عامل", "Factor")}</th><th>{L("چه دیده شد", "What was seen")}</th>
          <th>{L("علت احتمالی", "Likely cause")}</th><th>{L("چه باید کرد", "What to do")}</th></tr></thead>
        <tbody>{list.map((f) => <tr key={f.id}>
          <td><Chip tone={SEV[f.severity][2]}>{L(SEV[f.severity][0], SEV[f.severity][1])}</Chip></td>
          <td style={{ whiteSpace: "nowrap" }}>{fac(f.factor)}</td>
          <td style={{ minWidth: 260 }}><b>{f.title}</b><div className="sub">{f.detail}</div></td>
          <td style={{ minWidth: 180 }}>{f.cause}</td>
          <td style={{ minWidth: 220 }}>{f.action}{!f.queue && <div className="sub">{L("(پیشنهاد در صفحه‌ی بنرها و کلمات)", "(proposed on the banners page)")}</div>}</td>
        </tr>)}</tbody></table></div>
      {shown.length > 15 && <div style={{ padding: 10 }}><button className="btn ghost sm" onClick={() => setAll(!all)}>
        {all ? L("نمایش کمتر", "Show less") : L(`همه (${num(shown.length)})`, `All (${num(shown.length)})`)}</button></div>}
      {!shown.length && <Empty>{L("با این فیلتر چیزی نیست.", "Nothing with this filter.")}</Empty>}
    </Card>
  );
}

function Stores({ b }) {
  const [all, setAll] = useState(false);
  if (!b.stores || !b.stores.length) return null;
  const order = { high: 0, medium: 1, low: 2, ok: 3 };
  const rows = [...b.stores].sort((x, y) => order[x.status] - order[y.status]);
  const list = all ? rows : rows.slice(0, 12);
  return (
    <Card pad={false} testid="brand-stores" title={L(`شعبه‌های اکالا (${num(b.stores.length)} فروشگاه)`, `Okala stores (${num(b.stores.length)})`)}
      sub={L(`فروشگاه‌هایی که به نقطه‌ی جمع‌آوری می‌رسانند. «محصول اصلی» یعنی محصولی از اکتیو که دست‌کم در نیمی از فروشگاه‌ها هست (${num(b.core_products.length)} محصول).`,
        `Stores that deliver to the collection point. A «core product» is an Active product found in at least half of the stores (${num(b.core_products.length)}).`)}>
      <div className="tbl-wrap"><table className="tbl">
        <thead><tr><th>{L("فروشگاه", "Store")}</th><th>{L("وضعیت", "Status")}</th><th className="n">{L("پیشنهاد اکتیو", "Active offers")}</th>
          <th className="n">{L("سهم اکتیو", "Active share")}</th><th className="n">{L("ناموجود", "Out of stock")}</th>
          <th className="n">{L("محصول اصلی نیست", "Core missing")}</th><th className="n">{L("گران‌تر", "Dearer")}</th><th>{L("برند اول قفسه", "Shelf leader")}</th></tr></thead>
        <tbody>{list.map((s) => <tr key={s.store}>
          <td style={{ minWidth: 200 }}><b>{s.name}</b>{s.issues.length > 0 && <div className="sub">{s.issues.join("؛ ")}</div>}</td>
          <td>{s.status === "ok" ? <Chip tone="green">{L("خوب", "Good")}</Chip> : <Chip tone={SEV[s.status][2]}>{L(SEV[s.status][0], SEV[s.status][1])}</Chip>}</td>
          <td className={"n" + (s.own === 0 ? " pos" : "")}>{num(s.own)}</td><td className="n">{s.own_share == null ? "—" : `${num(s.own_share, 1)}%`}</td>
          <td className={"n" + (s.own_out ? " pos" : "")}>{num(s.own_out)}</td><td className={"n" + (s.missing_core_n ? " pos" : "")}>{num(s.missing_core_n)}</td>
          <td className={"n" + (s.dearer_n ? " pos" : "")}>{num(s.dearer_n)}</td>
          <td>{s.leader ? `${s.leader} (${num(s.leader_n)})` : "—"}</td>
        </tr>)}</tbody></table></div>
      {rows.length > 12 && <div style={{ padding: 10 }}><button className="btn ghost sm" onClick={() => setAll(!all)}>
        {all ? L("نمایش کمتر", "Show less") : L(`همه (${num(rows.length)})`, `All (${num(rows.length)})`)}</button></div>}
    </Card>
  );
}

export default function BrandAgent({ notify }) {
  const [d, setD] = useState(null);
  const [busy, setBusy] = useState(false);
  const [allPend, setAllPend] = useState(false);
  const load = () => api("/api/v2/market/brand-agent").then(setD).catch((e) => notify(e.message, true));
  useEffect(() => { load(); }, []);
  if (!d) return null;
  const b = d.brief;
  const rerun = async () => {
    setBusy(true);
    try { await post("/api/v2/market/brand-agent/run", {}); notify(L("ایجنت برند دوباره نگاه کرد.", "The brand agent looked again.")); await load(); }
    catch (e) { notify(e.message, true); } finally { setBusy(false); }
  };
  const look = d.newest_day && <Btn icon="refresh" disabled={busy} onClick={rerun}>{L("ایجنت دوباره نگاه کند", "Let the agent look again")}</Btn>;
  if (!b) return (<>
    <Collect notify={notify} onDone={load} />
    <Card testid="brand-agent" title={L("ایجنت برند", "Brand agent")} actions={look}>
      <Empty>{d.newest_day ? L("ایجنت هنوز این روز را بررسی نکرده است. دکمه‌ی «ایجنت دوباره نگاه کند» را بزنید.", "The agent has not looked at this day yet. Press the button.")
        : L("هنوز داده‌ی برندها جمع نشده است. دکمه‌ی «همین الان جمع‌آوری کن» را بزنید.", "No brand data yet. Press «Collect now».")}</Empty>
    </Card></>);
  const sc = b.scorecard || [];
  const scKinds = [...new Set(sc.map((r) => `${r.platform}|${r.kind}`))];
  return (
    <>
      <Collect notify={notify} onDone={load} />
      <Card testid="brand-agent" title={L("گزارش ایجنت برند: اکتیو در برابر رقبا", "Brand agent: Active against the rivals")}
        sub={L(`داده‌ی ${b.day}${b.previous ? `، در مقایسه با ${b.previous}` : ""} · بررسی ایجنت: ${when(b.at)} (${ago(b.at)})`,
          `Data of ${b.day}${b.previous ? `, against ${b.previous}` : ""} · agent looked: ${when(b.at)} (${ago(b.at)})`)} actions={look}>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 8 }}>
          <Chip tone="red">{L(`${num(b.counts.high)} مهم`, `${num(b.counts.high)} important`)}</Chip>
          <Chip tone="amber">{L(`${num(b.counts.medium)} متوسط`, `${num(b.counts.medium)} medium`)}</Chip>
          <Chip tone="gray">{L(`${num(b.counts.low)} کوچک`, `${num(b.counts.low)} small`)}</Chip>
          <Chip tone="green">{L(`جلوتر در ${num(b.ahead)} مورد`, `ahead in ${num(b.ahead)}`)}</Chip>
          <Chip tone="red">{L(`عقب‌تر در ${num(b.behind)} مورد`, `behind in ${num(b.behind)}`)}</Chip>
        </div>
        <b>{b.headline}</b>
        {b.llm?.text && <div className="banner info" style={{ marginTop: 8 }}><Icon name="agent" size={16} /><span>{b.llm.text}</span></div>}
        {b.by_factor?.length > 0 && <div className="tbl-wrap" style={{ marginTop: 10 }}><table className="tbl">
          <thead><tr><th>{L("عامل", "Factor")}</th><th className="n">{L("مهم", "Important")}</th><th className="n">{L("متوسط", "Medium")}</th><th className="n">{L("کوچک", "Small")}</th></tr></thead>
          <tbody>{b.by_factor.map((x) => <tr key={x.factor}><td>{fac(x.factor)}</td><td className={"n" + (x.high ? " pos" : "")}>{num(x.high)}</td>
            <td className="n">{num(x.medium)}</td><td className="n">{num(x.low)}</td></tr>)}</tbody></table></div>}
      </Card>

      {b.plan?.length > 0 && <Card testid="brand-plan" title={L("برنامه برای جلو زدن از رقبا", "Plan to get ahead of the rivals")}
        sub={L("ایجنت کمبودها را دسته کرده و به ترتیب اهمیت چیده است. هر ردیف: کار، کجا، و قدم‌های اول.", "The agent grouped the gaps and ranked them. Each row: the move, where, and the first steps.")}>
        <ol style={{ margin: 0, paddingInlineStart: 22 }}>{b.plan.map((p) => <li key={p.factor} style={{ marginBottom: 12 }}>
          <b>{p.title}</b> <Chip tone="blue">{fac(p.factor)}</Chip> <span className="muted" style={{ fontSize: 12 }}>
            {L(`${num(p.count)} مورد${p.high ? `، ${num(p.high)} مهم` : ""}`, `${num(p.count)} items${p.high ? `, ${num(p.high)} important` : ""}`)}</span>
          <div className="sub">{L("کجا: ", "Where: ")}{p.where.join("؛ ")}</div>
          <ul style={{ margin: "4px 0 0", paddingInlineStart: 18 }}>{p.steps.map((s, i) => <li key={i} className="sub">{s}</li>)}</ul>
        </li>)}</ol>
      </Card>}

      <Card testid="brand-pending" title={L(`منتظر تصمیم شما (${num(d.pending.length)})`, `Waiting for your decision (${num(d.pending.length)})`)}
        sub={L("کمبودهای مهم و متوسط یکی‌یکی، و کمبودهای کوچک هر سایت با هم. تأیید، ویرایش یا رد کنید؛ ایجنت تصمیم شما را رعایت و پیگیری می‌کند.",
          "Important and medium gaps one by one, the small ones of each shop together. Approve, edit or reject; the agent respects and follows up your decision.")}>
        {d.pending.length ? (allPend ? d.pending : d.pending.slice(0, 8)).map((r) => <Item key={r.recommendation_id} r={r} notify={notify} onDone={load} kinds={REC_KIND} />)
          : <Empty>{L("موردی منتظر تصمیم نیست.", "Nothing waits for a decision.")}</Empty>}
        {d.pending.length > 8 && <button className="btn ghost sm" onClick={() => setAllPend(!allPend)}>
          {allPend ? L("نمایش کمتر", "Show less") : L(`همه (${num(d.pending.length)})`, `All (${num(d.pending.length)})`)}</button>}
      </Card>

      {sc.length > 0 && <Card pad={false} testid="brand-scorecard" title={L("کارنامه: اکتیو در برابر رقیب", "Scorecard: Active against the rival")}
        sub={L("سهم، تنوع و جای فهرست در برابر برند اول؛ قیمت، تخفیف و موجودی در برابر پرعرضه‌ترین رقیب. قیمت به شکل شاخص است: اکتیو = 100.",
          "Share, range and list position against the leader; price, discount and stock against the biggest rival. Price as an index: Active = 100.")}>
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>{L("سایت و دسته", "Shop and kind")}</th><th>{L("عامل", "Factor")}</th><th className="n">{L("اکتیو", "Active")}</th>
            <th className="n">{L("رقیب", "Rival")}</th><th>{L("کدام رقیب", "Which rival")}</th><th>{L("نتیجه", "Result")}</th></tr></thead>
          <tbody>{scKinds.flatMap((k) => sc.filter((r) => `${r.platform}|${r.kind}` === k).map((r, i) => <tr key={k + r.factor}>
            <td>{i === 0 ? <b>{site(r.platform)}، {KIND[r.kind] ? L(...KIND[r.kind]) : r.kind}</b> : ""}</td>
            <td>{fac(r.factor)}</td><td className="n">{val(r, r.own)}</td><td className="n">{val(r, r.rival)}</td><td>{r.rival_brand}</td>
            <td>{r.verdict ? <Chip tone={VERDICT[r.verdict][2]}>{L(VERDICT[r.verdict][0], VERDICT[r.verdict][1])}</Chip> : "—"}</td></tr>))}</tbody></table></div>
      </Card>}

      <Findings items={b.findings || []} />
      <Stores b={b} />

      {b.strengths?.length > 0 && <Card testid="brand-strengths" title={L("جاهایی که اکتیو جلوتر است", "Where Active is ahead")}>
        <RunList items={b.strengths.map((t) => ({ tone: "green", title: t }))} /></Card>}

      {b.followups?.length > 0 && <Card pad={false} testid="brand-followups" title={L("پیگیری تصمیم‌های قبلی", "Follow-up of earlier decisions")}>
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>{L("تصمیم شما", "Your decision")}</th><th>{L("کی", "When")}</th><th>{L("امروز", "Today")}</th></tr></thead>
          <tbody>{b.followups.map((f) => <tr key={f.recommendation_id}><td style={{ whiteSpace: "pre-line" }}>{f.action}{f.note && <div className="sub">{f.note}</div>}</td>
            <td style={{ whiteSpace: "nowrap" }}>{when(f.decided_at)}</td>
            <td>{f.solved ? <Chip tone="green">{L("حل شد", "Solved")}</Chip> : f.today}</td></tr>)}</tbody></table></div>
      </Card>}

      {d.decided.length > 0 && <Card pad={false} testid="brand-decided" title={L("تصمیم‌های اخیر شما", "Your recent decisions")}>
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>{L("مورد", "Item")}</th><th>{L("تصمیم", "Decision")}</th><th>{L("کی", "When")}</th></tr></thead>
          <tbody>{d.decided.slice(0, 8).map((r) => { const s = STATUS[r.approval_status] || [r.approval_status, r.approval_status, "gray"];
            return <tr key={r.recommendation_id}><td>{r.finding}{r.decision_note && <div className="sub">{L("یادداشت: ", "Note: ")}{r.decision_note}</div>}</td>
              <td><Chip tone={s[2]}>{L(s[0], s[1])}</Chip></td><td style={{ whiteSpace: "nowrap" }}>{when(r.decided_at)}</td></tr>; })}</tbody></table></div>
      </Card>}
      {b.suppressed?.length > 0 && <div className="muted" style={{ fontSize: 12.5, margin: "-4px 0 12px" }}>
        {L(`${num(b.suppressed.length)} مورد را چون قبلاً درباره‌اش تصمیم گرفته‌اید، دوباره نیاورد.`, `${num(b.suppressed.length)} items not repeated because you already decided on them.`)}</div>}
    </>
  );
}
