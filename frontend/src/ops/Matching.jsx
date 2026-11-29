import { useEffect, useState } from "react";
import { L, accName, api, num, tv } from "../lib.jsx";
import { Card, Chip, Kpi, Loading } from "../ui.jsx";

const tone = (s) => (s.startsWith("هم") ? "green" : s.startsWith("مبهم") ? "amber" : "red");

export default function Matching({ notify }) {
  const [m, setM] = useState(null);
  const [status, setStatus] = useState("");
  useEffect(() => {
    api("/api/ops/matching" + (status ? "?status=" + encodeURIComponent(status) : "")).then(setM).catch((e) => notify(e.message, true));
  }, [status]);
  if (!m) return <Loading />;
  const total = Object.values(m.summary).reduce((a, b) => a + b, 0);
  return (
    <>
      <div className="page-h">
        <div><h1>{L("تطبیق کالا", "Product matching")}</h1>
          <p className="desc">{L("عنوان خام هر عرضه نرمال می‌شود (ارقام فارسی، فاصله، ترتیب کلمات) و مدل، وزن یا حجم، واحد و تعداد در بسته از آن بیرون کشیده می‌شود. ترتیب متفاوت کلمات هشدار نمی‌سازد؛ مغایرت به انسان ارجاع می‌شود. بدون بارکد، حتی «هم‌خوان» هم فقط نامزد است.",
            "Each raw offer title is normalised (Persian digits, spacing, word order) and model, weight or volume, unit and pack size are extracted. Different word order raises no alert; mismatches go to a person. Without a barcode even a match is only a candidate.")}</p></div>
      </div>
      <div className="grid g4" style={{ marginBottom: 16 }}>
        <Kpi label={L("همه عرضه‌ها", "All offers")} value={num(total)} icon="matching" />
        {Object.entries(m.summary).map(([k, v]) => <Kpi key={k} label={tv(k)} value={num(v)} />)}
      </div>
      <Card pad={false} title={L("نتیجه تطبیق", "Matching result")} actions={
        <select className="sel" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">{L("همه", "All")}</option>
          {Object.keys(m.summary).map((k) => <option key={k} value={k}>{tv(k)}</option>)}
        </select>}>
        <div style={{ height: 10 }} />
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>{L("عرضه", "Offer")}</th><th>{L("عنوان خام", "Raw title")}</th><th>{L("نام مرجع", "Reference name")}</th><th>{L("نتیجه", "Result")}</th><th>{L("مغایرت / داده ناقص", "Mismatch / missing")}</th></tr></thead>
          <tbody>{m.rows.map((r) => (
            <tr key={r.offer_id}>
              <td><code>{r.offer_id}</code><div className="sub">{accName(r.account_id)} · {r.location}</div></td>
              <td>{r.title}</td><td>{r.reference_name}</td>
              <td><Chip tone={tone(r.status)}>{tv(r.status)}</Chip></td>
              <td style={{ fontSize: 12.5 }}>{[...r.issues, ...r.missing].join(L("؛ ", "; ")) || "—"}</td>
            </tr>
          ))}</tbody>
        </table></div>
      </Card>
    </>
  );
}
