import { useEffect, useState } from "react";
import { ACCOUNT_COLOR, DECISION_TONE, L, accName, api, hourLabel, num, pct, timeAgo, tv, impactKind, impactLabel } from "../lib.jsx";
import { BarChart, Btn, Card, Chip, Donut, Gauge, Icon, Kpi, Loading, PillRows, Ring, RunList, Segments, Spark, Txt, VChip } from "../ui.jsx";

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

export default function Dashboard({ notify, tick, openCase, go, user }) {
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
  const real = target ? sales / target : null;
  const waiting = d.brief.pending ?? d.pending.length;
  const hh = new Date().getHours();
  const greet = hh < 12 ? L("صبح بخیر", "Good morning") : hh < 18 ? L("عصر بخیر", "Good afternoon") : L("شب بخیر", "Good evening");
  const top = d.pending[0];
  const dailyOf = (a) => (d.daily_by_account.find((x) => x.account_id === a) || { values: [] }).values;

  return (
    <>
      <div className="page-h">
        <div className="hello">
          {run && <span className="status"><i />{L(`آخرین اجرای زنجیره: ${timeAgo(run.finished)}`, `Last pipeline run: ${timeAgo(run.finished)}`)}</span>}
          <h1>{greet}{user?.name ? "، " + tv(user.name) : ""}</h1>
          <p className="desc">{d.brief.waiting} · {L(`مقطع داده: ${hourLabel(d.overview.as_of_hour)} · ماه ${tv(d.overview.month)}`,
            `Data cut-off: ${hourLabel(d.overview.as_of_hour)} · ${tv(d.overview.month)}`)}</p>
        </div>
        <div className="acts">
          <Chip tone="brand">{L("برند: اکتیو", "Brand: Active")} · {tv("مایع دستشویی")}</Chip>
          <Btn icon="pipeline" onClick={() => go("pipeline")}>{L("زنجیره پردازش", "Pipeline")}</Btn>
          <Btn kind="primary" icon="approvals" onClick={() => go("approvals")}>{L("صف تأیید", "Approvals")} · {num(waiting)}</Btn>
        </div>
      </div>

      <div className="grid g4" style={{ marginBottom: 16 }} data-testid="kpi-strip">
        <Kpi icon="results" tone="green" label={L("فروش خالص تا مقطع", "Net sales to date")} value={<span data-testid="dash-sales">{num(sales)}</span>}
          note={L("عدد، هر سه اکانت", "units, all three accounts")} spark={d.daily.map((x) => x.sales)} />
        <Kpi icon="scale" tone="blue" label={L("هدف تا مقطع", "Target to date")} value={num(target, 0)}
          note={L(`هدف کل ماه ${num(monthTarget)}`, `full month ${num(monthTarget)}`)} spark={d.daily.map((x) => x.target)} />
        <Kpi icon="cases" tone="red" label={L("پرونده‌های باز", "Open cases")} value={num(d.counts.open)}
          note={L(`${num(d.case_status["در حال پیگیری"] || 0)} در حال پیگیری`, `${num(d.case_status["در حال پیگیری"] || 0)} in follow-up`)} />
        <Kpi icon="approvals" tone="amber" label={L("منتظر تصمیم شما", "Waiting for you")} value={num(waiting)}
          note={d.brief.sized ? L(`${num(d.brief.sized)} مورد با برآورد زیان به تومان`, `${num(d.brief.sized)} sized in toman`) : L("پیش‌نویس عامل", "agent drafts")} />
      </div>

      <Brief b={d.brief} openCase={openCase} go={go} tick={tick} />

      <div className="grid g-dash">
        <div className="stack">
          <div className="grid g2">
            <Card title={L("تحقق هدف تا مقطع", "Target realisation to date")}
              sub={L("فروش خالص هر سه اکانت در برابر هدف وزنی همان بازه", "Net sales of all three accounts vs. the weighted target of the same period")}>
              <Gauge value={real} text={real == null ? "—" : pct(real, 0)} label={L("تحقق", "realised")} testid="dash-real" />
              <div className="stat3">
                <div><span>{L("فروش", "Sold")}</span><b>{num(sales)}</b></div>
                <div><span>{L("هدف تا مقطع", "Due to date")}</span><b>{num(target, 0)}</b></div>
                <div><span>{L("کسری", "Gap")}</span><b>{num(Math.max(0, target - sales), 0)}</b></div>
              </div>
            </Card>
            <Card className="hero-dark" title={L("مهم‌ترین کار امروز", "Top item today")} sub={top ? `${accName(top.account_id)} · ${tv(top.issue_type)}` : L("همه‌چیز بررسی شده", "Nothing urgent")} testid="hero">
              {top ? (
                <>
                  <div className="hero-tiles">
                    <div className="hero-tile"><span>{L("تصمیم عامل", "Agent output")}</span><b>{tv(top.decision)}</b></div>
                    <div className="hero-tile"><span>{L("زیان تخمینی", "Estimated cost")}</span><b>{impactLabel(top.impact) || L("بدون برآورد", "not sized")}</b></div>
                  </div>
                  <p className="hero-text"><Txt>{top.action}</Txt></p>
                  <div className="hero-alert">
                    <span>{L(`${top.case_id} منتظر تصمیم شماست`, `${top.case_id} is waiting for your decision`)}</span>
                    <Btn kind="dark" icon="arrow" onClick={() => openCase(top.case_id)}>{L("بررسی", "Review")}</Btn>
                  </div>
                </>
              ) : <p className="hero-text">{d.brief.headline}</p>}
            </Card>
          </div>

          <Card title={L("اکانت‌ها", "Accounts")} sub={L("روی هر اکانت بزنید تا جزئیاتش را ببینید", "Click an account for its details")}
            actions={<Btn icon="arrow" onClick={() => go("accounts")}>{L("نمای اکانت‌ها", "Account view")}</Btn>}>
            <div className="acc-grid">
              {accs.map((a) => (
                <button key={a.account_id} className="acc-card" onClick={() => go("accounts")} data-testid={`dash-acc-${a.account_id}`}>
                  <div className="top">
                    <span className="tile" style={{ background: ACCOUNT_COLOR[a.account_id] }}>{accName(a.account_id).slice(0, 1)}</span>
                    <span className="nm">{accName(a.account_id)}<span>{L(`${num(a.open_cases)} پرونده باز`, `${num(a.open_cases)} open cases`)}</span></span>
                    <Ring value={a.realization} text={pct(a.realization, 0)} color={ACCOUNT_COLOR[a.account_id]} size={48} stroke={5} />
                  </div>
                  <div className="bot">
                    <div><div className="big2">{num(a.sales_to_date)}</div><div className="sm">{L(`از ${num(a.target_to_date, 0)} عدد تا مقطع`, `of ${num(a.target_to_date, 0)} due`)}</div></div>
                    <Spark values={dailyOf(a.account_id)} color={ACCOUNT_COLOR[a.account_id]} />
                  </div>
                </button>
              ))}
            </div>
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
            <Card title={L("تحقق هدف به تفکیک اکانت", "Target realisation by account")} sub={L("نوار پر = 100% هدف تا مقطع", "Full bar = 100% of the target to date")} testid="chart-real">
              <PillRows rows={accs.map((a) => ({ label: accName(a.account_id), sub: tv(a.realization_status), value: a.realization, max: 1,
                color: ACCOUNT_COLOR[a.account_id], text: pct(a.realization, 1) }))} />
            </Card>
            <Card title={L("پرونده‌های باز", "Open cases")} sub={L("به تفکیک نوع مسئله", "By issue type")}>
              <PillRows rows={types.map((t) => ({ label: tv(t), value: d.open_by_type[t], max: Math.max(...Object.values(d.open_by_type)), color: "var(--brand-2)", text: num(d.open_by_type[t]) }))} />
              <div style={{ height: 6 }} />
              <Segments parts={statuses.map((s) => ({ label: tv(s), value: d.case_status[s] || 0, color: STATUS_COLORS[s] }))} />
            </Card>
          </div>

          <Card title={L("فروش روزانه", "Daily sales")}
            sub={L(`فروش خالص هر سه اکانت در ${num(d.daily.length)} روز آخر (شماره‌ی روز زیر هر ستون)، در برابر هدف روزانه (ستون کم‌رنگ)`,
              `Net sales of all three accounts over the last ${num(d.daily.length)} days vs. the daily target (light column)`)}
            actions={<div className="legend"><span><i style={{ background: "var(--green)" }} />{L("فروش", "Sales")}</span><span><i style={{ background: "var(--ghost)" }} />{L("هدف", "Target")}</span></div>}>
            <BarChart labels={d.daily.map((x) => num(x.day))} height={230} barWidth={0.5}
              series={[{ ghost: true, values: d.daily.map((x) => x.target) }, { values: d.daily.map((x) => x.sales), color: "var(--green)" }]} />
          </Card>

          {run && (
            <Card title={L("آخرین اجرای زنجیره پردازش", "Latest pipeline run")}
              sub={`${run.run_id} · ${timeAgo(run.finished)} · ${L("عامل در مرحله ششم", "agent is stage 6")}`}
              actions={<Btn icon="arrow" onClick={() => go("pipeline")}>{L("جزئیات", "Details")}</Btn>}>
              <RunList testid="dash-runs" items={run.stages.map((s, i) => ({
                tone: STAGE_TONE[s.status] || "gray", title: `${num(i + 1)}. ${L(s.fa, s.en)}`,
                sub: s.status === "ok" ? L("بدون مشکل", "no problem") : tv(s.status), right: s.ms != null ? `${num(s.ms, 0)} ms` : "" }))} />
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
              <div className="go"><Btn kind="ghost sm" icon="arrow" onClick={(e) => { e.stopPropagation(); openCase(p.case_id); }}>{L("بررسی", "Review")}</Btn></div>
            </div>
          ))}
          <Btn icon="approvals" onClick={() => go("approvals")} style={{ width: "100%", justifyContent: "center" }}>{L("همه موارد صف تأیید", "Open the approval queue")}</Btn>
        </Card>
      </div>
    </>
  );
}
