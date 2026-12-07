import { useCallback, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import Login from "./Login.jsx";
import { L, api, getLang, num, post, setLang as applyLang, tv } from "./lib.jsx";
import Acceptance from "./ops/Acceptance.jsx";
import Accounts from "./ops/Accounts.jsx";
import Agent from "./ops/Agent.jsx";
import Approvals from "./ops/Approvals.jsx";
import Budget from "./ops/Budget.jsx";
import BudgetOpt from "./ops/BudgetOpt.jsx";
import Brands from "./ops/Brands.jsx";
import Ads from "./ops/Ads.jsx";
import Market from "./ops/Market.jsx";
import Promotions from "./ops/Promotions.jsx";
import Media from "./ops/Media.jsx";
import Cases from "./ops/Cases.jsx";
import Compare from "./ops/Compare.jsx";
import Dashboard from "./ops/Dashboard.jsx";
import Copilot from "./ops/Copilot.jsx";
import Demo from "./ops/Demo.jsx";
import Matching from "./ops/Matching.jsx";
import Pipeline from "./ops/Pipeline.jsx";
import Schematic from "./ops/Schematic.jsx";
import Cells from "./screens/Cells.jsx";
import Domains from "./screens/Domains.jsx";
import Method from "./screens/Method.jsx";
import Results from "./screens/Results.jsx";
import Significance from "./screens/Significance.jsx";
import { Icon, Loading, ToastProvider, useToast } from "./ui.jsx";

// [id, icon, fa, en]
const NAV = [
  ["dashboard", "dashboard", "داشبورد", "Dashboard"],
  ["approvals", "approvals", "صف تأیید", "Approvals"],
  ["cases", "cases", "پرونده‌ها", "Cases"],
  ["pipeline", "pipeline", "زنجیره پردازش", "Pipeline"],
  ["agent", "agent", "عامل هوشمند", "Agent"],
  ["accounts", "accounts", "اکانت‌ها", "Accounts"],
  ["promotions", "promo", "پروموشن‌ها", "Promotions"],
  ["allocation", "budget", "تخصیص بودجه", "Budget allocation"],
  ["media", "media", "برنامه رسانه", "Media plan"],
  ["brands", "scale", "وضعیت برند و بازار", "Brand and market status"],
  ["ads", "eye", "بنرها و کلمات جست‌وجو", "Banners and search words"],
  ["market", "globe", "بازار واقعی", "Real market"],
  ["budget", "results", "فروش و بودجه", "Sales & budget"],
  ["matching", "matching", "تطبیق کالا", "Product matching"],
];
const GROUPS = [
  ["reports", "reports", "گزارش‌ها", "Reports", [
    ["demo", "یک روز کاری نمونه", "A sample working day"],
    ["compare", "عامل هوشمند یا صف ساده؟", "Smart agent or simple queue?"],
    ["acceptance", "آزمون‌های پذیرش", "Acceptance tests"],
  ]],
  ["tl", "transfer", "یادگیری انتقالی", "Transfer learning", [
    ["tl-results", "نتایج", "Results"],
    ["tl-significance", "معنی‌داری آماری", "Significance"],
    ["tl-domains", "دامنه‌ها", "Domains"],
    ["tl-cells", "جزئیات آزمایش‌ها", "Experiment cells"],
    ["tl-method", "روش و محدودیت‌ها", "Method & limits"],
  ]],
];
// The architecture page is not in the manager's menu; it stays reachable by the direct link #architecture.
const HIDDEN = [["architecture", "معماری سامانه", "System architecture", null]];
const ALL = [...NAV.map(([id, , fa, en]) => [id, fa, en, null]), ...HIDDEN,
  ...GROUPS.flatMap(([g, , gfa, gen, items]) => items.map(([id, fa, en]) => [id, fa, en, [gfa, gen]]))];
const routeOf = () => { const h = location.hash.slice(1).split("?")[0].split("/")[0]; return ALL.some(([id]) => id === h) ? h : "dashboard"; };
const caseOf = () => (location.hash.startsWith("#cases/") ? decodeURIComponent(location.hash.slice(7)) : null);

function Shell({ user, onLogout, lang, setLang, theme, setTheme }) {
  const [route, setRoute] = useState(routeOf);
  const [collapsed, setCollapsed] = useState(false);
  const [open, setOpen] = useState(() => ({ reports: routeOf().match(/demo|compare|acceptance/) != null, tl: routeOf().startsWith("tl-") }));
  const [counts, setCounts] = useState(null);
  const [tick, setTick] = useState(0);
  const [focusCase, setFocusCase] = useState(caseOf);
  const [tl, setTl] = useState(null);
  const [retryKey, setRetryKey] = useState(0);
  const notify = useToast();

  useEffect(() => { const f = () => { setRoute(routeOf()); const c = caseOf(); if (c) setFocusCase(c); }; window.addEventListener("hashchange", f); return () => window.removeEventListener("hashchange", f); }, []);
  // a stuck loader asked for a retry: re-mount the current page so it fetches again
  useEffect(() => {
    const f = () => {
      setRetryKey((k) => k + 1);
      if (route.startsWith("tl-")) api("/api/results").then(setTl).catch((e) => notify(e.message, true));
    };
    window.addEventListener("ui-retry", f);
    return () => window.removeEventListener("ui-retry", f);
  }, [route]);
  const go = (id) => { location.hash = id; setRoute(id); };
  const refresh = useCallback(() => { api("/api/ops/counts").then(setCounts).catch(() => {}); setTick((t) => t + 1); }, []);
  useEffect(refresh, [refresh]);
  useEffect(() => { if (route.startsWith("tl-") && !tl) api("/api/results").then(setTl).catch((e) => notify(e.message, true)); }, [route]);

  const openCase = (id) => { setFocusCase(id); location.hash = "cases/" + id; setRoute("cases"); };
  const [cur] = ALL.filter(([id]) => id === route);
  const pending = counts?.pending ?? null;
  const ctx = { notify, refresh, tick, openCase, go, user };

  const reset = async () => {
    if (!window.confirm(L("پایگاه پرونده به وضعیت اولیه (سابقه اکسل + یک اجرای زنجیره) برگردد؟ تصمیم‌های این نشست پاک می‌شوند.",
      "Reset the case store to its initial state (Excel history + one pipeline run)? Decisions made in this session are lost."))) return;
    try { await post("/api/ops/reset"); notify(L("بازنشانی انجام شد", "Reset done")); refresh(); } catch (e) { notify(e.message, true); }
  };

  const item = (id, icon, fa, en, extra) => (
    <button key={id} type="button" className={"nav-item" + (route === id ? " active" : "")} onClick={() => go(id)} title={L(fa, en)}
      aria-current={route === id ? "page" : undefined} data-testid={`nav-${id}`}>
      {icon && <Icon name={icon} />}<span className="lbl">{L(fa, en)}</span>{extra}
    </button>
  );
  const uname = tv(user.name) || user.email;
  const initials = (uname || "?").trim().slice(0, 1).toUpperCase();

  return (
    <div className={"shell" + (collapsed ? " collapsed" : "")}>
      <button type="button" className="skip" onClick={() => document.getElementById("main")?.focus()}>{L("پرش به محتوای صفحه", "Skip to content")}</button>
      <aside className="side">
        <div className="side-head">
          <img src="/brand/active-mark.jpg" alt="Active" />
          <div><div className="t">{L("پنل اکانت‌های ایکامرس", "E-commerce accounts")}</div><div className="v">Active · v2.0</div></div>
        </div>
        <nav aria-label={L("منوی اصلی", "Main menu")}>
          {NAV.map(([id, icon, fa, en]) => item(id, icon, fa, en,
            id === "approvals" && pending ? <span className="count" data-testid="pending-count">{num(pending)}</span> : null))}
          <div className="nav-sep">{L("تحلیل و مستندات", "Analysis & docs")}</div>
          {GROUPS.map(([g, icon, fa, en, items]) => (
            <div key={g}>
              <button type="button" className={"nav-item" + (open[g] ? " open" : "")} onClick={() => setOpen({ ...open, [g]: !open[g] })} title={L(fa, en)}
                aria-expanded={!!open[g]}>
                <Icon name={icon} /><span className="lbl">{L(fa, en)}</span><Icon name="chevron" size={16} className="chev" />
              </button>
              {open[g] && <div className="nav-sub">{items.map(([id, ifa, ien]) => item(id, null, ifa, ien))}</div>}
            </div>
          ))}
        </nav>
        <div className="side-foot">
          <div className="avatar">{user.picture ? <img src={user.picture} alt="" referrerPolicy="no-referrer" /> : initials}</div>
          <div className="who"><b>{uname}</b><span>{user.email}</span></div>
          <button type="button" className="iconbtn" onClick={onLogout} title={L("خروج", "Sign out")} aria-label={L("خروج", "Sign out")} data-testid="logout"><Icon name="logout" /></button>
        </div>
      </aside>

      <div className="main">
        <header className="top">
          <button type="button" className="iconbtn" onClick={() => setCollapsed(!collapsed)} aria-label={L("جمع یا باز کردن منو", "Collapse or expand the menu")} aria-expanded={!collapsed}><Icon name="panel" /></button>
          <span className="vsep" />
          <div className="crumb">
            {cur && cur[3] && <><span>{L(...cur[3])}</span><span className="faint">/</span></>}
            <b>{cur ? L(cur[1], cur[2]) : ""}</b>
          </div>
          <button type="button" className="langbtn" onClick={() => setLang(lang === "fa" ? "en" : "fa")} aria-label={lang === "fa" ? "Switch to English" : "تغییر زبان به فارسی"} data-testid="lang-toggle">
            <Icon name="globe" size={15} />{lang === "fa" ? "EN" : "فا"}
          </button>
          <button type="button" className="iconbtn" onClick={() => setTheme(theme === "dark" ? "light" : "dark")} title={L("تغییر پوسته", "Toggle theme")} aria-label={L("تغییر پوسته", "Toggle theme")}>
            <Icon name={theme === "dark" ? "sun" : "moon"} />
          </button>
          <button type="button" className="iconbtn" onClick={() => go("approvals")} title={L("در انتظار تأیید", "Pending approvals")} aria-label={L("در انتظار تأیید", "Pending approvals")}>
            <Icon name="bell" />{pending > 0 && <span className="dot" />}
          </button>
          <button type="button" className="iconbtn" onClick={reset} title={L("بازنشانی داده نمایشی", "Reset demo data")} aria-label={L("بازنشانی داده نمایشی", "Reset demo data")}><Icon name="refresh" /></button>
        </header>
        <div className="content" id="main" tabIndex={-1} key={retryKey}>
          {route === "dashboard" && <Dashboard {...ctx} />}
          {route === "approvals" && <Approvals {...ctx} />}
          {route === "cases" && <Cases key={focusCase || "x"} initial={focusCase} {...ctx} />}
          {route === "pipeline" && <Pipeline {...ctx} />}
          {route === "agent" && <Agent {...ctx} />}
          {route === "accounts" && <Accounts {...ctx} />}
          {route === "budget" && <Budget {...ctx} />}
          {route === "promotions" && <Promotions {...ctx} />}
          {route === "allocation" && <BudgetOpt {...ctx} />}
          {route === "brands" && <Brands {...ctx} />}
          {route === "ads" && <Ads {...ctx} />}
          {route === "market" && <Market {...ctx} />}
          {route === "media" && <Media {...ctx} />}
          {route === "matching" && <Matching {...ctx} />}
          {route === "demo" && <Demo {...ctx} />}
          {route === "compare" && <Compare {...ctx} />}
          {route === "acceptance" && <Acceptance {...ctx} />}
          {route === "architecture" && <Schematic />}
          {route.startsWith("tl-") && !tl && <Loading />}
          {tl && route === "tl-results" && <Results data={tl} />}
          {tl && route === "tl-significance" && <Significance data={tl} />}
          {route === "tl-domains" && <Domains />}
          {tl && route === "tl-cells" && <Cells data={tl} />}
          {tl && route === "tl-method" && <Method data={tl} onRerun={() => api("/api/results").then(setTl)} />}
        </div>
      </div>
      <Copilot route={route} go={go} />
    </div>
  );
}

function App() {
  const [user, setUser] = useState(undefined);
  const [lang, setLangS] = useState(getLang());
  const [theme, setThemeS] = useState(() => document.documentElement.dataset.theme || "dark");
  const setLang = (l) => { applyLang(l); setLangS(l); };
  const setTheme = (t) => { document.documentElement.dataset.theme = t; try { localStorage.setItem("theme", t); } catch (_) { /* */ } setThemeS(t); };

  useEffect(() => { api("/api/auth/me").then(setUser).catch(() => setUser(null)); }, []);
  useEffect(() => { const f = () => setUser(null); window.addEventListener("unauthenticated", f); return () => window.removeEventListener("unauthenticated", f); }, []);
  useEffect(() => { document.title = L("Active · پنل مدیریت اکانت‌های ایکامرس", "Active · E-commerce accounts panel"); }, [lang]);

  const logout = async () => { try { await post("/api/auth/logout"); } catch (_) { /* */ } setUser(null); };
  if (user === undefined) return <Loading />;
  const p = { lang, setLang, theme, setTheme };
  // key={lang} re-renders every screen in the new language and direction
  return (
    <ToastProvider key={lang}>
      {user ? <Shell user={user} onLogout={logout} {...p} /> : <Login onLogin={setUser} {...p} />}
    </ToastProvider>
  );
}

createRoot(document.getElementById("root")).render(<App />);
