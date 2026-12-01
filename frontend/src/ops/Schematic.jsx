import { L, getLang } from "../lib.jsx";
import { Card } from "../ui.jsx";

// System schematic. Drawn once in RTL coordinates; for English the layout is mirrored so it reads left → right.
const W = 1120;

const TONE = {
  base: ["var(--panel)", "var(--line)"],
  agent: ["var(--brand-soft)", "var(--brand-2)"],
  human: ["var(--green-soft)", "var(--green)"],
  store: ["var(--gray-soft)", "var(--muted)"],
  warn: ["var(--amber-soft)", "var(--amber)"],
};

function useMirror() {
  const rtl = getLang() === "fa";
  const bx = (x, w) => (rtl ? x : W - x - w);
  const px = (x) => (rtl ? x : W - x);
  const path = (d) => (rtl ? d : d.replace(/([ML])\s*(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)/g, (_, c, x, y) => `${c}${W - +x} ${y}`));
  return { rtl, bx, px, path };
}

function Box({ m, x, y, w, h, title, lines = [], tone = "base", dashed }) {
  const [fill, stroke] = TONE[tone];
  const X = m.bx(x, w);
  const tx = m.rtl ? X + w - 14 : X + 14;
  const dir = m.rtl ? "rtl" : "ltr";
  return (
    <g>
      <rect x={X} y={y} width={w} height={h} rx="12" style={{ fill, stroke }} strokeWidth="1.4" strokeDasharray={dashed ? "6 4" : undefined} />
      <text x={tx} y={y + 26} fontSize="15" fontWeight="700" style={{ fill: "var(--ink)" }} direction={dir}>{title}</text>
      {lines.map((l, i) => (
        <text key={i} x={tx} y={y + 50 + i * 20} fontSize="12.5"
          style={{ fill: l.startsWith("•") ? "var(--ink)" : "var(--muted)", fontFamily: /^[a-z]+_[a-z_]/.test(l) ? "var(--mono)" : undefined }}
          direction={/^[a-z]+_[a-z_]/.test(l) ? "ltr" : dir} textAnchor={/^[a-z]+_[a-z_]/.test(l) && m.rtl ? "end" : "start"}>{l}</text>
      ))}
    </g>
  );
}

function Arrow({ m, d, label, lx, ly, dashed }) {
  return (
    <g>
      <path d={m.path(d)} fill="none" style={{ stroke: "var(--muted)" }} strokeWidth="1.6" markerEnd="url(#ah)" strokeDasharray={dashed ? "5 4" : undefined} />
      {label && <text x={m.px(lx)} y={ly} fontSize="12" style={{ fill: "var(--muted)" }} textAnchor="middle" direction={m.rtl ? "rtl" : "ltr"}>{label}</text>}
    </g>
  );
}

export default function Schematic() {
  const m = useMirror();
  const T = (fa, en) => L(fa, en);
  return (
    <>
      <div className="page-h">
        <div><h1>{L("معماری سامانه", "System architecture")}</h1>
          <p className="desc">{L("ردیف بالا همان مراحل زنجیره پردازش است. کادر آبی عامل است و کادر سبز جایی که فقط مدیر تصمیم می‌گیرد. هیچ تغییری بیرون از سامانه اعمال نمی‌شود.",
            "The top row is the processing pipeline. The blue box is the agent; green boxes are where only the manager decides. Nothing is applied outside the system.")}</p></div>
      </div>
      <Card className="schematic">
        <svg viewBox="0 0 1120 760" role="img" aria-label={L("شمای جریان داده، عامل، تأیید و پیگیری", "Data flow, agent, approval and follow-up")}>
          <defs>
            <marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M0,0 L10,5 L0,10 z" style={{ fill: "var(--muted)" }} />
            </marker>
          </defs>

          {/* row 1: pipeline stages 1–4 */}
          <Box m={m} x={880} y={20} w={220} h={130} title={T("1. ورود داده", "1. Ingest")}
            lines={[T("• فایل نمونه اکسل (21 جدول)", "• Sample Excel file (21 tables)"), T("• ورود شبیه‌سازی‌شده JSON", "• Simulated JSON intake"), T("• نشانی شاهد fixture://", "• Evidence URLs fixture://"), T("بدون اتصال بیرونی", "No external connection")]} />
          <Box m={m} x={620} y={20} w={240} h={130} title={T("2. کنترل کیفیت", "2. Data quality")}
            lines={[T("• خالی‌ها ← NaN + ستون وضعیت", "• Blanks → NaN + status column"), T("• upsert با کلید تجاری + نسخه", "• Upsert by business key + version"), T("• تازگی 5 ساعت، خطای دریافت جدا", "• 5-hour freshness, fetch errors apart"), T("• شیت «ورودی آزمون» قرنطینه", "• Test-input sheet quarantined")]} />
          <Box m={m} x={330} y={20} w={270} h={130} title={T("3. محاسبه قواعد", "3. Rules")}
            lines={[T("• هدف روزانه وزنی، تحقق، نرخ لازم", "• Weighted daily target, realisation"), T("• تخفیف با مخرج معتبر", "• Discount on a valid denominator"), T("• سیاست معتبر همان روز", "• Policy valid on that day"), T("• موجودی دو سطح، تطبیق کالا", "• Two-level stock, product matching")]} />
          <Box m={m} x={20} y={20} w={290} h={130} title={T("4. پایش و یافته‌ها", "4. Monitoring & findings")}
            lines={[T("• برش زمانی: آینده دیده نمی‌شود", "• Time cut-off: no look-ahead"), T("• یافته = (نوع، اکانت، دامنه)", "• Finding = (type, account, scope)"), T("• تخفیف، ناموجودی، رسانه، عنوان", "• Discount, stock-out, media, title")]} />
          <Arrow m={m} d="M880 85 L862 85" />
          <Arrow m={m} d="M620 85 L602 85" />
          <Arrow m={m} d="M330 85 L312 85" />

          {/* row 2: stages 5–6 + draft */}
          <Box m={m} x={20} y={210} w={290} h={170} tone="store" title={T("5. پایگاه پرونده (SQLite)", "5. Case store (SQLite)")}
            lines={[T("• یک پرونده باز برای هر کلید", "• One open case per key"), T("• شاهد تکراری پیوست نمی‌شود", "• Duplicate evidence not attached"), T("• باز ← در حال پیگیری ←", "• Open → in progress →"), T("   در انتظار بازبینی ← بسته", "   awaiting review → closed"), T("• سابقه اکسل بازپخش شد", "• Workbook history replayed")]} />
          <Box m={m} x={360} y={210} w={460} h={170} tone="agent" title={T("6. عامل اولویت‌بندی (قاعده‌مند؛ مدل زبانی اختیاری)", "6. Prioritisation agent (rules; optional language model)")}
            lines={["read_latest_observation · read_valid_policy", "read_category_performance · read_account_stock", "read_evidence · read_media_report",
              T("تنها نوشتن: write_draft_action", "Only write: write_draft_action"), T("اولویت = شدت × عقب‌ماندگی دسته از هدف", "Priority = severity × category gap to target")]} />
          <Box m={m} x={870} y={210} w={230} h={170} title={T("پیش‌نویس اقدام", "Draft action")}
            lines={[T("یکی از سه خروجی:", "One of three outputs:"), T("• پیشنهاد اقدام", "• Action proposal"), T("• بررسی تکمیلی", "• Further check"), T("• ارجاع برای بررسی انسانی", "• Human review"), T("+ دلیل، شاهد، داده ناقص، ردگیری", "+ reason, evidence, gaps, trace")]} />
          <Arrow m={m} d="M165 150 L165 208" label={T("یافته‌ها", "findings")} lx={210} ly={185} />
          <Arrow m={m} d="M310 295 L358 295" />
          <Arrow m={m} d="M465 150 L465 208" dashed label={T("فقط خواندن تا مقطع", "read-only, up to cut-off")} lx={560} ly={185} />
          <Arrow m={m} d="M820 295 L868 295" />

          {/* row 3: manager, decision, follow-up, close */}
          <Box m={m} x={860} y={450} w={240} h={150} tone="human" title={T("7. صف تأیید مدیر", "7. Manager approval")}
            lines={[T("• تأیید", "• Approve"), T("• ویرایش و تأیید", "• Edit & approve"), T("• رد با دلیل", "• Reject with reason"), T("عامل حساب ورود ندارد", "The agent has no sign-in")]} />
          <Box m={m} x={560} y={450} w={270} h={150} title={T("نتیجه تصمیم", "Outcome")}
            lines={[T("• تأیید ← ارجاع داخلی به کارشناس", "• Approve → internal referral"), T("• رد ← بدون ارجاع، پرونده باز", "• Reject → no referral, case open"), T("هیچ قیمت، بودجه یا سفارشی", "No price, budget or order"), T("بیرون اعمال نمی‌شود", "is changed outside")]} />
          <Box m={m} x={290} y={450} w={240} h={150} title={T("پیگیری", "Follow-up")}
            lines={[T("مشاهده تازه همان عرضه:", "New observation of the offer:"), T("• خطای دریافت ← فقط شاهد", "• Fetch error → evidence only"), T("• کهنه ← دریافت دوباره", "• Stale → fetch again"), T("• رفع ← در انتظار بازبینی", "• Resolved → awaiting review")]} />
          <Box m={m} x={20} y={450} w={240} h={150} tone="human" title={T("بستن", "Close")}
            lines={[T("فقط با شاهد رفعِ همان عرضه", "Only with resolution evidence"), T("و فقط توسط مدیر", "and only by the manager"), T("اثر فروش اندازه‌گیری نشده", "Sales effect not measured,"), T("ادعا نمی‌شود", "so not claimed")]} />
          <Arrow m={m} d="M985 380 L985 448" />
          <Arrow m={m} d="M860 525 L832 525" />
          <Arrow m={m} d="M560 525 L532 525" />
          <Arrow m={m} d="M290 525 L262 525" />
          <Arrow m={m} d="M410 450 L410 415 L250 415 L250 382" label={T("شاهد جدید به همان پرونده", "new evidence → same case")} lx={330} ly={407} />

          {/* event log + boundaries */}
          <rect x={20} y={630} width={1080} height={54} rx="12" style={{ fill: "var(--gray-soft)", stroke: "var(--line)" }} />
          <text x={m.rtl ? 1086 : 34} y={652} fontSize="13.5" fontWeight="700" style={{ fill: "var(--ink)" }} direction={m.rtl ? "rtl" : "ltr"}>{T("دفتر رویداد", "Event log")}</text>
          <text x={m.rtl ? 1086 : 34} y={673} fontSize="12.5" style={{ fill: "var(--muted)" }} direction={m.rtl ? "rtl" : "ltr"}>
            {T("هر گام (اجرای زنجیره، ثبت، پیش‌نویس، تأیید، رد، ارجاع، شاهد رفع، بستن) با ساعت سناریو، کنشگر، شاهد و وضعیت بعدی ثبت می‌شود.",
              "Every step (pipeline run, case, draft, approval, rejection, referral, resolution, close) is logged with scenario hour, actor, evidence and next status.")}
          </text>
          <rect x={20} y={700} width={1080} height={44} rx="12" style={{ fill: "var(--amber-soft)", stroke: "var(--amber)" }} strokeDasharray="6 4" />
          <text x={m.rtl ? 1086 : 34} y={727} fontSize="12.5" style={{ fill: "var(--ink)" }} direction={m.rtl ? "rtl" : "ltr"}>
            {T("شیت «مرجع محاسبات» فقط در آزمون‌های پذیرش خوانده می‌شود و به عامل و برنامه وصل نیست. بودجه فقط با مدیر ایکامرس و فقط پیش‌نویس.",
              "The calculation-reference sheet is read only by the acceptance tests, never by the agent or app. Budget decisions: manager only, drafts only.")}
          </text>
        </svg>
      </Card>
    </>
  );
}
