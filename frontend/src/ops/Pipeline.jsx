import { useEffect, useState } from "react";
import { L, accName, api, hourLabel, num, pct, post, timeAgo, tv } from "../lib.jsx";
import { Btn, Card, Chip, Empty, Loading } from "../ui.jsx";

const ST_TONE = { ok: "green", warning: "amber", failed: "red", waiting: "blue", skipped: "gray", pending: "gray" };
const ST_TEXT = {
  ok: ["انجام شد", "Done"], warning: ["با هشدار", "Warning"], failed: ["خطا", "Failed"], waiting: ["منتظر مدیر", "Waiting for you"],
  skipped: ["اجرا نشد", "Skipped"], pending: ["در صف", "Queued"], running: ["در حال اجرا", "Running"],
};
const RUN_TEXT = { ok: ["کامل", "Complete"], waiting_approval: ["منتظر تأیید مدیر", "Waiting for manager"], failed: ["متوقف با خطا", "Stopped on error"] };
const TRIGGER = { manual: ["دستی", "Manual"], startup: ["شروع سرور", "Server start"], schedule: ["زمان‌بندی", "Scheduled"] };

const M = {
  tables: ["جدول", "tables"], sales_rows: ["ردیف فروش", "sales rows"], observations: ["مشاهده", "observations"],
  evidence_visible: ["شاهد قابل‌دیدن", "visible evidence"], rejected_rows: ["ردیف ردشده", "rejected rows"],
  offers_latest: ["عرضه", "offers"], fresh: ["تازه", "fresh"], stale: ["کهنه", "stale"], fetch_error: ["خطای دریافت", "fetch errors"],
  discount_unknown: ["تخفیف نامشخص", "unknown discount"], discount_checks: ["بررسی تخفیف", "discount checks"],
  discount_breaches: ["عبور از سقف", "cap breaches"], findings: ["یافته", "findings"], created: ["پرونده جدید", "new cases"],
  evidence_attached: ["شاهد پیوست", "evidence attached"], unchanged: ["بدون تغییر", "unchanged"], follow_up_events: ["رویداد پیگیری", "follow-up events"],
  open: ["پرونده باز", "open cases"], cases_reviewed: ["پرونده بررسی‌شده", "cases reviewed"], new_drafts: ["پیش‌نویس جدید", "new drafts"],
  reused_drafts: ["پیش‌نویس تکراری‌نشده", "drafts reused"], tool_calls: ["فراخوانی ابزار", "tool calls"], llm_tokens: ["توکن LLM", "LLM tokens"],
  pending: ["منتظر تأیید", "pending"],
};
const SHOW = {
  ingest: ["sales_rows", "observations", "evidence_visible", "rejected_rows"],
  quality: ["fresh", "stale", "fetch_error", "discount_unknown"],
  rules: ["discount_checks", "discount_breaches"],
  monitor: ["findings"],
  cases: ["created", "evidence_attached", "unchanged", "open"],
  agent: ["cases_reviewed", "new_drafts", "reused_drafts", "tool_calls", "llm_tokens"],
  approval: ["pending"],
};

function Stage({ s, i }) {
  const m = s.metrics || {};
  return (
    <div className={`st ${s.status}${s.id === "agent" ? " agent" : ""}`} data-testid={`stage-${s.id}`}>
      <div className="row between"><span className="n">{num(i + 1)}</span><Chip tone={ST_TONE[s.status]}>{L(...(ST_TEXT[s.status] || [s.status, s.status]))}</Chip></div>
      <div className="nm">{L(s.fa, s.en)}</div>
      <div className="ms">{s.ms != null ? `${num(s.ms, 0)} ms` : "—"}</div>
      {(SHOW[s.id] || []).filter((k) => m[k] != null).map((k) => (
        <div className="kv" key={k}>{num(m[k])} {L(...M[k])}</div>
      ))}
      {s.id === "rules" && m.realization && Object.entries(m.realization).map(([a, v]) => <div className="kv" key={a}>{accName(a)}: {pct(v, 1)}</div>)}
      {s.id === "monitor" && m.by_type && Object.entries(m.by_type).map(([t, v]) => <div className="kv" key={t}>{tv(t)}: {num(v)}</div>)}
      {s.id === "agent" && m.decisions && Object.entries(m.decisions).map(([t, v]) => <div className="kv" key={t}>{tv(t)}: {num(v)}</div>)}
    </div>
  );
}

export default function Pipeline({ notify, refresh, tick, go }) {
  const [runs, setRuns] = useState(null);
  const [meta, setMeta] = useState(null);
  const [busy, setBusy] = useState(false);
  const [fail, setFail] = useState("");
  const [broken, setBroken] = useState([]);
  const load = () => api("/api/ops/pipeline/runs").then(setRuns).catch((e) => notify(e.message, true));
  useEffect(() => { load(); api("/api/ops/meta").then(setMeta); }, [tick]);

  const run = async () => {
    setBusy(true);
    try {
      const r = await post("/api/ops/pipeline/run", { fail_stage: fail || null, broken_tools: broken });
      notify(r.status === "failed" ? L("زنجیره در یک مرحله متوقف شد", "The pipeline stopped at a stage") : L("زنجیره پردازش اجرا شد", "Pipeline run finished"), r.status === "failed");
      load(); refresh();
    } catch (e) { notify(e.message, true); }
    setBusy(false);
  };
  if (!runs || !meta) return <Loading />;
  const last = runs[0];
  return (
    <>
      <div className="page-h">
        <div><h1>{L("زنجیره پردازش", "Processing pipeline")}</h1>
          <p className="desc">{L("هر اجرا داده را می‌خواند، کیفیتش را می‌سنجد، قواعد را حساب می‌کند، یافته‌ها را به پرونده تبدیل می‌کند و سپس عامل روی پرونده‌های باز پیش‌نویس می‌نویسد. آخرین مرحله همیشه منتظر تصمیم شماست. اجرای دوباره روی همان داده چیزی را تکرار نمی‌کند.",
            "Each run reads the data, checks its quality, computes the rules, turns findings into cases, then the agent drafts actions on open cases. The last stage always waits for your decision. Re-running on the same data duplicates nothing.")}</p></div>
        <div className="acts">
          <Btn kind="primary" icon="play" disabled={busy} onClick={run} data-testid="run-pipeline">{busy ? L("در حال اجرا…", "Running…") : L("اجرای زنجیره", "Run pipeline")}</Btn>
        </div>
      </div>

      {last ? (
        <Card title={<span>{L("آخرین اجرا", "Latest run")} <code>{last.run_id}</code></span>}
          sub={`${L(...(TRIGGER[last.trigger] || [last.trigger, last.trigger]))} · ${timeAgo(last.finished)} · ${L("مقطع داده", "data cut-off")} ${hourLabel(last.as_of)}${last.actor ? " · " + tv(last.actor) : ""}`}
          actions={<Chip tone={last.status === "failed" ? "red" : last.status === "ok" ? "green" : "blue"}>{L(...(RUN_TEXT[last.status] || [last.status, last.status]))}</Chip>}>
          <div className="pipe" data-testid="pipeline-stages">{last.stages.map((s, i) => <Stage key={s.id} s={s} i={i} />)}</div>
          {last.stages.some((s) => s.notes?.length) && (
            <ul className="plain" style={{ marginTop: 14, fontSize: 12.5 }}>
              {last.stages.flatMap((s) => (s.notes || []).map((n, k) => <li key={s.id + k}><b>{L(s.fa, s.en)}:</b> {typeof n === "string" ? n : L(n.fa, n.en)}</li>))}
            </ul>
          )}
          {last.status === "waiting_approval" && (
            <div className="row" style={{ marginTop: 12 }}><Btn icon="approvals" onClick={() => go("approvals")}>{L("رفتن به صف تأیید", "Go to the approval queue")}</Btn></div>
          )}
        </Card>
      ) : <Card><Empty>{L("هنوز اجرایی ثبت نشده است.", "No runs yet.")}</Empty></Card>}

      <div className="grid g2">
        <Card title={L("عامل در زنجیره", "Agent in the pipeline")} sub={L("ابزارهایی که عامل در مرحله ششم می‌تواند بخواند", "Tools the agent may read in stage 6")}>
          <ul className="plain">{meta.tools.map((t) => <li key={t}><code>{t}</code></li>)}<li><code>write_draft_action</code> — {L("تنها نوشتن عامل؛ فقط پیش‌نویس", "the agent's only write: a draft")}</li></ul>
          <p className="muted" style={{ fontSize: 12.5, marginBottom: 0 }}>{L("عامل حساب کاربری ندارد، نمی‌تواند وارد پنل شود، تأیید کند یا پرونده ببندد.",
            "The agent has no account: it cannot sign in, approve or close cases.")}</p>
        </Card>
        <Card title={L("آزمایش حالت خطا", "Failure drill")} sub={L("برای نمایش رفتار زنجیره هنگام خطا", "Show how the pipeline behaves on errors")}>
          <div className="row" style={{ marginBottom: 10 }}>
            <span className="muted">{L("شکست شبیه‌سازی‌شده در مرحله:", "Simulated failure at stage:")}</span>
            <select className="sel" value={fail} onChange={(e) => setFail(e.target.value)} data-testid="fail-stage">
              <option value="">{L("هیچ", "None")}</option>
              {meta.stages.filter((s) => s.id !== "approval").map((s) => <option key={s.id} value={s.id}>{L(s.fa, s.en)}</option>)}
            </select>
          </div>
          <div className="muted" style={{ marginBottom: 6 }}>{L("ابزار از کار افتاده برای عامل:", "Tools unavailable to the agent:")}</div>
          <div className="row">{meta.tools.map((t) => (
            <label key={t} style={{ fontSize: 12.5 }}><input type="checkbox" checked={broken.includes(t)}
              onChange={() => setBroken((b) => (b.includes(t) ? b.filter((x) => x !== t) : [...b, t]))} /> <code>{t}</code></label>
          ))}</div>
          <p className="muted" style={{ fontSize: 12.5, marginBottom: 0 }}>{L("با خطای یک مرحله، مراحل بعد اجرا نمی‌شوند و چیزی وانمود نمی‌شود. با ابزار از کار افتاده، عامل به «بررسی تکمیلی» برمی‌گردد.",
            "If a stage fails, later stages are skipped and nothing is faked. With a tool down, the agent falls back to “further check”.")}</p>
        </Card>
      </div>

      <Card pad={false} title={L("سابقه اجراها", "Run history")}>
        <div style={{ height: 10 }} />
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>{L("شناسه", "Run")}</th><th>{L("زمان", "When")}</th><th>{L("محرک", "Trigger")}</th><th>{L("وضعیت", "Status")}</th>
            <th>{L("مراحل", "Stages")}</th><th className="n">{L("پیش‌نویس جدید", "New drafts")}</th></tr></thead>
          <tbody>{runs.map((r) => (
            <tr key={r.run_id}>
              <td><code>{r.run_id}</code></td><td>{timeAgo(r.finished)}</td><td>{L(...(TRIGGER[r.trigger] || [r.trigger, r.trigger]))}</td>
              <td><Chip tone={r.status === "failed" ? "red" : r.status === "ok" ? "green" : "blue"}>{L(...(RUN_TEXT[r.status] || [r.status, r.status]))}</Chip></td>
              <td><span className="row" style={{ gap: 3 }}>{r.stages.map((s) => <span key={s.id} title={L(s.fa, s.en)} style={{ width: 10, height: 10, borderRadius: 3, background: `var(--${{ ok: "green", warning: "amber", failed: "red", waiting: "blue" }[s.status] || "line"})` }} />)}</span></td>
              <td className="n">{num(r.stages[5]?.metrics?.new_drafts ?? 0)}</td>
            </tr>
          ))}</tbody>
        </table></div>
      </Card>
    </>
  );
}
