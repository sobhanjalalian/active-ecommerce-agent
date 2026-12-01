import { useEffect, useState } from "react";
import { APPROVAL_TONE, DECISION_TONE, L, accName, api, post, num, timeAgo, tv, impactKind, impactLabel } from "../lib.jsx";
import { Author, Btn, Card, Chip, Empty, Kpi, Loading, VChip, Reason, Txt } from "../ui.jsx";

const PROVIDER = { anthropic: "Claude (Anthropic)", openai: "OpenAI-compatible" };

function LlmCard({ s, m }) {
  if (!s) return null;
  return (
    <Card title={L("مدل زبانی", "Language model")} sub={s.enabled
      ? L("مدل پرونده‌های پرهزینه را با همان ابزارهای فقط‌خواندنی بررسی و توضیح می‌دهد. تصمیم و عددها از قاعده‌ها و ابزارهاست؛ اگر متن مدل از اعتبارسنج نگذرد، پیش‌نویس قاعده‌ای جایش می‌ماند.",
          "The model reviews the costliest cases with the same read-only tools. Decisions and numbers come from rules and tools; if the model's text fails the guard, the rule draft is kept.")
      : L("خاموش است؛ همه‌ی پیش‌نویس‌ها قاعده‌ای‌اند. برای روشن کردن، LLM_PROVIDER و LLM_API_KEY را در فایل ‎.env بگذارید و سرور را دوباره اجرا کنید.",
          "Off; all drafts are rule-based. Set LLM_PROVIDER and LLM_API_KEY in .env and restart the server.")}>
      <div className="llm-meta">
        <Chip tone={s.enabled ? "green" : "gray"}>{s.enabled ? L("روشن", "On") : L("خاموش", "Off")}</Chip>
        {s.provider !== "off" && <span><code>{PROVIDER[s.provider] || s.provider}</code> · <code>{s.model}</code> · {L("حالت", "mode")} <code>{s.mode}</code></span>}
        {s.enabled && <span>{L(`حداکثر ${num(s.max_cases)} پرونده و ${num(s.max_steps)} گام در هر اجرا`, `max ${num(s.max_cases)} cases, ${num(s.max_steps)} steps per run`)}</span>}
        {m.model_reviewed != null && <span>{L(`آخرین اجرا: ${num(m.model_reviewed)} پرونده به مدل رفت؛ ${num(m.model_drafts)} پیش‌نویس از مدل، ${num(m.model_overruled)} رد اعتبارسنج، ${num(m.model_errors)} خطا`,
          `Last run: ${num(m.model_reviewed)} reviewed; ${num(m.model_drafts)} model drafts, ${num(m.model_overruled)} overruled, ${num(m.model_errors)} errors`)}</span>}
      </div>
    </Card>
  );
}

function Ask({ enabled, notify }) {
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [log, setLog] = useState([]);       // [{q, a}]
  const [hist, setHist] = useState([]);
  const send = () => {
    if (!q.trim()) return;
    setBusy(true);
    post("/api/ops/agent/ask", { question: q, history: hist })
      .then((r) => { setLog((l) => [...l, { q, a: r }]); setHist(r.history || []); setQ(""); })
      .catch((e) => notify(e.message, true)).finally(() => setBusy(false));
  };
  const examples = [L("امروز مهم‌ترین مشکل چیست و چرا؟", "What is today's most important problem and why?"),
    L("چرا کرم در اسنپ‌مارکت ناموجود است؟", "Why is the cream out of stock on Snapp Market?"),
    L("کدام پرونده‌ها منتظر داده‌ی تازه‌اند؟", "Which cases are waiting for fresh data?")];
  return (
    <Card title={L("از عامل بپرس", "Ask the agent")} testid="agent-ask"
      sub={L("سؤال درباره‌ی پرونده‌ها و پیش‌نویس‌ها. عامل با ابزارهای فقط‌خواندنی جواب می‌دهد و هیچ چیزی را تغییر نمی‌دهد؛ عددی که از هیچ ابزاری نیامده باشد علامت می‌خورد.",
        "Questions about cases and drafts. The agent answers with read-only tools and changes nothing; numbers not found in any tool result are flagged.")}>
      {!enabled ? <Empty>{L("مدل زبانی خاموش است.", "The language model is off.")}</Empty> : (
        <>
          {log.map((x, i) => (
            <div key={i} className="ask-turn">
              <div className="ask-q">{x.q}</div>
              <div className="ask-a"><Txt>{x.a.answer}</Txt></div>
              {x.a.warnings.map((w, j) => <div key={j} className="ask-warn">{w}</div>)}
              <div className="sub">{L("ابزارها", "Tools")}: {x.a.tools.map((t) => t.tool).join("، ") || "—"} · {num(x.a.tokens)} {L("توکن", "tokens")} · {num(x.a.ms / 1000, 1)} {L("ثانیه", "s")}</div>
            </div>
          ))}
          <div className="ask-ex">{examples.map((e) => <button key={e} className="lnk" onClick={() => setQ(e)}>{e}</button>)}</div>
          <textarea className="ta" rows={2} value={q} onChange={(e) => setQ(e.target.value)} disabled={busy}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
            placeholder={L("سؤال خود را بنویسید…", "Type your question…")} />
          <div style={{ marginTop: 8, display: "flex", gap: 8 }}>
            <Btn kind="primary" icon="agent" onClick={send} disabled={busy || !q.trim()}>{busy ? L("در حال بررسی…", "Working…") : L("بپرس", "Ask")}</Btn>
            {log.length > 0 && <Btn onClick={() => { setLog([]); setHist([]); }}>{L("گفت‌وگوی تازه", "New conversation")}</Btn>}
          </div>
        </>
      )}
    </Card>
  );
}
import { Trace } from "./Cases.jsx";

export default function Agent({ notify, tick, openCase, go }) {
  const [d, setD] = useState(undefined);
  const [llm, setLlm] = useState(null);
  useEffect(() => { api("/api/ops/agent/last").then(setD).catch((e) => notify(e.message, true)); }, [tick]);
  useEffect(() => { api("/api/ops/llm").then(setLlm).catch(() => setLlm(null)); }, [tick]);
  if (d === undefined) return <Loading />;
  const st = d?.pipeline?.stages?.find((s) => s.id === "agent");
  const m = st?.metrics || {};
  return (
    <>
      <div className="page-h">
        <div><h1>{L("عامل هوشمند اولویت‌بندی", "Prioritisation agent")}</h1>
          <p className="desc">{L("عامل مرحله ششم زنجیره پردازش است. برای هر پرونده باز با ابزارهای فقط‌خواندنی شواهد را می‌خواند و یکی از سه خروجی را پیشنهاد می‌کند: «پیشنهاد اقدام»، «بررسی تکمیلی» یا «ارجاع برای بررسی انسانی». اگر مدل زبانی روشن باشد، پرونده‌های پرهزینه را مدل با همان ابزارها بررسی و توضیح می‌دهد؛ تصمیم نهایی و عددها همیشه از قاعده‌ها و ابزارهاست.",
            "The agent is stage 6 of the pipeline. For each open case it reads the evidence with read-only tools and proposes one of three outputs: action proposal, further check, or human review. If the language model is on, it reviews and explains the costliest cases with the same tools; the decision and numbers always come from rules and tools.")}</p></div>
        <div className="acts"><Btn kind="primary" icon="pipeline" onClick={() => go("pipeline")}>{L("اجرا از زنجیره پردازش", "Run from the pipeline")}</Btn></div>
      </div>
      <div className="grid g2" style={{ marginBottom: 16 }}>
        <LlmCard s={llm} m={m} />
        <Ask enabled={llm?.enabled} notify={notify} />
      </div>
      {!d ? <Card><Empty>{L("هنوز اجرایی نیست.", "No run yet.")}</Empty></Card> : (
        <>
          <div className="grid g4" style={{ marginBottom: 16 }}>
            <Kpi label={L("پرونده بررسی‌شده", "Cases reviewed")} value={num(m.cases_reviewed)} icon="cases" note={`${d.pipeline.run_id} · ${timeAgo(d.pipeline.finished)}`} />
            <Kpi label={L("فراخوانی ابزار", "Tool calls")} value={num(m.tool_calls)} icon="agent" />
            <Kpi label={L("زمان اجرای عامل", "Agent time")} value={`${num(m.agent_ms, 0)} ms`} icon="clock" />
            <Kpi label={L("توکن مدل زبانی", "LLM tokens")} value={num(m.llm_tokens)} icon="check"
              note={m.model_reviewed != null ? L(`${num(m.model_drafts)} پیش‌نویس از مدل`, `${num(m.model_drafts)} model drafts`) : L("تصمیم قاعده‌مند", "Rule-based decisions")} />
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
                    <td><VChip value={r.decision} tones={DECISION_TONE} /><Author r={r} /></td>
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
