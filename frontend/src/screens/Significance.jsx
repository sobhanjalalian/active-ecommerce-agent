import { L, MethodName, kLabel, num, signedPct, verdict } from "../lib.jsx";
import { Card, Chip } from "../ui.jsx";

export default function Significance({ data }) {
  return (
    <>
      <div className="page-h">
        <div><h1>{L("آیا انتقال واقعاً از آموزش مستقل بهتر است؟", "Is transfer really better than training alone?")}</h1>
          <p className="desc">{L("برای هر 9 جفت (اکانت هدف، پنجره زمانی) اختلاف WAPE هر روش با روش مستقل حساب شده است. عدد منفی یعنی خطای کمتر. بازه اطمینان 95% با بوت‌استرپ است؛ اگر کل بازه زیر صفر باشد، برتری معنی‌دار است.",
            "For each of the 9 (target account, time window) pairs, the WAPE difference to the independent method is computed. Negative means lower error. The 95% interval is bootstrapped; if it lies entirely below zero, the improvement is significant.")}</p></div>
      </div>
      <Card pad={false}>
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr>
            <th>{L("داده هدف", "Target data")}</th><th>{L("روش", "Method")}</th><th className="n">{L("اختلاف با مستقل", "Diff. vs independent")}</th>
            <th className="n">{L("بازه اطمینان 95%", "95% CI")}</th><th className="n">{L("تعداد برد", "Wins")}</th><th>{L("نتیجه", "Verdict")}</th>
          </tr></thead>
          <tbody>
            {data.k_values.flatMap((k) => data.methods.filter((m) => m !== "Independent").map((m) => {
              const p = data.paired_vs_independent.find((x) => x.method === m && String(x.k) === String(k));
              const [label, tone] = verdict(p.verdict);
              return (
                <tr key={k + m}>
                  <td>{kLabel(k)}</td><td><MethodName m={m} /></td>
                  <td className="n" data-testid={`diff-${m}-${k}`}>{signedPct(p.mean_diff_wape)}</td>
                  <td className="n">[{signedPct(p.ci[0])} , {signedPct(p.ci[1])}]</td>
                  <td className="n">{L(`${num(p.wins)} از ${num(p.n)}`, `${num(p.wins)} of ${num(p.n)}`)}</td>
                  <td><Chip tone={tone}>{label}</Chip></td>
                </tr>
              );
            }))}
          </tbody>
        </table></div>
      </Card>
    </>
  );
}
