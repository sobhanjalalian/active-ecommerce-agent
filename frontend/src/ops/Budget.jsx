import { useEffect, useState } from "react";
import { L, accName, api, num, pct, post, toman, tv } from "../lib.jsx";
import { PillBars } from "../charts.jsx";
import { Btn, Card, Chip, Icon, Loading } from "../ui.jsx";

export default function Budget({ notify }) {
  const [b, setB] = useState(null);
  const load = () => api("/api/ops/budget").then(setB).catch((e) => notify(e.message, true));
  useEffect(() => { load(); }, []);
  const draft = async () => {
    try { const r = await post("/api/ops/budget/draft"); notify(L(`پیش‌نویس ${r.proposal_id} ثبت شد`, `Draft ${r.proposal_id} saved`)); load(); } catch (e) { notify(e.message, true); }
  };
  const decide = async (id, approve) => {
    try { await post(`/api/ops/budget/${id}/decide`, { approve }); load(); } catch (e) { notify(e.message, true); }
  };
  if (!b) return <Loading />;
  const accs = b.accounts;
  return (
    <>
      <div className="page-h">
        <div><h1>{L("تحلیل فروش و بودجه", "Sales & budget analysis")}</h1>
          <p className="desc">{L(`فروش، بودجه تخفیف و بودجه رسانه کنار هم (${tv(accs[0]?.month)}). خروجی فقط فرضیه با شاهد و یک پیشنهاد پیش‌نویس است؛ هیچ بودجه‌ای جابه‌جا نمی‌شود.`,
            `Sales, discount budget and media budget side by side (${tv(accs[0]?.month)}). The output is hypotheses with evidence and one draft proposal; no budget is moved.`)}</p></div>
      </div>
      <div className="banner warn"><Icon name="alert" size={16} /><span>{L(b.attribution_limit, "There is no ad-attributed sales report or attribution method in the data, so the effect of media spend on sales is not measured; any link between media cost and sales is only a hypothesis.")}</span></div>
      <div className="grid g2">
        <Card title={L("مصرف بودجه در برابر زمان ماه", "Budget use vs. time elapsed")} sub={L("ستون کم‌رنگ = سهم سپری‌شده از ماه", "Light column = share of the month elapsed")}
          actions={<div className="legend"><span><i style={{ background: "var(--brand-2)" }} />{L("تخفیف", "Discount")}</span><span><i style={{ background: "var(--amber)" }} />{L("رسانه", "Media")}</span></div>}>
          <PillBars labels={accs.map((a) => accName(a.account_id))} height={230} format={(v) => num(v) + L("%", "%")}
            series={[{ ghost: true, name: L("سهم سپری‌شده‌ی ماه", "Month elapsed"), values: accs.map((a) => a.pace * 100) }, { name: L("تخفیف", "Discount"), values: accs.map((a) => a.discount_usage * 100), color: "#7c5cff" },
              { name: L("رسانه", "Media"), values: accs.map((a) => a.media_usage * 100), color: "#ff6a2b" }]} />
        </Card>
        <Card pad={false} title={L("ارقام", "Figures")}>
          <div style={{ height: 10 }} />
          <table className="tbl">
            <thead><tr><th>{L("اکانت", "Account")}</th><th className="n">{L("زمان ماه", "Month elapsed")}</th><th className="n">{L("تحقق", "Realisation")}</th>
              <th className="n">{L("تخفیف", "Discount")}</th><th className="n">{L("رسانه", "Media")}</th><th className="n">{L("مانده رسانه", "Media left")}</th></tr></thead>
            <tbody>{accs.map((a) => (
              <tr key={a.account_id}><td>{accName(a.account_id)}</td><td className="n">{pct(a.pace, 0)}</td><td className="n">{pct(a.realization, 1)}</td>
                <td className="n">{pct(a.discount_usage, 1)}</td><td className="n">{pct(a.media_usage, 1)}</td><td className="n">{toman((a.media_budget || 0) - (a.media_spent || 0))}</td></tr>
            ))}</tbody>
          </table>
        </Card>
      </div>
      <div className="grid g3" style={{ marginTop: 16 }}>
        {accs.map((a) => (
          <Card key={a.account_id} title={accName(a.account_id)} sub={L("فرضیه‌ها (نه نتیجه‌گیری)", "Hypotheses (not conclusions)")}>
            <ul className="plain">{a.hypotheses.map((h) => <li key={h}>{h}</li>)}</ul>
            <div className="muted" style={{ fontSize: 12.5, margin: "10px 0 4px" }}>{L("شاهد", "Evidence")}</div>
            <ul className="plain" style={{ fontSize: 12.5 }}>{a.evidence.map((h) => <li key={h}>{h}</li>)}</ul>
            <div className="muted" style={{ fontSize: 12.5, margin: "10px 0 4px" }}>{L("داده لازم ولی ناموجود", "Data needed but missing")}</div>
            <ul className="plain" style={{ fontSize: 12.5 }}>{a.missing.slice(1).map((h) => <li key={h}>{h}</li>)}</ul>
          </Card>
        ))}
      </div>
      <Card title={L("پیشنهاد پیش‌نویس", "Draft proposal")} sub={L("تصمیم فقط با شما (مدیر ایکامرس)؛ تصویب هم فقط وضعیت پیش‌نویس را عوض می‌کند.", "Only you (the manager) decide; approving only changes the draft's status.")}
        actions={<Btn kind="primary" onClick={draft}>{L("ثبت به‌عنوان پیش‌نویس", "Save as draft")}</Btn>}>
        <p style={{ marginTop: 0 }}>{b.proposal.text}</p>
        <div className="muted">{L("مبلغ موضوع پیشنهاد:", "Amount concerned:")} {toman(b.proposal.amount_toman)}</div>
        {b.proposals.length > 0 && (
          <table className="tbl" style={{ marginTop: 12 }}>
            <thead><tr><th>{L("شناسه", "ID")}</th><th>{L("اکانت", "Account")}</th><th>{L("وضعیت", "Status")}</th><th>{L("تصمیم‌گیرنده", "Decided by")}</th><th /></tr></thead>
            <tbody>{b.proposals.map((p) => (
              <tr key={p.proposal_id}>
                <td><code>{p.proposal_id}</code></td><td>{accName(p.account_id)}</td>
                <td><Chip tone={p.status.startsWith("در انتظار") ? "amber" : p.status === "ردشده" ? "red" : "green"}>{tv(p.status)}</Chip></td>
                <td>{tv(p.decided_by) || "—"}</td>
                <td>{p.status === "در انتظار تصویب مدیر" && (
                  <span className="row" style={{ gap: 6 }}>
                    <Btn kind="primary" className="btn primary sm" onClick={() => decide(p.proposal_id, true)}>{L("تصویب", "Approve")}</Btn>
                    <Btn kind="danger" className="btn danger sm" onClick={() => decide(p.proposal_id, false)}>{L("رد", "Reject")}</Btn>
                  </span>)}</td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </Card>
    </>
  );
}
