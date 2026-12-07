import { useEffect, useState } from "react";
import { L, api, getLang, num, post, timeAgo } from "../lib.jsx";
import { Btn, Card, Chip, Empty, Icon, RunList } from "../ui.jsx";

// The market agent's part of the «banners and search words» page: what it found in the latest run of the daily web
// scraping, what waits for the manager's decision (approve / edit / reject, with a note), the collection problems it
// could not solve, follow-up of earlier decisions, and the list of runs. Reads /api/v2/market/agent.

export const SEV = { high: ["مهم", "Important", "red"], medium: ["متوسط", "Medium", "amber"], low: ["کم", "Low", "gray"] };
const KIND = {
  banner: ["بنر", "Banner"], banner_share: ["سهم بنر", "Banner share"], featured: ["برند ویژه", "Featured brand"],
  keyword: ["جست‌وجو", "Search"], keyword_buy: ["خرید کلمه", "Buy a word"], data_issue: ["مشکل جمع‌آوری", "Collection problem"],
};
const RUN = { ok: ["کامل", "Complete", "green"], partial: ["با مشکل", "With problems", "amber"], failed: ["ناموفق", "Failed", "red"],
  running: ["در حال اجرا", "Running", "blue"], interrupted: ["نیمه‌کاره ماند", "Interrupted", "red"] };
const TRIG = { schedule: ["خودکار", "Scheduled"], retry: ["تلاش دوباره‌ی خودکار", "Automatic retry"], panel: ["از پنل", "From the panel"],
  manual: ["دستی", "Manual"], test: ["آزمایشی", "Test"] };
const STATUS = { APPROVED: ["تأیید شد", "Approved", "green"], EDITED: ["ویرایش و تأیید شد", "Edited and approved", "green"], REJECTED: ["رد شد", "Rejected", "red"] };
const sec = (ts) => (ts ? Date.parse(String(ts).replace(" ", "T")) / 1000 : null);
export const ago = (ts) => (sec(ts) ? timeAgo(sec(ts)) : "—");
export const when = (ts) => (ts ? new Date(sec(ts) * 1000).toLocaleString(getLang() === "fa" ? "fa-IR-u-nu-latn" : "en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "—");

export function Item({ r, onDone, notify, kinds = KIND }) {
  const [mode, setMode] = useState(null);               // null | "edit" | "reject"
  const [text, setText] = useState(r.suggested_action);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  const sev = SEV[r.severity] || SEV.low;
  const decide = async (approve) => {
    setBusy(true);
    try {
      await post(`/api/v2/recommendations/${r.recommendation_id}/${approve ? "approve" : "reject"}`,
        approve ? { edited_action: mode === "edit" ? text : null, note } : { note });
      notify(approve ? L("ثبت شد. ایجنت از اجرای بعد نتیجه‌اش را پیگیری می‌کند.", "Saved. The agent follows it up from the next run.")
        : L("رد شد. ایجنت تا 7 روز همین را دوباره پیشنهاد نمی‌دهد.", "Rejected. The agent will not propose it again for 7 days."));
      onDone();
    } catch (e) { notify(e.message, true); } finally { setBusy(false); }
  };
  const ev = (r.evidence || []).filter((e) => e.type !== "tool_trace");
  const ev0 = ev[0] || {};
  return (
    <div className="mitem" data-testid={`market-item-${r.recommendation_id}`} style={{ borderTop: "1px solid var(--line-2)", padding: "12px 0" }}>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <Chip tone={sev[2]}>{L(sev[0], sev[1])}</Chip>
        <Chip tone="gray">{kinds[r.entity_type] ? L(...kinds[r.entity_type]) : r.entity_type}</Chip>{ev0.factor_fa && <Chip tone="blue">{ev0.factor_fa}</Chip>}
        <span className="muted" style={{ fontSize: 12 }}>{L(`اطمینان ${num(r.confidence * 100)}%`, `confidence ${num(r.confidence * 100)}%`)} · {ago(r.created_at)}</span>
      </div>
      <div style={{ margin: "6px 0" }}><b>{r.finding}</b></div>
      {ev0.cause && <div className="sub" style={{ marginBottom: 4 }}>{L("علت احتمالی: ", "Likely cause: ")}{ev0.cause}</div>}
      <div className="sub" style={{ marginBottom: 8, whiteSpace: "pre-line" }}>{L("پیشنهاد ایجنت: ", "Agent proposes: ")}{r.suggested_action}
        {r.expected_impact && <> · {L("فایده: ", "Benefit: ")}{r.expected_impact}</>}
        {r.risk && <> · {L("ریسک: ", "Risk: ")}{r.risk}</>}</div>
      {mode === "edit" && <textarea className="ta" rows={2} value={text} onChange={(e) => setText(e.target.value)} />}
      {mode && <textarea className="ta" rows={1} value={note} placeholder={L("یادداشت شما برای ایجنت (اختیاری)", "Your note for the agent (optional)")}
        onChange={(e) => setNote(e.target.value)} style={{ marginTop: 6 }} />}
      <div style={{ display: "flex", gap: 8, marginTop: 8, flexWrap: "wrap" }}>
        {mode === null && <>
          <Btn kind="primary" icon="check" disabled={busy} onClick={() => decide(true)}>{L("تأیید", "Approve")}</Btn>
          <Btn disabled={busy} onClick={() => setMode("edit")}>{L("ویرایش و تأیید", "Edit and approve")}</Btn>
          <Btn icon="x" disabled={busy} onClick={() => setMode("reject")}>{L("رد", "Reject")}</Btn>
          {ev.length > 0 && <button className="btn ghost sm" onClick={() => setOpen(!open)}>{open ? L("بستن شواهد", "Hide evidence") : L("شواهد", "Evidence")}</button>}
        </>}
        {mode === "edit" && <><Btn kind="primary" icon="check" disabled={busy || !text.trim()} onClick={() => decide(true)}>{L("ثبت و تأیید", "Save and approve")}</Btn>
          <Btn onClick={() => setMode(null)}>{L("انصراف", "Cancel")}</Btn></>}
        {mode === "reject" && <><Btn icon="x" disabled={busy} onClick={() => decide(false)}>{L("ثبت رد", "Confirm reject")}</Btn>
          <Btn onClick={() => setMode(null)}>{L("انصراف", "Cancel")}</Btn></>}
      </div>
      {open && <pre dir="ltr" style={{ fontSize: 11.5, whiteSpace: "pre-wrap", background: "var(--bg-2, rgba(0,0,0,.03))", padding: 8, borderRadius: 8, marginTop: 8 }}>{JSON.stringify(ev, null, 1)}</pre>}
    </div>
  );
}

function Problem({ i }) {
  const sev = SEV[i.severity] || SEV.low;
  return (
    <tr>
      <td style={{ width: 90 }}>{i.resolved ? <Chip tone="green">{L("حل شد", "Solved")}</Chip> : <Chip tone={sev[2]}>{L(sev[0], sev[1])}</Chip>}</td>
      <td><b>{i.title}</b><div className="sub">{i.detail}</div></td>
      <td style={{ minWidth: 220 }}>{i.resolved ? i.resolution : i.fix}</td>
    </tr>
  );
}

const hm = (ts) => (ts ? String(ts).slice(11, 16) : "");

// Collecting: is the automatic collection on, what it does next and why, the run going now, and «collect now».
// Reads /api/v2/market/collect every 20 s; when a run ends, onDone reloads the page's data.
export function Collect({ notify, onDone }) {
  const [s, setS] = useState(null);
  const [busy, setBusy] = useState(false);
  const [was, setWas] = useState(false);
  const load = () => api("/api/v2/market/collect").then(setS).catch(() => {});
  useEffect(() => { load(); const t = setInterval(load, 20000); return () => clearInterval(t); }, []);
  useEffect(() => { if (!s) return; if (was && !s.running && onDone) onDone(); setWas(!!s.running); }, [s]);
  if (!s) return null;
  const go = async () => {
    setBusy(true);
    try {
      const r = await post("/api/v2/market/collect", {});
      notify(r.how === "collector"
        ? L("درخواست ثبت شد. جمع‌آوری تا یک دقیقه‌ی دیگر شروع می‌شود و حدود 20 دقیقه طول می‌کشد.", "Requested. Collecting starts within a minute and takes about 20 minutes.")
        : L("جمع‌آوری شروع شد و حدود 20 دقیقه طول می‌کشد.", "Collecting started; it takes about 20 minutes."));
      await load();
    } catch (e) { notify(e.message, true); } finally { setBusy(false); }
  };
  const on = s.collector?.alive;
  const dec = s.decision || {};
  return (
    <Card testid="market-collect" title={L("جمع‌آوری داده", "Data collection")}
      sub={L(`نوبت‌های هر روز: ${s.times.join("، ")} · نوبت بعدی: ${hm(s.next_slot)}. نوبتی که کامپیوتر خاموش بوده بعداً جبران می‌شود و اجرای مشکل‌دار تا 2 بار دوباره امتحان می‌شود.`,
        `Daily slots: ${s.times.join(", ")} · next: ${hm(s.next_slot)}. A slot missed while the computer was off is made up later; a run with problems is tried again up to 2 times.`)}
      actions={<Btn kind="primary" icon="refresh" disabled={busy || !!s.running || !!s.requested} onClick={go}>{L("همین الان جمع‌آوری کن", "Collect now")}</Btn>}>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        {s.running ? <Chip tone="blue">{L(`در حال جمع‌آوری از ساعت ${hm(s.running.started)}`, `Collecting since ${hm(s.running.started)}`)}</Chip>
          : s.requested ? <Chip tone="amber">{L("درخواست شما در صف است", "Your request is queued")}</Chip>
          : on ? <Chip tone="green">{L("جمع‌آوری خودکار روشن است", "Automatic collection is on")}</Chip>
          : <Chip tone="gray">{L("سرویس جمع‌آوری خودکار دیده نشد", "No automatic collection service seen")}</Chip>}
        {!s.running && dec.why_fa && <span className="muted">{on || !dec.run ? L(`${dec.why_fa}.`, `${dec.why}.`)
          : L("یک نوبت جا مانده است؛ دکمه‌ی «همین الان جمع‌آوری کن» را بزنید.", "A slot was missed; press «Collect now».")}</span>}
      </div>
      {!on && !s.running && <div className="muted" style={{ fontSize: 12.5, marginTop: 6 }}>
        {L(<>برای جمع‌آوری خودکار، Docker را روشن کنید (<code dir="ltr">docker compose up -d</code>) یا زمان‌بندی ویندوز را ثبت کنید (<code dir="ltr">scripts\schedule_daily.bat</code>). دکمه‌ی بالا در هر حال کار می‌کند.</>,
          <>For automatic collection, start Docker (<code>docker compose up -d</code>) or register the Windows schedule (<code>scripts\schedule_daily.bat</code>). The button above works either way.</>)}</div>}
    </Card>
  );
}

export default function MarketAgent({ notify }) {
  const [d, setD] = useState(null);
  const [busy, setBusy] = useState(false);
  const [allRuns, setAllRuns] = useState(false);
  const load = () => api("/api/v2/market/agent").then(setD).catch((e) => notify(e.message, true));
  useEffect(() => { load(); }, []);
  if (!d) return null;
  const b = d.brief;
  const rerun = async () => {
    setBusy(true);
    try { await post("/api/v2/market/agent/run", {}); notify(L("ایجنت دوباره نگاه کرد.", "The agent looked again.")); await load(); }
    catch (e) { notify(e.message, true); } finally { setBusy(false); }
  };
  const open = (d.latest_run?.issues || []).filter((i) => !i.resolved);
  const fixed = (d.latest_run?.issues || []).filter((i) => i.resolved);
  const lr = d.latest_run;
  const runs = allRuns ? d.runs : d.runs.slice(0, 6);
  return (
    <>
      <Collect notify={notify} onDone={load} />

      {d.stale && <div className="banner info" data-testid="market-stale" style={{ marginBottom: 12, borderColor: "var(--red, #d33)", color: "var(--red, #b42318)" }}><Icon name="alert" size={16} />
        <span><b>{d.stale.title}.</b> {d.stale.detail} {d.stale.fix}</span></div>}

      <Card testid="market-agent" title={L("گزارش ایجنت بازار", "Market agent report")}
        sub={lr ? L(`آخرین اجرا: ${when(lr.started_at)} (${TRIG[lr.trigger] ? TRIG[lr.trigger][0] : lr.trigger}) · ${ago(lr.finished_at || lr.started_at)}`,
          `Latest run: ${when(lr.started_at)} (${TRIG[lr.trigger] ? TRIG[lr.trigger][1] : lr.trigger}) · ${ago(lr.finished_at || lr.started_at)}`)
          : L("هنوز اجرایی ثبت نشده است. دکمه‌ی «همین الان جمع‌آوری کن» را بزنید.", "No run recorded yet. Press «Collect now».")}
        actions={lr && <Btn icon="refresh" disabled={busy} onClick={rerun}>{L("ایجنت دوباره نگاه کند", "Let the agent look again")}</Btn>}>
        {!lr ? <Empty>{L("بعد از اولین اجرا، این‌جا می‌آید: چه چیزی تصمیم شما را می‌خواهد و چه مشکلی پیش آمد.", "After the first run: what needs your decision and what went wrong.")}</Empty> : <>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", marginBottom: 8 }}>
            {RUN[lr.status] && <Chip tone={RUN[lr.status][2]}>{L(`جمع‌آوری ${RUN[lr.status][0]}`, `Collection ${RUN[lr.status][1].toLowerCase()}`)}</Chip>}
            {b && <b>{b.headline}</b>}
          </div>
          {b?.llm?.text && <div className="banner info" style={{ marginBottom: 8 }}><Icon name="agent" size={16} /><span>{b.llm.text}</span></div>}
          {b && b.good.length > 0 && <RunList items={b.good.map((t) => ({ tone: "green", title: t }))} />}
          {b && b.suppressed.length > 0 && <div className="muted" style={{ fontSize: 12.5, marginTop: 6 }}>
            {L(`${num(b.suppressed.filter((x) => x.why === "rejected").length)} مورد را چون اخیراً رد کرده‌اید و ${num(b.suppressed.filter((x) => x.why === "approved").length)} مورد را چون قبلاً تأیید کرده‌اید، دوباره نیاورد.`,
              `Not repeated: ${num(b.suppressed.filter((x) => x.why === "rejected").length)} you rejected recently, ${num(b.suppressed.filter((x) => x.why === "approved").length)} you already approved.`)}</div>}
        </>}
      </Card>

      <Card testid="market-pending" title={L(`منتظر تصمیم شما (${num(d.pending.length)})`, `Waiting for your decision (${num(d.pending.length)})`)}
        sub={L("هر مورد را تأیید، ویرایش یا رد کنید. سامانه خودش چیزی نمی‌خرد و به کسی پیام نمی‌دهد؛ فقط تصمیم شما ثبت می‌شود و ایجنت بعداً نتیجه را پیگیری می‌کند.",
          "Approve, edit or reject each item. The system buys nothing and messages no one; your decision is recorded and the agent follows it up.")}>
        {d.pending.length ? d.pending.map((r) => <Item key={r.recommendation_id} r={r} notify={notify} onDone={load} />)
          : <Empty>{L("موردی منتظر تصمیم نیست.", "Nothing waits for a decision.")}</Empty>}
      </Card>

      {(open.length > 0 || fixed.length > 0) && <Card pad={false} testid="market-issues" title={L("مشکل‌های جمع‌آوری در آخرین اجرا", "Collection problems in the latest run")}
        sub={L("مشکل‌هایی که سامانه خودش حل کرد سبزند. بقیه، اگر مهم باشند، در فهرست بالا برای تصمیم شما آمده‌اند.", "Problems the system solved itself are green. The others, if they matter, are in the list above.")}>
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>{L("وضعیت", "Status")}</th><th>{L("مشکل", "Problem")}</th><th>{L("راه‌حل", "What to do")}</th></tr></thead>
          <tbody>{[...open, ...fixed].map((i, k) => <Problem key={k} i={i} />)}</tbody></table></div>
      </Card>}

      {b && b.followups.length > 0 && <Card pad={false} testid="market-followups" title={L("پیگیری تصمیم‌های قبلی", "Follow-up of earlier decisions")}
        sub={L("کارهایی که تأیید کرده‌اید و وضعیت امروزشان.", "What you approved and how it stands today.")}>
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>{L("تصمیم شما", "Your decision")}</th><th>{L("کی", "When")}</th><th>{L("امروز", "Today")}</th></tr></thead>
          <tbody>{b.followups.map((f) => <tr key={f.recommendation_id}><td>{f.action}{f.note && <div className="sub">{f.note}</div>}</td>
            <td style={{ whiteSpace: "nowrap" }}>{when(f.decided_at)}</td><td>{f.today || <span className="muted">{L("امروز داده‌ای برایش نیست", "No data for it today")}</span>}</td></tr>)}</tbody></table></div>
      </Card>}

      {d.decided.length > 0 && <Card pad={false} testid="market-decided" title={L("تصمیم‌های اخیر شما", "Your recent decisions")}>
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>{L("مورد", "Item")}</th><th>{L("تصمیم", "Decision")}</th><th>{L("کی", "When")}</th></tr></thead>
          <tbody>{d.decided.slice(0, 8).map((r) => { const s = STATUS[r.approval_status] || [r.approval_status, r.approval_status, "gray"];
            return <tr key={r.recommendation_id}><td>{r.finding}{r.decision_note && <div className="sub">{L("یادداشت: ", "Note: ")}{r.decision_note}</div>}</td>
              <td><Chip tone={s[2]}>{L(s[0], s[1])}</Chip></td><td style={{ whiteSpace: "nowrap" }}>{when(r.decided_at)}</td></tr>; })}</tbody></table></div>
      </Card>}

      {d.runs.length > 0 && <Card pad={false} testid="market-runs" title={L("اجراهای جمع‌آوری", "Collection runs")}
        sub={L("هر اجرا: چه زمانی، خودکار یا دستی، نتیجه، مشکل‌های حل‌نشده و حل‌شده، و موردهای تازه‌ای که ایجنت ساخت.", "Each run: when, scheduled or manual, result, open and solved problems, and new items the agent made.")}>
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>{L("زمان", "When")}</th><th>{L("نوع", "Kind")}</th><th>{L("نتیجه", "Result")}</th><th className="n">{L("مشکل حل‌نشده", "Open problems")}</th>
            <th className="n">{L("حل‌شده", "Solved")}</th><th className="n">{L("مورد تازه", "New items")}</th></tr></thead>
          <tbody>{runs.map((r) => <tr key={r.run_id}><td style={{ whiteSpace: "nowrap" }}>{when(r.started_at)}<div className="sub"><bdi dir="ltr">{r.run_id}</bdi></div></td>
            <td>{TRIG[r.trigger] ? L(...TRIG[r.trigger]) : r.trigger}</td>
            <td>{RUN[r.status] ? <Chip tone={RUN[r.status][2]}>{L(RUN[r.status][0], RUN[r.status][1])}</Chip> : r.status}</td>
            <td className="n">{num(r.issues_open)}</td><td className="n">{num(r.issues_fixed)}</td><td className="n">{num(r.created)}</td></tr>)}</tbody></table></div>
        {d.runs.length > 6 && <div style={{ padding: 10 }}><button className="btn ghost sm" onClick={() => setAllRuns(!allRuns)}>{allRuns ? L("نمایش کمتر", "Show less") : L(`همه (${num(d.runs.length)})`, `All (${num(d.runs.length)})`)}</button></div>}
      </Card>}
    </>
  );
}
