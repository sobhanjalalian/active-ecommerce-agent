import { useEffect, useState } from "react";
import { L, accName, api, num } from "../lib.jsx";
import { Card, Kpi, Loading } from "../ui.jsx";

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

      <div className="grid g4" style={{ margin: "16px 0" }}>
        <Kpi label={L("پیشنهاد درست: عامل", "Correct suggestions: agent")} value={L(`${num(c.agent_correct)} از ${num(c.n)}`, `${num(c.agent_correct)} of ${num(c.n)}`)} testid="agent-correct" icon="agent" />
        <Kpi label={L("پیشنهاد درست: صف ساده", "Correct suggestions: simple queue")} value={L(`${num(c.fixed_correct)} از ${num(c.n)}`, `${num(c.fixed_correct)} of ${num(c.n)}`)} testid="fixed-correct" icon="reports" />
        <Kpi label={L("ترتیب درست (عامل / صف ساده)", "Correct order (agent / queue)")} value={`${num(c.agent_rank_correct)} / ${num(c.fixed_rank_correct)}`} note={L(`از ${num(c.n_ranked)} پرونده`, `of ${num(c.n_ranked)} cases`)} />
        <Kpi label={L("کار عامل", "Agent's work")} value={L(`${num(c.cost.agent_tool_calls)} بار خواندن اطلاعات`, `${num(c.cost.agent_tool_calls)} data reads`)}
          note={L(`${num(c.cost.agent_ms, 0)} میلی‌ثانیه برای ${num(c.cost.open_cases)} پرونده · ${num(c.cost.llm_tokens)} توکن مدل زبانی`, `${num(c.cost.agent_ms, 0)} ms for ${num(c.cost.open_cases)} cases · ${num(c.cost.llm_tokens)} LLM tokens`)} />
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
