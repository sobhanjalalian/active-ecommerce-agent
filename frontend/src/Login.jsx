import { useEffect, useRef, useState } from "react";
import { L, api, getLang, post } from "./lib.jsx";
import { GoogleG, Icon } from "./ui.jsx";

const ERR = {
  invalid_credentials: ["ایمیل یا رمز عبور درست نیست.", "Incorrect email or password."],
  too_many_attempts: ["تلاش‌های ناموفق زیاد بود. یک دقیقه دیگر دوباره امتحان کنید.", "Too many failed attempts. Try again in a minute."],
  google_disabled: ["ورود با گوگل روی این سرور فعال نشده است.", "Google sign-in is not enabled on this server."],
  google_invalid_token: ["تأیید حساب گوگل ناموفق بود. دوباره امتحان کنید.", "Google could not verify the sign-in. Please try again."],
  google_unverified_email: ["ایمیل این حساب گوگل تأییدنشده است.", "This Google account's email is not verified."],
  google_library_missing: ["کتابخانه google-auth روی سرور نصب نیست.", "The google-auth library is not installed on the server."],
  not_a_manager: ["این حساب گوگل دسترسی مدیر ندارد.", "This Google account does not have manager access."],
};
const errText = (code) => (ERR[code] ? L(...ERR[code]) : code);

function loadGsi() {
  return new Promise((resolve, reject) => {
    if (window.google?.accounts?.id) return resolve();
    const s = document.createElement("script");
    s.src = "https://accounts.google.com/gsi/client";
    s.async = true;
    s.onload = resolve;
    s.onerror = reject;
    document.head.appendChild(s);
  });
}

export default function Login({ onLogin, lang, setLang, theme, setTheme }) {
  const [cfg, setCfg] = useState(null);
  const [email, setEmail] = useState("");
  const [pw, setPw] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const [gsiReady, setGsiReady] = useState(false);
  const gsiRef = useRef(null);

  useEffect(() => { api("/api/auth/config").then(setCfg).catch(() => setCfg({})); }, []);

  useEffect(() => {
    if (!cfg?.google_client_id) return;
    loadGsi().then(() => {
      window.google.accounts.id.initialize({
        client_id: cfg.google_client_id,
        callback: async (resp) => {
          setErr(null); setBusy(true);
          try { const r = await post("/api/auth/google", { credential: resp.credential }); onLogin(r.user); }
          catch (e) { setErr(e.message); }
          setBusy(false);
        },
      });
      if (gsiRef.current) {
        gsiRef.current.innerHTML = "";
        window.google.accounts.id.renderButton(gsiRef.current, {
          theme: theme === "dark" ? "filled_black" : "outline", size: "large", shape: "rectangular",
          text: "signin_with", width: 380, locale: getLang(),
        });
        setGsiReady(true);
      }
    }).catch(() => setGsiReady(false));
  }, [cfg, lang, theme]);

  const submit = async (e) => {
    e.preventDefault();
    setErr(null); setBusy(true);
    try { const r = await post("/api/auth/login", { email, password: pw }); onLogin(r.user); }
    catch (e2) { setErr(e2.message); }
    setBusy(false);
  };

  return (
    <div className="login">
      <aside className="login-brand">
        <svg className="swoosh" viewBox="0 0 1200 120" preserveAspectRatio="none" aria-hidden="true">
          <path d="M0 90 C 300 20, 700 20, 1200 70" stroke="#e3262f" strokeWidth="10" fill="none" opacity=".85" />
          <path d="M0 104 C 320 40, 720 40, 1200 86" stroke="#ffffff" strokeWidth="5" fill="none" opacity=".55" />
        </svg>
        <div />
        <div className="mark-wrap">
          <img className="mark" src="/brand/active-logo.png" alt="Active" />
          <div>
            <h1>{L("پنل مدیریت یکپارچه اکانت‌های فروش آنلاین", "Unified e-commerce accounts panel")}</h1>
            <p style={{ marginTop: 10 }}>
              {L("فروش، تخفیف، موجودی و رسانه دیجی‌کالا، اکالا و اسنپ‌مارکت در یک نما؛ هر اقدام فقط پس از تأیید شما.",
                "Sales, discounts, stock and media for Digikala, Okala and Snapp Market in one view. Nothing is executed without your approval.")}
            </p>
          </div>
          <div className="dots"><i /><i /><i /></div>
        </div>
        <div className="foot">© Active · {L("ویژه مدیر ایکامرس", "For the e-commerce manager")}</div>
      </aside>

      <main className="login-form">
        <div className="tools">
          <button className="langbtn" onClick={() => setLang(lang === "fa" ? "en" : "fa")} data-testid="lang-toggle">
            <Icon name="globe" size={15} />{lang === "fa" ? "English" : "فارسی"}
          </button>
          <button className="iconbtn" onClick={() => setTheme(theme === "dark" ? "light" : "dark")} aria-label="theme">
            <Icon name={theme === "dark" ? "sun" : "moon"} />
          </button>
        </div>
        <div className="login-card">
          <img className="logo-sm" src="/brand/active-logo.png" alt="Active" />
          <h2>{L("ورود به پنل مدیریت", "Sign in to the manager panel")}</h2>
          <p className="lead">{L("با حساب گوگل سازمانی یا ایمیل و رمز عبور وارد شوید.", "Use your organisation's Google account or your email and password.")}</p>

          {cfg?.google_client_id ? (
            <>
              <div id="gsi-btn" ref={gsiRef} data-testid="google-btn" />
              {!gsiReady && <button className="gbtn" disabled><GoogleG />{L("در حال آماده‌سازی ورود با گوگل…", "Preparing Google sign-in…")}</button>}
            </>
          ) : (
            <button className="gbtn" disabled data-testid="google-btn"
              title={L("برای فعال‌سازی، GOOGLE_CLIENT_ID را در فایل .env تنظیم کنید", "Set GOOGLE_CLIENT_ID in .env to enable")}>
              <GoogleG />{L("ورود با حساب گوگل", "Sign in with Google")}
            </button>
          )}
          {cfg && !cfg.google_client_id && (
            <div className="faint" style={{ fontSize: 12, marginTop: 6, textAlign: "center" }}>
              {L("ورود با گوگل پس از تنظیم شناسه کلاینت گوگل فعال می‌شود.", "Google sign-in turns on once a Google client ID is configured.")}
            </div>
          )}

          <div className="or">{L("یا", "or")}</div>

          <form onSubmit={submit}>
            {err && <div className="form-err" data-testid="login-error">{errText(err)}</div>}
            <div className="field">
              <label htmlFor="email">{L("ایمیل", "Email")}</label>
              <div className="input">
                <Icon name="mail" size={16} />
                <input id="email" type="email" autoComplete="username" required value={email}
                  onChange={(e) => setEmail(e.target.value)} placeholder="name@company.com" />
              </div>
            </div>
            <div className="field">
              <label htmlFor="pw">{L("رمز عبور", "Password")}</label>
              <div className="input">
                <Icon name="lock" size={16} />
                <input id="pw" type={show ? "text" : "password"} autoComplete="current-password" required value={pw}
                  onChange={(e) => setPw(e.target.value)} />
                <button type="button" className="toggle" onClick={() => setShow(!show)} aria-label="show password"><Icon name="eye" size={16} /></button>
              </div>
            </div>
            <button className="submit" disabled={busy} data-testid="login-submit">{busy ? L("در حال ورود…", "Signing in…") : L("ورود", "Sign in")}</button>
          </form>

          {cfg?.demo_hint && (
            <div className="hint-box">
              {L("حالت نمایشی: ", "Demo mode: ")}<span className="ltr">{cfg.demo_email}</span>
              {" · "}<span className="ltr">Active@1405</span>
              <br />{L("پیش از استفاده واقعی، رمز را در فایل .env عوض کنید.", "Change the password in .env before real use.")}
            </div>
          )}
          <div className="legal">{L("دسترسی فقط برای مدیر ایکامرس اکتیو", "Access restricted to Active's e-commerce manager")}</div>
        </div>
      </main>
    </div>
  );
}
