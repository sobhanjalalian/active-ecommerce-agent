import { Fragment, useEffect, useState } from "react";
import { L, accName, api, num, tv } from "../lib.jsx";
import { PetalDonut } from "../charts.jsx";
import { Card, Chip, Loading, Plat } from "../ui.jsx";

const tone = (s) => (s.startsWith("مطابق") ? "green" : s.startsWith("اطلاعات ناقص") ? "amber" : "red");
const COLOR = (s) => (s.startsWith("مطابق") ? "var(--green)" : s.startsWith("اطلاعات ناقص") ? "var(--amber)" : "var(--red)");
const SHORT = (s) => (s.startsWith("مطابق") ? L("مطابق (بدون بارکد)", "Matches (no barcode)") : s.startsWith("اطلاعات ناقص") ? L("اطلاعات ناقص", "Incomplete") : L("مغایرت دارد", "Mismatch"));

export default function Matching({ notify }) {
  const [m, setM] = useState(null);
  const [status, setStatus] = useState("");
  const [open, setOpen] = useState(() => new Set());
  useEffect(() => {
    api("/api/ops/matching" + (status ? "?status=" + encodeURIComponent(status) : "")).then(setM).catch((e) => notify(e.message, true));
  }, [status]);
  if (!m) return <Loading />;
  const total = Object.values(m.summary).reduce((a, b) => a + b, 0);
  const PLAT = ["ACC-DIGI", "ACC-OKALA", "ACC-SNAPP"];
  const groups = [];
  for (const r of m.rows) {
    const key = `${r.city}|${r.location}`;
    let g = groups.find((x) => x.key === key);
    if (!g) groups.push((g = { key, city: r.city, location: r.location, rows: [], st: {} }));
    g.rows.push(r);
    const t = tone(r.status);
    g.st[t] = (g.st[t] || 0) + 1;
  }
  groups.sort((a, b) => (a.city === "تهران" ? -1 : b.city === "تهران" ? 1 : a.city.localeCompare(b.city, "fa")) || a.location.localeCompare(b.location, "fa"));
  groups.forEach((g) => g.rows.sort((a, b) => PLAT.indexOf(a.account_id) - PLAT.indexOf(b.account_id) || a.offer_id.localeCompare(b.offer_id)));
  const shown = groups;
  const toggle = (k) => setOpen((o) => { const n = new Set(o); n.has(k) ? n.delete(k) : n.add(k); return n; });
  const allOpen = shown.length > 0 && shown.every((g) => open.has(g.key));
  const statChips = (st) => <>
    {st.green ? <Chip tone="green">{L(`${num(st.green)} مطابق`, `${num(st.green)} match`)}</Chip> : null}{" "}
    {st.amber ? <Chip tone="amber">{L(`${num(st.amber)} ناقص`, `${num(st.amber)} incomplete`)}</Chip> : null}{" "}
    {st.red ? <Chip tone="red">{L(`${num(st.red)} مغایرت`, `${num(st.red)} mismatch`)}</Chip> : null}</>;
  return (
    <>
      <div className="page-h">
        <div><h1>{L("تطبیق کالا", "Product matching")}</h1>
          <p className="desc">{L("هر عنوان خام (مثل «مایع دستشویی شفاف 450 گرمی») با کالای مرجع مقایسه می‌شود: مدل، وزن، واحد و تعداد در بسته. ترتیب کلمات و فارسی یا انگلیسی بودن ارقام مهم نیست.",
            "Each raw title (e.g. «clear hand wash 450 g») is compared with the reference product: model, weight, unit and pack size. Word order and Persian or Latin digits do not matter.")}</p></div>
      </div>
      <div className="grid g2" style={{ marginBottom: 16, alignItems: "start" }}>
        <Card title={L("نتیجه‌ی تطبیق همه‌ی عرضه‌ها", "Matching result of all offers")} sub={L(`${num(total)} عرضه · روی هر بخش بروید`, `${num(total)} offers · hover a segment`)} testid="donut-matching">
          <PetalDonut parts={Object.entries(m.summary).map(([k, v]) => ({ label: SHORT(k), value: v, color: COLOR(k) }))} centerLabel={L("عرضه", "offers")} />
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
        <>
        <button className="btn" onClick={() => setOpen(allOpen ? new Set() : new Set(shown.map((g) => g.key)))}>
          {allOpen ? L("بستن همه‌ی مناطق", "Collapse all") : L("باز کردن همه‌ی مناطق", "Expand all")}
        </button>{" "}
        <select className="sel" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">{L("همه", "All")}</option>
          {Object.keys(m.summary).map((k) => <option key={k} value={k}>{SHORT(k)}</option>)}
        </select></>}>
        <div className="sub" style={{ padding: "10px 16px 0", lineHeight: 1.9 }}>
          {L("عرضه‌ها بر اساس «منطقه» دسته‌بندی شده‌اند؛ هر دسته با نام منطقه و شهر شروع می‌شود و تعداد نتیجه‌ها را نشان می‌دهد. منطقه یعنی محله‌ای از شهر که عرضه در آن ثبت شده (مثل ونک یا نارمک)؛ شعبه‌ی فروشگاه نیست. در اکالا هر منطقه شعبه‌ی خودش را دارد، ولی اینجا فقط نام منطقه آمده. روی نام هر منطقه بزنید تا عرضه‌هایش باز یا بسته شود.",
            "Offers are grouped by “area”; each group starts with the area and city and shows its result counts. An area is the neighbourhood of the city where the offer was recorded (e.g. Vanak or Narmak); it is not a store branch. On Okala each area has its own branch, but only the area name is shown. Click an area to open or close its offers.")}
        </div>
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>{L("عرضه و پلتفرم", "Offer and platform")}</th><th>{L("عنوان خام", "Raw title")}</th><th>{L("نام مرجع", "Reference name")}</th><th>{L("نتیجه", "Result")}</th><th>{L("چه چیزی فرق دارد یا نوشته نشده؟", "What differs or is missing?")}</th></tr></thead>
          <tbody>{shown.map((g) => (
            <Fragment key={g.key}>
              <tr className={"grp-h" + (open.has(g.key) ? " open" : "")} onClick={() => toggle(g.key)} role="button" tabIndex={0} aria-expanded={open.has(g.key)}
                onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(g.key); } }}>
                <td colSpan={5}>
                  <span className="chev" aria-hidden="true">▾</span>
                  <b>{L("منطقه", "Area")} {g.location}</b> <span className="sub" style={{ display: "inline" }}>· {L("شهر", "City")} {g.city} · {L(`${num(g.rows.length)} عرضه`, `${num(g.rows.length)} offers`)}</span>
                  <span style={{ marginInlineStart: 10 }}>{statChips(g.st)}</span>
                </td></tr>
              {open.has(g.key) && g.rows.map((r) => (
              <tr key={r.offer_id}>
                  <td><code>{r.offer_id}</code>
                    <div className="sub" style={{ marginTop: 4 }}><Plat id={r.account_id} size={14}>{accName(r.account_id)}</Plat></div></td>
                  <td>{r.title}</td><td>{r.reference_name}</td>
                  <td><Chip tone={tone(r.status)}>{tv(r.status)}</Chip></td>
                  <td style={{ fontSize: 12.5 }}>{[...r.issues, ...r.missing].join(L("؛ ", "; ")) || "—"}</td>
                </tr>
              ))}
            </Fragment>
          ))}</tbody>
        </table></div>
      </Card>
    </>
  );
}
