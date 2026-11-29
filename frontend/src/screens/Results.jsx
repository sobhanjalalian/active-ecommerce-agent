import { useState } from "react";
import { KSelector, L, MethodName, kLabel, pct, verdict } from "../lib.jsx";
import { Card, Chip, Kpi } from "../ui.jsx";

export default function Results({ data }) {
  const [k, setK] = useState(14);
  const rows = data.methods.map((m) => data.table.find((r) => r.method === m && String(r.k) === String(k)));
  const best = rows.reduce((a, b) => (b.wape < a.wape ? b : a));
  const indep = rows.find((r) => r.method === "Independent");
  const bestPaired = data.paired_vs_independent.find((p) => p.method === best.method && String(p.k) === String(k));
  const maxScale = Math.max(...rows.map((r) => r.wape_ci[1])) * 1.05;
  const verdictOf = (m, kk) => data.paired_vs_independent.find((p) => p.method === m && String(p.k) === String(kk));
  const [vl, vt] = bestPaired ? verdict(bestPaired.verdict) : [];

  return (
    <>
      <div className="page-h">
        <div><h1>{L("یادگیری انتقالی: نتایج", "Transfer learning: results")}</h1>
          <p className="desc">{L("پیش‌بینی فروش فردای هر (اکانت، محصول) وقتی اکانت هدف داده کمی دارد. خطا با WAPE سنجیده می‌شود؛ کمتر بهتر است.",
            "Forecasting next-day sales per (account, product) when the target account has little data. Error is WAPE; lower is better.")}</p></div>
        <div className="acts"><span className="muted">{L("داده اکانت هدف:", "Target data:")}</span><KSelector values={data.k_values} value={k} onChange={setK} /></div>
      </div>

      <div className="grid g3" style={{ marginBottom: 16 }}>
        <Kpi label={L(`بهترین روش (${kLabel(k)})`, `Best method (${kLabel(k)})`)} icon="results"
          value={<span style={{ fontSize: 16 }}><MethodName m={best.method} /></span>}
          note={<>WAPE: <span data-testid="best-wape">{pct(best.wape)}</span></>} />
        <Kpi label={L("خطای روش مستقل (مبنا)", "Independent (baseline) error")} value={<span data-testid="indep-wape">{pct(indep.wape)}</span>}
          note={L("هر اکانت فقط با داده خودش", "Each account on its own data only")} icon="method" />
        <Kpi label={L("کاهش خطا نسبت به مستقل", "Error reduction vs. independent")} value={pct((indep.wape - best.wape) / indep.wape, 0)} icon="sig"
          note={best.method === "Independent" ? L("بهترین روش خودِ مستقل است", "Independent is itself the best") : <Chip tone={vt}>{vl}</Chip>} />
      </div>

      <Card title={L(`مقایسه روش‌ها – ${kLabel(k)}`, `Methods compared – ${kLabel(k)}`)}
        sub={L("طول نوار = میانگین WAPE روی ۹ آزمایش (۳ اکانت هدف × ۳ پنجره زمانی). خط تیره = بازه اطمینان ۹۵٪. کوتاه‌تر بهتر است.",
          "Bar = mean WAPE over 9 runs (3 target accounts × 3 time windows). Dark line = 95% confidence interval. Shorter is better.")}>
        <div className="bars">
          {rows.map((r) => <Bar key={r.method} r={r} best={r === best} scale={maxScale} />)}
        </div>
      </Card>

      <Card pad={false} title={L("جدول کامل: مبنا در برابر انتقال", "Full table: baseline vs. transfer")}
        sub={<>{L("میانگین WAPE.", "Mean WAPE.")} <span className="mark-good">✓</span> {L("برتری معنی‌دار بر مستقل", "significantly better than independent")} · <span className="mark-bad">✗</span> {L("بدتر معنی‌دار", "significantly worse")} · {L("خانه پررنگ = بهترین ستون", "bold = best in column")}</>}>
        <div style={{ height: 10 }} />
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>{L("روش", "Method")}</th>{data.k_values.map((kk) => <th key={kk} className="n">{kLabel(kk)}</th>)}</tr></thead>
          <tbody>
            {data.methods.map((m) => (
              <tr key={m}>
                <td><MethodName m={m} /></td>
                {data.k_values.map((kk) => {
                  const r = data.table.find((x) => x.method === m && String(x.k) === String(kk));
                  const col = data.table.filter((x) => String(x.k) === String(kk));
                  const isBest = r.wape === Math.min(...col.map((x) => x.wape));
                  const v = verdictOf(m, kk);
                  return (
                    <td key={kk} className="n" style={isBest ? { fontWeight: 700, background: "var(--brand-soft)" } : null}>
                      <span data-testid={`wape-${m}-${kk}`}>{pct(r.wape)}</span>{" "}
                      {v && v.verdict === "better" && <span className="mark-good">✓</span>}
                      {v && v.verdict === "worse" && <span className="mark-bad">✗</span>}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table></div>
      </Card>
    </>
  );
}

function Bar({ r, best, scale }) {
  const w = (x) => `${(x / scale) * 100}%`;
  return (
    <>
      <div className="name"><MethodName m={r.method} /></div>
      <div className="track">
        <div className={"fill" + (best ? " best" : "")} style={{ width: w(r.wape) }} />
        <div className="ci" style={{ insetInlineStart: w(r.wape_ci[0]), width: `${((r.wape_ci[1] - r.wape_ci[0]) / scale) * 100}%` }} />
      </div>
      <div className="val">{pct(r.wape)} [{pct(r.wape_ci[0])}–{pct(r.wape_ci[1])}]</div>
    </>
  );
}
