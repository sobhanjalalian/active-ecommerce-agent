import { useEffect, useState } from "react";
import { ACCOUNT_COLOR, L, accName, api, compact, num, pct, post, toman } from "../lib.jsx";
import { BubbleDonut } from "../charts.jsx";
import { Btn, Card, Chip, DataSource, Empty, Icon, Kpi, Loading, Plat, Stepper } from "../ui.jsx";

const ACC = { digikala: "ACC-DIGI", snappmarket: "ACC-SNAPP", okala: "ACC-OKALA" };
const pf = (p) => accName(ACC[p] || p);
const PLACEMENT = {
  slider_a: ["اسلایدر A", "Slider A"], slider_b: ["اسلایدر B", "Slider B"], slider_c: ["اسلایدر C", "Slider C"],
  carousel: ["کاروسل", "Carousel"], store_banner: ["بنر فروشگاه", "Store banner"], keyword: ["کلمه کلیدی", "Keyword"],
};
const PLACE_COLOR = { slider_a: "#3b8ced", slider_b: "#7cb9f7", slider_c: "#b8dafc", carousel: "#f5b301", store_banner: "#16a34a", keyword: "#a855f7" };
const placeName = (p) => L(...(PLACEMENT[p] || [p, p]));
const SCEN = { conservative: ["محتاطانه", "Conservative"], balanced: ["متعادل", "Balanced"], optimistic: ["خوش‌بینانه", "Optimistic"] };
const REASON = [
  [/already bought/, "قبلاً برند دیگری خریده؛ در این دوره در دسترس نیست", "Already bought by another brand this period"],
  [/not positive/, "سود موردانتظار مثبت نیست", "Expected contribution is not positive"],
  [/another slider/, "برای این صفحه نوع دیگری از اسلایدر انتخاب شد", "Another slider type was chosen for this page"],
  [/did not fit/, "سودآور است ولی در ترکیب بهینه‌ی این بودجه جا نشد", "Positive, but not in the best mix for this budget"],
  [/platform not included/, "پلتفرم کنار گذاشته شده", "Platform not included"],
  [/excluded/, "مدیر کنار گذاشته", "Excluded by the manager"],
  [/below the minimum/, "بازده کمتر از حداقل تعیین‌شده", "ROAS below the minimum"],
  [/must-include/, "اجباری (انتخاب مدیر)", "Must-include (manager's choice)"],
  [/chosen/, "بهترین سود در این بودجه", "Best contribution within the budget"],
];
const reason = (r) => { const m = REASON.find(([re]) => re.test(r)); return m ? L(m[1], m[2]) : r; };
const T = (fa, en) => L(`${fa} (تومان)`, `${en} (IRT)`);
const ttl = (x) => (x.title_en ? L(x.title, x.title_en) : x.title);
const ROAS = () => L("بازده تبلیغ (ROAS)", "ROAS");
const VERDICT = { buy: ["green", "بخرید", "Buy"], skip: ["gray", "نخرید", "Skip"], unavailable: ["red", "در دسترس نیست", "Unavailable"] };
const BUDGETS = [100, 250, 500, 1000];

function PfDot({ p }) {
  return <Plat id={p} size={18}>{pf(p)}</Plat>;
}

export default function Media({ notify }) {
  const [form, setForm] = useState({ budget: 250, margin: 30, scenario: "balanced", minRoas: 0 });
  const [card, setCard] = useState(null);
  const [ev, setEv] = useState(null);
  const [kw, setKw] = useState(null);
  const [plan, setPlan] = useState(null);
  const [rec, setRec] = useState(null);
  const [busy, setBusy] = useState(false);
  const [why, setWhy] = useState(false);
  const margin = form.margin / 100;
  const breakEven = margin > 0 ? 1 / margin : null;
  const base = () => ({ gross_margin: margin, scenario: form.scenario });
  const set = (k) => (v) => setForm((f) => ({ ...f, [k]: v }));

  const loadSide = () => Promise.all([post("/api/v2/media/evaluate", base()).then(setEv), post("/api/v2/media/keywords", base()).then(setKw)])
    .catch((e) => notify(e.message, true));
  useEffect(() => { api("/api/v2/media/rate-card").then(setCard).catch((e) => notify(e.message, true)); }, []);
  useEffect(() => { if (form.margin > 0) loadSide(); }, [form.margin, form.scenario]);

  const run = async () => {
    setBusy(true);
    try {
      const r = await post("/api/v2/media/plan", { ...base(), budget: form.budget * 1e6, min_roas: Number(form.minRoas) || 0 });
      setPlan(r);
      const recs = await api("/api/v2/recommendations?agent=media&status=PENDING");
      setRec(recs.items.find((x) => x.entity_id === r.plan_id) || null);
      notify(L(`برنامه ${r.plan_id} ساخته شد و برای تأیید در صف قرار گرفت`, `Plan ${r.plan_id} created and queued for approval`));
    } catch (e) { notify(e.message, true); } finally { setBusy(false); }
  };
  const decide = async (approve) => {
    try {
      await post(`/api/v2/recommendations/${rec.recommendation_id}/${approve ? "approve" : "reject"}`, {});
      setRec({ ...rec, approval_status: approve ? "APPROVED" : "REJECTED" });
      notify(approve ? L("برنامه تأیید شد (فقط وضعیت پیش‌نویس؛ چیزی رزرو نمی‌شود)", "Approved (draft status only; nothing is booked)") : L("رد شد", "Rejected"));
    } catch (e) { notify(e.message, true); }
  };

  if (!card) return <Loading />;
  const p = plan && plan.scenarios[plan.chosen];
  const roasOk = p && p.totals.roas != null && breakEven && p.totals.roas >= breakEven;

  return (
    <>
      <div className="page-h">
        <div><h1>{L("برنامه رسانه: بنرها و کلمات کلیدی", "Media plan: banners & search keywords")}</h1>
          <p className="desc">{L("برای هر بنر و کلمه‌ی کلیدی، بازدید، کلیک، سفارش، درآمد و سود موردانتظار برآورد می‌شود و بهترین ترکیب در حد بودجه انتخاب می‌شود. خروجی فقط پیش‌نویس است و هیچ جایگاهی رزرو نمی‌شود.",
            "Expected impressions, clicks, orders, revenue and contribution are estimated for every banner and keyword, and the best mix within the budget is chosen. The output is a draft; nothing is booked.")}</p></div>
      </div>
      <DataSource origins={[card.origin]} />
      {card.origin === "SIMULATED" && <div className="banner warn" data-testid="media-simulated"><Icon name="alert" size={16} />
        <span>{L("تعرفه‌ها، ترافیک صفحه‌ها و نرخ‌های کلیک و خرید نمونه و ساختگی‌اند؛ عددها فقط روش را نشان می‌دهند. با تعرفه‌ی واقعی پلتفرم‌ها و نتیجه‌ی کمپین‌های قبلی جایگزین شوند.",
          "Rates, page traffic and click/purchase rates are invented samples; the numbers only demonstrate the method. Replace them with the platforms' real rate cards and past campaign results.")}</span></div>}

      <Card title={L("ورودی‌ها", "Inputs")} actions={<Btn kind="primary" icon="play" onClick={run} disabled={busy || !(form.budget > 0) || !(form.margin > 0)} data-testid="media-run">{L("ساخت برنامه", "Build plan")}</Btn>}>
        <div className="grid g4" style={{ marginBottom: 0 }}>
          <div className="field"><label>{L("بودجه این دوره", "Budget for the period")}</label>
            <Stepper value={form.budget} onChange={set("budget")} step={50} min={10} max={100000} suffix={L("میلیون تومان", "M IRT")} testid="media-budget" />
            <div className="presets">{BUDGETS.map((b) => <button key={b} type="button" className={form.budget === b ? "on" : ""} onClick={() => set("budget")(b)}>{b >= 1000 ? L(`${num(b / 1000)} میلیارد`, `${num(b / 1000)}B`) : L(`${num(b)} میلیون`, `${num(b)}M`)}</button>)}</div></div>
          <div className="field"><label>{L("حاشیه سود ناخالص", "Gross margin")}</label>
            <Stepper value={form.margin} onChange={set("margin")} step={5} min={1} max={100} suffix="%" />
            <div className="hint">{L("از هر 100 تومان فروش، چند تومان سود (قبل از هزینه تبلیغ) می‌ماند", "Profit left from each 100 of sales, before ad cost")}</div></div>
          <div className="field"><label>{L("سناریو", "Scenario")}</label>
            <select className="sel" style={{ width: "100%", height: 40 }} value={form.scenario} onChange={(e) => set("scenario")(e.target.value)}>
              {Object.entries(SCEN).map(([k, v]) => <option key={k} value={k}>{L(...v)}</option>)}</select>
            <div className="hint">{L("محتاطانه: کلیک 70% و خرید 80% مقدار پایه؛ خوش‌بینانه: 120% و 110%", "Conservative: clicks 70%, purchases 80% of base; optimistic: 120% and 110%")}</div></div>
          <div className="field"><label>{L("حداقل بازده تبلیغ (ROAS)", "Minimum ROAS")}</label>
            <Stepper value={form.minRoas} onChange={set("minRoas")} step={0.5} min={0} max={50} decimals={1} suffix={L("برابر", "×")} />
            {breakEven && <div className="presets"><button type="button" onClick={() => set("minRoas")(Math.ceil(breakEven * 10) / 10)}>{L(`سربه‌سر: ${num(breakEven, 1)}`, `Break-even: ${num(breakEven, 1)}`)}</button>
              <button type="button" onClick={() => set("minRoas")(0)}>{L("بدون حداقل", "No minimum")}</button></div>}</div>
        </div>
      </Card>

      <Card title={L("بازده تبلیغ (ROAS) یعنی چه؟", "What does ROAS mean?")} actions={<Btn icon="method" onClick={() => setWhy(!why)}>{why ? L("بستن", "Hide") : L("توضیح", "Explain")}</Btn>}>
        <div className="explain">
          {L(<>ROAS مخفف <b>Return On Ad Spend</b> است؛ به فارسی <b>بازده هزینه‌ی تبلیغ</b>: به ازای هر 1 تومان که خرج تبلیغ می‌شود، چند تومان <b>فروش</b> برمی‌گردد. <b>ROAS = فروش حاصل از تبلیغ ÷ هزینه تبلیغ</b>.</>,
            <>ROAS = <b>Return On Ad Spend</b>: sales generated per 1 unit of ad spend. <b>ROAS = ad-driven sales ÷ ad cost</b>.</>)}
          {why && <>
            <br />{L(<>اما فروش با سود یکی نیست. با حاشیه سود <b>{num(form.margin)}%</b>، از هر 1 تومان فروش فقط <b>{num(margin, 2)}</b> تومان سود می‌ماند؛ پس تبلیغ وقتی خرج خودش را درمی‌آورد که ROAS دست‌کم <b>1 ÷ {num(margin, 2)} = {num(breakEven, 2)}</b> باشد (<b>ROAS سربه‌سر</b>). بالاتر از آن سود، پایین‌تر از آن ضرر.</>,
              <>But sales are not profit. With a <b>{num(form.margin)}%</b> margin, each 1 of sales leaves <b>{num(margin, 2)}</b> of profit, so an ad pays for itself only when ROAS ≥ <b>1 ÷ {num(margin, 2)} = {num(breakEven, 2)}</b> (<b>break-even ROAS</b>).</>)}
            <br />{L(<>مثال: بنری با قیمت 10 میلیون که 40 میلیون فروش بیاورد، ROAS = 4 دارد. سود آن فروش {num(40 * margin, 1)} میلیون است، منهای 10 میلیون هزینه = <b>{num(40 * margin - 10, 1)} میلیون</b> {40 * margin - 10 >= 0 ? "سود" : "ضرر"}.</>,
              <>Example: a 10M banner bringing 40M of sales has ROAS 4. Its profit is {num(40 * margin, 1)}M minus the 10M cost = <b>{num(40 * margin - 10, 1)}M</b>.</>)}
            <br />{L("برای همین برنامه بر اساس «سود» (ستون سود) انتخاب می‌کند، نه بیشترین ROAS: جایگاهی با ROAS کمتر ولی فروش خیلی بیشتر ممکن است سود بیشتری بدهد.",
              "That is why the plan maximises contribution, not ROAS: a placement with lower ROAS but much larger sales can earn more.")}
          </>}
        </div>
      </Card>

      {p && <>
        <div className="grid g4" style={{ marginTop: 16 }}>
          <Kpi label={L("هزینه", "Spend")} value={toman(p.totals.spend)} note={L(`از ${toman(p.budget)}`, `of ${toman(p.budget)}`)} icon="budget" testid="media-spend" />
          <Kpi label={L("فروش موردانتظار", "Expected sales")} value={toman(p.totals.revenue)} note={L(`${num(p.totals.orders)} سفارش`, `${num(p.totals.orders)} orders`)} icon="results" />
          <Kpi label={L("سود موردانتظار", "Expected contribution")} value={toman(p.totals.contribution)} note={L("سود فروش منهای هزینه تبلیغ", "profit on sales minus ad cost")} icon="sig" />
          <Kpi label={ROAS()} value={p.totals.roas == null ? "—" : num(p.totals.roas, 2)} icon="scale"
            delta={p.totals.roas == null ? null : { tone: roasOk ? "green" : "red", text: roasOk ? L("بالای سربه‌سر", "above break-even") : L("زیر سربه‌سر", "below break-even") }}
            note={p.totals.roas == null ? "" : L(`هر 1 تومان تبلیغ ← ${num(p.totals.roas, 1)} تومان فروش`, `each 1 of ads → ${num(p.totals.roas, 1)} of sales`)} />
        </div>
        {p.selected.length > 0 && <div className="grid g2">
          <Card title={L("بودجه به تفکیک پلتفرم", "Spend by platform")} sub={L("هزینه‌ی جایگاه‌های انتخاب‌شده (تومان)", "Cost of the selected placements (IRT)")} testid="media-donut-platform">
            <BubbleDonut cap="round" bubble="light" parts={Object.entries(p.by_platform).map(([k, v]) => ({ label: pf(k), value: v.spend, color: ACCOUNT_COLOR[ACC[k]] || "var(--faint)" }))}
              format={compact} centerLabel={L("کل هزینه", "total spend")} />
          </Card>
          <Card title={L("بودجه به تفکیک نوع جایگاه", "Spend by placement type")} sub={L("اسلایدر، کاروسل، بنر فروشگاه و کلمه کلیدی", "Sliders, carousels, store banners and keywords")} testid="media-donut-placement">
            <BubbleDonut cap="round" bubble="light" parts={Object.entries(p.by_placement).map(([k, v]) => ({ label: placeName(k), value: v.spend, color: PLACE_COLOR[k] || "var(--faint)" }))}
              format={compact} centerLabel={L("کل هزینه", "total spend")} />
          </Card>
        </div>}
        {p.status !== "OPTIMAL" && <div className="banner warn"><Icon name="alert" size={16} /><span>{p.reasons.join("؛ ")}</span></div>}

        <div className="grid g2">
          <Card title={L("مقایسه سناریوها", "Scenario comparison")} sub={L("همان بودجه، فرض‌های متفاوت درباره نرخ کلیک و خرید", "Same budget, different click/purchase assumptions")} pad={false}>
            <div style={{ height: 10 }} />
            <table className="tbl"><thead><tr><th>{L("سناریو", "Scenario")}</th><th className="n">{L("جایگاه", "Items")}</th><th className="n">{T("هزینه", "Spend")}</th>
              <th className="n">{T("سود", "Contribution")}</th><th className="n">{L("بازده", "ROAS")}</th></tr></thead>
              <tbody>{Object.entries(plan.scenarios).map(([k, s]) => (
                <tr key={k} style={k === plan.chosen ? { fontWeight: 600 } : null}><td>{L(...SCEN[k])}</td><td className="n">{num(s.selected.length)}</td>
                  <td className="n">{compact(s.totals.spend)}</td><td className="n">{compact(s.totals.contribution)}</td><td className="n">{s.totals.roas == null ? "—" : num(s.totals.roas, 2)}</td></tr>))}</tbody></table>
          </Card>
          <Card title={L("پیشنهاد برای تأیید", "Recommendation for approval")} sub={L("ایجنت رسانه؛ تصمیم با شما", "Media agent; you decide")}>
            {rec ? <>
              <p style={{ marginTop: 0 }}>{L(`${num(p.selected.length)} جایگاه با هزینه‌ی ${toman(p.totals.spend)}؛ سود موردانتظار ${toman(p.totals.contribution)}.`, rec.finding)}</p>
              <div className="muted" style={{ fontSize: 12.5, marginBottom: 12 }}>{L("تأیید فقط وضعیت پیش‌نویس را عوض می‌کند و هیچ جایگاهی در پلتفرم‌ها رزرو نمی‌شود.", "Approving only changes the draft's status; nothing is booked on any platform.")}</div>
              {rec.approval_status === "PENDING" ? <div style={{ display: "flex", gap: 8 }}>
                <Btn kind="primary" icon="check" onClick={() => decide(true)} data-testid="media-approve">{L("تأیید", "Approve")}</Btn>
                <Btn icon="x" onClick={() => decide(false)}>{L("رد", "Reject")}</Btn></div>
                : <Chip tone={rec.approval_status === "APPROVED" ? "green" : "red"}>{rec.approval_status === "APPROVED" ? L("تأیید شد", "Approved") : L("رد شد", "Rejected")}</Chip>}
            </> : <Empty>{L("پیشنهادی ساخته نشد", "No recommendation")}</Empty>}
          </Card>
        </div>

        <Card title={L("جایگاه‌های انتخاب‌شده", "Selected placements")} pad={false} testid="media-selected">
          <div style={{ height: 10 }} /><PlanTable rows={p.selected} />
        </Card>
        <Card title={L("انتخاب‌نشده و دلیل", "Not selected, and why")} pad={false}>
          <div style={{ height: 10 }} /><PlanTable rows={p.not_selected} />
        </Card>
      </>}

      <div style={{ marginTop: 16, display: "grid", gap: 16 }}>
        <SliderExplainer items={ev?.items || []} plan={p} />
        <Keywords kw={kw} />
      </div>
    </>
  );
}

// ---------------------------------------------------------------- sliders A / B / C
function SliderExplainer({ items, plan }) {
  const rows = items.filter((x) => x.placement.startsWith("slider_"));
  const groups = {};
  [...rows].sort((a, b) => (a.page === "home" ? 0 : 1) - (b.page === "home" ? 0 : 1)).forEach((x) => { (groups[`${x.platform}|${x.page}`] ||= []).push(x); });
  const chosen = new Set((plan?.selected || []).map((x) => x.item_id));
  const pattern = { slider_a: [1, 1, 1, 1, 1, 1, 1, 1], slider_b: [1, 0, 1, 0, 1, 0, 1, 0], slider_c: [1, 0, 0, 0, 1, 0, 0, 0] };
  const share = { slider_a: L("100%", "100%"), slider_b: L("50%", "50%"), slider_c: L("25%", "25%") };
  const pageName = (pg) => (pg === "home" ? L("صفحه اصلی", "home page") : pg?.startsWith("category:") ? L("صفحه دسته", "category page") : pg);
  return (
    <Card title={L("اسلایدر A، B و C چه فرقی دارند؟", "How do sliders A, B and C differ?")}
      sub={L("اسلایدر یک قاب بنر بالای صفحه است که چند بنر به نوبت در آن نشان داده می‌شوند", "A slider is one banner frame at the top of a page that rotates several banners")}>
      <div className="grid g2" style={{ marginBottom: 16, alignItems: "start" }}>
          <div className="explain">
            {L(<>هر بار که کسی صفحه را باز می‌کند، قاب اسلایدر فقط <b>یک</b> بنر نشان می‌دهد. نوع A یعنی قاب <b>فقط مال شماست</b>؛ B یعنی با <b>یک برند دیگر</b> شریک هستید؛ C یعنی با <b>سه برند دیگر</b>. پس C ارزان‌تر است ولی کمتر دیده می‌شود. سؤال درست این است: <b>هر 1000 بار دیده شدن واقعی چند تومان تمام می‌شود؟</b></>,
              <>Each time someone opens the page, the slider frame shows <b>one</b> banner. Type A: the frame is <b>yours alone</b>; B: you share it with <b>one other brand</b>; C: with <b>three others</b>. C is cheaper but seen less. The right question: <b>what does each thousand real views cost?</b></>)}
          </div>
        <div>
          <div className="loads"><span />{[...Array(8)].map((_, i) => <span key={i} className="head">{L(`بار ${num(i + 1)}`, `load ${i + 1}`)}</span>)}</div>
          {Object.keys(pattern).map((k) => (
            <div className="loads" key={k}><span className="lbl">{placeName(k)}</span>
              {pattern[k].map((u, i) => <span key={i} className={"cell " + (u ? "us" : "other")}>{u ? L("بنر شما", "yours") : L("دیگری", "other")}</span>)}</div>))}
          <div className="muted" style={{ fontSize: 12.5, marginTop: 8 }}>{L("از هر 8 بار باز شدن صفحه، بنر شما با اسلایدر A در 8 بار، با B در 4 بار و با C در 2 بار دیده می‌شود.", "In 8 page loads your banner is seen 8 times with A, 4 with B, 2 with C.")}</div>
        </div>
      </div>
      <div className="grid g2" style={{ marginBottom: 0, alignItems: "start" }}>
          {Object.entries(groups).map(([g, xs]) => {
            const sorted = [...xs].sort((a, b) => a.placement.localeCompare(b.placement));
            const cheapest = [...xs].sort((a, b) => a.cpm - b.cpm)[0];
            const a = xs.find((x) => x.placement === "slider_a");
            return (
              <div key={g} style={{ marginBottom: 14 }}>
                <div style={{ fontWeight: 600, marginBottom: 6 }}><PfDot p={xs[0].platform} /> · {pageName(xs[0].page)}</div>
                <div className="tbl-wrap"><table className="tbl"><thead><tr><th>{L("نوع", "Type")}</th><th className="n">{L("سهم", "Share")}</th>
                  <th className="n">{L("دیده شدن", "Views")}</th><th className="n">{T("قیمت", "Price")}</th><th className="n">{T("هر 1000 بار دیده شدن", "Per 1,000 views")}</th></tr></thead>
                  <tbody>{sorted.map((x) => (
                    <tr key={x.item_id} className={x.item_id === cheapest.item_id ? "best" : ""}><td style={{ whiteSpace: "nowrap" }}>{placeName(x.placement)}{chosen.has(x.item_id) && <div style={{ marginTop: 4 }}><Chip tone="green">{L("در برنامه", "in plan")}</Chip></div>}</td><td className="n">{share[x.placement]}</td>
                      <td className="n">{compact(x.impressions)}</td><td className="n">{compact(x.price)}</td><td className="n">{num(x.cpm)}</td></tr>))}</tbody></table></div>
                {a && cheapest.item_id !== a.item_id && <div className="muted" style={{ fontSize: 12.5, marginTop: 6 }}>
                  {L(`${placeName(cheapest.placement)} هر 1000 بار دیده شدن را ${num((1 - cheapest.cpm / a.cpm) * 100)}% ارزان‌تر از اسلایدر A می‌خرد، ولی ${num(a.impressions / cheapest.impressions)} برابر کمتر دیده می‌شود.`,
                    `${placeName(cheapest.placement)} buys views ${num((1 - cheapest.cpm / a.cpm) * 100)}% cheaper than slider A, but is seen ${num(a.impressions / cheapest.impressions)}× less.`)}</div>}
              </div>);
          })}
        </div>
      <div className="muted" style={{ fontSize: 12.5, marginTop: 4 }}>{L("ردیف رنگی = ارزان‌ترین «هر 1000 بار دیده شدن» در آن صفحه. برنامه ممکن است باز هم اسلایدر A را انتخاب کند: A گران‌تر است ولی چند برابر بیشتر دیده می‌شود، پس اگر بودجه کافی باشد سود کل بیشتری می‌دهد. روی هر صفحه فقط یکی از A، B یا C خریده می‌شود.",
        "Highlighted row = cheapest per 1,000 views on that page. The plan may still pick A: it costs more but is seen several times more, so with enough budget it earns more in total. Only one of A, B or C is bought per page.")}</div>
    </Card>
  );
}

// ---------------------------------------------------------------- keywords
function Keywords({ kw }) {
  return (
    <Card title={L("کلمات کلیدی جست‌وجو", "Search keywords")} testid="media-keywords"
      sub={L("خرید یک کلمه یعنی وقتی کسی آن را جست‌وجو کند، محصول شما بالای نتایج نشان داده شود", "Buying a keyword puts your product at the top when someone searches it")}>
      <div className="explain" style={{ marginBottom: 12 }}>
        {L(<>ارزش یک کلمه فقط به تعداد جست‌وجو بستگی ندارد؛ مهم این است که <b>جست‌وجوکننده دنبال محصول شما باشد</b>. مثلاً «ماشین لباسشویی» جست‌وجوی زیادی دارد ولی بیشتر کسانی که آن را می‌زنند ماشین می‌خواهند، نه مایع لباسشویی؛ پس <b>ارتباط</b> آن با محصولات اکتیو کم است و خریدنش ضرر می‌دهد. برای اسم خود برند («اکتیو») هم بیشتر خریداران بدون تبلیغ هم اکتیو را می‌خریدند، پس فقط بخش کوچکی از سفارش‌ها <b>اضافی</b> حساب می‌شود.</>,
          <>A keyword's value is not just its search volume; what matters is whether <b>searchers want your product</b>. "Washing machine" is searched a lot, but most searchers want a machine, not detergent, so its <b>relevance</b> to Active is low and buying it loses money. For the brand's own name, most buyers would have bought Active anyway, so only a small share of orders count as <b>extra</b>.</>)}
      </div>
      {kw ? <div className="tbl-wrap"><table className="tbl"><thead><tr><th>{L("کلمه", "Keyword")}</th><th>{L("پلتفرم", "Platform")}</th><th className="n">{L("جست‌وجوی ماهانه", "Monthly searches")}</th>
        <th className="n">{L("ارتباط با محصولات اکتیو", "Relevance to Active")}</th><th className="n">{L("سفارش اضافی", "Extra orders")}</th>
        <th className="n">{T("قیمت هفته", "Weekly price")}</th><th className="n">{T("سود", "Contribution")}</th><th>{L("نتیجه", "Verdict")}</th></tr></thead>
        <tbody>{kw.items.map((k) => { const v = VERDICT[k.verdict]; return (
          <tr key={k.item_id}><td>{ttl(k)}</td><td><PfDot p={k.platform} /></td><td className="n">{num(k.monthly_searches)}</td>
            <td className="n">{pct(k.relevance, 0)}</td><td className="n">{pct(k.incrementality, 0)}</td><td className="n">{compact(k.price)}</td>
            <td className="n" style={{ color: k.contribution < 0 ? "var(--red)" : null }}>{compact(k.contribution)}</td><td><Chip tone={v[0]}>{L(v[1], v[2])}</Chip></td></tr>); })}</tbody></table></div> : <Loading />}
      <div className="muted" style={{ fontSize: 12.5, marginTop: 10 }}>{L("کلمات و عددهای این جدول نمونه‌اند. منبع واقعی: پنل تبلیغات هر پلتفرم (حجم جست‌وجو و قیمت)، پیشنهادهای خودکار جعبه‌ی جست‌وجو و گزارش کمپین‌های قبلی.",
        "These keywords and numbers are samples. Real sources: each platform's ads panel (volume and price), the search box's suggestions, and past campaign reports.")}</div>
    </Card>
  );
}

function PlanTable({ rows }) {
  if (!rows.length) return <Empty>{L("موردی نیست", "None")}</Empty>;
  return (
    <div className="tbl-wrap"><table className="tbl"><thead><tr><th>{L("جایگاه", "Placement")}</th><th>{L("پلتفرم", "Platform")}</th><th>{L("نوع", "Type")}</th>
      <th className="n">{T("قیمت", "Price")}</th><th className="n">{L("دیده شدن", "Views")}</th><th className="n">{L("سفارش", "Orders")}</th>
      <th className="n">{T("فروش", "Sales")}</th><th className="n">{T("سود", "Contribution")}</th><th className="n">{L("بازده", "ROAS")}</th><th>{L("دلیل", "Reason")}</th></tr></thead>
      <tbody>{rows.map((x) => (
        <tr key={x.item_id}><td>{ttl(x)}</td><td><PfDot p={x.platform} /></td><td>{placeName(x.placement)}</td>
          <td className="n">{compact(x.price)}</td><td className="n">{compact(x.impressions)}</td><td className="n">{num(x.orders)}</td>
          <td className="n">{compact(x.revenue)}</td><td className="n" style={{ color: x.contribution < 0 ? "var(--red)" : null }}>{compact(x.contribution)}</td>
          <td className="n">{num(x.roas, 2)}</td><td className="muted" style={{ fontSize: 12.5, minWidth: 180 }}>{reason(x.reason)}</td></tr>))}</tbody></table></div>
  );
}
