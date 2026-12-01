"""UI gate: numbers shown in the browser equal the backend, and the manager-only approval flow behaves as the brief requires.

Needs: pip install playwright && playwright install chromium ; the app running on :8000 (or APP_URL)
Usage: python scripts/check_ui.py [--screens out_dir]
Login: ACTIVE_ADMIN_EMAIL / ACTIVE_ADMIN_PASSWORD (defaults: admin@active.local / Active@1405)
WARNING: resets the demo case store (same as the reset button in the app).
"""
import http.cookiejar
import json
import os
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FA = str.maketrans("۰۱۲۳۴۵۶۷۸۹٫−٬", "0123456789.-,")
URL = os.environ.get("APP_URL", "http://localhost:8000")
EMAIL = os.environ.get("ACTIVE_ADMIN_EMAIL", "admin@active.local")
PASSWORD = os.environ.get("ACTIVE_ADMIN_PASSWORD", "Active@1405")

_jar = http.cookiejar.CookieJar()
_http = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(_jar))


def parse(text: str) -> float:
    t = text.translate(FA)
    for ch in "٪%+⁦⁩,":
        t = t.replace(ch, "")
    return float(t.strip())


def call(path, body=None):
    req = urllib.request.Request(URL + path, data=None if body is None else json.dumps(body).encode(),
                                 method="GET" if body is None else "POST", headers={"Content-Type": "application/json"})
    with _http.open(req) as r:
        return json.loads(r.read())


def main():
    res = json.loads((ROOT / "results" / "results.json").read_text(encoding="utf-8"))
    out = Path(sys.argv[sys.argv.index("--screens") + 1]) if "--screens" in sys.argv else None
    if out:
        out.mkdir(parents=True, exist_ok=True)
    checked, bad = 0, []

    def check(cond, what):
        nonlocal checked
        checked += 1
        if not cond:
            bad.append(what)

    def shot(page, name):
        if out:
            page.screenshot(path=str(out / f"{name}.png"), full_page=True)

    # the API refuses everything without a session
    try:
        call("/api/ops/counts")
        check(False, "API answered without a session")
    except urllib.error.HTTPError as e:
        check(e.code == 401, ("no-session status", e.code))
    call("/api/auth/login", {"email": EMAIL, "password": PASSWORD})
    call("/api/ops/reset", {})

    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        ctx.add_init_script("if(!localStorage.getItem('lang')){localStorage.setItem('lang','fa');localStorage.setItem('theme','light')}")
        page = ctx.new_page()

        # ---------------- login
        page.goto(URL)
        page.wait_for_selector('[data-testid="login-submit"]')
        shot(page, "01_login_fa")
        page.fill("#email", EMAIL)
        page.fill("#pw", "wrong-password")
        page.get_by_test_id("login-submit").click()
        page.wait_for_selector('[data-testid="login-error"]')
        check(page.url.endswith("/") or "#" not in page.url, "wrong password let the user in")
        page.fill("#pw", PASSWORD)
        page.get_by_test_id("login-submit").click()
        page.wait_for_selector('[data-testid="dash-sales"]')

        # ---------------- dashboard
        dash = call("/api/ops/dashboard")
        check(parse(page.get_by_test_id("dash-sales").inner_text()) == sum(a["sales_to_date"] for a in dash["overview"]["accounts"]), "dashboard sales")
        check(int(parse(page.get_by_test_id("pending-count").inner_text())) == call("/api/ops/counts")["pending"], "pending badge")
        shot(page, "02_dashboard_fa")

        # ---------------- pipeline: the agent is stage 6, the run is idempotent
        page.goto(URL + "/#pipeline")
        page.wait_for_selector('[data-testid="stage-agent"]')
        before = call("/api/ops/counts")
        page.get_by_test_id("run-pipeline").click()
        page.wait_for_selector('[data-testid="toast"]')
        page.wait_for_timeout(600)
        after = call("/api/ops/counts")
        check(after["drafts"] == before["drafts"] and after["events"] == before["events"], ("re-run duplicated work", before, after))
        last = call("/api/ops/pipeline/runs")[0]
        check([s["id"] for s in last["stages"]][5] == "agent" and last["status"] == "waiting_approval", ("pipeline", last["status"]))
        shot(page, "03_pipeline_fa")

        # failure drill: stop at monitoring -> later stages skipped
        page.get_by_test_id("fail-stage").select_option("monitor")
        page.get_by_test_id("run-pipeline").click()
        page.wait_for_timeout(1200)
        failed = call("/api/ops/pipeline/runs")[0]
        check(failed["status"] == "failed" and all(s["status"] == "skipped" for s in failed["stages"][4:]), ("failure drill", failed["status"]))
        page.get_by_test_id("fail-stage").select_option("")

        # ---------------- agent page
        page.goto(URL + "/#agent")
        page.wait_for_selector('[data-testid="agent-results"]')
        check(page.locator('[data-testid="agent-results"] tbody tr').count() == len(call("/api/ops/agent/last")["results"]), "agent rows")
        shot(page, "04_agent_fa")

        # ---------------- approval queue: approve CASE-007 (Okala discount above cap)
        page.goto(URL + "/#approvals")
        page.wait_for_selector('[data-testid="approvals-table"]')
        shot(page, "05_approvals_fa")
        refs = call("/api/ops/counts")["referrals"]
        page.locator('[data-testid="appr-CASE-007"] [data-testid="approve"]').click()
        page.wait_for_timeout(1200)
        check(call("/api/ops/counts")["referrals"] == refs + 1, "approval did not create a referral")
        approved = call("/api/ops/cases/CASE-007")["drafts"][-1]
        check(str(approved["decided_by"]).startswith("مدیر ایکامرس (") and EMAIL in approved["decided_by"], ("decided_by", approved["decided_by"]))
        # reject the next one: no referral
        refs = call("/api/ops/counts")["referrals"]
        page.locator('[data-testid="approvals-table"] [data-testid="reject"]').first.click()
        page.get_by_test_id("reject-confirm").click()
        page.wait_for_timeout(1000)
        check(call("/api/ops/counts")["referrals"] == refs, "rejection created a referral")

        # ---------------- cases: closing without resolution evidence is refused
        page.goto(URL + "/#cases/CASE-007")
        page.wait_for_selector('[data-testid="case-detail"] >> text=CASE-007')
        page.get_by_test_id("close-case").click()
        page.wait_for_timeout(800)
        check(call("/api/ops/cases/CASE-007")["status"] != "بسته", "closed without resolution evidence")
        shot(page, "06_case_detail_fa")

        # ---------------- accounts
        page.goto(URL + "/#accounts")
        page.wait_for_selector('[data-testid="acc-ACC-OKALA"]')
        for a in call("/api/ops/overview")["accounts"]:
            shown = parse(page.get_by_test_id(f"real-{a['account_id']}").inner_text())
            check(abs(shown - round(a["realization"] * 100, 1)) < 1e-9, ("realization", a["account_id"], shown))
        shot(page, "07_accounts_fa")

        # ---------------- reports
        page.goto(URL + "/#demo")
        page.get_by_test_id("run-main").click()
        page.wait_for_selector('[data-testid="scenario-main"]')
        page.get_by_test_id("run-error").click()
        page.wait_for_selector('[data-testid="scenario-error"]')
        txt = page.get_by_test_id("scenario-main").inner_text() + page.get_by_test_id("scenario-error").inner_text()
        check("رد" not in [x.strip() for x in txt.split("\n")], "a scenario step failed")
        shot(page, "08_demo_fa")

        page.goto(URL + "/#compare")
        page.wait_for_selector('[data-testid="agent-correct"]')
        cmp_ = call("/api/ops/compare")
        check(page.get_by_test_id("agent-correct").inner_text().translate(FA).startswith(str(cmp_["agent_correct"])), "agent score")
        check(page.get_by_test_id("fixed-correct").inner_text().translate(FA).startswith(str(cmp_["fixed_correct"])), "fixed score")
        shot(page, "09_compare_fa")

        page.goto(URL + "/#acceptance")
        page.wait_for_selector('[data-testid="acceptance-score"]', timeout=60000)
        acc = call("/api/ops/acceptance")
        check(f"{acc['passed']} از {acc['total']}" in page.get_by_test_id("acceptance-score").inner_text().translate(FA), "acceptance score")
        check(acc["passed"] == 18, ("acceptance", acc["passed"]))
        shot(page, "10_acceptance_fa")

        for name, route in [("11_budget_fa", "budget"), ("12_matching_fa", "matching"), ("13_architecture_fa", "architecture")]:
            page.goto(URL + "/#" + route)
            page.wait_for_timeout(1200)
            shot(page, name)

        # ---------------- media plan (banners + keywords; simulated rate card)
        page.goto(URL + "/#media")
        page.wait_for_selector('[data-testid="media-simulated"]')
        page.get_by_test_id("media-budget").fill("250")
        page.get_by_test_id("media-run").click()
        page.wait_for_selector('[data-testid="media-approve"]', timeout=30000)
        check(page.get_by_test_id("media-selected").locator("tbody tr").count() > 0, "media plan has placements")
        check(page.get_by_test_id("media-keywords").locator("tbody tr").count() >= 5, "keyword ranking shown")
        shot(page, "18_media_fa")
        page.get_by_test_id("media-approve").click()
        page.wait_for_timeout(800)
        recs = call("/api/v2/recommendations?agent=media")["items"]
        check(any(r["approval_status"] == "APPROVED" for r in recs), "media plan approved by the manager")

        # ---------------- transfer learning numbers
        page.goto(URL + "/#tl-results")
        page.wait_for_selector('[data-testid="best-wape"]')
        for r in res["table"]:
            shown = parse(page.get_by_test_id(f"wape-{r['method']}-{r['k']}").inner_text())
            check(abs(shown - round(r["wape"] * 100, 2)) < 1e-9, ("wape", r["method"], r["k"], shown))
        shot(page, "14_tl_results_fa")
        page.goto(URL + "/#tl-significance")
        page.wait_for_selector('[data-testid^="diff-"]')
        for d in res["paired_vs_independent"]:
            shown = parse(page.get_by_test_id(f"diff-{d['method']}-{d['k']}").inner_text())
            check(abs(shown - round(d["mean_diff_wape"] * 100, 2)) < 1e-9, ("diff", d["method"], d["k"], shown))
        page.goto(URL + "/#tl-domains")
        page.wait_for_selector('[data-testid="total-realization"]')
        check(abs(parse(page.get_by_test_id("total-realization").inner_text()) - 88.85) < 1e-9, "total realisation")

        # ---------------- English + dark: same numbers, Latin digits
        page.get_by_test_id("lang-toggle").click()
        page.wait_for_timeout(500)
        check(page.evaluate("document.documentElement.dir") == "ltr", "English did not switch to LTR")
        page.goto(URL + "/#tl-domains")
        page.wait_for_selector('[data-testid="total-realization"]')
        check(page.get_by_test_id("total-realization").inner_text().strip() == "88.85%", "English number format")
        page.evaluate("localStorage.setItem('theme','dark')")
        page.goto(URL + "/#dashboard")
        page.reload()
        page.wait_for_selector('[data-testid="dash-sales"]')
        check(page.get_by_test_id("dash-sales").inner_text().replace(",", "") == str(int(sum(a["sales_to_date"] for a in dash["overview"]["accounts"]))), "English dashboard sales")
        shot(page, "15_dashboard_en_dark")
        page.goto(URL + "/#pipeline")
        page.wait_for_selector('[data-testid="stage-agent"]')
        shot(page, "16_pipeline_en_dark")

        # ---------------- logout locks the API again
        page.get_by_test_id("logout").click()
        page.wait_for_selector('[data-testid="login-submit"]')
        check(page.evaluate("fetch('/api/ops/counts').then(r => r.status)") == 401, "API still open after logout")
        shot(page, "17_login_en_dark")
        b.close()

    call("/api/ops/reset", {})
    print(f"checked {checked} UI numbers/behaviours, failures: {len(bad)}")
    for x in bad:
        print("  FAIL", x)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
