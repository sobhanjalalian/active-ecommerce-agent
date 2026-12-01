import { useEffect, useState } from "react";
import { DECISION_TONE, L, accName, api, num, tv, impactKind, impactLabel } from "../lib.jsx";
import { Author, Card, Empty, Kpi, Loading, VChip, Reason, Txt } from "../ui.jsx";
import { DraftActions } from "./Cases.jsx";

export default function Approvals({ notify, tick, refresh, openCase }) {
  const [rows, setRows] = useState(null);
  const [filter, setFilter] = useState("");
  const load = () => api("/api/ops/approvals").then(setRows).catch((e) => notify(e.message, true));
  useEffect(() => { load(); }, [tick]);
  const done = () => { load(); refresh(); };
  if (!rows) return <Loading />;
  const by = (k) => rows.filter((r) => r.decision === k).length;
  const shown = filter ? rows.filter((r) => r.decision === filter) : rows;
  return (
    <>
      <div className="page-h">
        <div><h1>{L("صف تأیید", "Approval queue")}</h1>
          <p className="desc">{L("پیش‌نویس‌هایی که عامل نوشته و منتظر تصمیم شماست، به ترتیب اولویت: اول مواردی که همین الان پول از دست می‌دهند (به ترتیب زیان تخمینی روزانه)، بعد مواردی که داده یا تصمیم انسانی کم دارند. تأیید فقط یک ارجاع داخلی شبیه‌سازی‌شده برای کارشناس همان اکانت می‌سازد؛ هیچ قیمت، بودجه یا سفارشی تغییر نمی‌کند. رد کردن ارجاعی نمی‌سازد.",
            "Drafts written by the agent, waiting for your decision: first the problems that lose money now (by estimated cost per day), then those that need data or a human decision. Approving only creates a simulated internal referral for that account's specialist; no price, budget or order changes. Rejecting creates no referral.")}</p></div>
      </div>
      <div className="grid g4" style={{ marginBottom: 16 }}>
        <Kpi label={L("منتظر تصمیم", "Waiting")} value={num(rows.length)} icon="approvals" testid="appr-total" />
        <Kpi label={tv("پیشنهاد اقدام")} value={num(by("پیشنهاد اقدام"))} icon="check" />
        <Kpi label={tv("بررسی تکمیلی")} value={num(by("بررسی تکمیلی"))} icon="clock" />
        <Kpi label={tv("ارجاع برای بررسی انسانی")} value={num(by("ارجاع برای بررسی انسانی"))} icon="alert" />
      </div>
      <Card pad={false} title={L("موارد", "Items")} actions={
        <div className="seg">
          {["", "پیشنهاد اقدام", "بررسی تکمیلی", "ارجاع برای بررسی انسانی"].map((k) => (
            <button key={k} className={filter === k ? "active" : ""} onClick={() => setFilter(k)}>{k ? tv(k) : L("همه", "All")}</button>
          ))}
        </div>}>
        <div style={{ height: 12 }} />
        {shown.length === 0 ? <Empty>{L("موردی منتظر تأیید نیست.", "Nothing to approve.")}</Empty> : (
          <div className="tbl-wrap">
            <table className="tbl" data-testid="approvals-table">
              <thead><tr>
                <th>{L("پرونده", "Case")}</th><th>{L("خروجی عامل", "Agent output")}</th>
                <th style={{ width: "44%" }}>{L("اقدام پیشنهادی و دلیل", "Proposed action & reason")}</th>
                <th className="n">{L("زیان تخمینی", "Estimated cost")}</th><th>{L("تصمیم شما", "Your decision")}</th>
              </tr></thead>
              <tbody>
                {shown.map((r) => (
                  <tr key={r.draft_id} data-testid={`appr-${r.case_id}`}>
                    <td><a href="#" onClick={(e) => { e.preventDefault(); openCase(r.case_id); }}>{r.case_id}</a>
                      <div className="sub">{accName(r.account_id)} · {tv(r.issue_type)}</div>
                      <div className="sub ltr">{r.scope_id}</div></td>
                    <td><VChip value={r.decision} tones={DECISION_TONE} /><Author r={r} /></td>
                    <td><div style={{ fontWeight: 500 }}><Txt>{r.action}</Txt></div><Reason text={r.reason} style={{ marginTop: 6 }} />
                      {r.missing?.length > 0 && <div className="sub" style={{ color: "var(--red)" }}>{L("داده ناقص: ", "Missing: ")}{r.missing.join(L("؛ ", "; "))}</div>}</td>
                    <td className="n" style={{ whiteSpace: "nowrap" }}>{impactLabel(r.impact)
                      ? <><b>{impactLabel(r.impact)}</b><div className="sub">{impactKind(r.impact)}</div></>
                      : <span className="faint" title={L("این مورد پول از دست نمی‌دهد؛ داده یا تصمیم انسانی کم دارد", "Not sized in toman: needs data or a human decision")}>{L("بدون برآورد", "not sized")}</span>}</td>
                    <td><DraftActions d={r} onDone={done} notify={notify} compact /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}
