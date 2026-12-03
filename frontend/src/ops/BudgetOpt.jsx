import { BubbleDonut, PillBars } from "../charts.jsx";
import { useEffect, useState } from "react";
import { ACCOUNT_COLOR, L, accName, api, compact, getLang, num, pct, post, toman } from "../lib.jsx";
import { Btn, Card, Chip, DataSource, Empty, Icon, Kpi, Loading, Plat, Stepper } from "../ui.jsx";
import { SampleLoader } from "./Promotions.jsx";

const ACC = { digikala: "ACC-DIGI", snappmarket: "ACC-SNAPP", okala: "ACC-OKALA" };
const PLATFORMS = ["digikala", "okala", "snappmarket"];
const pf = (p) => accName(ACC[p] || p);
const color = (p) => ACCOUNT_COLOR[ACC[p]] || "var(--faint)";
const SCEN = [["conservative", "محتاطانه", "Conservative", "#7cb9f7"], ["balanced", "متعادل", "Balanced", "#3b8ced"], ["aggressive", "تهاجمی", "Aggressive", "#1d5fae"]];
const RISK = { low: ["green", "کم", "low"], medium: ["amber", "متوسط", "medium"], high: ["red", "زیاد", "high"] };
const LINE_ST = {
  OPTIMISED: ["green", "بهینه شد", "Optimised"], INSUFFICIENT_DATA: ["gray", "داده‌ی ناکافی", "Insufficient data"],
  NOT_EXECUTABLE: ["red", "قابل اجرا نیست", "Not executable"],
};
const RUN_ST = { OPTIMAL: ["green", "بهینه", "Optimal"], INFEASIBLE: ["red", "ناممکن", "Infeasible"], INSUFFICIENT_DATA: ["gray", "داده‌ی ناکافی", "Insufficient data"] };
const REASON = [
  [/inventory unavailable/, "موجودی ندارد؛ بودجه‌ای نمی‌گیرد", "No inventory: gets no budget"],
  [/no spend history|no historical spend/, "سابقه‌ی هزینه ندارد", "No spend history"],
  [/attributed revenue/, "فروش منتسب به تبلیغ ندارد", "No attributed revenue"],
  [/margin/, "حاشیه سود نامعلوم", "Unknown margin"],
];
const reason = (r) => { const m = REASON.find(([re]) => re.test(r)); return m ? L(m[1], m[2]) : r; };
const BUDGETS = [300, 600, 900, 1500];

function chip(map, k) { const t = map[k] || ["gray", k, k]; return <Chip tone={t[0]}>{L(t[1], t[2])}</Chip>; }

export default function BudgetOpt({ notify }) {
  const [st, setSt] = useState(null);
  const [kpi, setKpi] = useState(null);
  const [form, setForm] = useState({ budget: 600, level: "platform", scenario: "balanced", margin: 35, platforms: PLATFORMS, noStock: [] });
  const [res, setRes] = useState(null);
  const [rec, setRec] = useState(null);
  const [busy, setBusy] = useState(false);
  const [runs, setRuns] = useState([]);
  const set = (k) => (v) => setForm((f) => ({ ...f, [k]: v }));
  const toggle = (k, p) => setForm((f) => ({ ...f, [k]: f[k].includes(p) ? f[k].filter((x) => x !== p) : [...f[k], p] }));

  const load = () => {
    api("/api/v2/sample/status").then(setSt).catch((e) => notify(e.message, true));
    api("/api/v2/analytics/media-kpis?group_by=platform").then(setKpi).catch((e) => notify(e.message, true));
    api("/api/v2/budgets/runs?limit=5").then((r) => setRuns(r.items)).catch(() => {});
  };
  useEffect(load, []);

  const run = async () => {
    setBusy(true);
    try {
      const overrides = {};
      form.platforms.forEach((p) => { overrides[p] = { gross_margin: form.margin / 100, ...(form.noStock.includes(p) ? { inventory_available: false } : {}) }; });
      if (form.level === "campaign") {
        // campaign lines are "platform:campaign"; the same margin and stock switch apply to each campaign of a platform
        const k = await api("/api/v2/analytics/media-kpis?group_by=campaign");
        k.forEach((x) => { const id = `${x.platform}:${x.campaign_id}`; overrides[id] = { gross_margin: form.margin / 100, ...(form.noStock.includes(x.platform) ? { inventory_available: false } : {}) }; });
      }
      const r = await post("/api/v2/budgets/optimize", { total_budget: form.budget * 1e6, level: form.level, scenario: form.scenario,
        include_platforms: form.platforms, overrides });
      setRes(r);
      const recs = await api("/api/v2/recommendations?agent=budget&status=PENDING");
      setRec(recs.items.find((x) => x.entity_id === r.opt_id) || null);
      api("/api/v2/budgets/runs?limit=5").then((x) => setRuns(x.items)).catch(() => {});
      notify(L(`اجرای ${r.opt_id} انجام شد؛ پیشنهاد عامل بودجه در صف تأیید است`, `Run ${r.opt_id} done; the budget agent's proposal is waiting for approval`));
    } catch (e) { notify(e.message, true); } finally { setBusy(false); }
  };
  const decide = async (approve) => {
    try {
      await post(`/api/v2/recommendations/${rec.recommendation_id}/${approve ? "approve" : "reject"}`, {});
      setRec({ ...rec, approval_status: approve ? "APPROVED" : "REJECTED" });
      notify(approve ? L("تأیید شد (فقط وضعیت پیش‌نویس؛ هیچ بودجه‌ای در پلتفرم‌ها جابه‌جا نمی‌شود)", "Approved (draft status only; no budget is moved on any platform)") : L("رد شد", "Rejected"));
    } catch (e) { notify(e.message, true); }
  };

  if (!st || !kpi) return <Loading />;
  const head = (
    <div className="page-h">
      <div><h1>{L("تخصیص بودجه‌ی رسانه", "Media budget allocation")}</h1>
        <p className="desc">{L("عامل بودجه از سابقه‌ی هزینه و فروش منتسب به تبلیغِ هر پلتفرم (یا هر کمپین) منحنی بازده می‌سازد و بودجه را جایی می‌گذارد که سود بیشتری بدهد، در سه سناریو. خروجی پیش‌نویس است و فقط با تأیید مدیر وضعیتش عوض می‌شود.",
          "The budget agent fits a diminishing-returns curve to each platform's (or campaign's) spend and attributed sales, and puts the budget where it earns the most contribution, in three scenarios. The output is a draft; only the manager's approval changes its status.")}</p></div>
    </div>
  );
  if (!st.media_performance) return <>{head}<SampleLoader notify={notify} onLoaded={load}
    what={L("برای تخصیص بودجه، سابقه‌ی هزینه و فروش منتسب به تبلیغ هر پلتفرم لازم است (گزارش کمپین‌ها).", "Allocating the budget needs each platform's spend and attributed sales history (campaign reports).")} /></>;

  const sim = kpi.some((k) => (k.data_origins || []).includes("SIMULATED"));
  const chosen = res && res.scenarios[res.chosen];
  return (
    <>
      {head}
      <DataSource origins={kpi.flatMap((k) => k.data_origins || [])} />
      {sim && <div className="banner warn" data-testid="budget-simulated"><Icon name="alert" size={16} />
        <span>{L("هزینه و کلیک‌ها از «اجرای رسانه»ی فایل نمونه‌اند. فایل نمونه فروشِ منتسب به تبلیغ ندارد؛ برای این‌که روش قابل نمایش باشد، فروش منتسب یک فرض است (کلمه‌ی کلیدی 7 برابر هزینه، بنر 4.5 و پیامک 3 برابر) و برچسب «برآوردی» دارد. با گزارش واقعی پلتفرم‌ها جایگزین شود.",
          "Spend and clicks come from the sample's media execution sheet. The sample has no ad-attributed sales; to demonstrate the method, attributed sales are an assumption (keywords 7× spend, banners 4.5×, SMS 3×), flagged as estimated. Replace with the platforms' real reports.")}</span></div>}

      <Card pad={false} title={L("سابقه‌ی هر پلتفرم", "History per platform")} sub={L("ورودی عامل بودجه", "What the budget agent starts from")} testid="budget-history">
        <table className="tbl"><thead><tr><th>{L("پلتفرم", "Platform")}</th><th>{L("دوره", "Period")}</th><th className="n">{L("هزینه", "Spend")}</th><th className="n">{L("کلیک", "Clicks")}</th>
          <th className="n">{L("هزینه هر کلیک", "CPC")}</th><th className="n">{L("فروش منتسب", "Attributed sales")}</th><th className="n">ROAS</th></tr></thead>
          <tbody>{kpi.map((k) => <tr key={k.platform}><td><Plat id={k.platform} size={18}>{pf(k.platform)}</Plat></td>
            <td className="sub">{num(k.rows)} {L("گزارش", "reports")}</td><td className="n">{toman(k.spend)}</td><td className="n">{num(k.clicks)}</td>
            <td className="n">{k.cpc == null ? "—" : toman(k.cpc)}</td><td className="n">{toman(k.attributed_revenue)}{k.estimated_rows ? <div className="sub">{L("برآوردی", "estimated")}</div> : null}</td>
            <td className="n">{k.roas == null ? "—" : num(k.roas, 2)}</td></tr>)}</tbody></table>
      </Card>

      <Card title={L("ورودی‌ها", "Inputs")} actions={<Btn kind="primary" icon="play" onClick={run} disabled={busy || !(form.budget > 0) || !form.platforms.length} data-testid="budget-run">{busy ? L("در حال محاسبه…", "Working…") : L("اجرای عامل بودجه", "Run the budget agent")}</Btn>}>
        <div className="grid g4" style={{ marginBottom: 0 }}>
          <div className="field"><label>{L("کل بودجه‌ی دوره", "Total budget")}</label>
            <Stepper value={form.budget} onChange={set("budget")} step={50} min={10} max={100000} suffix={L("میلیون تومان", "M IRT")} testid="budget-total" />
            <div className="presets">{BUDGETS.map((b) => <button key={b} type="button" className={form.budget === b ? "on" : ""} onClick={() => set("budget")(b)}>{b >= 1000 ? L(`${num(b / 1000, 1)} میلیارد`, `${num(b / 1000, 1)}B`) : L(`${num(b)} میلیون`, `${num(b)}M`)}</button>)}</div></div>
          <div className="field"><label>{L("سطح تخصیص", "Allocate by")}</label>
            <div className="seg">{[["platform", "پلتفرم", "Platform"], ["campaign", "کمپین", "Campaign"]].map(([k, fa, en]) => <button key={k} type="button" className={form.level === k ? "active" : ""} onClick={() => set("level")(k)}>{L(fa, en)}</button>)}</div>
            <div className="hint">{L("در سطح کمپین، کلمه‌ی کلیدی، بنر و پیامک جدا سنجیده می‌شوند", "Per campaign, keywords, banners and SMS are weighed separately")}</div></div>
          <div className="field"><label>{L("حاشیه سود ناخالص", "Gross margin")}</label>
            <Stepper value={form.margin} onChange={set("margin")} step={5} min={5} max={90} suffix="%" />
            <div className="hint">{L(`سربه‌سر: ROAS ≥ ${num(100 / form.margin, 2)}`, `Break-even: ROAS ≥ ${num(100 / form.margin, 2)}`)}</div></div>
          <div className="field"><label>{L("سناریوی پیشنهادی", "Scenario to propose")}</label>
            <select className="sel" style={{ width: "100%", height: 40 }} value={form.scenario} onChange={(e) => set("scenario")(e.target.value)}>
              {SCEN.map(([k, fa, en]) => <option key={k} value={k}>{L(fa, en)}</option>)}</select>
            <div className="hint">{L("هر سه محاسبه می‌شوند؛ این یکی به صف تأیید می‌رود", "All three are computed; this one goes to approval")}</div></div>
        </div>
        <div className="row" style={{ marginTop: 14 }}>
          <span className="muted" style={{ fontSize: 13 }}>{L("پلتفرم‌ها:", "Platforms:")}</span>
          {PLATFORMS.map((p) => <label key={p} className="row" style={{ gap: 4, fontSize: 13 }}><input type="checkbox" checked={form.platforms.includes(p)} onChange={() => toggle("platforms", p)} />{pf(p)}</label>)}
          <span className="muted" style={{ fontSize: 13, marginInlineStart: 16 }}>{L("موجودی ندارد:", "Out of stock:")}</span>
          {PLATFORMS.map((p) => <label key={p} className="row" style={{ gap: 4, fontSize: 13 }}><input type="checkbox" checked={form.noStock.includes(p)} onChange={() => toggle("noStock", p)} data-testid={`budget-nostock-${p}`} />{pf(p)}</label>)}
        </div>
      </Card>

      {res && <>
        <div className="grid g3" style={{ marginTop: 16 }} data-testid="budget-scenarios">
          {SCEN.map(([k, fa, en]) => { const s = res.scenarios[k]; const t = s.totals; return (
            <Card key={k} className={k === res.chosen ? "chosen" : ""} title={<span className="row" style={{ gap: 8 }}>{L(fa, en)}{k === res.chosen && <Chip tone="brand">{L("پیشنهاد به مدیر", "proposed")}</Chip>}</span>}
              sub={L(`β = ${num(s.assumptions.beta, 1)} · سقف ${num(s.assumptions.max_scale, 2)}× هزینه‌ی قبلی`, `β = ${num(s.assumptions.beta, 1)} · cap ${num(s.assumptions.max_scale, 2)}× past spend`)}>
              {s.status !== "OPTIMAL" ? <div>{chip(RUN_ST, s.status)}<ul className="plain">{(s.reasons || []).map((r) => <li key={r}>{reason(r)}</li>)}</ul></div> : <>
                <div className="kvrow"><span>{L("تخصیص‌یافته", "Allocated")}</span><b>{toman(t.allocated)}</b></div>
                <div className="kvrow"><span>{L("مصرف بودجه", "Budget used")}</span><b>{pct(t.utilization, 0)}</b></div>
                <div className="kvrow"><span>{L("فروش منتسب موردانتظار", "Expected attributed sales")}</span><b>{toman(t.expected_attributed_revenue)}</b></div>
                <div className="kvrow"><span>{L("سود موردانتظار", "Expected contribution")}</span><b>{toman(t.expected_attributed_contribution)}</b></div>
                <div className="kvrow"><span>ROAS</span><b>{num(t.expected_roas, 2)}</b></div>
                <div className="kvrow"><span>{L("اطمینان پیش‌بینی", "Forecast confidence")}</span><b>{pct(s.forecast_confidence, 0)}</b></div>
                <div className="kvrow"><span>{L("ریسک", "Risk")}</span>{chip(RISK, s.risk_level)}</div>
              </>}
            </Card>); })}
        </div>

        {chosen?.status === "OPTIMAL" && <div className="grid g2">
          <Card title={L("تقسیم بودجه در سه سناریو", "Allocation in the three scenarios")} sub={L("میلیون تومان، به تفکیک پلتفرم", "Million IRT, per platform")}
            actions={<div className="legend">{SCEN.map(([k, fa, en, c]) => <span key={k}><i style={{ background: c }} />{L(fa, en)}</span>)}</div>} testid="budget-bars">
            <PillBars variant="thin" labels={form.platforms.map(pf)} height={230} format={(v) => num(v)}
              series={SCEN.map(([k, fa, en, c]) => ({ name: L(fa, en), color: c, values: form.platforms.map((p) => (res.scenarios[k].by_platform?.[p] || 0) / 1e6) }))} />
          </Card>
          <Card title={L("سناریوی پیشنهادی", "Proposed scenario")} sub={L("سهم هر پلتفرم از بودجه‌ی تخصیص‌یافته", "Each platform's share of the allocated budget")} testid="budget-donut">
            <BubbleDonut cap="flat" bubble="light" parts={Object.entries(chosen.by_platform).map(([p, v]) => ({ label: pf(p), value: v, color: color(p) }))} format={compact} centerLabel={L("تخصیص", "allocated")} />
          </Card>
        </div>}

        {chosen && <Card pad={false} title={L("جزئیات سناریوی پیشنهادی", "Proposed scenario in detail")} sub={L("برای هر خط: کف و سقف مجاز، مبلغ پیشنهادی و بازده نهایی (بازده آخرین تومان)", "Per line: allowed range, proposed amount and marginal return (return on the last toman)")} testid="budget-lines">
          <div className="tbl-wrap"><table className="tbl">
            <thead><tr><th>{L("خط", "Line")}</th><th>{L("وضعیت", "Status")}</th><th className="n">{L("بازه مجاز", "Allowed range")}</th><th className="n">{L("مبلغ پیشنهادی", "Proposed")}</th>
              <th className="n">{L("فروش موردانتظار", "Expected sales")}</th><th className="n">ROAS</th><th className="n">{L("ROAS نهایی", "Marginal ROAS")}</th></tr></thead>
            <tbody>{(chosen.lines || []).map((l) => <tr key={l.line_id}>
              <td><Plat id={l.platform} size={16}>{pf(l.platform)}</Plat>{l.campaign_id && <div className="sub">{l.campaign_id}</div>}</td>
              <td>{chip(LINE_ST, l.status)}{l.reasons?.length ? <div className="sub">{l.reasons.map(reason).join("، ")}</div> : null}</td>
              <td className="n sub">{compact(l.lower)} – {compact(l.upper)}</td><td className="n"><b>{toman(l.allocation)}</b></td>
              <td className="n">{l.expected_revenue == null ? "—" : toman(l.expected_revenue)}</td>
              <td className="n">{l.expected_roas == null ? "—" : num(l.expected_roas, 2)}</td><td className="n">{l.marginal_roas == null ? "—" : num(l.marginal_roas, 2)}</td></tr>)}</tbody>
          </table></div>
          <div className="card-b" style={{ borderTop: "1px solid var(--line-2)" }}>
            <div className="muted" style={{ fontSize: 12.5, marginBottom: 6 }}>{L("توضیح عامل", "The agent's explanation")}</div>
            {getLang() === "fa" && chosen.status === "OPTIMAL" ? <ul className="plain" style={{ fontSize: 13 }}>
              <li>{chosen.totals.utilization < 0.999 ? `خرج بیشتر از ${toman(chosen.totals.allocated)} سود موردانتظار را کم می‌کند (بازده آخرین تومان کمتر از هزینه‌اش می‌شود)؛ بقیه‌ی بودجه عمداً خرج نمی‌شود.`
                : `بودجه محدودکننده است: هر خط تا جایی بودجه می‌گیرد که بازده آخرین تومانش با بقیه برابر شود (ROAS نهایی ${num((chosen.lines || []).find((l) => l.status === "OPTIMISED")?.marginal_roas, 2)}).`}</li>
              {(chosen.lines || []).filter((l) => l.status === "OPTIMISED").slice(0, 8).map((l) => <li key={l.line_id}>{pf(l.platform)}{l.campaign_id ? ` / ${l.campaign_id}` : ""}: {toman(l.allocation)}؛ ROAS موردانتظار {num(l.expected_roas, 2)}</li>)}
              {(chosen.lines || []).filter((l) => l.status !== "OPTIMISED").map((l) => <li key={l.line_id}>{pf(l.platform)}{l.campaign_id ? ` / ${l.campaign_id}` : ""}: {L(...(LINE_ST[l.status] || [l.status, l.status]).slice(1))} — {(l.reasons || []).map(reason).join("، ")}</li>)}
              <li>فروش، «منتسب به تبلیغ» است؛ این‌که بدون تبلیغ هم اتفاق می‌افتاد یا نه، ثابت نشده.</li>
            </ul> : <ul className="plain" style={{ fontSize: 13 }}>{(chosen.explanation || []).map((x) => <li key={x}>{x}</li>)}</ul>}
            <div className="muted" style={{ fontSize: 12.5 }}>{L("مدل: فروش(s) = h · R · (s/S)^β ؛ بودجه جایی می‌رود که «سود × فروش − هزینه» بیشینه شود. در نقطه‌ی بهینه بازده نهایی همه‌ی خط‌ها برابر است. اگر خرج بیشتر سود را کم کند، بخشی از بودجه عمداً خرج نمی‌شود.",
              "Model: sales(s) = h · R · (s/S)^β; the budget goes where margin × sales − spend is largest. At the optimum every line has the same marginal return. If spending more would lower contribution, part of the budget is deliberately left unspent.")}</div>
          </div>
        </Card>}

        {rec && <Card title={L("پیشنهاد عامل بودجه", "Budget agent's proposal")} sub={L(`شناسه ${rec.recommendation_id} · اجرا ${res.opt_id}`, `ID ${rec.recommendation_id} · run ${res.opt_id}`)} testid="budget-rec"
          actions={rec.approval_status === "PENDING" ? <div className="row"><Btn kind="primary" icon="check" onClick={() => decide(true)} data-testid="budget-approve">{L("تأیید", "Approve")}</Btn>
            <Btn kind="danger" icon="x" onClick={() => decide(false)}>{L("رد", "Reject")}</Btn></div> : chip({ APPROVED: ["green", "تأییدشده", "Approved"], REJECTED: ["red", "ردشده", "Rejected"] }, rec.approval_status)}>
          <p style={{ marginTop: 0 }}>{chosen?.status === "OPTIMAL" ? L(
            `سناریوی «${SCEN.find(([k]) => k === res.chosen)[1]}»: ${toman(chosen.totals.allocated)} از ${toman(chosen.total_budget)} تخصیص داده شود — ${Object.entries(chosen.by_platform).map(([p, v]) => `${pf(p)} ${toman(v)}`).join("، ")}.`,
            `Scenario “${SCEN.find(([k]) => k === res.chosen)[2]}”: allocate ${toman(chosen.totals.allocated)} of ${toman(chosen.total_budget)} — ${Object.entries(chosen.by_platform).map(([p, v]) => `${pf(p)} ${toman(v)}`).join(", ")}.`)
            : rec.finding}</p>
          <div className="sub muted" style={{ fontSize: 12 }}>{rec.suggested_action}</div>
          <div className="muted" style={{ fontSize: 13 }}>{L("تأیید فقط وضعیت این پیش‌نویس را عوض می‌کند و در گزارش ممیزی ثبت می‌شود؛ سامانه به حساب هیچ پلتفرمی دست نمی‌زند.",
            "Approval only changes this draft's status and is written to the audit log; the system touches no platform account.")}</div>
        </Card>}
      </>}

      {runs.length > 0 && <Card pad={false} title={L("اجراهای اخیر", "Recent runs")}>
        <table className="tbl"><thead><tr><th>{L("شناسه", "ID")}</th><th>{L("زمان", "When")}</th><th>{L("توسط", "By")}</th><th className="n">{L("بودجه", "Budget")}</th><th>{L("وضعیت", "Status")}</th></tr></thead>
          <tbody>{runs.map((r) => <tr key={r.opt_id}><td><code>{r.opt_id}</code></td><td>{new Date(r.created_at).toLocaleString(getLang() === "fa" ? "fa-IR-u-nu-latn" : "en-GB")}</td><td>{r.created_by}</td>
            <td className="n">{toman(r.total_budget)}</td><td>{chip(RUN_ST, r.status)}</td></tr>)}</tbody></table>
      </Card>}
      {!res && <Empty>{L("بودجه را وارد کنید و «اجرای عامل بودجه» را بزنید.", "Enter a budget and press “Run the budget agent”.")}</Empty>}
    </>
  );
}
