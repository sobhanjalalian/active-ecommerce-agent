"""The daily web-scraping comparison: today against the day before, for banners, search keywords and brands.

    python -m app.intelligence.daily_compare                 # latest day: writes compare.json + compare.md
    python -m app.intelligence.daily_compare 2026-12-04
    python -m app.intelligence.daily_compare --print         # also print the sentences

Reads only the dated files of market_checks/<date>/ written by the collectors:
  placements-<platform>.json   banners           (app/connectors/placements_collect.py)
  keywords-<platform>.json     search ranks      (app/connectors/daily_collect.py)
  brands-<platform>.json       shelf and prices  (app/connectors/daily_collect.py; report in brand_report.py)
and writes market_checks/<date>/compare.json (read by the panel page «بنرها و کلمات جست‌وجو») and compare.md
(the same in plain Persian, with tables, to send to a manager). No network, no database, no language model: the
sentences come from fixed rules below, so the same files always give the same report.

"The day before" is the latest earlier date that has the same kind of file, so a missed day is skipped over.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.intelligence import brand_market as bm
from app.intelligence import search_watch as sw
from app.intelligence.brand_market import OTHER, OWN

ROOT = Path(__file__).resolve().parents[2]
SNAP_DIR = ROOT / "market_checks"
ORDER = ["okala", "snappmarket", "digikala"]
PLATFORM_FA = {"okala": "اکالا", "snappmarket": "اسنپ‌مارکت", "digikala": "دیجی‌کالا"}
PAGE_FA = {"home": "صفحه‌ی اصلی", "store": "صفحه‌ی فروشگاه", "search": "صفحه‌ی جست‌وجو"}
TYPE_FA = {"slider_a": "بنر نوع A", "slider_b": "بنر نوع B", "slider_c": "بنر نوع C", "carousel": "ردیف برندها",
           "store_banner": "بنر صفحه‌ی فروشگاه", "keyword": "کلمه‌ی جست‌وجو", "other": "سایر"}
OPP_FA = {"free_and_weak": "آزاد؛ اکتیو پایین است — ارزش پرسیدن قیمت دارد",
          "free_and_strong": "آزاد؛ اکتیو همین حالا در 3 تای اول است",
          "rival_sponsor": "رقیب آن را خریده است", "own_sponsor": "اکتیو آن را خریده است",
          "absent": "اکتیو در نتیجه‌ها نیست"}
MOVE = 3                  # places moved before a rank change gets a sentence (same as keyword_ranks.DROP_THRESHOLD)
SHARE_MOVE = 10           # percentage points of banner share before a change gets a sentence
MAX_LIST = 6              # names listed in one sentence


def _rivals() -> set[str]:
    """Brands of Active's own shelves (the market pages' brand list): a banner of theirs is a direct rival's."""
    return {c for c, _ in bm.BRANDS} - {OWN}


# ---------------------------------------------------------------- reading
def _days(kind: str, base: Path) -> list[str]:
    return sorted(d.name for d in base.glob("????-??-??") if list(d.glob(f"{kind}-*.json")))


def days(base: Path | None = None) -> list[str]:
    base = base or SNAP_DIR
    return sorted(set(_days("placements", base)) | set(_days("keywords", base)) | set(_days("brands", base)), reverse=True)


def _load(kind: str, day: str | None, base: Path) -> dict[str, dict]:
    if not day:
        return {}
    out = {}
    for p in ORDER:
        f = base / day / f"{kind}-{p}.json"
        if f.exists():
            out[p] = json.loads(f.read_text(encoding="utf-8"))
    return out


def _before(kind: str, day: str, base: Path) -> str | None:
    return next((d for d in reversed(_days(kind, base)) if d < day), None)


# ---------------------------------------------------------------- banners
def _summary(doc: dict) -> dict:
    from app.connectors.placements_collect import summary
    return doc.get("summary") or summary(doc)


def _banner_key(b: dict) -> str:
    return b.get("key") or f"{b.get('page')}|{b.get('zone')}|{b.get('title')}"


def banners(cur: dict[str, dict], prev: dict[str, dict]) -> dict[str, dict]:
    out = {}
    for p in ORDER:
        doc = cur.get(p)
        if not doc:
            continue
        old = prev.get(p)
        if doc.get("status") != "ok":
            out[p] = {"status": doc.get("status"), "reason": doc.get("reason"), "note": doc.get("note")}
            continue
        sm = _summary(doc)
        osm = _summary(old) if old and old.get("status") == "ok" else None
        before = {r["brand"]: r for r in (osm or {}).get("brands", [])}
        rows = []
        for r in sm["brands"]:
            b = before.get(r["brand"])
            rows.append({**r, "banners_before": b["banners"] if b else (0 if osm else None),
                         "share_before": b["share"] if b else (0.0 if osm else None)})
        for name, b in before.items():                          # brands that had banners yesterday and none today
            if name not in {r["brand"] for r in rows}:
                rows.append({"brand": name, "own": name == OWN, "banners": 0, "A": 0, "B": 0, "C": 0, "carousel": 0,
                             "store": 0, "weight": 0, "share": 0.0, "pages": [], "banners_before": b["banners"],
                             "share_before": b["share"]})
        keys_old = {_banner_key(b) for b in (old or {}).get("banners") or []} if osm else None
        keys_new = {_banner_key(b) for b in doc.get("banners") or []}
        new = [b for b in doc["banners"] if keys_old is not None and _banner_key(b) not in keys_old and not b.get("house")]
        gone = [b for b in (old or {}).get("banners") or [] if osm and _banner_key(b) not in keys_new and not b.get("house")]
        sp_old = {s["page"]: s.get("brand") for s in (old or {}).get("sponsored") or []}
        sponsored = [{"page": s["page"], "brand": s.get("brand"), "before": sp_old.get(s["page"]) if old else None,
                      "changed": bool(old) and s["page"] in sp_old and sp_old[s["page"]] != s.get("brand")}
                     for s in doc.get("sponsored") or []]
        out[p] = {"status": "ok", "observed_at": doc.get("observed_at"), "pages": doc.get("pages"),
                  "house": sm["house"], "total_weight": sm["total_weight"], "brands": rows,
                  "own": next((r for r in rows if r["own"]), None),
                  "list": [_slim(b) for b in doc["banners"]], "new": [_slim(b) for b in new], "gone": [_slim(b) for b in gone],
                  "empty_slots": [s for s in doc.get("slots") or [] if not s.get("banners")],
                  "sponsored": sponsored, "compared": osm is not None}
    return out


def _slim(b: dict) -> dict:
    return {k: b.get(k) for k in ("key", "page", "zone", "placement_type", "share_class", "exposure", "advertiser",
                                  "brand_source", "house", "title", "target_url", "image_url", "start", "end", "seen", "loads")}


# ---------------------------------------------------------------- keywords
def keywords(cur: dict[str, dict], prev: dict[str, dict]) -> dict[str, dict]:
    out = {}
    for p in ORDER:
        doc = cur.get(p)
        if not doc:
            continue
        old = prev.get(p)
        out[p] = {"observed_at": doc.get("observed_at"), "compared": old is not None,
                  "rows": sw.compare(doc, old), "suggestions": sw.suggestion_changes(doc, old)}
    return out


# ---------------------------------------------------------------- sentences (fixed rules)
def _n(x, d=0) -> str:
    return "—" if x is None else f"{x:,.{d}f}"


def _names(items: list[str]) -> str:
    items = list(dict.fromkeys(items))
    more = len(items) - MAX_LIST
    return "، ".join(items[:MAX_LIST]) + (f" و {more} مورد دیگر" if more > 0 else "")


def _where(b: dict) -> str:
    t = TYPE_FA.get(b["placement_type"], b["placement_type"])
    return f"{t} در {PAGE_FA.get(b['page'], b['page'])}"


def insights(bn: dict[str, dict], kw: dict[str, dict]) -> list[dict]:
    out = []
    rivals = _rivals()

    def add(tone, p, part, text):
        out.append({"tone": tone, "platform": p, "part": part, "text": text})

    # banners
    for p, x in bn.items():
        name = PLATFORM_FA[p]
        if x["status"] != "ok":
            add("info", p, "banners", f"بنرهای {name} بدون ورود به حساب دیده نمی‌شوند (پاسخ سایت: {x['status']})؛ "
                                      "اگر لازم است، از روی عکس صفحه وارد شوند.")
            continue
        own = x["own"]
        top = next((r for r in x["brands"] if not r["own"] and r["banners"]), None)
        if own and own["banners"]:
            cls = "، ".join(f"{own[c]} نوع {c}" for c in ("A", "B", "C") if own[c])
            add("good", p, "banners", f"{name}: اکتیو امروز {own['banners']} بنر دارد" + (f" ({cls})" if cls else "")
                + f" و {_n(own['share'], 1)}% از نمایش بنرهای برندها را گرفته است.")
        elif top:
            add("info", p, "banners", f"{name}: امروز هیچ بنری از اکتیو دیده نشد. بیشترین سهم بنر با {top['brand']} است "
                                      f"({top['banners']} بنر، {_n(top['share'], 1)}% از نمایش‌ها).")
        if x["compared"]:
            if own and own.get("banners_before") and not own["banners"]:
                add("warn", p, "banners", f"{name}: بنرهای اکتیو که دیروز بودند ({own['banners_before']} بنر) امروز دیده نشدند.")
            fresh = [b for b in x["new"] if b["advertiser"] and b["advertiser"] != OWN]
            direct = [b for b in fresh if b["advertiser"] in rivals]
            if direct:
                add("warn", p, "banners", f"{name}: بنر تازه از رقیب‌های مستقیم: "
                    + _names([f"{b['advertiser']} ({_where(b)})" for b in direct]) + ".")
            other = [b for b in fresh if b["advertiser"] not in rivals]
            if other:
                add("info", p, "banners", f"{name}: {len(other)} بنر تازه از برندهای دیگر: "
                    + _names([b["advertiser"] for b in other]) + ".")
            for r in x["brands"]:
                if r["own"] or r["share_before"] is None or r["share"] is None:
                    continue
                if r["brand"] in rivals and r["share"] - r["share_before"] >= SHARE_MOVE:
                    add("warn", p, "banners", f"{name}: سهم نمایش بنرهای {r['brand']} از {_n(r['share_before'], 1)}% به "
                                              f"{_n(r['share'], 1)}% رسید.")
        for s in x["sponsored"]:
            if not s["changed"]:
                continue
            where = (f"جست‌وجوی «{s['page'][7:]}»" if s["page"].startswith("search:") else f"دسته‌ی {s['page'][9:]}")
            tone = "good" if s["brand"] == OWN else ("warn" if s["brand"] else "info")
            add(tone, p, "banners", f"{name}: ردیف «برند ویژه»ی {where} از «{s['before'] or 'هیچ‌کس'}» به "
                                    f"«{s['brand'] or 'هیچ‌کس'}» رسید.")
    # keywords
    for p, x in kw.items():
        name = PLATFORM_FA[p]
        for r in x["rows"]:
            k, now, bef = r["keyword"], r["now"], r["before"]
            if now["results"] == 0:
                continue
            if now["own_best"] is None:
                add("warn", p, "keywords", f"{name}، جست‌وجوی «{k}»: در {now['results']} نتیجه‌ی اول هیچ محصول اکتیوی نیست"
                    + (f" (اول: {now['leader']})." if now["leader"] else "."))
            elif r["move"] is not None and abs(r["move"]) >= MOVE:
                up = r["move"] > 0
                add("good" if up else "warn", p, "keywords",
                    f"{name}، جست‌وجوی «{k}»: اولین محصول اکتیو از جایگاه {bef['own_best']} به {now['own_best']} "
                    + ("بالا آمد." if up else "پایین رفت."))
            if bef is not None and bef["own_best"] is None and now["own_best"] is not None:
                add("good", p, "keywords", f"{name}، جست‌وجوی «{k}»: اکتیو دوباره در نتیجه‌ها دیده شد (جایگاه {now['own_best']}).")
            if bef is not None and now["leader"] and bef["leader"] and now["leader"] != bef["leader"] and now["leader"] != OWN:
                add("info", p, "keywords", f"{name}، جست‌وجوی «{k}»: نفر اول از {bef['leader']} به {now['leader']} تغییر کرد.")
            if r["opportunity"] == "free_and_weak":
                add("info", p, "keywords", f"{name}، کلمه‌ی «{k}»: هیچ برندی آن را نخریده و اکتیو در جایگاه {now['own_best']} است؛ "
                                           "ارزش دارد قیمت خریدش پرسیده شود.")
        for s in x["suggestions"]:
            fresh = [w for w in s["new"] if bm.brand_of("", w) != OTHER]
            if fresh:
                add("info", p, "keywords", f"{name}: پیشنهادهای جست‌وجو برای «{s['q']}» کلمه‌ی تازه دارد: {_names(fresh)}.")
            if not s["own_words"] and s["brand_words"]:
                add("info", p, "keywords", f"{name}: در پیشنهادهای جست‌وجو برای «{s['q']}» نام اکتیو نیست؛ برندهایی که آمده‌اند: "
                    + _names([b for b, _ in s["brand_words"]]) + ".")
    order = {"warn": 0, "good": 1, "info": 2}
    out.sort(key=lambda i: (order[i["tone"]], ORDER.index(i["platform"]) if i["platform"] in ORDER else 9))
    return out


def kpis(bn: dict[str, dict], kw: dict[str, dict]) -> dict:
    ok = [x for x in bn.values() if x["status"] == "ok"]
    rows = [r for x in kw.values() for r in x["rows"] if r["now"]["results"]]
    return {
        "own_banners": sum((x["own"] or {}).get("banners", 0) for x in ok),
        "brand_banners": sum(r["banners"] for x in ok for r in x["brands"]),
        "new_rival_banners": sum(1 for x in ok for b in x["new"] if b["advertiser"] and b["advertiser"] != OWN),
        "own_share": {p: (x["own"] or {}).get("share", 0.0) for p, x in bn.items() if x["status"] == "ok"},
        "keyword_checks": len(rows),
        "own_top3": sum(1 for r in rows if r["now"]["own_best"] is not None and r["now"]["own_best"] <= 3),
        "own_absent": sum(1 for r in rows if r["now"]["own_best"] is None),
        "opportunities": sum(1 for r in rows if r["opportunity"] == "free_and_weak"),
        "rival_sponsored": sum(1 for r in rows if r["opportunity"] == "rival_sponsor"),
    }


# ---------------------------------------------------------------- the report
def report(day: str, base: Path | None = None) -> dict:
    base = base or SNAP_DIR
    if day not in days(base):
        raise FileNotFoundError(day)
    prev_p, prev_k = _before("placements", day, base), _before("keywords", day, base)
    bn = banners(_load("placements", day, base), _load("placements", prev_p, base))
    kw = keywords(_load("keywords", day, base), _load("keywords", prev_k, base))
    brand = None
    if list((base / day).glob("brands-*.json")):
        from app.intelligence import brand_report as br
        try:
            rep = br.report(day, base)
            brand = {"previous": rep["previous"], "insights": rep["insights"][:12], "changes": rep["changes"]}
        except Exception as e:                       # noqa: BLE001 - the banner / keyword parts still stand
            brand = {"error": str(e)}
    ins = insights(bn, kw)
    return {"date": day, "own": OWN, "days": days(base), "previous": {"banners": prev_p, "keywords": prev_k,
                                                                      "brands": (brand or {}).get("previous")},
            "kpi": kpis(bn, kw), "insights": ins, "banners": bn, "keywords": kw, "brands": brand,
            "labels": {"platform": PLATFORM_FA, "page": PAGE_FA, "type": TYPE_FA, "opportunity": OPP_FA}}


# ---------------------------------------------------------------- Markdown for a manager
def _cell(x) -> str:
    return str(x).replace("|", "/").replace("\n", " ") if x not in (None, "") else "—"


def _table(head: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def markdown(rep: dict) -> str:
    L = [f"# مقایسه‌ی روزانه‌ی بازار — {rep['date']}", "",
         f"برند ما: **{rep['own']}**. روز قبلِ مقایسه: بنرها {rep['previous']['banners'] or 'ندارد'}، "
         f"کلمه‌ها {rep['previous']['keywords'] or 'ندارد'}، برندها {rep['previous']['brands'] or 'ندارد'}.", "",
         "همه‌ی عددها از صفحه‌های عمومی سایت‌ها، بدون ورود به حساب، جمع شده‌اند. این‌ها «دیده‌شده» هستند، نه «خریده‌شده» یا «فروش».", ""]
    k = rep["kpi"]
    L += ["## در یک نگاه", "", _table(["شاخص", "عدد"], [
        ["بنرهای اکتیو (همه‌ی سایت‌ها)", k["own_banners"]], ["همه‌ی بنرهای برندها", k["brand_banners"]],
        ["بنرهای تازه‌ی رقبا نسبت به روز قبل", k["new_rival_banners"]],
        ["جست‌وجوهایی که اکتیو در 3 تای اول است", f"{k['own_top3']} از {k['keyword_checks']}"],
        ["جست‌وجوهایی که اکتیو اصلاً نیست", k["own_absent"]],
        ["کلمه‌های آزاد که ارزش خرید دارند", k["opportunities"]],
        ["کلمه‌هایی که رقیب خریده", k["rival_sponsored"]],
    ]), ""]
    if rep["insights"]:
        mark = {"warn": "⚠️", "good": "✅", "info": "ℹ️"}
        L += ["## خلاصه برای مدیر", ""] + [f"- {mark[i['tone']]} {i['text']}" for i in rep["insights"]] + [""]
    for p, x in rep["banners"].items():
        name = PLATFORM_FA[p]
        L += [f"## بنرهای {name}", ""]
        if x["status"] != "ok":
            L += [f"دیده نشد: {x['status']}. {x.get('reason') or ''}", ""]
            continue
        L += ["سهم نمایش = چه بخشی از بارهایی که صفحه باز می‌شود، بنرِ آن برند دیده می‌شود (A همیشه، B نصف، C یک‌چهارم).", "",
              _table(["برند", "بنر", "A", "B", "C", "ردیف برندها", "سهم نمایش امروز", "دیروز"],
                     [[("**" + r["brand"] + "** (ما)") if r["own"] else r["brand"], r["banners"], r["A"], r["B"], r["C"], r["carousel"],
                       f"{_n(r['share'], 1)}%", "—" if r["share_before"] is None else f"{_n(r['share_before'], 1)}%"]
                      for r in x["brands"]]), ""]
        if x["new"]:
            L += ["**بنرهای تازه:**", "", _table(["برند", "کجا", "عنوان", "از", "تا"],
                                                 [[b["advertiser"] or "؟", _where(b), b["title"], b["start"], b["end"]] for b in x["new"]]), ""]
        if x["gone"]:
            L += ["**بنرهایی که دیگر نیستند:**", "", _table(["برند", "کجا", "عنوان"],
                                                          [[b["advertiser"] or "؟", _where(b), b["title"]] for b in x["gone"]]), ""]
        if x["sponsored"]:
            L += ["**ردیف «برند ویژه» در دسته‌ها و جست‌وجوها:**", "",
                  _table(["صفحه", "امروز", "دیروز"], [[s["page"].replace("search:", "جست‌وجو: ").replace("category:", "دسته: "),
                                                       s["brand"] or "هیچ‌کس", s["before"] or "—"] for s in x["sponsored"]]), ""]
    for p, x in rep["keywords"].items():
        name = PLATFORM_FA[p]
        L += [f"## جست‌وجو در {name}", "", "جایگاه = اولین محصول اکتیو در نتیجه‌ها (1 یعنی اول). «—» یعنی در نتیجه‌های خوانده‌شده نبود.", "",
              _table(["کلمه", "جایگاه امروز", "دیروز", "اکتیو در 10 تای اول", "نفر اول", "برند ویژه", "خرید کلمه"],
                     [[r["keyword"], r["now"]["own_best"], (r["before"] or {}).get("own_best") if r["before"] else "—",
                       r["now"]["own_top10"], r["now"]["leader"], r["now"]["sponsored"] or "ندارد", OPP_FA[r["opportunity"]]]
                      for r in x["rows"]]), ""]
        for s in x["suggestions"]:
            L += [f"پیشنهادهای جست‌وجو برای «{s['q']}»: " + "، ".join(s["words"]) + "", ""]
    if rep.get("brands") and rep["brands"].get("insights"):
        L += ["## قفسه و قیمت (از گزارش برندها)", ""] + [f"- {i['text']}" for i in rep["brands"]["insights"]] + [""]
    L += ["---", "ساخته‌شده با `python -m app.intelligence.daily_compare`؛ جمله‌ها با قاعده‌های ثابت ساخته می‌شوند، نه با مدل زبانی."]
    return "\n".join(L) + "\n"


def write(day: str, base: Path | None = None) -> dict:
    base = base or SNAP_DIR
    rep = report(day, base)
    (base / day / "compare.json").write_text(json.dumps(rep, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (base / day / "compare.md").write_text(markdown(rep), encoding="utf-8")
    return rep


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("date", nargs="?")
    ap.add_argument("--print", action="store_true", help="print the sentences")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ds = days()
    if not ds:
        print("nothing collected yet: run run_daily.bat (or python -m app.connectors.daily_all)")
        return 1
    day = a.date or ds[0]
    rep = write(day)
    print(f"comparison {day} -> market_checks/{day}/compare.md and compare.json "
          f"(previous: banners {rep['previous']['banners']}, keywords {rep['previous']['keywords']})")
    if a.print:
        for i in rep["insights"]:
            print(f"[{i['tone']}] {i['text']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
