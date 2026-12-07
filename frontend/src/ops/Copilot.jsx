import { useEffect, useRef, useState } from "react";
import { L, latin, post } from "../lib.jsx";
import { Icon } from "../ui.jsx";

// The manager copilot: a small chat panel. It only reads. Answers are shown as plain text (never as HTML),
// every answer lists its evidence, counter-evidence, missing data and the tools that were called.

const STATUS = {
  DATA_OK: ["cp-ok", "داده‌ی کافی", "Enough data"],
  PARTIAL: ["cp-warn", "داده‌ی ناقص", "Partial data"],
  INSUFFICIENT_DATA: ["cp-bad", "داده‌ی کافی نیست", "Not enough data"],
  SIMULATED: ["cp-sim", "شبیه‌سازی", "Simulation"],
  OUT_OF_SCOPE: ["cp-off", "خارج از توان من", "Outside what I do"],
};

const SUGGEST = {
  default: [["سلامت داده‌ها چطور است؟", "How healthy is the data?"], ["پیشنهادهای در انتظار تأیید کدام‌اند؟", "Which suggestions wait for my decision?"], ["چه کارهایی می‌توانی انجام بدهی؟", "What can you do?"]],
  promotions: [["چند تخفیف بالاتر از سقف مصوب داریم؟", "How many discounts are above the limit?"], ["تخفیف‌های دیجی‌کالا چطور است؟", "How are the Digikala discounts?"]],
  allocation: [["آخرین اجرای تخصیص بودجه چه شد؟", "What was the last budget run?"], ["اگر بودجه ۹ میلیون تومان شود چطور تقسیم می‌شود؟", "If the budget is 9 million, how is it split?"]],
  media: [["ROAS چقدر است؟", "What is the ROAS?"], ["جایگاه بنرهای ما چطور است؟", "How are our banner places?"]],
  ads: [["رتبه ما در دیجی‌کالا چطور است؟", "What is our rank on Digikala?"], ["جایگاه بنرهای ما چطور است؟", "How are our banner places?"]],
  approvals: [["پیشنهادهای در انتظار تأیید کدام‌اند؟", "Which suggestions wait for my decision?"], ["آخرین رویدادهای حسابرسی چه بود؟", "What are the latest audit events?"]],
  matching: [["وضعیت تطبیق کالا چطور است؟", "How is product matching?"]],
  cases: [["چند پرونده باز داریم؟", "How many cases are open?"]],
};

// Persian text with a Latin token inside it (REC-0123, ROAS, SKU-9) is reordered by the bidi algorithm: "REC-…)" ends up
// scrambled. Every Latin run is isolated, and every line gets the page direction, so the order stays as written.
const LATIN = /([A-Za-z][A-Za-z0-9_.:/\-…]*)/g;
const isolate = (t) => t.split(LATIN).map((p, i) => (i % 2 ? <bdi key={i} dir="ltr" className="cp-ltr">{p}</bdi> : p));

function Rich({ text }) {
  const dir = L("rtl", "ltr");
  return String(text ?? "").split("\n").map((ln, i) => {
    if (!ln.trim()) return <div key={i} className="cp-gap" />;
    const bullet = /^\s*[-•]\s+/.test(ln);
    return <div key={i} dir={dir} className={"cp-line" + (bullet ? " cp-bul" : "")}>{isolate(bullet ? ln.replace(/^\s*[-•]\s+/, "") : ln)}</div>;
  });
}

function Orb({ size = 32, calm }) {
  return <span className={"cp-orb" + (calm ? " calm" : "")} style={{ "--s": size + "px" }} aria-hidden="true" />;
}

// ---- project status tree: area -> item. Every line is read by the server from the system (GET /api/copilot/status);
// nothing here is typed in. A dot shows how much to trust a line; a click opens the page where that data lives.
const AREA_EN = { media_budget: "Media & budget", market: "Market & rivals", promo_stock: "Discounts & stock", operations: "Operations" };
const ITEM_EN = { budget_runs: "Budget allocation", media_kpi: "Ad performance", placements: "Banner places", keyword_rank: "Keyword rank",
  promotions: "Discounts", availability: "Stock", matching_summary: "Product matching", pending_recommendations: "Waiting for approval",
  cases_summary: "Cases", data_health: "Data intake" };
const AREA_OF_ROUTE = { allocation: "media_budget", media: "media_budget", ads: "media_budget", budget: "media_budget", brands: "market", market: "market",
  promotions: "promo_stock", matching: "promo_stock", dashboard: "operations", approvals: "operations", cases: "operations", pipeline: "operations",
  agent: "operations", accounts: "operations" };

function useStatusTree(active) {
  const [st, setSt] = useState({ state: "idle", data: null });
  const load = async () => {
    setSt((s) => ({ ...s, state: "loading" }));
    try {
      const r = await fetch("/api/copilot/status", { credentials: "same-origin" });
      if (!r.ok) throw new Error(String(r.status));
      setSt({ state: "ready", data: latin(await r.json()) });
    } catch (_) { setSt({ state: "error", data: null }); }
  };
  useEffect(() => { if (active) load(); }, [active]);       // fetched when the panel opens, again on request
  return [st, load];
}

function StatusTree({ st, reload, route, go, folded, onFold, onPick }) {
  const here = AREA_OF_ROUTE[route];
  const [open, setOpen] = useState({});
  const isOpen = (id) => !!open[id];                          // folded to start with; the area you are in is marked with a dot
  const body = () => {
    if (st.state === "error") return (
      <div className="cp-tree-msg">{L("وضعیت پروژه خوانده نشد.", "The project status could not be read.")}{" "}
        <button type="button" className="cp-link" onClick={reload}>{L("تلاش دوباره", "Try again")}</button></div>);
    if (!st.data) return <div className="cp-tree-skel" aria-hidden="true"><i /><i /><i /></div>;
    return (
      <ul className="cp-tree" role="tree">
        {st.data.groups.map((g) => {
          const stg = STATUS[g.status] || STATUS.OUT_OF_SCOPE;
          return (
            <li key={g.id} role="treeitem" aria-expanded={isOpen(g.id)} className={"cp-area" + (g.id === here ? " here" : "")}>
              <button type="button" className="cp-area-h" onClick={() => setOpen({ ...open, [g.id]: !isOpen(g.id) })}>
                <Icon name="chevron" size={13} className={"cp-chev" + (isOpen(g.id) ? " on" : "")} />
                <span className="cp-area-t">{L(g.title, AREA_EN[g.id] || g.title)}</span>
                <span className={"cp-dot " + stg[0]} title={L(stg[1], stg[2])}><span className="sr">{L(stg[1], stg[2])}</span></span>
              </button>
              {isOpen(g.id) && (
                <ul role="group" className="cp-branch">
                  {g.items.map((it) => {
                    const s = STATUS[it.status] || STATUS.OUT_OF_SCOPE;
                    const inner = (
                      <>
                        <span className={"cp-dot " + s[0]} title={L(s[1], s[2])}><span className="sr">{L(s[1], s[2])}</span></span>
                        <span className="cp-leaf-b">
                          <b>{L(it.label, ITEM_EN[it.tool] || it.label)}</b>
                          <span className="cp-leaf-t">{it.text}</span>
                          {it.note && <span className="cp-leaf-n">{it.note}</span>}
                        </span>
                      </>);
                    return (
                      <li key={it.tool} role="treeitem" className="cp-leaf">
                        {it.route ? <button type="button" className="cp-leaf-btn" onClick={() => { go(it.route); onPick?.(); }}>{inner}</button>
                          : <div className="cp-leaf-btn static">{inner}</div>}
                      </li>);
                  })}
                </ul>)}
            </li>);
        })}
      </ul>);
  };
  return (
    <div className="cp-status">
      <button type="button" className="cp-status-h" onClick={onFold} aria-expanded={!folded}>
        <Icon name="chevron" size={14} className={"cp-chev" + (folded ? "" : " on")} />
        <b>{L("وضعیت پروژه", "Project status")}</b>
        <span className="cp-faint">{L("از داده‌ی همین سامانه", "read from this system")}</span>
      </button>
      {!folded && body()}
      {!folded && st.data?.as_of && <div className="cp-faint cp-asof">{L("زمان داده:", "Data time:")} {st.data.as_of}</div>}
    </div>
  );
}

function Section({ title, items, render }) {
  const [open, setOpen] = useState(false);
  if (!items || !items.length) return null;
  return (
    <div className="cp-sec">
      <button type="button" className="cp-sec-h" onClick={() => setOpen(!open)} aria-expanded={open}>
        <span>{title} <span className="cp-count">{items.length}</span></span><Icon name="chevron" size={14} className={open ? "cp-rot" : ""} />
      </button>
      {open && <ul className="cp-list">{items.map((x, i) => <li key={i}>{render(x)}</li>)}</ul>}
    </div>
  );
}

// Copies the answer's short summary so the manager can paste it into the official decision note. It only copies; it decides nothing.
function CopyNote({ text }) {
  const [done, setDone] = useState(false);
  const copy = async () => {
    try { await navigator.clipboard.writeText(text); }
    catch (_) {
      const t = document.createElement("textarea"); t.value = text; t.style.position = "fixed"; t.style.opacity = "0";
      document.body.appendChild(t); t.select(); try { document.execCommand("copy"); } catch (_e) { /* the manager can still select the text */ } t.remove();
    }
    setDone(true); setTimeout(() => setDone(false), 1800);
  };
  return <button type="button" className="btn sm" onClick={copy} data-testid="cp-copy-note">{done ? L("کپی شد", "Copied") : L("کپی برای یادداشت تصمیم", "Copy for the decision note")}</button>;
}

function Answer({ a, go, last }) {
  const st = STATUS[a.status] || STATUS.OUT_OF_SCOPE;
  return (
    <div className="cp-msg cp-bot" data-testid="cp-answer" data-last={last ? "1" : undefined}>
      <div className="cp-meta">
        <span className={"cp-chip " + st[0]}>{L(st[1], st[2])}</span>
        {a.as_of && <span className="cp-faint">{L("تا", "as of")} {String(a.as_of)}</span>}
      </div>
      <div className="cp-text"><Rich text={a.answer} /></div>
      <Section title={L("شاهدها", "Evidence")} items={a.evidence} render={(e) => (
        <><span dir="auto">{e.summary}</span> <code className="cp-code" title={e.source + " · " + e.record_id}>{e.content_hash}</code>
          {e.untrusted_text && <span className="cp-faint"> · {L("متن بیرونی", "outside text")}</span>}</>)} />
      <Section title={L("شاهد نقض", "Counter-evidence")} items={a.counter_evidence} render={(e) => <span>{e.summary}</span>} />
      <Section title={L("داده‌ی کم‌شده", "Missing data")} items={a.missing_data} render={(m) => <span>{typeof m === "string" ? m : JSON.stringify(m)}</span>} />
      <Section title={L("ابزارهای استفاده‌شده", "Tools used")} items={a.tools_used} render={(t) => <code className="cp-code">{t.name} · {t.ms} ms</code>} />
      {a.warnings?.length > 0 && <div className="cp-warnbox">{a.warnings.join(" · ")}</div>}
      {(a.links?.length > 0 || a.decision_note) && (
        <div className="cp-links">{(a.links || []).map((l, i) => (
          <button key={i} type="button" className="btn sm" onClick={() => go(l.route)}>{l.label}</button>))}
          {a.decision_note && <CopyNote text={a.decision_note} />}</div>)}
    </div>
  );
}

export default function Copilot({ route, go }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [log, setLog] = useState([]);       // {role:"me"|"bot"|"err", text|data}
  const [folded, setFolded] = useState(false);
  const [tree, reloadTree] = useStatusTree(open);
  const body = useRef(null);
  const input = useRef(null);
  const sug = SUGGEST[route] || SUGGEST.default;

  // a new answer is read from its first line; the question you just sent and the typing dots stay at the bottom
  useEffect(() => {
    const el = body.current; if (!el) return;
    const last = log[log.length - 1];
    if (last && last.role === "bot" && !busy) el.querySelector("[data-last]")?.scrollIntoView?.({ block: "start" });
    else el.scrollTop = el.scrollHeight;
  }, [log, open, busy]);
  useEffect(() => { if (open) input.current?.focus?.(); }, [open]);
  useEffect(() => {
    if (!open) return undefined;
    const esc = (e) => { if (e.key === "Escape") setOpen(false); };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [open]);

  const ask = async (text) => {
    const t = (text ?? q).trim();
    if (!t || busy) return;
    setQ(""); setBusy(true); setFolded(true);
    setLog((l) => [...l, { role: "me", text: t }]);
    try {
      const a = await post("/api/copilot/ask", { question: t.slice(0, 500), context: { page: route } });
      setLog((l) => [...l, { role: "bot", data: a }]);
    } catch (e) {
      const msg = e.status === 429 ? L("سؤال‌ها زیاد است؛ کمی صبر کنید و دوباره بپرسید.", "Too many questions; wait a little and ask again.")
        : e.status === 401 ? L("نشست تمام شده؛ دوباره وارد شوید.", "Your session ended; sign in again.")
        : L("پاسخ گرفته نشد. دوباره تلاش کنید.", "No answer. Please try again.");
      setLog((l) => [...l, { role: "err", text: msg }]);
    } finally { setBusy(false); }
  };

  if (!open) {
    return (
      <button type="button" className="cp-fab" onClick={() => setOpen(true)} aria-label={L("باز کردن دستیار مدیر", "Open the manager assistant")} data-testid="cp-open">
        <Orb size={30} /><span>{L("دستیار", "Assistant")}</span>
      </button>
    );
  }
  const fresh = log.length === 0;
  return (
    <section className="cp-panel" aria-label={L("دستیار مدیر Active", "Active manager assistant")} data-testid="cp-panel">
      <header className="cp-head">
        <Orb size={34} calm />
        <div className="cp-title"><b>{L("دستیار مدیر Active", "Active manager assistant")}</b>
          <div className="cp-faint">{L("فقط می‌خوانم؛ چیزی را تأیید یا رد نمی‌کنم.", "Read-only: I never approve or reject.")}</div></div>
        <button type="button" className="cp-x" onClick={() => setOpen(false)} aria-label={L("بستن", "Close")}>
          <svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true"><path d="M2 2l10 10M12 2L2 12" /></svg>
        </button>
      </header>
      <div className="cp-body" aria-live="polite" ref={body}>
        {fresh && (
          <div className="cp-hello">
            <Orb size={54} />
            <h2>{L("چه کمکی از دستم برمی‌آید؟", "How can I help?")}</h2>
            <p>{L("درباره‌ی داده‌های همین پنل بپرسید؛ من فقط می‌خوانم و جواب را با شاهد می‌دهم.", "Ask about the data in this panel. I only read, and I show my evidence.")}</p>
          </div>)}
        <StatusTree st={tree} reload={reloadTree} route={route} go={go} folded={folded} onFold={() => setFolded(!folded)}
          onPick={() => { if (typeof window !== "undefined" && window.innerWidth <= 640) setOpen(false); }} />
        {fresh && <div className="cp-ideas">{sug.map(([fa, en]) => (
          <button key={fa} type="button" className="cp-idea" disabled={busy} onClick={() => ask(fa)}>{L(fa, en)}</button>))}</div>}
        {log.map((m, i) => m.role === "bot" ? <Answer key={i} a={m.data} go={go} last={i === log.length - 1} />
          : <div key={i} className={"cp-msg " + (m.role === "me" ? "cp-me" : "cp-err")}>{m.text}</div>)}
        {busy && <div className="cp-msg cp-bot cp-typing" aria-label={L("در حال پاسخ", "Answering")}><i /><i /><i /></div>}
      </div>
      {!fresh && <div className="cp-sug">{sug.map(([fa, en]) => (
        <button key={fa} type="button" className="cp-pill" disabled={busy} onClick={() => ask(fa)}>{L(fa, en)}</button>))}</div>}
      <form className="cp-form" onSubmit={(e) => { e.preventDefault(); ask(); }}>
        <input ref={input} className="cp-input" value={q} maxLength={500} onChange={(e) => setQ(e.target.value)} placeholder={L("سؤال بنویسید…", "Type a question…")}
          aria-label={L("سؤال", "Question")} data-testid="cp-input" />
        <button type="submit" className="cp-send" disabled={busy || !q.trim()} data-testid="cp-send" aria-label={L("پرسیدن", "Ask")}>
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M8 13V3M3.5 7.5L8 3l4.5 4.5" /></svg>
        </button>
      </form>
    </section>
  );
}
