// Shared helpers: API, language (fa / en), number formatting, value translation.
// No number in the UI is typed here: everything comes from /api/*.

let LANG = (() => { try { return localStorage.getItem("lang") || "fa"; } catch (_) { return "fa"; } })();
export const getLang = () => LANG;
export function setLang(l) {
  LANG = l;
  try { localStorage.setItem("lang", l); } catch (_) { /* ignore */ }
  document.documentElement.lang = l;
  document.documentElement.dir = l === "fa" ? "rtl" : "ltr";
}
setLang(LANG);

// L("فارسی", "English") -> text in the active language
export const L = (fa, en) => (LANG === "fa" ? fa : en);

export class ApiError extends Error {
  constructor(status, detail) { super(detail); this.status = status; }
}

// The panel shows Latin digits only. The backend writes some sentences with Persian digits; normalise them here.
const FA_DIG = /[۰-۹٫٬٪]/;
const FA_MAP = { "٫": ".", "٬": ",", "٪": "%" };
const latinStr = (t) => (FA_DIG.test(t) ? t.replace(/[۰-۹٫٬٪]/g, (c) => FA_MAP[c] || String("۰۱۲۳۴۵۶۷۸۹".indexOf(c))) : t);
export function latin(v) {
  if (typeof v === "string") return latinStr(v);
  if (Array.isArray(v)) return v.map(latin);
  if (v && typeof v === "object") { const o = {}; for (const k of Object.keys(v)) o[latinStr(k)] = latin(v[k]); return o; }
  return v;
}

// A failed read is announced on window so a loader that is still on screen can turn into an error with a retry button.
export async function api(path, opts) {
  try {
    return await request(path, opts);
  } catch (e) {
    const isRead = !opts || !opts.method || opts.method === "GET";
    if (isRead && !(e instanceof ApiError && e.status === 401)) {
      const message = e instanceof ApiError ? e.message : L("اتصال به سرور برقرار نشد", "Could not reach the server");
      window.dispatchEvent(new CustomEvent("apierror", { detail: { path, message } }));
    }
    throw e;
  }
}

async function request(path, opts) {
  const r = await fetch(path, { credentials: "same-origin", ...opts });
  if (!r.ok) {
    let detail = r.statusText;
    try { detail = (await r.json()).detail || detail; } catch (_) { /* ignore */ }
    if (r.status === 401 && !path.startsWith("/api/auth/")) window.dispatchEvent(new Event("unauthenticated"));
    throw new ApiError(r.status, detail);
  }
  return latin(await r.json());
}

export const post = (path, body) =>
  api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });

// ---- numbers -------------------------------------------------------------------------------
const loc = () => (LANG === "fa" ? "fa-IR-u-nu-latn" : "en-US");           // dates: Jalali calendar, Latin digits
const fmt = (x, d) => x.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });   // numbers: always Latin digits
export const num = (x, d = 0) => (x == null || Number.isNaN(x) ? L("نامشخص", "n/a") : fmt(x, d));
export const pct = (x, d = 2) => (x == null || Number.isNaN(x) ? L("نامشخص", "n/a") : fmt(x * 100, d) + (LANG === "fa" ? "%" : "%"));
// LRI ... PDI keeps the sign on the left inside RTL text
export const signedPct = (x, d = 2) => "⁦" + (x > 0 ? "+" : x < 0 ? "−" : "") + pct(Math.abs(x), d) + "⁩";
const one = (v) => num(v, 1).replace(/\.0$/, "");        // 90.0 -> 90, 21.5 stays 21.5
export const compact = (x) => {
  if (x == null) return "—";
  if (Math.abs(x) >= 1e9) return one(x / 1e9) + L(" میلیارد", "B");
  if (Math.abs(x) >= 1e6) return one(x / 1e6) + L(" میلیون", "M");
  if (Math.abs(x) >= 1e3 && LANG === "en") return one(x / 1e3) + "k";
  return num(x);
};
// The agent's estimate of what a problem costs per day (toman), or null when it cannot be sized.
export const impactLabel = (imp) => (imp && imp.toman_per_day != null
  ? L(`≈ ${compact(imp.toman_per_day)} تومان در روز`, `≈ ${compact(imp.toman_per_day)} IRT/day`) : null);
export const impactKind = (imp) => (imp ? tv(imp.kind) : null);
export const toman = (x) => (x == null ? "—" : `${compact(x)} ${L("تومان", "IRT")}`);

// scenario hour = (day - 1) * 24 + hour of day
export const hourLabel = (h) => {
  if (h == null) return "—";
  const day = Math.floor(h / 24) + 1;
  const m = Math.round((h - Math.floor(h / 24) * 24) * 60);
  const hh = Math.floor(m / 60), mm = m % 60;
  const clock = `${num(hh)}:${mm < 10 ? num(0) : ""}${num(mm)}`;
  return L(`روز ${num(day)}، ساعت ${clock}`, `Day ${num(day)}, ${clock}`);
};
export const timeAgo = (ts) => {
  if (!ts) return "—";
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return L("همین الان", "just now");
  if (s < 3600) return L(`${num(Math.floor(s / 60))} دقیقه پیش`, `${num(Math.floor(s / 60))} min ago`);
  if (s < 86400) return L(`${num(Math.floor(s / 3600))} ساعت پیش`, `${num(Math.floor(s / 3600))} h ago`);
  return new Date(ts * 1000).toLocaleString(loc());
};

// ---- domain vocabulary ---------------------------------------------------------------------
export const ACCOUNTS = ["ACC-DIGI", "ACC-OKALA", "ACC-SNAPP"];
const ACC = { "ACC-DIGI": ["دیجی‌کالا", "Digikala"], "ACC-OKALA": ["اکالا", "Okala"], "ACC-SNAPP": ["اسنپ‌مارکت", "Snapp Market"] };
export const accName = (a) => (ACC[a] ? L(...ACC[a]) : a);
export const ACCOUNT_COLOR = { "ACC-DIGI": "#ef394e", "ACC-OKALA": "#3b8ced", "ACC-SNAPP": "#f5b301" };

// Persian values produced by the backend -> English (Persian stays as is)
const VALUE_EN = {
  "باز": "Open", "در حال پیگیری": "In follow-up", "در انتظار بازبینی": "Awaiting review", "بسته": "Closed",
  "پیشنهاد اقدام": "Action proposal", "بررسی تکمیلی": "Further check", "ارجاع برای بررسی انسانی": "Human review",
  "در انتظار تأیید": "Pending approval", "تأیید": "Approved", "ویرایش و تأیید": "Edited & approved", "رد": "Rejected",
  "تخفیف": "Discount", "ناموجودی": "Out of stock", "عنوان کالا": "Product title", "خلاقه رسانه": "Ad creative",
  "مقصد رسانه": "Ad destination", "شاهد رسانه ناکافی": "Insufficient ad evidence",
  "ثبت مسئله": "Issue logged", "پیش‌نویس پیگیری": "Follow-up draft", "رد پیشنهاد": "Proposal rejected",
  "تأیید بررسی داخلی": "Internal review approved", "ارجاع داخلی": "Internal referral", "دریافت خطادار": "Fetch error",
  "دریافت شاهد رفع": "Resolution evidence", "دریافت شاهد جدید": "New evidence", "بستن توسط مسئول": "Closed by owner",
  "تازه": "Fresh", "داده کهنه": "Stale data", "خطای دریافت": "Fetch error", "قابل سفارش": "Orderable", "ناموجود": "Out of stock",
  "نامشخص": "Unknown", "داده ناکافی": "Insufficient data", "شروع نشده": "Not started", "محاسبه‌شده": "Computed",
  "کارشناس اکالا": "Okala specialist", "کارشناس اسنپ": "Snapp specialist", "کارشناس دیجی‌کالا": "Digikala specialist",
  "کارشناس اکانت": "Account specialist", "عامل": "Agent", "مدیر ایکامرس": "E-commerce manager", "پایش خودکار": "Automatic monitoring",
  "سابقه اکسل": "Excel history", "پایش": "Monitoring",
  "مهر": "Mehr", "آبان": "Aban", "آذر": "Azar", "دی": "Dey", "بهمن": "Bahman", "اسفند": "Esfand",
  "در انتظار تصویب مدیر": "Awaiting manager", "ردشده": "Rejected", "تصویب‌شده (شبیه‌سازی؛ اجرای بیرونی ندارد)": "Approved (simulated; nothing executed)",
  "مطابق است؛ بدون بارکد، تأیید نهایی با کارشناس": "Matches; no barcode, final confirmation by a specialist",
  "مغایرت وجود دارد؛ برای پیگیری کارشناس ثبت شد": "Mismatch found; logged for a specialist to follow up",
  "اطلاعات ناقص است؛ برای بررسی کارشناس ثبت شد": "Information incomplete; logged for a specialist to review",
  "مایع دستشویی": "Hand wash", "اکتیو": "Active",
};
export const tv = (v) => {
  if (v == null) return v;
  if (LANG === "fa") return v;
  if (VALUE_EN[v]) return VALUE_EN[v];
  if (typeof v === "string" && v.startsWith("مدیر ایکامرس (")) return "Manager " + v.slice("مدیر ایکامرس ".length);
  return v;
};

export const STATUS_TONE = { "باز": "red", "در حال پیگیری": "amber", "در انتظار بازبینی": "blue", "بسته": "gray" };
export const DECISION_TONE = { "پیشنهاد اقدام": "green", "بررسی تکمیلی": "amber", "ارجاع برای بررسی انسانی": "blue" };
export const APPROVAL_TONE = { "در انتظار تأیید": "amber", "تأیید": "green", "ویرایش و تأیید": "green", "رد": "red" };

// ---- transfer-learning vocabulary ----------------------------------------------------------
const METHOD = {
  "Naive (plan x recent level)": ["ساده: برنامه × سطح اخیر (بدون یادگیری)", "Naive: plan × recent level (no learning)"],
  "Independent": ["مستقل: هر دامنه جدا", "Independent: each domain alone"],
  "Pooled": ["تجمیعی: همه داده‌ها بدون تفکیک دامنه", "Pooled: all data, no domain term"],
  "Pooled + domain": ["بازنمایی مشترک + جزء دامنه", "Shared representation + domain term"],
  "CAT-style v1 (pre-declared)": ["CAT-style نسخه 1 (از پیش اعلام‌شده)", "CAT-style v1 (pre-declared)"],
  "CAT-style": ["CAT-style (نسخه نهایی)", "CAT-style (final)"],
};
export const methodName = (m) => (METHOD[m] ? L(...METHOD[m]) : m);
export const kLabel = (k) => (k === "all" ? L("کل تاریخچه", "Full history") : L(`${num(k)} روز`, `${num(k)} days`));
export const verdict = (v) => ({
  "better": [L("بهتر از مستقل", "Better than independent"), "green"],
  "worse": [L("بدتر از مستقل", "Worse than independent"), "red"],
  "no significant difference": [L("تفاوت معنی‌دار نیست", "No significant difference"), "gray"],
}[v]);

export function MethodName({ m }) {
  return (
    <span>
      {methodName(m)}
      {getLang() === "fa" && <><br /><span className="en">{m}</span></>}
    </span>
  );
}

export function KSelector({ values, value, onChange }) {
  return (
    <div className="seg">
      {values.map((k) => (
        <button key={k} className={String(k) === String(value) ? "active" : ""} onClick={() => onChange(k)}>
          {kLabel(k)}
        </button>
      ))}
    </div>
  );
}
