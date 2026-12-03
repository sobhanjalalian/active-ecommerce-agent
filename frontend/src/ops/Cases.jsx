import { useEffect, useState } from "react";
import { ACCOUNTS, APPROVAL_TONE, DECISION_TONE, L, STATUS_TONE, accName, api, hourLabel, num, post, tv, impactKind, impactLabel } from "../lib.jsx";
import { Author, Btn, Card, Chip, Empty, Loading, VChip, Reason, Txt, pressable } from "../ui.jsx";

export function Trace({ trace }) {
  if (!trace || !trace.length) return null;
  return (
    <details style={{ marginTop: 6 }}>
      <summary>{L(`ردگیری ابزارهای عامل (${num(trace.length)} فراخوانی)`, `Agent tool trace (${num(trace.length)} calls)`)}</summary>
      <pre className="trace">{trace.map((t) =>
        `${t.tool}(${JSON.stringify(t.args)})  ${t.ms}ms  as_of=${t.as_of}\n  → ${JSON.stringify(t.result)}`).join("\n\n")}</pre>
    </details>
  );
}

// Approve / edit / reject. The server takes the decision-maker from the session, never from the page.
export function DraftActions({ d, onDone, notify, compact }) {
  const [edit, setEdit] = useState(false);
  const [text, setText] = useState(d.action);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const act = async (path, body, msg) => {
    setBusy(true);
    try { const r = await post(path, body); notify(msg + (r.referral_id ? ` · ${r.referral_id}` : "")); onDone(); }
    catch (e) { notify(e.message, true); }
    setBusy(false);
  };
  if (edit) {
    return (
      <div style={{ marginTop: 10 }}>
        <textarea className="ta" rows={3} value={text} onChange={(e) => setText(e.target.value)} />
        <div className="row" style={{ marginTop: 8 }}>
          <Btn kind="primary" icon="check" disabled={busy} data-testid="approve-edited"
            onClick={() => act(`/api/ops/drafts/${d.draft_id}/approve`, { edited_action: text }, L("ویرایش و تأیید شد؛ ارجاع داخلی ثبت شد", "Edited and approved; internal referral created"))}>
            {L("ثبت ویرایش و تأیید", "Save edit & approve")}</Btn>
          <Btn onClick={() => { setEdit(false); setText(d.action); }}>{L("انصراف", "Cancel")}</Btn>
        </div>
      </div>
    );
  }
  if (rejecting) {
    return (
      <div className="row" style={{ marginTop: 10 }}>
        <input className="in" style={{ flex: 1, minWidth: 200 }} placeholder={L("دلیل رد (اختیاری)", "Reason (optional)")} value={reason} onChange={(e) => setReason(e.target.value)} />
        <Btn kind="danger" icon="x" disabled={busy} data-testid="reject-confirm"
          onClick={() => act(`/api/ops/drafts/${d.draft_id}/reject`, { reason }, L("پیشنهاد رد شد؛ ارجاعی ساخته نشد", "Proposal rejected; no referral created"))}>
          {L("تأیید رد", "Confirm reject")}</Btn>
        <Btn onClick={() => setRejecting(false)}>{L("انصراف", "Cancel")}</Btn>
      </div>
    );
  }
  return (
    <div className="row" style={{ marginTop: compact ? 0 : 10, gap: 6 }}>
      <Btn kind="primary" icon="check" className={"btn primary" + (compact ? " sm" : "")} disabled={busy} data-testid="approve"
        onClick={() => act(`/api/ops/drafts/${d.draft_id}/approve`, {}, L("تأیید شد؛ ارجاع داخلی ثبت شد", "Approved; internal referral created"))}>
        {L("تأیید", "Approve")}</Btn>
      <Btn className={"btn" + (compact ? " sm" : "")} onClick={() => setEdit(true)}>{L("ویرایش", "Edit")}</Btn>
      <Btn kind="danger" className={"btn danger" + (compact ? " sm" : "")} onClick={() => setRejecting(true)} data-testid="reject">{L("رد", "Reject")}</Btn>
    </div>
  );
}

function Draft({ d, onDone, notify }) {
  const pending = d.approval_status === "در انتظار تأیید";
  return (
    <div className="draft" data-testid={`draft-${d.draft_id}`}>
      <div className="row between">
        <span className="row" style={{ gap: 6 }}><b className="ltr">{d.draft_id}</b><VChip value={d.decision} tones={DECISION_TONE} /><Author r={d} />
          <span className="faint" style={{ fontSize: 12 }}>{impactLabel(d.impact) ? `${impactKind(d.impact)}: ${impactLabel(d.impact)}` : L("بدون برآورد ریالی", "not sized")}</span></span>
        <span className="row" style={{ gap: 6 }}><VChip value={d.approval_status} tones={APPROVAL_TONE} />
          <span className="faint" style={{ fontSize: 12 }}>{hourLabel(d.hour)}</span></span>
      </div>
      <div className="act"><Txt>{d.final_action || d.action}</Txt></div>
      <div className="kvs">
        <span className="k">{L("دلیل", "Reason")}</span><Reason text={d.reason} />
        {d.evidence?.length > 0 && <><span className="k">{L("شاهد", "Evidence")}</span>
          <span>{d.evidence.map((e) => <code key={e.ref} style={{ marginInlineEnd: 6 }}>{e.ref}{e.hour != null ? ` (${hourLabel(e.hour)})` : ""}</code>)}</span></>}
        {d.missing?.length > 0 && <><span className="k">{L("داده ناقص", "Missing data")}</span><span>{d.missing.join(L("؛ ", "; "))}</span></>}
        {d.decided_by && <><span className="k">{L("تصمیم‌گیرنده", "Decided by")}</span><span>{tv(d.decided_by)}</span></>}
      </div>
      <Trace trace={d.trace} />
      {pending && <DraftActions d={d} onDone={onDone} notify={notify} />}
    </div>
  );
}

export function CaseDetail({ id, notify, refresh }) {
  const [c, setC] = useState(null);
  const load = () => api(`/api/ops/cases/${id}`).then(setC).catch((e) => notify(e.message, true));
  useEffect(() => { setC(null); load(); }, [id]);
  const done = () => { load(); refresh(); };
  const runAgent = async () => {
    try { await post("/api/ops/agent", { case_ids: [id] }); done(); } catch (e) { notify(e.message, true); }
  };
  const close = async () => {
    try { await post(`/api/ops/cases/${id}/close`); notify(L("پرونده بسته شد", "Case closed")); done(); } catch (e) { notify(e.message, true); }
  };
  if (!c) return <Card><Loading /></Card>;
  return (
    <Card testid="case-detail" title={<span>{c.case_id} · {tv(c.issue_type)}</span>}
      sub={<>{accName(c.account_id)} · <span className="ltr">{c.scope_id}</span>{c.location ? ` · ${c.location}` : ""}</>}
      actions={<VChip value={c.status} tones={STATUS_TONE} />}>
      <div className="kvs" style={{ marginBottom: 12 }}>
        <span className="k">{L("محصول", "Product")}</span><span><code>{c.product_id}</code></span>
        <span className="k">{L("گیرنده ارجاع", "Referral recipient")}</span><span>{tv(c.owner)}</span>
        <span className="k">{L("باز شده", "Opened")}</span><span>{hourLabel(c.opened_hour)} · {tv(c.origin)}</span>
        {c.closed_hour != null && <><span className="k">{L("بسته شده", "Closed")}</span><span>{hourLabel(c.closed_hour)}</span></>}
      </div>
      {c.status !== "بسته" && (
        <div className="row" style={{ marginBottom: 14 }}>
          <Btn icon="agent" onClick={runAgent} data-testid="agent-one">{L("اجرای دوباره عامل روی این پرونده", "Re-run the agent on this case")}</Btn>
          <Btn icon="check" onClick={close} data-testid="close-case">{L("بستن پرونده", "Close case")}</Btn>
          <span className="faint" style={{ fontSize: 12 }}>{L("بستن فقط با شاهد رفعِ همان عرضه ممکن است", "Closing needs resolution evidence for the same offer")}</span>
        </div>
      )}
      <h3 style={{ fontSize: 14, margin: "4px 0 10px" }}>{L("پیش‌نویس‌های عامل", "Agent drafts")}</h3>
      {c.drafts.length === 0 && <Empty>{L("هنوز پیش‌نویسی نیست.", "No drafts yet.")}</Empty>}
      {[...c.drafts].reverse().map((d) => <Draft key={d.draft_id} d={d} onDone={done} notify={notify} />)}
      {c.referrals.length > 0 && (
        <>
          <h3 style={{ fontSize: 14, margin: "14px 0 8px" }}>{L("ارجاع‌های داخلی (شبیه‌سازی)", "Internal referrals (simulated)")}</h3>
          <ul className="plain">{c.referrals.map((r) => (
            <li key={r.referral_id}><code>{r.referral_id}</code> → {tv(r.assignee)}: {r.action} <span className="muted">({hourLabel(r.hour)})</span></li>
          ))}</ul>
        </>
      )}
      <h3 style={{ fontSize: 14, margin: "16px 0 10px" }}>{L("سابقه رویدادها", "Event history")}</h3>
      <ul className="timeline">
        {c.events.map((e) => (
          <li key={e.event_id}>
            <b>{tv(e.event_type)}</b> → {tv(e.status_after)}{e.evidence_ref && <> · <code>{e.evidence_ref}</code></>}
            <div className="m">{hourLabel(e.hour)} · {tv(e.actor)}{e.note ? ` · ${e.note}` : ""}</div>
          </li>
        ))}
      </ul>
    </Card>
  );
}

const STATUSES = ["", "باز", "در حال پیگیری", "در انتظار بازبینی", "بسته"];

export default function Cases({ notify, tick, refresh, initial }) {
  const [status, setStatus] = useState("");
  const [account, setAccount] = useState("");
  const [list, setList] = useState(null);
  const [sel, setSel] = useState(initial || null);
  useEffect(() => {
    const q = new URLSearchParams();
    if (status) q.set("status", status);
    if (account) q.set("account", account);
    api("/api/ops/cases?" + q).then((l) => {
      l.sort((a, b) => (a.status === "بسته") - (b.status === "بسته") || b.opened_hour - a.opened_hour);
      setList(l);
      if (!sel && l.length) setSel(l[0].case_id);
    }).catch((e) => notify(e.message, true));
  }, [status, account, tick]);
  return (
    <>
      <div className="page-h">
        <div><h1>{L("پرونده‌ها", "Cases")}</h1>
          <p className="desc">{L("هر مسئله یک پرونده دارد با یک کلید یکتا (نوع، اکانت، دامنه). شاهد تکراری پیوست نمی‌شود و بستن فقط با شاهد رفع ممکن است.",
            "One case per issue key (type, account, scope). Duplicate evidence is never attached; a case closes only with resolution evidence.")}</p></div>
      </div>
      <div className="split">
        <Card pad={false}>
          <div className="row" style={{ padding: 12, borderBottom: "1px solid var(--line-2)" }}>
            <select className="sel" value={status} onChange={(e) => setStatus(e.target.value)}>
              {STATUSES.map((s) => <option key={s} value={s}>{s ? tv(s) : L("همه وضعیت‌ها", "All statuses")}</option>)}
            </select>
            <select className="sel" value={account} onChange={(e) => setAccount(e.target.value)}>
              <option value="">{L("همه اکانت‌ها", "All accounts")}</option>
              {ACCOUNTS.map((a) => <option key={a} value={a}>{accName(a)}</option>)}
            </select>
            {list && <span className="muted" style={{ fontSize: 12.5 }}>{num(list.length)} {L("پرونده", "cases")}</span>}
          </div>
          {!list ? <Loading /> : (
            <div className="list" data-testid="case-list">
              {list.map((c) => (
                <div key={c.case_id} className={"it" + (sel === c.case_id ? " sel" : "")} aria-pressed={sel === c.case_id} {...pressable(() => setSel(c.case_id))}>
                  <div className="t"><span>{c.case_id} · {tv(c.issue_type)}</span><VChip value={c.status} tones={STATUS_TONE} /></div>
                  <div className="s">{accName(c.account_id)} · <span className="ltr">{c.scope_id}</span>{c.location ? ` · ${c.location}` : ""}</div>
                  {c.last_draft && <div className="s" style={{ marginTop: 2 }}><Chip tone={APPROVAL_TONE[c.last_draft.approval_status] || "gray"}>{tv(c.last_draft.approval_status)}</Chip> {tv(c.last_draft.decision)}</div>}
                </div>
              ))}
            </div>
          )}
        </Card>
        {sel ? <CaseDetail id={sel} notify={notify} refresh={refresh} /> : <Card><Empty>{L("پرونده‌ای انتخاب نشده", "No case selected")}</Empty></Card>}
      </div>
    </>
  );
}
