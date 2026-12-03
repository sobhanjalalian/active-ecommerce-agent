import { useEffect, useState } from "react";
import { ACCOUNTS, ACCOUNT_COLOR, L, accName, api, hourLabel, num, pct, toman, tv } from "../lib.jsx";
import { Card, Gauge, Loading, Meter, PlatformLogo, brandClass, hasLogo } from "../ui.jsx";

const SRC = {
  "فروش روزانه اکانت": ["Daily account sales", "account × product × day", "units (net sales)"],
  "مشاهده قیمت و موجودی": ["Price & availability observations", "offer × store/location", "IRT / status"],
  "موجودی اکانت": ["Account stock", "account total (not per store)", "units"],
  "گزارش اجرای رسانه": ["Media delivery report", "media commitment", "IRT / impressions"],
};

export default function Accounts({ notify }) {
  const [account, setAccount] = useState("");
  const [month, setMonth] = useState("");
  const [d, setD] = useState(null);
  useEffect(() => {
    const q = new URLSearchParams();
    if (account) q.set("account", account);
    if (month) q.set("month", month);
    api("/api/ops/overview?" + q).then(setD).catch((e) => notify(e.message, true));
  }, [account, month]);
  if (!d) return <Loading />;
  return (
    <>
      <div className="page-h">
        <div><h1>{L("نمای یکپارچه اکانت‌ها", "Unified account view")}</h1>
          <p className="desc">{L(`مقطع: ${hourLabel(d.as_of_hour)}. تحقق با منحنی هدف روزانه وزنی (روزهای کمپین وزن 1.4) حساب می‌شود، نه خطی. خط تیره روی هر نوار، زمانِ سپری‌شده از ماه است.`,
          `Cut-off: ${hourLabel(d.as_of_hour)}. Realisation uses the weighted daily target curve (campaign days weigh 1.4), not a straight line. The dark tick on each bar is the share of the month elapsed.`)}</p></div>
        <div className="acts">
          <select className="sel" value={account} onChange={(e) => setAccount(e.target.value)} data-testid="filter-account">
            <option value="">{L("همه اکانت‌ها", "All accounts")}</option>
            {ACCOUNTS.map((a) => <option key={a} value={a}>{accName(a)}</option>)}
          </select>
          <select className="sel" value={month || d.month} onChange={(e) => setMonth(e.target.value)} data-testid="filter-month">
            {d.months.map((m) => <option key={m} value={m}>{tv(m)}</option>)}
          </select>
        </div>
      </div>
      <div className="grid g3">
        {d.accounts.map((a) => {
          const pace = a.days_elapsed / a.days_in_month;
          const ol = a.offers_latest;
          return (
            <Card key={a.account_id} className={brandClass(a.account_id)} testid={`acc-${a.account_id}`}
              title={<span className="row" style={{ gap: 8 }}>{hasLogo(a.account_id) ? <PlatformLogo id={a.account_id} size={24} /> : <span style={{ width: 10, height: 10, borderRadius: 3, background: ACCOUNT_COLOR[a.account_id] }} />}{accName(a.account_id)}</span>}
              sub={`${tv(a.brand)} · ${tv(a.category)} · ${tv(a.month)} · ${L(`${num(a.days_elapsed)} از ${num(a.days_in_month)} روز`, `day ${num(a.days_elapsed)} of ${num(a.days_in_month)}`)}`}>
              <Gauge value={a.realization} text={pct(a.realization, 1)} label={`${L("تحقق تا مقطع", "Realisation to date")} · ${tv(a.realization_status)}`} color={ACCOUNT_COLOR[a.account_id]} testid={`real-${a.account_id}`} size={220} fs={26} />
              <Meter value={a.sales_to_date / a.month_target} pace={pace} color={ACCOUNT_COLOR[a.account_id]} />
              <div className="muted" style={{ fontSize: 12, marginBottom: 8 }}>
                {L(`فروش ${num(a.sales_to_date)} از هدف تا مقطع ${num(a.target_to_date, 0)} عدد؛ هدف ماه ${num(a.month_target)}؛ نرخ لازم ${num(a.required_daily_rate, 1)} در روز`,
                  `Sold ${num(a.sales_to_date)} of ${num(a.target_to_date, 0)} units due to date; month target ${num(a.month_target)}; required pace ${num(a.required_daily_rate, 1)}/day`)}
              </div>
              <div className="metric"><span>{L("مصرف بودجه تخفیف", "Discount budget used")}</span><span className="v">{pct(a.discount_usage, 1)}</span></div>
              <Meter value={a.discount_usage} pace={pace} />
              <div className="metric"><span>{L("مصرف بودجه رسانه (گزارش اکانت)", "Media budget used (account report)")}</span><span className="v">{pct(a.media_usage, 1)}</span></div>
              <Meter value={a.media_usage} pace={pace} />
              <div className="metric"><span>{L("بودجه تخفیف / رسانه", "Discount / media budget")}</span><span className="v">{toman(a.discount_budget)} / {toman(a.media_budget)}</span></div>
              <div className="metric"><span>{L("موجودی کل اکانت", "Account stock")}</span><span className="v">{num(a.stock_units)} <span className="faint" style={{ fontWeight: 400 }}>({hourLabel(a.stock_hour)})</span></span></div>
              <div className="metric"><span>{L(`آخرین وضعیت ${num(ol.n)} عرضه`, `Latest state of ${num(ol.n)} offers`)}</span>
                <span>{Object.entries(ol.by_time_status).map(([k, v]) => `${tv(k)}: ${num(v)}`).join(" · ")}</span></div>
              <div className="metric"><span>{L("در عرضه‌های تازه", "Among fresh offers")}</span>
                <span>{Object.entries(ol.fresh_availability).map(([k, v]) => `${tv(k)}: ${num(v)}`).join(" · ") || "—"}</span></div>
              <div className="metric"><span>{L("پرونده باز", "Open cases")}</span><span className="v">{num(a.open_cases)}</span></div>
              <details style={{ marginTop: 10 }}>
                <summary>{L("منبع، سطح و تازگی هر داده", "Source, level and freshness of each input")}</summary>
                <table className="tbl" style={{ marginTop: 8, fontSize: 12.5 }}>
                  <thead><tr><th>{L("منبع", "Source")}</th><th>{L("سطح", "Level")}</th><th>{L("زمان", "As of")}</th></tr></thead>
                  <tbody>{a.sources.map((s) => (
                    <tr key={s.name}><td>{L(s.name, SRC[s.name]?.[0] || s.name)}<div className="sub">{L(s.unit, SRC[s.name]?.[2] || s.unit)}</div></td>
                      <td>{L(s.level, SRC[s.name]?.[1] || s.level)}</td><td>{s.as_of}{s.freshness ? <div className="sub">{s.freshness}</div> : null}</td></tr>
                  ))}</tbody>
                </table>
              </details>
            </Card>
          );
        })}
      </div>
      <p className="muted" style={{ fontSize: 12.5 }}>{L("فروش در سطح اکانت و محصول است و به فروشگاه تقسیم نمی‌شود. خطای دریافت و داده کهنه هرگز «ناموجود» حساب نمی‌شوند.",
        "Sales are at account × product level and are never split by store. Fetch errors and stale data are never counted as out of stock.")}</p>
    </>
  );
}
