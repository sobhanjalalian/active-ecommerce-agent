import { useEffect, useState } from "react";
import { ACCOUNT_COLOR, L, accName, api, num, pct, tv } from "../lib.jsx";
import { Card, Kpi, Loading } from "../ui.jsx";

export default function Domains() {
  const [d, setD] = useState(null);
  const [err, setErr] = useState(null);
  useEffect(() => { api("/api/domains").then(setD).catch((e) => setErr(e.message)); }, []);
  if (err) return <p className="form-err">{err}</p>;
  if (!d) return <Loading />;
  const accs = d.accounts.map((a) => a.account_id);
  return (
    <>
      <div className="page-h">
        <div><h1>{L("دامنه‌ها", "Domains")}</h1>
          <p className="desc">{L("هر اکانت یک دامنه است. هرچه فروش اکانت‌ها شبیه‌تر باشد، دانش مشترک بیشتر و فضای نمایش اثر انتقال کمتر است.",
            "Each account is a domain. The more alike the accounts' sales, the more shared knowledge and the less room to show a transfer effect.")}</p></div>
      </div>
      <div className="grid g4" style={{ marginBottom: 16 }}>
        {d.accounts.map((a) => (
          <Kpi key={a.account_id} label={<span className="row" style={{ gap: 6 }}><span style={{ width: 9, height: 9, borderRadius: 3, background: ACCOUNT_COLOR[a.account_id] }} />{accName(a.account_id)}</span>}
            value={num(a.net_units)}
            note={L(`فروش خالص تا مقطع · ${num(a.rows)} ردیف · میانگین روزانه ${num(a.mean_daily_units, 1)}`, `net units to cut-off · ${num(a.rows)} rows · ${num(a.mean_daily_units, 1)}/day`)} />
        ))}
        <Kpi label={L("تحقق تجمعی هر سه اکانت", "Combined realisation")} value={<span data-testid="total-realization">{pct(d.total_realization.realization)}</span>}
          note={L(`${num(d.total_realization.sales)} از ${num(d.total_realization.target, 0)} واحد`, `${num(d.total_realization.sales)} of ${num(d.total_realization.target, 0)} units`)} icon="accounts" />
      </div>
      <div className="grid g2">
        <Card title={L("شباهت دامنه‌ها", "Domain similarity")} sub={L("همبستگی فروش روزانه هر محصول بین اکانت‌ها. نزدیک ۱ یعنی تقریباً یکسان.", "Correlation of daily product sales between accounts. Close to 1 means nearly identical.")}>
          <table className="tbl heat">
            <thead><tr><th />{accs.map((a) => <th key={a} className="n">{accName(a)}</th>)}</tr></thead>
            <tbody>{accs.map((a, i) => (
              <tr key={a}><th>{accName(a)}</th>
                {d.correlation[i].map((c, j) => (
                  <td key={j} className="cell n" style={{ background: `rgba(0,19,139,${Math.max(0, (c - 0.9) * 8)})`, color: c > 0.97 ? "#fff" : "inherit" }}>{num(c, 3)}</td>
                ))}</tr>
            ))}</tbody>
          </table>
        </Card>
        <Card title={L("تحقق هدف ماهانه (تا مقطع)", "Monthly target realisation (to cut-off)")}
          sub={L(`مقطع: روز ${num(d.cutoff.day)} ساعت ${num(d.cutoff.hour)}. نوسان ماهانه در هر سه اکانت هم‌جهت است؛ این همان دانش مشترکی است که منتقل می‌شود.`,
            `Cut-off: day ${num(d.cutoff.day)}, ${num(d.cutoff.hour)}:00. Monthly swings move together in all three accounts; that is the shared knowledge being transferred.`)}>
          <table className="tbl">
            <thead><tr><th>{L("ماه", "Month")}</th>{accs.map((a) => <th key={a} className="n">{accName(a)}</th>)}</tr></thead>
            <tbody>{d.monthly_realization.map((m) => (
              <tr key={m.month}><td>{tv(m.month)}</td>
                {accs.map((a) => <td key={a} className="n">{m[a] == null ? <span className="muted">{tv(m[a + "_status"])}</span> : pct(m[a], 1)}</td>)}</tr>
            ))}</tbody>
          </table>
        </Card>
      </div>
    </>
  );
}
