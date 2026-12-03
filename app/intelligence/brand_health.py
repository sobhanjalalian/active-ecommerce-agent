"""Where Active is behind its rivals, factor by factor, and what to do about each gap (fixed rules, plain Persian).

Input: the brand report of one day (app.intelligence.brand_report.report): the league of every product kind on every
shop, the changes since the day before, Active's products, the search words, the data-quality levels and, for Okala,
one row per store (brand_market.store_view). Output:

  findings   every gap, also the small ones: code, factor, severity, where (shop, kind, store), what was seen (with the
             numbers), the likely cause, what to do and what it would bring
  strengths  where Active is ahead
  scorecard  Active against the leader / the main rival, factor by factor, on every shop (all products and main kinds)
  plan       the findings grouped into a short list of moves to get ahead, most important first

Factors: presence · share · assortment · price · discount · stock · shelf · store · trend · search · data.
The causes are the likely ones the numbers point to, never certainties; the actions are proposals for a person.
Nothing here touches the network or the database.
"""

from __future__ import annotations

from app.intelligence.brand_market import KIND_FA, OTHER, OWN

SITE = {"okala": "اکالا", "snappmarket": "اسنپ‌مارکت", "digikala": "دیجی‌کالا"}
CORE = ("liquid", "powder")         # Active's main business: gaps here weigh more
MIN_OFFERS = 20                     # a kind with fewer offers on a shop is too small to judge
MIN_RIVAL = 5                       # a rival needs this many offers to count
SEV_RANK = {"high": 3, "medium": 2, "low": 1}
FACTOR_FA = {"presence": "حضور", "share": "سهم از قفسه", "assortment": "تنوع محصول", "price": "قیمت",
             "discount": "تخفیف", "stock": "موجودی", "shelf": "جای محصول در فهرست", "store": "شعبه‌ها",
             "trend": "تغییر نسبت به روز قبل", "search": "جست‌وجو", "data": "کیفیت داده"}


def _n(x, d=0) -> str:
    if x is None:
        return "نامشخص"
    return f"{x:,.{d}f}" if d else f"{round(x):,}"


def _kfa(kind: str) -> str:
    return "همه‌ی محصولات" if kind == "all" else KIND_FA.get(kind, kind)


def _f(code, factor, severity, p, kind, title, detail, cause, action, impact, evidence, key, *, store=None, queue=True) -> dict:
    where = ":".join(x for x in (p, kind, store) if x)
    return {"id": f"{code}:{where}", "code": code, "factor": factor, "severity": severity, "platform": p, "kind": kind,
            "store": store, "title": title, "detail": detail, "cause": cause, "action": action, "impact": impact,
            "evidence": evidence, "key": key, "queue": queue}


def _rows(L: dict) -> tuple[dict | None, list[dict]]:
    own = next((r for r in L["rows"] if r["own"]), None)
    real = [r for r in L["rows"] if not r["own"] and r["brand"] != OTHER and r["offers"] >= MIN_RIVAL]
    return own, real


def _relevant(rep: dict) -> set[str]:
    """Kinds that matter for Active: in its official list, or Active seen in them on any shop."""
    out = set(CORE)
    for r in ((rep.get("catalog") or {}).get("rows") or []):
        if r.get("official"):
            out.add(r["kind"])
    for p, lg in (rep.get("league") or {}).items():
        for k, L in lg.items():
            if k != "all" and any(r["own"] for r in L["rows"]):
                out.add(k)
    return out


def _main_rival(own: dict, real: list[dict]) -> dict | None:
    priced = [r for r in real if r.get("price_index") and not r.get("price_doubt")]
    return max(priced, key=lambda r: r["offers"]) if priced and own.get("unit") else None


# ---------------------------------------------------------------- one shop, one kind
def _kind(p: str, kind: str, L: dict, rep: dict, official: dict, out: list, good: list) -> None:
    site, kfa = SITE.get(p, p), _kfa(kind)
    core = kind in CORE
    own, real = _rows(L)
    leader = real[0] if real else None
    ev = {"platform": p, "kind": kind, "day": rep["date"], "offers": L["offers"], "brands": L["brands_total"]}
    if own is None:
        if kind == "all":
            return
        n_off = official.get(kind, 0)
        out.append(_f("ABSENT", "presence", "high" if core else "medium", p, kind,
                      f"{site}، {kfa}: اکتیو نیست",
                      f"{site}، {kfa}: {L['offers']} پیشنهاد از {L['brands_total']} برند دیده شد ولی هیچ محصول اکتیوی نبود"
                      + (f"؛ پرعرضه‌ترین برند {leader['brand']} است با {_n(leader['share'], 1)}%." if leader else "."),
                      "یا محصول اکتیو در این سایت فهرست نشده، یا ناموجود است و سایت آن را نشان نمی‌دهد.",
                      f"با مسئول فروش {site} بررسی شود محصولات {kfa} اکتیو"
                      + (f" ({n_off} محصول رسمی)" if n_off else "") + " در فهرست سایت و موجود باشند.",
                      f"ورود به قفسه‌ای که مشتری {kfa} را در {site} از آن می‌خرد",
                      {**ev, "leader": leader and leader["brand"], "official": n_off}, "absent"))
        return
    # share: the place among brands
    if leader and own["place"] > 1 and leader["share"] and own["share"]:
        ratio = leader["share"] / own["share"]
        sev = "high" if core and own["place"] > 3 else "medium" if ratio >= 1.5 and (core or kind == "all") else "low"
        if own["products"] < leader["products"]:
            cause = f"اکتیو محصول کمتری دارد ({own['products']} محصول در برابر {leader['products']} محصول {leader['brand']})."
            act = f"محصولات بیشتری از اکتیو در {site} ({kfa}) فهرست شود، اول پرفروش‌ها."
        elif p == "okala" and own.get("stores") is not None and leader.get("stores") and own["stores"] < leader["stores"]:
            cause = f"اکتیو در فروشگاه‌های کمتری هست ({own['stores']} در برابر {leader['stores']} فروشگاه)."
            act = "فروشگاه‌هایی که اکتیو را ندارند (جدول شعبه‌ها) پیگیری شوند."
        else:
            cause = f"هر محصول {leader['brand']} در جاهای بیشتری عرضه شده است."
            act = f"پخش محصولات فعلی اکتیو در {site} بیشتر شود."
        out.append(_f("SHARE", "share", sev, p, kind, f"{site}، {kfa}: اکتیو رتبه‌ی {own['place']} است",
                      f"{site}، {kfa}: اکتیو با {_n(own['share'], 1)}% از پیشنهادها رتبه‌ی {own['place']} است؛ "
                      f"{leader['brand']} با {_n(leader['share'], 1)}% اول است.", cause, act,
                      "سهم بیشتر از قفسه یعنی دیده‌شدن و فروش بیشتر",
                      {**ev, "own_share": own["share"], "place": own["place"], "leader": leader["brand"],
                       "leader_share": leader["share"]}, f"place{own['place']}:{round(own['share'])}"))
    elif own["place"] == 1 and kind != "all":
        good.append(f"{site}، {kfa}: اکتیو با {_n(own['share'], 1)}% از پیشنهادها اول است.")
    # assortment against the leader
    if leader and leader["products"] >= 5 and own["products"] < 0.6 * leader["products"] and kind != "all":
        out.append(_f("ASSORTMENT", "assortment", "medium" if core else "low", p, kind,
                      f"{site}، {kfa}: تنوع محصول اکتیو کم است",
                      f"{site}، {kfa}: اکتیو {own['products']} محصول دارد و {leader['brand']} {leader['products']} محصول.",
                      "بخشی از محصولات اکتیو در این سایت فهرست نشده یا اصلاً در این دسته محصول کمتری داریم.",
                      f"فهرست محصولات اکتیو در {site} با فهرست رسمی مقایسه شود و محصولات جاافتاده اضافه شوند.",
                      "قفسه‌ی پرتر و جواب دادن به مشتری‌هایی که اندازه یا رایحه‌ی دیگری می‌خواهند",
                      {**ev, "own_products": own["products"], "leader": leader["brand"], "leader_products": leader["products"]},
                      f"{own['products']}/{leader['products']}"))
    off = official.get(kind)
    if off and off >= 3 and kind != "all" and own["products"] < 0.5 * off:
        out.append(_f("CATALOG_GAP", "assortment", "low", p, kind, f"{site}، {kfa}: بیشتر محصولات رسمی دیده نشد",
                      f"{site}، {kfa}: از {off} محصول رسمی اکتیو در این دسته، {own['products']} محصول در سایت دیده شد.",
                      "محصول در این سایت تعریف نشده، یا ناموجود است، یا نامش طوری است که در این دسته نمی‌آید.",
                      f"فهرست محصولات رسمی اکتیو به فروشنده‌ی {site} داده شود تا محصولات جاافتاده اضافه شوند.",
                      "استفاده از همه‌ی سبد محصول اکتیو", {**ev, "official": off, "seen": own["products"]},
                      f"{own['products']}/{off}"))
    if kind == "all":                        # price, discount, stock and shelf only make sense inside one kind
        return
    # price per kilo / litre against the main rival
    rival = _main_rival(own, real)
    if rival:
        idx = rival["price_index"]
        if idx <= 95:
            dear = 100 - idx
            sev = "high" if core and dear >= 20 else "medium" if dear >= 10 else "low"
            out.append(_f("PRICE", "price", sev, p, kind, f"{site}، {kfa}: اکتیو {dear}% گران‌تر از {rival['brand']}",
                          f"{site}، {kfa}: قیمت هر کیلو یا لیتر اکتیو {_n(own['unit'])} تومان است و {rival['brand']} "
                          f"(پرعرضه‌ترین رقیب) {_n(rival['unit'])} تومان؛ اکتیو {dear}% گران‌تر است.",
                          "قیمت مصرف‌کننده‌ی اکتیو بالاتر است، یا محصولات اکتیو در این دسته بیشتر از اندازه‌های کوچک‌اند "
                          "که هر کیلویشان گران‌تر است.",
                          f"قیمت هر کیلو در {kfa} بازبینی شود؛ اگر کاهش قیمت ممکن نیست، تخفیف دوره‌ای یا بسته‌ی بزرگ‌تر در {site}.",
                          "مشتری حساس به قیمت از اکتیو به رقیب نمی‌رود",
                          {**ev, "own_unit": own["unit"], "rival": rival["brand"], "rival_unit": rival["unit"], "index": idx},
                          f"{rival['brand']}:{idx // 5 * 5}"))
        elif idx >= 105:
            good.append(f"{site}، {kfa}: هر کیلو یا لیتر {rival['brand']} {idx - 100}% گران‌تر از اکتیو است.")
        cheap = [r for r in real if r is not rival and r.get("price_index") and not r.get("price_doubt")
                 and r["offers"] >= 10 and r["price_index"] <= 80]
        if cheap and kind != "all":
            c = min(cheap, key=lambda r: r["price_index"])
            out.append(_f("PRICE_LOW_RIVAL", "price", "low", p, kind, f"{site}، {kfa}: رقیب ارزان {c['brand']}",
                          f"{site}، {kfa}: هر کیلو یا لیتر {c['brand']} {100 - c['price_index']}% ارزان‌تر از اکتیو است "
                          f"({c['offers']} پیشنهاد).",
                          "این برند با قیمت پایین مشتری اقتصادی را جذب می‌کند.",
                          "اگر این بخش از بازار برای اکتیو مهم است، یک محصول اقتصادی یا بسته‌ی بزرگ‌تر بررسی شود.",
                          "نگه داشتن مشتری اقتصادی",
                          {**ev, "rival": c["brand"], "index": c["price_index"]}, f"{c['brand']}:{c['price_index'] // 5 * 5}"))
    # discounts: how often and how deep
    disc = [r for r in real if r.get("disc_share") is not None and r["disc_share"] >= 30]
    if disc and own.get("disc_share") is not None:
        r = max(disc, key=lambda r: r["offers"])
        often = r["disc_share"] - own["disc_share"] >= 15
        deeper = r.get("disc_pct") and (own.get("disc_pct") or 0) + 3 < r["disc_pct"]
        if often or deeper:
            parts = []
            if often:
                parts.append(f"{r['brand']} روی {_n(r['disc_share'])}% پیشنهادهایش تخفیف دارد و اکتیو روی {_n(own['disc_share'])}%")
            if deeper:
                parts.append(f"میانه‌ی تخفیف {r['brand']} {_n(r['disc_pct'], 1)}% است و اکتیو {_n(own.get('disc_pct') or 0, 1)}%")
            out.append(_f("DISCOUNT", "discount", "medium" if core and often and deeper else "low", p, kind,
                          f"{site}، {kfa}: تخفیف {r['brand']} بیشتر است", f"{site}، {kfa}: " + "؛ ".join(parts) + ".",
                          "رقیب برنامه‌ی تخفیف منظم‌تری در این سایت دارد.",
                          f"برنامه‌ی تخفیف اکتیو در {site} ({kfa}) با رقیب سنجیده شود: چند محصول، چند درصد، چه روزهایی.",
                          "برچسب تخفیف در فهرست، کلیک و خرید بیشتر می‌آورد",
                          {**ev, "rival": r["brand"], "rival_disc_share": r["disc_share"], "rival_disc_pct": r.get("disc_pct"),
                           "own_disc_share": own["disc_share"], "own_disc_pct": own.get("disc_pct")},
                          f"{r['brand']}:{round(r['disc_share'] / 10)}:{round((own['disc_share'] or 0) / 10)}"))
        elif own["disc_share"] >= r["disc_share"] + 15 and kind != "all":
            good.append(f"{site}، {kfa}: اکتیو بیشتر از {r['brand']} تخفیف می‌دهد ({_n(own['disc_share'])}% در برابر {_n(r['disc_share'])}%).")
    # stock
    if own.get("in_stock") is not None and own["in_stock"] < 98:
        rv = max((r for r in real if r.get("in_stock") is not None), key=lambda r: r["offers"], default=None)
        out.append(_f("STOCK", "stock", "medium" if own["in_stock"] < 85 else "low", p, kind,
                      f"{site}، {kfa}: بخشی از اکتیو ناموجود است",
                      f"{site}، {kfa}: {_n(own['in_stock'])}% از پیشنهادهای اکتیو موجود است"
                      + (f" ({rv['brand']}: {_n(rv['in_stock'])}%)." if rv else "."),
                      "تأمین به این سایت یا فروشگاه‌هایش به‌موقع نرسیده است.",
                      f"موجودی و زمان ارسال به {site} بررسی شود؛ فهرست محصولات ناموجود در جدول محصولات آمده است.",
                      "مشتری‌ای که محصول را ناموجود می‌بیند، برند دیگری می‌خرد",
                      {**ev, "in_stock": own["in_stock"], "rival": rv and rv["brand"], "rival_in_stock": rv and rv["in_stock"]},
                      f"{round(own['in_stock'])}"))
    # place in the list / on the shelf
    if leader and own.get("rank_med") and leader.get("rank_med") and own["rank_med"] >= 1.5 * leader["rank_med"] \
            and own["rank_med"] - leader["rank_med"] >= 3:
        where = "قفسه‌ی فروشگاه‌ها" if p == "okala" else "فهرست سایت"
        out.append(_f("SHELF", "shelf", "medium" if core else "low", p, kind, f"{site}، {kfa}: اکتیو پایین‌تر در {where}",
                      f"{site}، {kfa}: محصولات اکتیو به‌طور میانه در جایگاه {_n(own['rank_med'], 1)} {where} هستند و "
                      f"{leader['brand']} در جایگاه {_n(leader['rank_med'], 1)}.",
                      "سایت محصولات پرفروش‌تر یا تبلیغ‌شده را بالاتر می‌گذارد.",
                      f"از {site} درباره‌ی جایگاه بالاتر (ردیف ویژه یا پیشنهاد فروشگاه) برای محصولات اکتیو پرسیده شود.",
                      "دیده‌شدن در اولین ردیف‌ها، بی‌آن‌که مشتری پایین برود",
                      {**ev, "own_rank_med": own["rank_med"], "leader": leader["brand"], "leader_rank_med": leader["rank_med"],
                       "own_top10": own.get("top10"), "leader_top10": leader.get("top10")},
                      f"{round(own['rank_med'])}/{round(leader['rank_med'])}"))


# ---------------------------------------------------------------- since the day before
def _trend(rep: dict, relevant: set[str], out: list) -> None:
    for c in rep.get("changes") or []:
        p, kind = c["platform"], c["kind"]
        if kind != "all" and kind not in relevant:
            continue
        site, kfa = SITE.get(p, p), _kfa(kind)
        parts, sev = [], "low"
        s0, s1 = c["share"]
        if s0 is not None and s1 is not None and s0 - s1 >= 3:
            parts.append(f"سهم اکتیو از {_n(s0, 1)}% به {_n(s1, 1)}% رسید")
            sev = "medium" if kind in CORE or kind == "all" else "low"
        p0, p1 = c["place"]
        if p0 and p1 and p1 > p0:
            parts.append(f"رتبه‌ی اکتیو از {p0} به {p1} رسید")
        u0, u1 = c["unit"]
        if u0 and u1 and u1 >= 1.05 * u0:
            parts.append(f"قیمت هر کیلو یا لیتر اکتیو از {_n(u0)} به {_n(u1)} تومان رسید")
        d0, d1 = c["disc_share"]
        if d0 is not None and d1 is not None and d0 - d1 >= 15:
            parts.append(f"سهم پیشنهادهای تخفیف‌دار اکتیو از {_n(d0)}% به {_n(d1)}% رسید")
        if parts:
            out.append(_f("TREND", "trend", sev, p, kind, f"{site}، {kfa}: نسبت به روز قبل بدتر شد",
                          f"{site}، {kfa}: " + "؛ ".join(parts) + ".",
                          "ممکن است تخفیف تمام شده، محصولی ناموجود شده یا رقیب محصول تازه آورده باشد.",
                          "علت در جدول‌های همین صفحه (محصولات، تخفیف، موجودی) دیده شود؛ اگر تکرار شد، با فروشنده‌ی سایت پیگیری شود.",
                          "جلوگیری از افت پیوسته",
                          {"platform": p, "kind": kind, "day": rep["date"], "before": rep.get("previous"), **c},
                          "|".join(parts)))


# ---------------------------------------------------------------- Okala stores
def _stores(rep: dict, out: list, good: list) -> list[dict]:
    sv = rep.get("stores") or {}
    rows = sv.get("rows") or []
    before = {r["store"]: r for r in ((rep.get("stores_before") or {}).get("rows") or [])}
    table = []
    for r in rows:
        name = r.get("name") or f"فروشگاه {r['store']}"
        issues, actions, sev = [], [], "low"

        def add(text, act, s):
            nonlocal sev
            issues.append(text)
            actions.append(act)
            if SEV_RANK[s] > SEV_RANK[sev]:
                sev = s
        if r["offers"] < 10:
            continue
        b = before.get(r["store"])
        if r["own"] == 0:
            add(f"هیچ محصول اکتیوی ندارد ({r['offers']} پیشنهاد از {r['brands']} برند)"
                + (f"؛ روز قبل {b['own']} پیشنهاد اکتیو داشت" if b and b.get("own") else ""),
                "علت نبودن اکتیو در این فروشگاه از پخش‌کننده پرسیده شود", "high")
        else:
            if b and b.get("own") and r["own"] <= 0.5 * b["own"]:
                add(f"پیشنهادهای اکتیو از {b['own']} به {r['own']} رسید", "علت کم شدن از پخش‌کننده پرسیده شود", "medium")
            if r["missing_core_n"]:
                big = r["missing_core_n"] >= 3 or r["missing_core_n"] >= 0.4 * max(1, sv.get("core_n") or 1)
                add(f"{r['missing_core_n']} محصول اصلی اکتیو را ندارد: " + "، ".join(r["missing_core"][:3])
                    + ("…" if r["missing_core_n"] > 3 else ""),
                    "این محصولات به سفارش بعدی فروشگاه اضافه شوند", "medium" if big else "low")
            if r["own_out"]:
                many = r["own_out"] >= 0.2 * r["own"]
                add(f"{r['own_out']} از {r['own']} پیشنهاد اکتیو ناموجود است: " + "، ".join(r["out_titles"][:3]),
                    "موجودی فروشگاه پر شود", "medium" if many else "low")
            if r["dearer_n"]:
                top = r["dearer"][0]
                worst = top[1] / top[2] if top[2] else 1
                add(f"{r['dearer_n']} محصول اکتیو را گران‌تر از بقیه‌ی فروشگاه‌ها می‌فروشد "
                    f"(مثلاً {top[0]}: {_n(top[1])} تومان، معمولاً {_n(top[2])} تومان)",
                    "قیمت این فروشگاه با قیمت مصرف‌کننده‌ی مصوب مقایسه و اصلاح شود",
                    "medium" if r["dearer_n"] >= 3 or worst >= 1.15 else "low")
            if r.get("leader") and r["leader_n"] >= 2 * r["own"]:
                add(f"{r['leader']} با {r['leader_n']} پیشنهاد قفسه را در دست دارد (اکتیو {r['own']})",
                    "برای سهم بیشتر از قفسه‌ی این فروشگاه با پخش‌کننده صحبت شود", "low")
            core_gap = [k for k in r.get("kinds_without_own") or [] if k in CORE]
            if core_gap:
                add("در " + "، ".join(KIND_FA[k] for k in core_gap) + " رقیب هست و اکتیو نیست",
                    "محصولات این دسته به فروشگاه برسد", "medium")
        table.append({"store": r["store"], "name": name, "position": r.get("position"), "distance_km": r.get("distance_km"),
                      "offers": r["offers"], "own": r["own"], "own_products": r["own_products"], "own_share": r.get("own_share"),
                      "own_out": r["own_out"], "missing_core_n": r["missing_core_n"], "dearer_n": r["dearer_n"],
                      "leader": r.get("leader"), "leader_n": r.get("leader_n"),
                      "status": sev if issues else "ok", "issues": issues})
        if issues:
            out.append(_f("STORE", "store", sev, "okala", None, f"اکالا، {name}: {len(issues)} مشکل",
                          f"اکالا، {name}: " + "؛ ".join(issues) + ".",
                          "فروشگاه سفارش یا قیمت‌گذاری خودش را دارد و پخش‌کننده آن را پیگیری نکرده است.",
                          "؛ ".join(dict.fromkeys(actions)) + ".",
                          "اکتیو در هر شعبه کامل، موجود و با قیمت درست",
                          {"platform": "okala", "store": r["store"], "name": name, "day": rep["date"], "row": r},
                          "|".join(sorted(i.split(":")[0] for i in issues)), store=r["store"]))
    if rows:
        ok = [t for t in table if t["status"] == "ok"]
        absent = [t for t in table if t["own"] == 0]
        if ok:
            good.append(f"اکالا: در {len(ok)} از {len(table)} فروشگاه اکتیو کامل، موجود و با قیمت عادی است.")
        if len(absent) >= 3:
            out.append(_f("STORES_ABSENT", "store", "high", "okala", None, f"اکالا: اکتیو در {len(absent)} فروشگاه نیست",
                          f"اکالا: از {len(table)} فروشگاهی که به این نقطه می‌رسانند، {len(absent)} فروشگاه هیچ محصول اکتیوی ندارند: "
                          + "، ".join(t["name"] for t in absent[:5]) + ("…" if len(absent) > 5 else "") + ".",
                          "این فروشگاه‌ها از پخش‌کننده‌ی اکتیو خرید نمی‌کنند یا تأمینشان قطع شده است.",
                          "فهرست این فروشگاه‌ها به مدیر فروش داده شود تا پخش‌کننده سراغشان برود.",
                          "حضور در همه‌ی فروشگاه‌های اکالا",
                          {"platform": "okala", "day": rep["date"], "stores": [t["store"] for t in absent]},
                          f"{len(absent)}/{len(table)}"))
    return table


# ---------------------------------------------------------------- products, search words, data
def _products(rep: dict, out: list) -> None:
    for p, rows in (rep.get("products") or {}).items():
        gone = [r for r in rows if r.get("out_n") and not r.get("in_n")]
        if gone:
            site = SITE.get(p, p)
            out.append(_f("PRODUCTS_OUT", "stock", "medium" if len(gone) >= 3 else "low", p, None,
                          f"{site}: {len(gone)} محصول اکتیو کاملاً ناموجود",
                          f"{site}: این محصولات اکتیو هیچ‌جا موجود نیستند: " + "، ".join(r["title"] for r in gone[:5])
                          + ("…" if len(gone) > 5 else "") + ".",
                          "موجودی این محصولات به سایت نرسیده یا تولید آن‌ها متوقف است.",
                          f"موجودی این محصولات در {site} پر شود، یا اگر دیگر تولید نمی‌شوند از فهرست سایت برداشته شوند.",
                          "صفحه‌ی ناموجود مشتری را به محصول رقیب می‌فرستد",
                          {"platform": p, "day": rep["date"], "titles": [r["title"] for r in gone]},
                          ",".join(sorted(r["title"] for r in gone))[:200]))


def _search(rep: dict, out: list) -> None:
    for k in rep.get("keywords") or []:
        for p, v in k["platforms"].items():
            site = SITE.get(p, p)
            if v.get("own_first") is None:
                out.append(_f("SEARCH_ABSENT", "search", "medium", p, None, f"{site}، «{k['keyword']}»: اکتیو نیست",
                              f"{site}، جست‌وجوی «{k['keyword']}»: در {v.get('looked_at')} نتیجه‌ی اول اکتیو نیست"
                              + (f" (اول: {v['leader']})." if v.get("leader") else "."),
                              "عنوان محصولات اکتیو این کلمه را ندارد یا رقیب کلمه را خریده است.",
                              "در صفحه‌ی «بنرها و کلمات جست‌وجو» ایجنت بازار برای این کلمه پیشنهاد داده است.",
                              "دیده‌شدن در جست‌وجوی مشتری", {"platform": p, "keyword": k["keyword"], **v},
                              "absent", store=None, queue=False))
            elif v["own_first"] > 10 and v.get("leader") != OWN:
                out.append(_f("SEARCH_LOW", "search", "low", p, None, f"{site}، «{k['keyword']}»: اکتیو پایین",
                              f"{site}، جست‌وجوی «{k['keyword']}»: اولین محصول اکتیو در جایگاه {v['own_first']} است.",
                              "رقیب‌ها بالاترند؛ شاید کلمه را خریده‌اند یا فروش بیشتری دارند.",
                              "در صفحه‌ی «بنرها و کلمات جست‌وجو» ایجنت بازار برای این کلمه پیشنهاد داده است.",
                              "دیده‌شدن در جست‌وجوی مشتری", {"platform": p, "keyword": k["keyword"], **v},
                              str(v["own_first"]), queue=False))


def _data(rep: dict, out: list) -> None:
    for q in (rep.get("quality") or {}).get("platforms") or []:
        p, site = q["platform"], SITE.get(q["platform"], q["platform"])
        bad = [c["text"] for c in q.get("checks") or [] if c.get("level") in ("warn", "bad")]
        if q["level"] in ("low", "medium") and bad:
            out.append(_f("DATA", "data", "medium" if q["level"] == "low" else "low", p, None,
                          f"{site}: اعتماد به عددهای امروز {'پایین' if q['level'] == 'low' else 'متوسط'} است",
                          f"{site}: " + " ".join(bad[:3]),
                          "جمع‌آوری امروز کامل نبوده یا سایت شکل داده‌اش را عوض کرده است.",
                          "تا رفع این مشکل، برای تصمیم‌های این سایت به عددهای امروز تکیه نکنید؛ مشکل‌های جمع‌آوری در صفحه‌ی بنرها آمده است.",
                          "تصمیم روی عدد درست", {"platform": p, "day": rep["date"], "level": q["level"], "checks": bad},
                          q["level"]))


# ---------------------------------------------------------------- scorecard and plan
def _verdict(own, rival, higher_is_better=True, tol=0.0):
    if own is None or rival is None:
        return None
    if abs(own - rival) <= tol:
        return "even"
    return "ahead" if (own > rival) == higher_is_better else "behind"


def scorecard(rep: dict) -> list[dict]:
    rows = []
    for p, lg in (rep.get("league") or {}).items():
        for kind in ("all", *CORE):
            L = lg.get(kind)
            if not L or L["offers"] < MIN_OFFERS:
                continue
            own, real = _rows(L)
            if not own:
                continue
            leader = real[0] if real else None
            rival = _main_rival(own, real) or leader

            def row(factor, o, r, who, better=True, tol=0.0, unit=""):
                rows.append({"platform": p, "kind": kind, "factor": factor, "own": o, "rival": r, "rival_brand": who,
                             "unit": unit, "verdict": _verdict(o, r, better, tol)})
            if leader:
                row("share", own["share"], leader["share"], leader["brand"], tol=1, unit="%")
                row("assortment", own["products"], leader["products"], leader["brand"])
                if kind != "all":
                    row("shelf", own.get("rank_med"), leader.get("rank_med"), leader["brand"], better=False, tol=1)
            if rival and kind != "all":
                if rival.get("price_index") and not rival.get("price_doubt"):
                    row("price", 100, rival["price_index"], rival["brand"], better=False, tol=5, unit="شاخص")
                row("discount", own.get("disc_share"), rival.get("disc_share"), rival["brand"], tol=5, unit="%")
                row("stock", own.get("in_stock"), rival.get("in_stock"), rival["brand"], tol=2, unit="%")
    return rows


PLAN = {
    "presence": ("اکتیو را به قفسه‌هایی که در آن نیست برسانید", 1.4),
    "store": ("شعبه‌ها را یکی‌یکی کامل کنید: محصول اصلی، موجودی و قیمت درست", 1.3),
    "stock": ("ناموجودی را صفر کنید", 1.3),
    "price": ("قیمت هر کیلو را در دسته‌هایی که اکتیو گران‌تر است بازبینی کنید", 1.2),
    "share": ("سهم از قفسه را با محصول و پخش بیشتر بالا ببرید", 1.1),
    "assortment": ("محصولات جاافتاده‌ی اکتیو را در سایت‌ها فهرست کنید", 1.1),
    "discount": ("برنامه‌ی تخفیف را هم‌پای رقیب کنید", 1.0),
    "shelf": ("جایگاه بالاتر در فهرست سایت‌ها بگیرید", 0.9),
    "trend": ("افت‌های امروز را پیگیری کنید تا تکرار نشوند", 0.9),
    "data": ("مشکل داده را حل کنید تا تصمیم روی عدد درست باشد", 0.8),
}


def plan(found: list[dict], top: int = 6) -> list[dict]:
    by: dict[str, list[dict]] = {}
    for f in found:
        if f["factor"] in PLAN:
            by.setdefault(f["factor"], []).append(f)
    items = []
    for factor, fs in by.items():
        title, w = PLAN[factor]
        score = round(w * sum(SEV_RANK[f["severity"]] for f in fs), 1)
        fs = sorted(fs, key=lambda f: -SEV_RANK[f["severity"]])
        items.append({"factor": factor, "factor_fa": FACTOR_FA[factor], "title": title, "score": score,
                      "count": len(fs), "high": sum(1 for f in fs if f["severity"] == "high"),
                      "where": [f["title"] for f in fs[:4]], "steps": list(dict.fromkeys(f["action"] for f in fs))[:3],
                      "findings": [f["id"] for f in fs]})
    items.sort(key=lambda i: -i["score"])
    return items[:top]


# ---------------------------------------------------------------- everything
def analyse(rep: dict) -> dict:
    found: list[dict] = []
    good: list[str] = []
    official = {r["kind"]: r["official"] for r in ((rep.get("catalog") or {}).get("rows") or [])}
    relevant = _relevant(rep)
    for p, lg in (rep.get("league") or {}).items():
        for kind, L in lg.items():
            if L["offers"] < MIN_OFFERS or (kind != "all" and kind not in relevant):
                continue
            _kind(p, kind, L, rep, official, found, good)
    _trend(rep, relevant, found)
    stores = _stores(rep, found, good)
    _products(rep, found)
    _search(rep, found)
    _data(rep, found)
    found.sort(key=lambda f: (-SEV_RANK[f["severity"]], f["factor"], f["id"]))
    sc = scorecard(rep)
    by_factor: dict[str, dict] = {}
    for f in found:
        x = by_factor.setdefault(f["factor"], {"factor": f["factor"], "factor_fa": FACTOR_FA[f["factor"]],
                                                "high": 0, "medium": 0, "low": 0})
        x[f["severity"]] += 1
    return {"day": rep["date"], "previous": rep.get("previous"), "findings": found, "strengths": good,
            "scorecard": sc, "plan": plan(found), "stores": stores,
            "stores_total": (rep.get("stores") or {}).get("stores", 0),
            "core_products": (rep.get("stores") or {}).get("core") or [],
            "by_factor": sorted(by_factor.values(), key=lambda x: (-x["high"], -x["medium"], -x["low"])),
            "counts": {s: sum(1 for f in found if f["severity"] == s) for s in ("high", "medium", "low")},
            "ahead": sum(1 for r in sc if r["verdict"] == "ahead"), "behind": sum(1 for r in sc if r["verdict"] == "behind")}
