import { useEffect, useState } from "react";
import { L, api, num } from "../lib.jsx";
import { Btn, Card, Chip, Loading } from "../ui.jsx";

export default function Acceptance({ notify }) {
  const [r, setR] = useState(null);
  const [busy, setBusy] = useState(false);
  const load = (rerun) => {
    setBusy(true);
    api("/api/ops/acceptance" + (rerun ? "?rerun=true" : "")).then(setR).catch((e) => notify(e.message, true)).finally(() => setBusy(false));
  };
  useEffect(() => load(false), []);
  if (!r) return <Loading />;
  return (
    <>
      <div className="page-h">
        <div><h1 data-testid="acceptance-score">{L(`آزمون‌های پذیرش: ${num(r.passed)} از ${num(r.total)} قبول`, `Acceptance tests: ${num(r.passed)} of ${num(r.total)} pass`)}</h1>
          <p className="desc">{L("هر ردیف یکی از 18 آزمون شیت «آزمون‌ها» است که برنامه‌ای اجرا شده. ستون «نتیجه واقعی» همان متنی است که در results/acceptance_filled.xlsx در ستون «نتیجه و شاهد اجرای تیم» نوشته شده.",
            "Each row is one of the 18 tests in the workbook's test sheet, run programmatically. The “actual” column is the text written into results/acceptance_filled.xlsx. Test names, criteria and results come from the workbook in Persian.")}</p></div>
        <div className="acts"><Btn icon="refresh" disabled={busy} onClick={() => load(true)}>{busy ? L("در حال اجرا (حدود 15 ثانیه)…", "Running (~15 s)…") : L("اجرای دوباره", "Run again")}</Btn></div>
      </div>
      <Card pad={false}>
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>#</th><th>{L("آزمون", "Test")}</th><th>{L("معیار پذیرش", "Acceptance criterion")}</th><th>{L("نتیجه واقعی و شاهد", "Actual result & evidence")}</th><th>{L("وضعیت", "Status")}</th></tr></thead>
          <tbody>{r.tests.map((t) => (
            <tr key={t.n} data-testid={`acc-test-${t.n}`}>
              <td>{num(t.n)}</td>
              <td style={{ minWidth: 170 }}><b>{t.name}</b><div className="sub">{t.input}</div><code>{t.function}</code></td>
              <td style={{ fontSize: 12.5 }}>{t.criterion}</td>
              <td style={{ fontSize: 12.5 }}>{t.actual}</td>
              <td><Chip tone={t.pass ? "green" : "red"}>{t.pass ? L("قبول", "Pass") : L("رد", "Fail")}</Chip></td>
            </tr>
          ))}</tbody>
        </table></div>
      </Card>
    </>
  );
}
