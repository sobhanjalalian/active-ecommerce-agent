import { useEffect, useState } from "react";
import { L, accName, api, num, tv } from "../lib.jsx";
import { Card, Chip, Donut, Loading } from "../ui.jsx";

const tone = (s) => (s.startsWith("مطابق") ? "green" : s.startsWith("اطلاعات ناقص") ? "amber" : "red");
const COLOR = (s) => (s.startsWith("مطابق") ? "var(--green)" : s.startsWith("اطلاعات ناقص") ? "var(--amber)" : "var(--red)");
const SHORT = (s) => (s.startsWith("مطابق") ? L("مطابق (بدون بارکد)", "Matches (no barcode)") : s.startsWith("اطلاعات ناقص") ? L("اطلاعات ناقص", "Incomplete") : L("مغایرت دارد", "Mismatch"));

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
          <p className="desc">{L("هر عنوان خام (مثل «مایع دستشویی شفاف 450 گرمی») با کالای مرجع مقایسه می‌شود: مدل، وزن، واحد و تعداد در بسته. ترتیب کلمات و فارسی یا انگلیسی بودن ارقام مهم نیست.",
            "Each raw title (e.g. «clear hand wash 450 g») is compared with the reference product: model, weight, unit and pack size. Word order and Persian or Latin digits do not matter.")}</p></div>
      </div>
      <div className="grid g2" style={{ marginBottom: 16, alignItems: "start" }}>
        <Card title={L("نتیجه‌ی تطبیق همه‌ی عرضه‌ها", "Matching result of all offers")} sub={L(`${num(total)} عرضه · روی هر بخش بروید`, `${num(total)} offers · hover a segment`)} testid="donut-matching">
          <Donut parts={Object.entries(m.summary).map(([k, v]) => ({ label: SHORT(k), value: v, color: COLOR(k) }))} centerLabel={L("عرضه", "offers")} />
        </Card>
      <Card pad={false} title={L("هر نتیجه یعنی چه؟", "What does each result mean?")}>
        <div style={{ height: 10 }} />
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>{L("نتیجه", "Result")}</th><th>{L("یعنی", "Meaning")}</th><th>{L("بعدش چه می‌شود؟", "What happens next?")}</th></tr></thead>
          <tbody>
            <tr><td><Chip tone="green">{L("مطابق (بدون بارکد)", "Matches (no barcode)")}</Chip></td>
              <td>{L("مدل، وزن و تعداد در بسته با کالای مرجع یکی است.", "Model, weight and pack size equal the reference product.")}</td>
              <td>{L("چون بارکد نداریم، مطمئن نیستیم همان کالاست؛ کارشناس باید تأیید کند.", "Without a barcode we cannot be sure it is the same product; a specialist confirms.")}</td></tr>
            <tr><td><Chip tone="red">{L("مغایرت دارد", "Mismatch")}</Chip></td>
              <td>{L("دست‌کم یکی از این‌ها با مرجع فرق دارد: مدل، وزن، واحد یا تعداد در بسته.", "At least one of model, weight, unit or pack size differs from the reference.")}</td>
              <td>{L("برای کارشناس پرونده ثبت می‌شود تا پیگیری کند.", "A case is logged for a specialist to follow up.")}</td></tr>
            <tr><td><Chip tone="amber">{L("اطلاعات ناقص", "Incomplete")}</Chip></td>
              <td>{L("در عنوان، مدل یا وزن نوشته نشده و نمی‌شود مقایسه کرد.", "The title does not state the model or weight, so it cannot be compared.")}</td>
              <td>{L("برای کارشناس پرونده ثبت می‌شود تا بررسی کند.", "A case is logged for a specialist to review.")}</td></tr>
          </tbody>
        </table></div>
      </Card>
      </div>
      <Card pad={false} title={L("نتیجه تطبیق", "Matching result")} actions={
        <select className="sel" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">{L("همه", "All")}</option>
          {Object.keys(m.summary).map((k) => <option key={k} value={k}>{SHORT(k)}</option>)}
        </select>}>
        <div style={{ height: 10 }} />
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>{L("عرضه", "Offer")}</th><th>{L("عنوان خام", "Raw title")}</th><th>{L("نام مرجع", "Reference name")}</th><th>{L("نتیجه", "Result")}</th><th>{L("چه چیزی فرق دارد یا نوشته نشده؟", "What differs or is missing?")}</th></tr></thead>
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
