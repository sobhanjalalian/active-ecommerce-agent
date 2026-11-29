import { useEffect, useState } from "react";
import { ACCOUNTS, KSelector, L, MethodName, accName, api, num, pct } from "../lib.jsx";
import { Card, Loading } from "../ui.jsx";

const WINDOWS = ["115-121", "122-128", "129-135"];

export default function Cells({ data }) {
  const [target, setTarget] = useState("ACC-OKALA");
  const [win, setWin] = useState("129-135");
  const [k, setK] = useState(14);
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState(null);
  useEffect(() => {
    setRows(null);
    api(`/api/cells?target=${target}&window=${win}&k=${k}`).then(setRows).catch((e) => setErr(e.message));
  }, [target, win, k]);
  const best = rows && Math.min(...rows.map((r) => r.wape));
  return (
    <>
      <div className="page-h">
        <div><h1>{L("جزئیات یک آزمایش", "One experiment in detail")}</h1>
          <p className="desc">{L("یک اکانت هدف، یک پنجره تست ۷روزه و یک مقدار داده هدف را انتخاب کنید. منبع‌ها همیشه دو اکانت دیگرند.",
            "Pick a target account, a 7-day test window and an amount of target data. The sources are always the other two accounts.")}</p></div>
      </div>
      <Card pad={false} actions={
        <div className="row">
          <select className="sel" value={target} onChange={(e) => setTarget(e.target.value)}>
            {ACCOUNTS.map((a) => <option key={a} value={a}>{L("هدف: ", "Target: ")}{accName(a)}</option>)}
          </select>
          <select className="sel" value={win} onChange={(e) => setWin(e.target.value)}>
            {WINDOWS.map((w) => <option key={w} value={w}>{L("روز ", "Days ")}{w.split("-").map((x) => num(+x)).join(L(" تا ", "–"))}</option>)}
          </select>
          <KSelector values={data.k_values} value={k} onChange={setK} />
        </div>} title={L("نتیجه", "Result")}>
        <div style={{ height: 10 }} />
        {err && <p className="form-err">{err}</p>}
        {!rows ? <Loading /> : (
          <table className="tbl">
            <thead><tr><th>{L("روش", "Method")}</th><th className="n">WAPE</th><th className="n">{L("MAE (واحد)", "MAE (units)")}</th>
              <th className="n">{L("ردیف آموزش هدف", "Target train rows")}</th><th className="n">{L("ردیف تست", "Test rows")}</th></tr></thead>
            <tbody>{data.methods.map((m) => {
              const r = rows.find((x) => x.method === m);
              return (
                <tr key={m} style={r.wape === best ? { background: "var(--brand-soft)", fontWeight: 600 } : null}>
                  <td><MethodName m={m} /></td><td className="n">{pct(r.wape)}</td><td className="n">{num(r.mae, 2)}</td>
                  <td className="n">{num(r.n_train_target)}</td><td className="n">{num(r.n_test)}</td>
                </tr>
              );
            })}</tbody>
          </table>
        )}
      </Card>
    </>
  );
}
