import { useEffect, useState } from "react";
import { L, api, num } from "../lib.jsx";
import { Card, Kpi, Loading } from "../ui.jsx";

const VARIANT = { main: ["سناریوی اصلی", "Main scenario"], fetch_error: ["خطای دریافت", "Fetch error"], stale: ["شاهد کهنه", "Stale evidence"] };
const Mark = ({ ok }) => (ok == null ? <span className="faint">—</span> : ok ? <span className="mark-good">✓</span> : <span className="mark-bad">✗</span>);

export default function Compare({ notify }) {
  const [c, setC] = useState(null);
  useEffect(() => { api("/api/ops/compare").then(setC).catch((e) => notify(e.message, true)); }, []);
  if (!c) return <Loading />;
  return (
    <>
      <div className="page-h">
        <div><h1>{L("عامل در برابر صف قواعد ثابت", "Agent vs. fixed-rules queue")}</h1>
          <p className="desc">{L("صف ثابت پرونده‌ها را با ترتیب ثابت نوع مسئله مرتب می‌کند و برای هر نوع یک اقدام ثابت دارد. پاسخ درست هر حالت پیش از اجرا در کد تعریف شده است.",
            "The fixed queue sorts cases by a fixed issue-type order and has one fixed action per type. The correct answer for each case is defined in code before the run.")}</p></div>
      </div>
      <div className="grid g4" style={{ marginBottom: 16 }}>
        <Kpi label={L("اقدام درست عامل", "Agent: correct action")} value={L(`${num(c.agent_correct)} از ${num(c.n)}`, `${num(c.agent_correct)} of ${num(c.n)}`)} testid="agent-correct" icon="agent" />
        <Kpi label={L("اقدام درست صف ثابت", "Fixed queue: correct action")} value={L(`${num(c.fixed_correct)} از ${num(c.n)}`, `${num(c.fixed_correct)} of ${num(c.n)}`)} testid="fixed-correct" icon="reports" />
        <Kpi label={L("رتبه درست (عامل / صف ثابت)", "Correct rank (agent / fixed)")} value={`${num(c.agent_rank_correct)} / ${num(c.fixed_rank_correct)}`} note={L(`از ${num(c.n_ranked)}`, `of ${num(c.n_ranked)}`)} />
        <Kpi label={L("هزینه عامل", "Agent cost")} value={L(`${num(c.cost.agent_tool_calls)} فراخوانی`, `${num(c.cost.agent_tool_calls)} calls`)}
          note={L(`${num(c.cost.agent_ms, 0)} میلی‌ثانیه روی ${num(c.cost.open_cases)} پرونده · ${num(c.cost.llm_tokens)} توکن LLM`, `${num(c.cost.agent_ms, 0)} ms on ${num(c.cost.open_cases)} cases · ${num(c.cost.llm_tokens)} LLM tokens`)} />
      </div>
      <Card pad={false} title={L("حالت‌های برچسب‌خورده", "Labelled cases")} sub={L("علامت اول: اقدام؛ علامت دوم: رتبه (فقط در سناریوی اصلی)", "First mark: action; second: rank (main scenario only)")}>
        <div style={{ height: 10 }} />
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>{L("حالت", "Variant")}</th><th>{L("پرونده", "Case")}</th><th>{L("پاسخ مورد انتظار", "Expected")}</th><th>{L("عامل", "Agent")}</th><th /><th>{L("صف ثابت", "Fixed queue")}</th><th /></tr></thead>
          <tbody>{c.rows.map((r, i) => (
            <tr key={i}>
              <td>{L(...(VARIANT[r.variant] || [r.variant, r.variant]))}</td><td>{r.case}</td><td>{r.expected}</td>
              <td>{r.agent}<div className="sub ltr">{r.agent_tools.join(" → ")}</div></td><td><Mark ok={r.agent_ok} /> <Mark ok={r.agent_rank_ok} /></td>
              <td>{r.fixed}</td><td><Mark ok={r.fixed_ok} /> <Mark ok={r.fixed_rank_ok} /></td>
            </tr>
          ))}</tbody>
        </table></div>
      </Card>
      <Card pad={false} title={L("پرونده‌های واقعی نمونه که عامل اقدام دقیق‌تری داد", "Real sample cases where the agent was more precise")}>
        <div style={{ height: 10 }} />
        <table className="tbl">
          <thead><tr><th>{L("پرونده", "Case")}</th><th>{L("صف ثابت", "Fixed queue")}</th><th>{L("عامل", "Agent")}</th><th>{L("چرا", "Why")}</th></tr></thead>
          <tbody>{c.examples.map((e) => (
            <tr key={e.case_id}><td>{e.case_id}</td><td>{e.fixed}</td><td>{e.agent}</td><td>{e.why}</td></tr>
          ))}</tbody>
        </table>
        <p className="muted" style={{ fontSize: 12.5, padding: "0 18px 4px" }}>{L("محدودیت: نمونه کوچک است و برچسب‌ها را خود تیم نوشته است. ادعای برتری در مقیاس واقعی به داوری مستقل کارشناسان روی پرونده‌های بیشتر نیاز دارد.",
          "Limitation: the sample is small and the labels were written by the team. A claim of superiority at scale needs independent expert review of more cases.")}</p>
      </Card>
    </>
  );
}
