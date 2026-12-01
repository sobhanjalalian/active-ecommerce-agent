import { useEffect, useState } from "react";
import { L, accName, api, num } from "../lib.jsx";
import { Card, Gauge, Loading, PillRows } from "../ui.jsx";

const VARIANT = {
  main: ["حالت عادی", "Normal day"],
  fetch_error: ["دریافت اطلاعات خطا داد", "Data fetch failed"],
  stale: ["اطلاعات قدیمی بود", "Data was old"],
};
const Mark = ({ ok }) => (ok == null ? <span className="faint">—</span> : ok ? <span className="mark-good">✓</span> : <span className="mark-bad">✗</span>);
const caseName = (s) => { const [issue, acc] = String(s).split(" / "); return acc ? `${issue} · ${accName(acc)}` : s; };

export default function Compare({ notify }) {
  const [c, setC] = useState(null);
  useEffect(() => { api("/api/ops/compare").then(setC).catch((e) => notify(e.message, true)); }, []);
  if (!c) return <Loading />;
  return (
    <>
      <div className="page-h">
        <div><h1>{L("عامل هوشمند یا صف ساده؟", "Smart agent or simple queue?")}</h1>
          <p className="desc">{L("همین مشکل‌ها را با دو روش بررسی کردیم و جواب‌ها را کنار هم گذاشتیم. جواب درست هر مورد را پیش از اجرا نوشته بودیم، پس بعد از دیدن نتیجه عوض نمی‌شود.",
            "We ran the same problems through two methods and put the answers side by side. The correct answer for each case was written before the run, so it cannot change after seeing the result.")}</p></div>
      </div>

      <Card pad={false} title={L("دو روش چه فرقی دارند؟", "How do the two methods differ?")}>
        <div style={{ height: 10 }} />
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th />
            <th>{L("صف ساده", "Simple queue")}</th><th>{L("عامل هوشمند", "Smart agent")}</th></tr></thead>
          <tbody>
            <tr><td><b>{L("ترتیب پرونده‌ها", "Order of cases")}</b></td>
              <td>{L("فقط بر اساس نوع مشکل؛ ترتیب همیشه یکی است.", "Only by problem type; always the same order.")}</td>
              <td>{L("بر اساس اهمیت هر پرونده، مثلاً ناموجودی در گروهی که از هدف عقب است.", "By how important each case is, e.g. a stock-out in a category behind target.")}</td></tr>
            <tr><td><b>{L("پیشنهاد برای هر پرونده", "Suggestion per case")}</b></td>
              <td>{L("برای هر نوع مشکل یک کار ثابت. اطلاعات پرونده را نمی‌خواند.", "One fixed action per problem type. Reads nothing about the case.")}</td>
              <td>{L("اول اطلاعات همان پرونده را می‌خواند (موجودی، قیمت، سقف تخفیف)، بعد پیشنهاد می‌دهد.", "Reads the case's data first (stock, price, discount cap), then suggests.")}</td></tr>
            <tr><td><b>{L("اگر اطلاعات خراب یا قدیمی باشد", "If data is broken or old")}</b></td>
              <td>{L("باز هم همان کار ثابت را پیشنهاد می‌دهد.", "Still suggests the same fixed action.")}</td>
              <td>{L("تصمیم نمی‌گیرد؛ اطلاعات تازه می‌خواهد.", "Does not decide; asks for fresh data.")}</td></tr>
            <tr><td><b>{L("تصمیم نهایی", "Final decision")}</b></td>
              <td>{L("کارشناس", "The specialist")}</td>
              <td>{L("کارشناس؛ عامل فقط پیشنهاد می‌دهد.", "The specialist; the agent only suggests.")}</td></tr>
          </tbody>
        </table></div>
      </Card>

      <div className="grid g2" style={{ margin: "16px 0", alignItems: "start" }}>
        <Card title={L("پیشنهاد درست", "Correct suggestions")} sub={L("از همه‌ی موردهای زیر، هر روش چندتا را درست گفت؟", "Out of all the cases below, how many did each method get right?")}>
          <div className="grid g2">
            <div><Gauge value={c.n ? c.agent_correct / c.n : 0} text={L(`${num(c.agent_correct)} از ${num(c.n)}`, `${num(c.agent_correct)} / ${num(c.n)}`)} label={L("عامل هوشمند", "Smart agent")} testid="agent-correct" size={210} /></div>
            <div><Gauge value={c.n ? c.fixed_correct / c.n : 0} text={L(`${num(c.fixed_correct)} از ${num(c.n)}`, `${num(c.fixed_correct)} / ${num(c.n)}`)} label={L("صف ساده", "Simple queue")} color="var(--amber)" testid="fixed-correct" size={210} /></div>
          </div>
        </Card>
        <Card title={L("ترتیب درست و کار عامل", "Correct order and the agent's work")}>
          <PillRows rows={[
            { label: L("ترتیب: عامل", "Order: agent"), value: c.agent_rank_correct, max: c.n_ranked || 1, color: "var(--brand-2)", text: L(`${num(c.agent_rank_correct)} از ${num(c.n_ranked)}`, `${num(c.agent_rank_correct)} / ${num(c.n_ranked)}`) },
            { label: L("ترتیب: صف ساده", "Order: queue"), value: c.fixed_rank_correct, max: c.n_ranked || 1, color: "var(--amber)", text: L(`${num(c.fixed_rank_correct)} از ${num(c.n_ranked)}`, `${num(c.fixed_rank_correct)} / ${num(c.n_ranked)}`) },
          ]} />
          <div className="metric"><span>{L("خواندن اطلاعات توسط عامل", "Data reads by the agent")}</span><span className="v">{num(c.cost.agent_tool_calls)}</span></div>
          <div className="metric"><span>{L("زمان اجرا", "Run time")}</span><span className="v">{num(c.cost.agent_ms, 0)} {L("میلی‌ثانیه", "ms")}</span></div>
          <div className="metric"><span>{L("تعداد پرونده", "Cases")}</span><span className="v">{num(c.cost.open_cases)}</span></div>
          <div className="metric"><span>{L("توکن مدل زبانی", "LLM tokens")}</span><span className="v">{num(c.cost.llm_tokens)}</span></div>
        </Card>
      </div>

      <Card pad={false} title={L("هر مورد جدا", "Case by case")} sub={L("✓ یعنی درست و ✗ یعنی نادرست. علامت اول پیشنهاد را می‌سنجد و علامت دوم ترتیب را (ترتیب فقط در حالت عادی سنجیده می‌شود).", "✓ is correct and ✗ is wrong. The first mark scores the suggestion, the second the order (order is scored in the normal case only).")}>
        <div style={{ height: 10 }} />
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>{L("حالت", "Situation")}</th><th>{L("پرونده", "Case")}</th><th>{L("جواب درست", "Correct answer")}</th><th>{L("عامل هوشمند", "Smart agent")}</th><th>{L("صف ساده", "Simple queue")}</th></tr></thead>
          <tbody>{c.rows.map((r, i) => (
            <tr key={i}>
              <td>{L(...(VARIANT[r.variant] || [r.variant, r.variant]))}</td><td>{caseName(r.case)}</td><td>{r.expected}</td>
              <td><Mark ok={r.agent_ok} /> <Mark ok={r.agent_rank_ok} /> {r.agent}</td>
              <td><Mark ok={r.fixed_ok} /> <Mark ok={r.fixed_rank_ok} /> {r.fixed}</td>
            </tr>
          ))}</tbody>
        </table></div>
      </Card>

      <div style={{ height: 16 }} />
      <Card pad={false} title={L("نمونه‌هایی از داده‌ی نمونه که عامل دقیق‌تر بود", "Examples from the sample data where the agent was more precise")}>
        <div style={{ height: 10 }} />
        <table className="tbl">
          <thead><tr><th>{L("پرونده", "Case")}</th><th>{L("صف ساده", "Simple queue")}</th><th>{L("عامل هوشمند", "Smart agent")}</th><th>{L("چرا؟", "Why?")}</th></tr></thead>
          <tbody>{c.examples.map((e) => (
            <tr key={e.case_id}><td>{e.case_id}</td><td>{e.fixed}</td><td>{e.agent}</td><td>{e.why}</td></tr>
          ))}</tbody>
        </table>
        <p className="muted" style={{ fontSize: 12.5, padding: "0 18px 4px" }}>{L("محدودیت: نمونه‌ها کم‌اند و جواب‌های درست را خود تیم نوشته است. برای ادعای برتری در کار واقعی، کارشناسان مستقل باید پرونده‌های بیشتری را بررسی کنند.",
          "Limitation: there are few cases and the team wrote the correct answers. To claim an advantage in real work, independent experts must review more cases.")}</p>
      </Card>
    </>
  );
}
