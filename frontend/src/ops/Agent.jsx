import { useEffect, useState } from "react";
import { APPROVAL_TONE, DECISION_TONE, L, accName, api, num, timeAgo, tv, impactKind, impactLabel } from "../lib.jsx";
import { Btn, Card, Empty, Kpi, Loading, VChip, Reason, Txt } from "../ui.jsx";
import { Trace } from "./Cases.jsx";

export default function Agent({ notify, tick, openCase, go }) {
  const [d, setD] = useState(undefined);
  useEffect(() => { api("/api/ops/agent/last").then(setD).catch((e) => notify(e.message, true)); }, [tick]);
  if (d === undefined) return <Loading />;
  const st = d?.pipeline?.stages?.find((s) => s.id === "agent");
  const m = st?.metrics || {};
  return (
    <>
      <div className="page-h">
        <div><h1>{L("عامل هوشمند اولویت‌بندی", "Prioritisation agent")}</h1>
          <p className="desc">{L("عامل مرحله ششم زنجیره پردازش است. برای هر پرونده باز با ابزارهای فقط‌خواندنی شواهد را می‌خواند و یکی از سه خروجی را پیشنهاد می‌کند: «پیشنهاد اقدام»، «بررسی تکمیلی» یا «ارجاع برای بررسی انسانی». تصمیم قاعده‌مند و قابل‌ردگیری است و از مدل زبانی استفاده نمی‌شود.",
            "The agent is stage 6 of the pipeline. For each open case it reads the evidence with read-only tools and proposes one of three outputs: action proposal, further check, or human review. Decisions are rule-based and fully traceable; no language model is used.")}</p></div>
        <div className="acts"><Btn kind="primary" icon="pipeline" onClick={() => go("pipeline")}>{L("اجرا از زنجیره پردازش", "Run from the pipeline")}</Btn></div>
      </div>
      {!d ? <Card><Empty>{L("هنوز اجرایی نیست.", "No run yet.")}</Empty></Card> : (
        <>
          <div className="grid g4" style={{ marginBottom: 16 }}>
            <Kpi label={L("پرونده بررسی‌شده", "Cases reviewed")} value={num(m.cases_reviewed)} icon="cases" note={`${d.pipeline.run_id} · ${timeAgo(d.pipeline.finished)}`} />
            <Kpi label={L("فراخوانی ابزار", "Tool calls")} value={num(m.tool_calls)} icon="agent" />
            <Kpi label={L("زمان اجرای عامل", "Agent time")} value={`${num(m.agent_ms, 0)} ms`} icon="clock" />
            <Kpi label={L("توکن مدل زبانی", "LLM tokens")} value={num(m.llm_tokens)} icon="check" note={L("تصمیم قاعده‌مند", "Rule-based decisions")} />
          </div>
          <Card pad={false} title={L("پیشنهاد فعلی عامل برای هر پرونده باز", "The agent's current recommendation per open case")}
            sub={L("به ترتیب اولویت. اگر داده عوض نشده باشد، اجرای دوباره همان پیش‌نویس را نگه می‌دارد. روی پرونده بزنید تا جزئیات را ببینید و تصمیم بگیرید.",
              "By priority. If the data has not changed, a re-run keeps the same draft. Click a case to see details and decide.")}>
            <div style={{ height: 10 }} />
            {d.results.length === 0 ? <Empty>{L("پرونده بازی نیست.", "No open cases.")}</Empty> : (
              <div className="tbl-wrap"><table className="tbl" data-testid="agent-results">
                <thead><tr><th>#</th><th>{L("پرونده", "Case")}</th><th>{L("خروجی", "Output")}</th>
                  <th style={{ width: "46%" }}>{L("اقدام پیشنهادی و دلیل", "Proposed action & reason")}</th><th>{L("ابزارها", "Tools")}</th><th>{L("وضعیت", "Status")}</th></tr></thead>
                <tbody>{d.results.map((r) => (
                  <tr key={r.draft_id}>
                    <td>{num(r.rank)}{impactLabel(r.impact) && <div className="sub" style={{ whiteSpace: "nowrap" }}>{impactLabel(r.impact)}</div>}</td>
                    <td><a href="#" onClick={(e) => { e.preventDefault(); openCase(r.case_id); }}>{r.case_id}</a>
                      <div className="sub">{accName(r.account_id)} · {tv(r.issue_type)}</div></td>
                    <td><VChip value={r.decision} tones={DECISION_TONE} /></td>
                    <td><Txt>{r.action}</Txt><Reason text={r.reason} style={{ marginTop: 6 }} /><Trace trace={r.trace} /></td>
                    <td>{r.tools.map((t, i) => <div key={i}><code>{t}</code></div>)}</td>
                    <td><VChip value={r.approval_status} tones={APPROVAL_TONE} /></td>
                  </tr>
                ))}</tbody>
              </table></div>
            )}
          </Card>
        </>
      )}
    </>
  );
}
