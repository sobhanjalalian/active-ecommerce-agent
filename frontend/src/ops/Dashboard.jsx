import { useEffect, useState } from "react";
import { ACCOUNT_COLOR, DECISION_TONE, L, accName, api, hourLabel, num, pct, timeAgo, tv, impactKind, impactLabel } from "../lib.jsx";
import { BarChart, Btn, Card, Chip, Donut, Icon, Loading, StackBar, Txt, VChip } from "../ui.jsx";

const STATUS_COLORS = { "باز": "var(--red)", "در حال پیگیری": "var(--amber)", "در انتظار بازبینی": "var(--blue)", "بسته": "#9aa3af" };
const STAGE_TONE = { ok: "green", warning: "amber", failed: "red", waiting: "blue", skipped: "gray" };

// Today's brief: written by the backend from the agent's pending drafts (core/brief.py), so every line traces to a draft.
function Brief({ b, openCase, go, tick }) {
  const [v2, setV2] = useState(null);
  useEffect(() => {
    api("/api/v2/recommendations?status=PENDING&limit=200")
      .then((r) => setV2((r.items || []).filter((x) => x.agent === "budget" || x.agent === "media").length))
      .catch(() => setV2(null));
  }, [tick]);
  if (!b) return null;
  return (
    <Card title={L("خلاصه‌ی امروز", "Today's brief")} testid="brief"
      sub={L(`از روی پیش‌نویس‌های عامل · ${b.as_of_label}`, `From the agent's pending drafts · ${b.as_of_label}`)}
      actions={<Btn icon="check" onClick={() => go("approvals")}>{L("صف تأیید", "Approvals")}</Btn>}>
      <div className="brief">
        <p className="h">{b.headline}</p>
        {b.top.length > 0 && <ol>{b.top.map((t) => (
          <li key={t.draft_id}><a href="#" onClick={(e) => { e.preventDefault(); openCase(t.case_id); }}>{t.text}</a></li>))}</ol>}
        <p>{b.waiting}{v2 ? ` ${L(`${num(v2)} پیشنهاد بودجه یا رسانه هم منتظر تأیید است.`, `${num(v2)} budget/media proposals also wait.`)}` : ""}</p>
        {b.linked_note && <p className="note">{b.linked_note}</p>}
      </div>
    </Card>
  );
}

export default function Dashboard({ notify, tick, openCase, go }) {
  const [d, setD] = useState(null);
  useEffect(() => { api("/api/ops/dashboard").then(setD).catch((e) => notify(e.message, true)); }, [tick]);
  if (!d) return <Loading />;
  const accs = d.overview.accounts;
  const sales = accs.reduce((a, x) => a + x.sales_to_date, 0);
  const target = accs.reduce((a, x) => a + x.target_to_date, 0);
  const monthTarget = accs.reduce((a, x) => a + x.month_target, 0);
  const statuses = ["باز", "در حال پیگیری", "در انتظار بازبینی", "بسته"];
  const types = Object.keys(d.open_by_type);
  const run = d.last_run;

  return (
    <>
      <div className="page-h">
        <div>
          <h1>{L("داشبورد", "Dashboard")}</h1>
          <p className="desc">{L(`مقطع داده: ${hourLabel(d.overview.as_of_hour)} · ماه ${tv(d.overview.month)}`,
            `Data cut-off: ${hourLabel(d.overview.as_of_hour)} · ${tv(d.overview.month)}`)}</p>
        </div>
        <div className="acts">
          <Chip tone="brand">{L("برند: اکتیو", "Brand: Active")} · {tv("مایع دستشویی")}</Chip>
          <Btn icon="pipeline" onClick={() => go("pipeline")}>{L("زنجیره پردازش", "Pipeline")}</Btn>
        </div>
      </div>

      <Brief b={d.brief} openCase={openCase} go={go} tick={tick} />

      <div className="grid g-dash">
        <div className="stack">
          <Card title={L("خلاصه عملکرد", "Performance overview")}
            sub={L("فروش خالص سه اکانت تا مقطع، در برابر هدف وزنی همان بازه", "Net sales of the three accounts to date vs. the weighted target for the same period")}>
            <div className="row" style={{ gap: 40, alignItems: "flex-end" }}>
              <div><div className="big" data-testid="dash-sales">{num(sales)}</div><div className="big-l">{L("فروش خالص (عدد)", "Net sales (units)")}</div></div>
              <div><div className="big">{num(target, 0)}</div><div className="big-l">{L("هدف تا مقطع (عدد)", "Target to date (units)")}</div></div>
              <div><div className="big" data-testid="dash-real">{pct(sales / target, 1)}</div><div className="big-l">{L("تحقق تا مقطع", "Realisation to date")}</div></div>
              <div className="muted" style={{ fontSize: 12.5, marginInlineStart: "auto" }}>{L(`هدف کل ماه: ${num(monthTarget)} عدد`, `Full-month target: ${num(monthTarget)} units`)}</div>
            </div>
            <div className="status-row">
              {statuses.map((s) => (
                <span className="s" key={s}>{num(d.case_status[s] || 0)} <VChip value={s} tones={{ "باز": "red", "در حال پیگیری": "amber", "در انتظار بازبینی": "blue", "بسته": "gray" }} /></span>
              ))}
              <span className="muted" style={{ fontSize: 12.5 }}>{L("پرونده", "cases")}</span>
            </div>
            <StackBar parts={statuses.map((s) => ({ label: tv(s), value: d.case_status[s] || 0, color: STATUS_COLORS[s] }))} />
          </Card>

          <div className="grid g2">
            <Card title={L("پرونده‌ها به تفکیک وضعیت", "Cases by status")} sub={L(`${num(statuses.length)} وضعیت · روی هر بخش بروید`, `${statuses.length} statuses · hover a segment`)} testid="donut-status">
              <Donut parts={statuses.map((s) => ({ label: tv(s), value: d.case_status[s] || 0, color: STATUS_COLORS[s] }))} centerLabel={L("کل پرونده‌ها", "total cases")} />
            </Card>
            <Card title={L("سهم هر اکانت از فروش", "Sales share by account")} sub={L("فروش خالص تا مقطع (عدد)", "Net sales to date (units)")} testid="donut-sales">
              <Donut parts={accs.map((a) => ({ label: accName(a.account_id), value: a.sales_to_date, color: ACCOUNT_COLOR[a.account_id] }))} centerLabel={L("فروش کل (عدد)", "total units")} />
            </Card>
          </div>

          <div className="grid g2">
            <Card title={L("تحقق هدف به تفکیک اکانت", "Target realisation by account")}
              sub={L("درصد تحقق تا مقطع؛ ستون کم‌رنگ = ۱۰۰٪", "Realisation to date; light column = 100%")}>
              <BarChart labels={accs.map((a) => accName(a.account_id))} testid="chart-real"
                series={[{ ghost: true, values: accs.map(() => 100) },
                  { values: accs.map((a) => Math.round(a.realization * 1000) / 10), colors: accs.map((a) => ACCOUNT_COLOR[a.account_id]) }]}
                format={(v) => num(v) + (L("٪", "%"))} height={210} />
            </Card>
            <Card title={L("پرونده‌های باز", "Open cases")} sub={L("به تفکیک نوع مسئله", "By issue type")}>
              <BarChart labels={types.map((t) => tv(t))} series={[{ values: types.map((t) => d.open_by_type[t]), color: "var(--ink)" }]} height={210} />
            </Card>
          </div>

          <Card title={L("فروش روزانه", "Daily sales")}
            sub={L(`فروش خالص هر سه اکانت در ${num(d.daily.length)} روز آخر، در برابر هدف روزانه (ستون کم‌رنگ)`,
              `Net sales of all three accounts over the last ${num(d.daily.length)} days vs. the daily target (light column)`)}
            actions={<div className="legend"><span><i style={{ background: "var(--green)" }} />{L("فروش", "Sales")}</span><span><i style={{ background: "var(--ghost)" }} />{L("هدف", "Target")}</span></div>}>
            <BarChart labels={d.daily.map((x) => L(`روز ${num(x.day)}`, `D${num(x.day)}`))} height={230} barWidth={0.5}
              series={[{ ghost: true, values: d.daily.map((x) => x.target) }, { values: d.daily.map((x) => x.sales), color: "var(--green)" }]} />
          </Card>

          {run && (
            <Card title={L("آخرین اجرای زنجیره پردازش", "Latest pipeline run")}
              sub={`${run.run_id} · ${timeAgo(run.finished)} · ${L("عامل در مرحله ششم", "agent is stage 6")}`}
              actions={<Btn icon="arrow" onClick={() => go("pipeline")}>{L("جزئیات", "Details")}</Btn>}>
              <div className="row">
                {run.stages.map((s, i) => (
                  <span key={s.id} className="row" style={{ gap: 6 }}>
                    <Chip tone={STAGE_TONE[s.status] || "gray"}>{num(i + 1)}. {L(s.fa, s.en)}</Chip>
                    {i < run.stages.length - 1 && <Icon name="arrow" size={14} className="faint" style={{ transform: document.documentElement.dir === "rtl" ? "scaleX(-1)" : "" }} />}
                  </span>
                ))}
              </div>
            </Card>
          )}
        </div>

        <Card className="rail" title={L("در انتظار تأیید شما", "Awaiting your approval")}
          sub={L(`${num(d.counts.drafts ? d.pending.length : 0)} مورد با بالاترین اولویت`, `${num(d.pending.length)} highest-priority items`)} testid="rail">
          {d.pending.length === 0 && <div className="empty">{L("پیش‌نویسی منتظر تصمیم نیست.", "Nothing is waiting for you.")}</div>}
          {d.pending.map((p) => (
            <div className="item" key={p.draft_id} onClick={() => openCase(p.case_id)}>
              <div className="t"><span>{accName(p.account_id)}</span><span className="ring" /></div>
              <div className="s">{p.case_id} · {tv(p.issue_type)} · <span className="ltr">{p.scope_id}</span></div>
              <div className="a"><Txt>{p.action}</Txt></div>
              <div className="b">
                <VChip value={p.decision} tones={DECISION_TONE} />
                <span className="faint" style={{ fontSize: 12 }}>{impactLabel(p.impact) || L("بدون برآورد", "not sized")}</span>
              </div>
            </div>
          ))}
          <Btn icon="approvals" onClick={() => go("approvals")} style={{ width: "100%", justifyContent: "center" }}>{L("همه موارد صف تأیید", "Open the approval queue")}</Btn>
        </Card>
      </div>
    </>
  );
}
