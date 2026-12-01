import { useState } from "react";
import { L, api, hourLabel, num } from "../lib.jsx";
import { Btn, Card, Chip } from "../ui.jsx";

const CNT = { cases: ["پرونده", "cases"], open: ["باز", "open"], events: ["رویداد", "events"], drafts: ["پیش‌نویس", "drafts"], referrals: ["ارجاع", "referrals"] };
const TITLE = { main: ["روز عادی", "Normal day"], error: ["روز با خطا", "Day with an error"] };

export default function Demo({ notify }) {
  const [res, setRes] = useState({});
  const [busy, setBusy] = useState("");
  const run = async (name) => {
    setBusy(name);
    try { const r = await api(`/api/ops/scenario/${name}`); setRes((x) => ({ ...x, [name]: r })); }
    catch (e) { notify(e.message, true); }
    setBusy("");
  };
  return (
    <>
      <div className="page-h">
        <div><h1>{L("یک روز کاری نمونه", "A sample working day")}</h1>
          <p className="desc">{L("ببینید عامل در یک روز با دو مشکل چه می‌کند. همه‌ی داده‌ها ساختگی‌اند و هر اجرا جدا انجام می‌شود، پس داده‌ی پنل تغییر نمی‌کند.",
            "See what the agent does with two problems in one day. All data is synthetic and each run is separate, so the panel's data does not change.")}</p></div>
        <div className="acts">
          <Btn kind="primary" icon="play" disabled={!!busy} onClick={() => run("main")} data-testid="run-main">{L("اجرای روز عادی", "Run the normal day")}</Btn>
          <Btn icon="alert" disabled={!!busy} onClick={() => run("error")} data-testid="run-error">{L("اجرای روز با خطا", "Run the day with an error")}</Btn>
        </div>
      </div>

      <Card pad={false} title={L("صبح همان روز (ساعت ۹) چه وضعی است؟", "What does the morning (09:00) look like?")}>
        <div style={{ height: 10 }} />
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>{L("اکانت", "Account")}</th><th>{L("فروش تا امروز", "Sales so far")}</th><th>{L("هدف ماه", "Monthly target")}</th><th>{L("مشکل", "Problem")}</th></tr></thead>
          <tbody>
            <tr><td><b>{L("اکالا", "Okala")}</b></td><td>{L("۸۰۰ عدد", "800 units")}</td><td>{L("۱٬۰۰۰ عدد (۸۰٪ انجام شده)", "1,000 units (80% done)")}</td>
              <td>{L("یک کالا در فروشگاه ونک تهران ناموجود شده، ولی انبار اکانت ۳۰۰ عدد از آن دارد.", "One product is out of stock in the Vanak store in Tehran, but the account's warehouse holds 300 units.")}</td></tr>
            <tr><td><b>{L("اسنپ‌مارکت", "Snapp Market")}</b></td><td>{L("۹۵۰ عدد", "950 units")}</td><td>{L("۱٬۰۰۰ عدد (۹۵٪ انجام شده)", "1,000 units (95% done)")}</td>
              <td>{L("همان کالا ۲۵٪ تخفیف دارد (از ۱۰۰٬۰۰۰ به ۷۵٬۰۰۰ تومان)، ولی سقف مجاز ۲۰٪ است.", "The same product is 25% off (100,000 → 75,000 toman), but the allowed cap is 20%.")}</td></tr>
          </tbody>
        </table></div>
      </Card>

      <div style={{ height: 16 }} />
      <Card pad={false} title={L("دو دکمه‌ی بالا چه نشان می‌دهند؟", "What do the two buttons show?")}>
        <div style={{ height: 10 }} />
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th />
            <th>{L("چه اتفاقی می‌افتد؟", "What happens?")}</th><th>{L("چه چیزی ثابت می‌شود؟", "What does it prove?")}</th></tr></thead>
          <tbody>
            <tr><td><b>{L("روز عادی", "Normal day")}</b></td>
              <td>{L("عامل دو مشکل را بررسی و اولویت‌بندی می‌کند. کارشناس یکی را تأیید و دیگری را رد می‌کند. ساعت ۱۳ کالا دوباره موجود دیده می‌شود و مسئول پرونده را می‌بندد.",
                "The agent reviews and ranks the two problems. A specialist approves one and rejects the other. At 13:00 the product is back in stock and the owner closes the case.")}</td>
              <td>{L("مسیر کامل از دیدن مشکل تا بسته شدن آن؛ عامل خودش پرونده‌ای نمی‌بندد.", "The full path from spotting a problem to closing it; the agent never closes a case itself.")}</td></tr>
            <tr><td><b>{L("روز با خطا", "Day with an error")}</b></td>
              <td>{L("ساعت ۱۳ دریافت اطلاعات اکالا خطا می‌دهد. بعد همان داده دوباره اجرا می‌شود و در ساعت ۲۰ اطلاعات قدیمی می‌شود.",
                "At 13:00 fetching Okala's data fails. Then the same data is run again and by 20:00 it is old.")}</td>
              <td>{L("خطا به‌عنوان «مشکل رفع شد» حساب نمی‌شود، پرونده بسته نمی‌شود، چیزی دوباره ساخته نمی‌شود و با اطلاعات قدیمی تصمیم گرفته نمی‌شود.",
                "An error is not counted as «fixed», the case cannot be closed, nothing is created twice, and no decision is made on old data.")}</td></tr>
          </tbody>
        </table></div>
      </Card>

      {["main", "error"].filter((n) => res[n]).map((n) => {
        const r = res[n];
        const ok = r.steps.filter((s) => s.pass).length;
        return (
          <div key={n} style={{ marginTop: 16 }}>
            <Card pad={false} testid={`scenario-${n}`} title={L(...TITLE[n])}
              actions={<Chip tone={ok === r.steps.length ? "green" : "red"}>{L(`${num(ok)} از ${num(r.steps.length)} مرحله درست بود`, `${num(ok)} of ${num(r.steps.length)} steps were correct`)}</Chip>}>
              <div style={{ height: 10 }} />
              <div className="tbl-wrap"><table className="tbl">
                <thead><tr><th>{L("مرحله", "Step")}</th><th>{L("زمان", "Time")}</th><th>{L("انتظار ما", "What we expected")}</th><th>{L("آنچه شد", "What happened")}</th><th>{L("نتیجه", "Result")}</th></tr></thead>
                <tbody>{r.steps.map((s) => (
                  <tr key={s.n}>
                    <td><b>{num(s.n)}. {s.title}</b></td>
                    <td>{hourLabel(s.as_of)}</td>
                    <td>{s.expected}</td><td>{s.actual}</td>
                    <td><Chip tone={s.pass ? "green" : "red"}>{s.pass ? L("درست", "Correct") : L("نادرست", "Wrong")}</Chip></td>
                  </tr>
                ))}</tbody>
              </table></div>
              <div className="muted" style={{ fontSize: 12.5, padding: "10px 18px" }}>{L("در پایان: ", "At the end: ")}
                {Object.entries(r.counts).map(([k, v]) => `${num(v)} ${L(...(CNT[k] || [k, k]))}`).join(" · ")}</div>
            </Card>
          </div>
        );
      })}
    </>
  );
}
