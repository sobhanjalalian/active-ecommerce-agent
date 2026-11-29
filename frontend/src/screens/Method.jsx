import { useState } from "react";
import { ACCOUNTS, L, accName, api, num } from "../lib.jsx";
import { Btn, Card } from "../ui.jsx";

export default function Method({ data, onRerun }) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const m = data.meta;
  const sep = L("، ", ", ");
  async function rerun() {
    setBusy(true); setMsg(null);
    try {
      const s = await api("/api/rerun", { method: "POST" });
      setMsg(s.fresh ? L("نتایج از نو محاسبه و ذخیره شد.", "Results recomputed and saved.") : L("محاسبه انجام شد ولی هش داده هم‌خوان نیست.", "Computed, but the data hash does not match."));
      onRerun();
    } catch (e) { setMsg(L("خطا: ", "Error: ") + e.message); }
    setBusy(false);
  }
  return (
    <>
      <div className="page-h"><div><h1>{L("روش و محدودیت‌ها", "Method & limitations")}</h1></div></div>
      <div className="grid g2">
        <Card title={L("طرح آزمایش", "Experiment design")}>
          <ul className="plain">
            <li><b>{L("وظیفه:", "Task:")}</b> {L("پیش‌بینی فروش خالص فردای هر (اکانت، محصول)، با اطلاعات تا پایان امروز.", "forecast next-day net sales per (account, product) using data up to end of today.")}</li>
            <li><b>{L("دامنه‌ها:", "Domains:")}</b> {ACCOUNTS.map(accName).join(sep)}. {L("هر بار یک اکانت «هدف» است و دو اکانت دیگر «منبع».", "Each time one account is the target and the other two are sources.")}</li>
            <li><b>{L("کمبود داده:", "Data scarcity:")}</b> {L("اکانت هدف فقط ۷، ۱۴ یا ۳۰ روز تاریخچه دارد (یا کل تاریخچه). منبع‌ها کل تاریخچه را دارند.", "the target has only 7, 14 or 30 days of history (or all of it); sources have full history.")}</li>
            <li><b>{L("تست:", "Test:")}</b> {L("سه پنجره ۷روزه پشت‌سرهم: ", "three consecutive 7-day windows: ")}{m.test_windows.map(([a, b]) => `${num(a)}${L(" تا ", "–")}${num(b)}`).join(sep)}. {L(`همه قبل از مقطع روز ${num(m.cutoff_day)}.`, `All before the day-${num(m.cutoff_day)} cut-off.`)}</li>
            <li><b>{L("معیار:", "Metric:")}</b> <code>{m.metric}</code></li>
            <li><b>{L("مدل:", "Model:")}</b> {L("همه روش‌ها Ridge خطی‌اند تا فقط «چه داده‌ای و با چه ساختاری» مقایسه شود.", "all methods use linear Ridge, so only what data and which structure is compared.")}</li>
            <li><b>{L("بدون نشت داده:", "No leakage:")}</b> {L("هیچ ویژگی از فروش همان روز یا آینده استفاده نمی‌کند (آزمون خودکار دارد).", "no feature uses same-day or future sales (covered by an automated test).")}</li>
          </ul>
        </Card>
        <Card title={L("درباره CAT", "About CAT")}>
          <p style={{ marginTop: 0 }}>{L("CAT در مقاله You و همکاران (UAI 2022، PMLR 180) یک روش یادگیری تقویتی است: تناظر حالت‌ـعمل را از چند تسک منبع به تسک هدف یاد می‌گیرد و سیاست‌های منبع را تطبیقی وزن می‌دهد. پیش‌بینی فروش سیاست ندارد، پس اینجا نسخه نظارت‌شده‌ای ساخته شده که همان سه جزء را نگه می‌دارد: مدل جدا برای هر منبع، نگاشت تناظر منبع به هدف، و وزن‌دهی تطبیقی منبع‌ها.",
            "CAT (You et al., UAI 2022, PMLR 180) is a reinforcement-learning method: it learns state-action correspondence from several source tasks to the target and weights source policies adaptively. Sales forecasting has no policy, so a supervised version was built that keeps the same three parts: one model per source, a source→target correspondence mapping, and adaptive source weighting.")}</p>
          <p className="en" style={{ display: "block" }}>{m.cat_note}</p>
          <p style={{ marginBottom: 0 }}>{L("نسخه ۱ قبل از دیدن نتایج تعریف شد. نسخه نهایی فقط پیش‌فرضِ جزء ثابت نگاشت را عوض کرده، بر اساس عیب‌یابی روی داده آموزش. هر دو نسخه نمایش داده می‌شوند.",
            "Version 1 was defined before seeing any results. The final version only changes the default of the mapping's constant term, based on diagnostics on training data. Both versions are shown.")}</p>
        </Card>
        <Card title={L("محدودیت‌ها", "Limitations")}>
          <ul className="plain">
            <li>{L(`داده مصنوعی است و همبستگی فروش اکانت‌ها ${Object.values(m.domain_correlation).map((c) => num(c, 3)).join(sep)} است؛ دامنه‌ها تقریباً یکسان‌اند.`,
              `The data is synthetic and the accounts' sales correlate at ${Object.values(m.domain_correlation).map((c) => num(c, 3)).join(sep)}; the domains are nearly identical.`)}</li>
            <li>{L("فقط ۹ جفت آزمایش برای هر مقدار داده هدف وجود دارد، پس بازه‌های اطمینان پهن‌اند.", "Only 9 experiment pairs per target-data size, so confidence intervals are wide.")}</li>
            <li>{L("روش ساده بدون یادگیری رقیب جدی است، چون برنامه فروش روزانه بیشتر سیگنال را دارد.", "The naive no-learning method is a strong rival because the daily sales plan carries most of the signal.")}</li>
            <li>{L("نتیجه درباره این داده است و به داده واقعی بازارگاه‌ها تعمیم داده نمی‌شود.", "Conclusions are about this data and are not generalised to real marketplace data.")}</li>
          </ul>
        </Card>
        <Card title={L("منشأ اعداد", "Where the numbers come from")}>
          <p style={{ marginTop: 0 }}>{L("همه اعداد این بخش از ", "All numbers in this section are read from ")}<code>results/results.json</code>{L(" خوانده می‌شوند که ", ", produced by ")}<code>python -m core.experiment</code>{L(" می‌سازد.", ".")}<br />
            {L("هش داده: ", "Data hash: ")}<code>{m.data_sha256_16}</code> · seed: <code>{m.seed}</code></p>
          <div className="row"><Btn kind="primary" icon="refresh" disabled={busy} onClick={rerun}>{busy ? L("در حال محاسبه…", "Computing…") : L("محاسبه دوباره از روی داده", "Recompute from data")}</Btn>{msg && <span>{msg}</span>}</div>
        </Card>
      </div>
    </>
  );
}
