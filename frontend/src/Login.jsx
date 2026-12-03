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

// Quiet network of drifting points behind the card. Static when the system asks for less motion.
// a soft light that follows the mouse (desktop only; off for reduced motion and touch screens)
function CursorGlow() {
  const ref = useRef(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || window.matchMedia("(prefers-reduced-motion: reduce)").matches || !window.matchMedia("(pointer: fine)").matches) return;
    let raf = 0, x = 0, y = 0;
    const draw = () => { raf = 0; el.style.transform = `translate(${x}px, ${y}px)`; el.style.opacity = "1"; };
    const move = (e) => { x = e.clientX; y = e.clientY; if (!raf) raf = requestAnimationFrame(draw); };
    const leave = () => { el.style.opacity = "0"; };
    window.addEventListener("mousemove", move, { passive: true });
    document.addEventListener("mouseleave", leave);
    return () => { window.removeEventListener("mousemove", move); document.removeEventListener("mouseleave", leave); if (raf) cancelAnimationFrame(raf); };
  }, []);
  return <div ref={ref} className="login-glow" aria-hidden="true" />;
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
          theme: "filled_black", size: "large", shape: "rectangular",
          text: "signin_with", width: 348, locale: getLang(),
        });
        setGsiReady(true);
      }
    }).catch(() => setGsiReady(false));
  }, [cfg, lang]);

  const submit = async (e) => {
    e.preventDefault();
    setErr(null); setBusy(true);
    try { const r = await post("/api/auth/login", { email, password: pw }); onLogin(r.user); }
    catch (e2) { setErr(e2.message); }
    setBusy(false);
  };

  return (
    <div className="login">
      <CursorGlow />
      <div className="login-tools">
        <button type="button" className="langbtn" onClick={() => setLang(lang === "fa" ? "en" : "fa")} data-testid="lang-toggle">
          <Icon name="globe" size={15} />{lang === "fa" ? "English" : "فارسی"}
        </button>
      </div>
      <main className="login-form">
        <div className="login-card">
          <div className="login-logo"><img src="/brand/active-logo.png" alt="Active" /></div>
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
            {err && <div className="form-err" role="alert" data-testid="login-error">{errText(err)}</div>}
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
                <button type="button" className="toggle" onClick={() => setShow(!show)} aria-label={L("نمایش رمز عبور", "Show password")} aria-pressed={show}><Icon name="eye" size={16} /></button>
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
        <p className="login-foot">© Active · {L("ویژه مدیر ایکامرس", "For the e-commerce manager")}</p>
      </main>
    </div>
  );
}
