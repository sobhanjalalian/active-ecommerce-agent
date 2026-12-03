"""Banner (media placement) parsers for Digikala and Okala, and the brand behind each banner.

Pure functions: no network, no database. `placements_collect.py` does the polite fetching and calls these.

VERIFIED LIVE on 2026-12-03 in the built-in browser, anonymous (no login, no cookies, no token), the same
answers a shopper's browser gets:

Digikala (api.digikala.com, robots.txt answers 404)
  home      GET /discovery/api/v1/home
              -> {"data": {"widgets": [{"id", "type", "utm", "data": {"items": [...], "show_type"}}            (filled)
                                        or {"id", "type", "utm", "url": <widget url>}, ...]}}            (loaded later)
  widget    GET /discovery/api/v1/widget-factory/widget/<id>
              -> {"data": {"id", "type", "utm", "data": {"items": [...], "show_type"}}}
  * banner widgets are type "dkms_banner" (show_type "slider" = the big rotating slider, "banner" = fixed banners
    at the top / middle of the page) and "image_carousel" with utm "brands_web" («محبوب‌ترین برندها»).
  * a banner item: {"id", "title", "url": {"url"}, "image": {"url"}}. Bought banners are titled
    «پارتنرشیپ-<brand>» (partnership-<brand>); other titles are Digikala's own promotions (gold, Digi Style ...).
  * a widget whose items are empty is a slot nobody holds today.
  autocomplete GET /discovery/api/v1/autocomplete?q=<text>
              -> {"data": {"categories": [{"keyword", "category"}], "auto_complete": [{"keyword"}], "trends": [...]}}
              the words the site suggests while a shopper types: a list in the site's order, not search volumes.

Okala (apigateway.okala.com, robots.txt answers 404)
  stores    GET /api/opex/v4/stores/nearby?latitude=<lat>&longitude=<lon>
              -> {"success": true, "data": {"stores": [{"storeId", "storeName", ...}]}}
  banners   GET /api/azarakhsh/v1/widgets/profiles/relevant?pageName=<n>&platform=0&StoreIds=<id>&StoreIds=...
              pageName 1 = home page, 0 = store page, 4 = search page (2, 3, 5-7 answered empty; 8+ answer 400)
              -> [{"designType", "displayPriority", "items": [{"id", "name", "link", "fileAddress", "exposure",
                   "widgetProfileItemMediaBrandGuids", "startDateTime", "endDateTime", "displayPriority"}]}]
  * `exposure` is 100, 50 or 25: the share of page loads that show the banner. These are exactly the slider
    types A, B and C of the media plan (app/media/model.py). The answer changes from one load to the next (the
    B and C banners take turns), so a page is read several times and every banner seen is kept.
  * designType 0 = main slider, 1 = top store banner, 3 = Okala's own service shortcuts, 6 = banner pairs.
  * `name` is the media team's internal label, e.g. «360-Azar-W1-Pril-HomeA» or «ad-service-uni-cif-sliderhome-azar»:
    the brand is read from it. `widgetProfileItemMediaBrandGuids` is the advertiser's id (the same id on every
    banner of that brand), so a brand found once in a name is remembered for its id (market_checks/banner_brands.json).
  * a banner without a brand id is Okala's own promotion (weekend offers, its services): kept, marked `house`.

Snapp Market: the home page sections (svc.snapp.market/express-home/...) answer 401 without the guest token the
web app fetches for itself. This project never sends a token, so Snapp Market banners are reported AUTH_REQUIRED
and can be typed in from a screenshot instead (dataset media_placements).

If a shape stops holding, the parser raises ParseError and nothing is saved for that platform: nothing is guessed.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import quote, urlencode

from app.connectors.base import ParseError
from app.intelligence import brand_market as bm

ROOT = Path(__file__).resolve().parents[2]
GUID_FILE = ROOT / "market_checks" / "banner_brands.json"

DK_BASE = "https://api.digikala.com"
DK_HOME_PATH = "/discovery/api/v1/home"
DK_WIDGET_PATH = "/discovery/api/v1/widget-factory/widget/{id}"
DK_AUTOCOMPLETE_PATH = "/discovery/api/v1/autocomplete"
DK_BANNER_TYPES = {"dkms_banner", "image_carousel"}

OK_BASE = "https://apigateway.okala.com"
OK_STORES_PATH = "/api/opex/v4/stores/nearby"
OK_WIDGETS_PATH = "/api/azarakhsh/v1/widgets/profiles/relevant"
OK_LAT, OK_LON = 35.737156785003556, 51.41540956014044          # okala.com's own default point
OK_PAGES = {"home": 1, "store": 0, "search": 4}
OK_DESIGN = {0: "main_slider", 1: "store_top", 3: "service_shortcuts", 6: "banner_pair"}

SM_HOME_URL = "https://svc.snapp.market/express-home/sections/mega-banner?lat=35.773643&long=51.418311"

PARTNER = "پارتنرشیپ"
SHARE_CLASS = {100: "A", 50: "B", 25: "C"}
CLASS_TYPE = {"A": "slider_a", "B": "slider_b", "C": "slider_c"}

# Latin brand names seen in banner labels -> the Persian name the market pages use. Extended at import time with
# every Latin alias of the brand list (brand_market.BRANDS + market_checks/brand_lexicon.json).
LATIN = {
    "active": "اکتیو", "golrang": "گلرنگ", "persil": "پرسیل", "pril": "پریل", "softlan": "سافتلن", "tage": "تاژ",
    "taj": "تاژ", "tazh": "تاژ", "ariel": "آریل", "domestos": "دامستوس", "cif": "سیف", "clear": "کلییر", "dove": "داو",
    "lux": "لوکس", "omo": "اومو", "emo": "امو", "comfort": "کامفورت", "schauma": "شاوما", "pakanplast": "پاکان پلاست",
    "pakban": "پاکبان", "petroclean": "پتروکلین", "mazmaz": "مزمز", "delvese": "دلوسه", "nestle": "نستله",
    "test": "تست", "barf": "برف", "purex": "پورکس", "porex": "پورکس", "vanish": "ونیش", "lenor": "لنور",
    "fairy": "فیری", "finish": "فینیش", "nivea": "نیوآ", "sehat": "صحت", "rexona": "رکسونا", "sunsilk": "سان سیلک",
    "caspian": "کاسپین", "bingo": "بینگو", "homeplus": "هوم پلاس", "sepid": "سپید", "firooz": "فیروز",
    "mybaby": "مای بیبی", "pino": "پینو بیبی", "dorto": "دورتو", "nevitex": "نویتکس", "bama": "باما", "vernel": "ورنل",
    "head": "هد اند شولدرز", "pantene": "پنتن", "gillette": "ژیلت", "kalleh": "کاله", "pegah": "پگاه",
}
# A company that owns several brands: skipped when a brand follows it in the label (Henkel-pril -> Pril).
COMPANY = {"henkel", "uni", "unilever", "pg", "pandg", "procter", "golrangind"}
# Words of the media team's labels that never name the advertiser.
_SKIP = set("""
ad ads service adservice campagin campaign camp promo banner slider sliderhome home homea homeb homec store storea storeb
storec search searcha searchb searchc search1 search2 search3 type typea typeb typec a b c fri sat sun mon tue wed thu we
weekend co new offer top middle week w1 w2 w3 w4 w5 azar dey bahman esfand farvardin ordibehesht khordad tir mordad
shahrivar mehr aban yalda black friday
""".split())


def _latin_aliases() -> dict:
    out = dict(LATIN)
    for canon, aliases in bm.BRANDS:
        for a in aliases:
            a = bm.norm(a).lower()
            if re.fullmatch(r"[a-z][a-z ]+", a):
                out.setdefault(a.replace(" ", ""), canon)
    return out


# ---------------------------------------------------------------- brand of a banner
def _tokens(name: str) -> list[str]:
    t = bm.norm(name).lower()
    out = []
    for w in re.split(r"[^a-z0-9؀-ۿ]+", t):
        w = re.sub(r"^\d+", "", w)                       # «360mazmaz» -> «mazmaz»
        if w and not re.fullmatch(r"\d+|w\d+", w):
            out.append(w)
    return out


def label_brand(name: str) -> tuple[str | None, bool]:
    """(advertiser, sure) named in a media label such as «360-Azar-W1-Pril-HomeA».

    sure = the word is a known brand name. Otherwise the first unknown Latin word is returned (it may be a
    product, e.g. «campagin-360parmesan»), marked unsure: shown, but never learned as that advertiser id's brand.
    """
    latin = _latin_aliases()
    toks = [w for w in _tokens(name) if w not in _SKIP]
    known = [latin[w] for w in toks if w in latin]
    if known:
        return known[0], True
    rest = [w for w in toks if w not in COMPANY and re.fullmatch(r"[a-z]{3,}", w)]
    return (rest[0], False) if rest else (None, False)


def brand_from_label(name: str) -> str | None:
    """The advertiser named in a media label, or None when it names none (see label_brand)."""
    return label_brand(name)[0]


def partner_brand(title: str | None) -> str | None:
    """«پارتنرشیپ-وچه» -> «وچه» (the brand Digikala sold the banner to); None for Digikala's own promotions."""
    t = bm.norm(title)
    if not t.startswith(PARTNER):
        return None
    b = t[len(PARTNER):].strip(" -_:")
    if not b:
        return None
    if re.fullmatch(r"[A-Za-z0-9 ]+", b):
        return brand_from_label(b) or b.lower()
    return bm.brand_of(b, b)


def load_guids(path: Path | None = None) -> dict[str, str]:
    f = path or GUID_FILE
    if not f.exists():
        return {}
    try:
        return dict(json.loads(f.read_text(encoding="utf-8")).get("guids") or {})
    except (ValueError, AttributeError):
        return {}


def save_guids(guids: dict[str, str], path: Path | None = None) -> None:
    f = path or GUID_FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    doc = {"note": "Okala advertiser id (widgetProfileItemMediaBrandGuids) -> brand, learned from banner labels "
                   "by app/connectors/placements_collect.py. Correct a wrong line by hand; it is kept.",
           "guids": dict(sorted(guids.items(), key=lambda kv: kv[1]))}
    f.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- Digikala
def _json(body: str):
    try:
        return json.loads(body)
    except (TypeError, ValueError):
        raise ParseError("response is not JSON (blocked, challenge page, or the endpoint changed)") from None


def dk_home_url(base: str = DK_BASE) -> str:
    return base.rstrip("/") + DK_HOME_PATH


def dk_widget_url(wid, base: str = DK_BASE) -> str:
    return base.rstrip("/") + DK_WIDGET_PATH.format(id=int(wid))


def dk_autocomplete_url(q: str, base: str = DK_BASE) -> str:
    return base.rstrip("/") + DK_AUTOCOMPLETE_PATH + "?q=" + quote(q)


def dk_home_widgets(body: str) -> list[dict]:
    """Banner widgets of the home page: [{"id", "type", "utm", "show_type", "items" (None = load it separately)}]."""
    doc = _json(body)
    widgets = ((doc or {}).get("data") or {}).get("widgets") if isinstance(doc, dict) else None
    if not isinstance(widgets, list):
        raise ParseError("Digikala home answer without data.widgets")
    out = []
    for w in widgets:
        if not isinstance(w, dict) or w.get("type") not in DK_BANNER_TYPES or w.get("id") is None:
            continue
        d = w.get("data") if isinstance(w.get("data"), dict) else None
        items = d.get("items") if d and isinstance(d.get("items"), list) else None
        out.append({"id": int(w["id"]), "type": w["type"], "utm": w.get("utm") or "",
                    "show_type": (d or {}).get("show_type"), "items": items})
    if not out:
        raise ParseError("Digikala home answer has no banner widget (dkms_banner / image_carousel)")
    return out


def dk_widget(body: str) -> dict:
    doc = _json(body)
    w = (doc or {}).get("data") if isinstance(doc, dict) else None
    if not isinstance(w, dict) or w.get("id") is None:
        raise ParseError("Digikala widget answer without data.id")
    d = w.get("data") if isinstance(w.get("data"), dict) else {}
    items = d.get("items") if isinstance(d.get("items"), list) else []
    return {"id": int(w["id"]), "type": w.get("type"), "utm": w.get("utm") or "", "show_type": d.get("show_type"),
            "title": d.get("title"), "items": items}


def _zone(utm: str) -> str:
    z = re.sub(r"_homepage_tab_all$", "", utm or "")
    return {"banner_slider": "slider", "brands_web": "popular_brands"}.get(z, z.replace("dkms_", "") or "banner")


def _url(x) -> str | None:
    if isinstance(x, dict):
        return x.get("url")
    return x if isinstance(x, str) else None


def dk_banners(widgets: list[dict], observed_at: str) -> list[dict]:
    """Every banner of the Digikala home page widgets (as given by dk_home_widgets + dk_widget), in page order.

    The big slider serves all its banners on every load, so each counts as type A (shown 100%); Digikala does not
    publish shares the way Okala does. Fixed banners are always on the page (A as well). The popular-brands row is a
    carousel. A banner titled «پارتنرشیپ-…» is a bought one; anything else is Digikala's own promotion (`house`).
    """
    out = []
    for w in widgets:
        zone = _zone(w["utm"])
        carousel = w["type"] == "image_carousel"
        for pos, it in enumerate(w.get("items") or [], start=1):
            if not isinstance(it, dict):
                continue
            title = bm.norm(it.get("title")) or None
            if carousel:
                adv, src = (bm.brand_of(title, title) if title else None), "carousel title"
                key = f"dk-{w['id']}-{title}"
            else:
                adv, src = partner_brand(title), "partner title"
                key = f"dk-{it.get('id')}"
            out.append({
                "key": key, "page": "home", "zone": zone, "widget": w["id"],
                "placement_type": "carousel" if carousel else "slider_a",
                "share_class": None if carousel else "A", "exposure": 100, "position": pos,
                "advertiser": adv, "brand_source": src if adv else None, "house": adv is None,
                "title": title, "name": title, "target_url": _url(it.get("url")), "image_url": _url(it.get("image")),
                "start": None, "end": None, "seen": 1, "loads": 1, "observed_at": observed_at,
            })
    return out


def dk_suggestions(body: str) -> list[str]:
    """Autocomplete words in the site's order (category suggestions first), without repeats."""
    doc = _json(body)
    d = (doc or {}).get("data") if isinstance(doc, dict) else None
    if not isinstance(d, dict):
        raise ParseError("Digikala autocomplete answer without data")
    words = []
    for block in ("categories", "auto_complete"):
        for x in d.get(block) or []:
            w = bm.norm((x or {}).get("keyword")) if isinstance(x, dict) else ""
            if w and w not in words:
                words.append(w)
    return words


# ---------------------------------------------------------------- Okala
def ok_stores_url(base: str = OK_BASE, lat: float = OK_LAT, lon: float = OK_LON) -> str:
    return base.rstrip("/") + OK_STORES_PATH + "?" + urlencode({"latitude": lat, "longitude": lon})


def ok_widgets_url(page: str, store_ids: list[int], base: str = OK_BASE) -> str:
    if page not in OK_PAGES:
        raise ValueError(f"unknown Okala page {page!r}; one of {', '.join(OK_PAGES)}")
    q = [("pageName", OK_PAGES[page]), ("platform", 0)] + [("StoreIds", int(s)) for s in store_ids]
    return base.rstrip("/") + OK_WIDGETS_PATH + "?" + urlencode(q)


def ok_store_ids(body: str) -> list[int]:
    doc = _json(body)
    if not isinstance(doc, dict) or doc.get("success") is False:
        raise ParseError("Okala stores answer is an error")
    stores = ((doc.get("data") or {}).get("stores")) if isinstance(doc.get("data"), dict) else None
    if not isinstance(stores, list):
        raise ParseError("Okala stores answer without data.stores")
    ids = []
    for s in stores:
        v = s.get("storeId") if isinstance(s, dict) else None
        if isinstance(v, (int, float)) and int(v) not in ids:
            ids.append(int(v))
    return ids


def ok_banners(body: str, page: str, observed_at: str, guids: dict[str, str] | None = None) -> list[dict]:
    """Banners of one Okala page load. `guids` (advertiser id -> brand) is read and extended in place."""
    doc = _json(body)
    if not isinstance(doc, list):
        raise ParseError("Okala banner answer is not a list of widgets")
    guids = guids if guids is not None else {}
    out = []
    for w in doc:
        if not isinstance(w, dict) or not isinstance(w.get("items"), list):
            raise ParseError("Okala widget without an items list")
        design = w.get("designType")
        zone = f"{OK_DESIGN.get(design, f'design{design}')}" + (f"-{w['displayPriority']}" if w.get("displayPriority") else "")
        for pos, it in enumerate(w["items"], start=1):
            if not isinstance(it, dict) or it.get("id") is None:
                raise ParseError("Okala banner without an id")
            name = bm.norm(it.get("name")) or None
            ids = [g for g in (it.get("widgetProfileItemMediaBrandGuids") or []) if isinstance(g, str)]
            label, sure = label_brand(name or "") if ids else (None, False)
            known = next((guids[g] for g in ids if g in guids), None)
            if sure:
                adv, src = label, "label"
                for g in ids:
                    guids.setdefault(g, label)
            elif known:
                adv, src = known, "advertiser id"
            else:
                adv, src = label, ("label, unsure" if label else None)
            exp = it.get("exposure")
            exp = int(exp) if isinstance(exp, (int, float)) else None
            cls = SHARE_CLASS.get(exp)
            if design == 3:
                ptype = "other"
            elif page == "store":
                ptype = "store_banner"
            else:
                ptype = CLASS_TYPE.get(cls, "other")
            out.append({
                "key": f"ok-{int(it['id'])}", "page": page, "zone": zone, "widget": design,
                "placement_type": ptype, "share_class": cls, "exposure": exp, "position": pos,
                "advertiser": adv, "brand_source": src, "house": not ids, "advertiser_ids": ids,
                "title": name, "name": name, "target_url": it.get("link"), "image_url": it.get("fileAddress"),
                "start": it.get("startDateTime"), "end": it.get("endDateTime"),
                "seen": 1, "loads": 1, "observed_at": observed_at,
            })
    return out


def merge_loads(loads: list[list[dict]]) -> list[dict]:
    """Several loads of the same page -> one list: each banner once, with how many of the loads showed it."""
    n = len(loads)
    merged: dict[str, dict] = {}
    for banners in loads:
        for b in banners:
            if b["key"] in merged:
                merged[b["key"]]["seen"] += 1
            else:
                merged[b["key"]] = {**b, "seen": 1}
    out = list(merged.values())
    for b in out:
        b["loads"] = n
    return out


def fill_from_guids(banners: list[dict], guids: dict[str, str]) -> None:
    """A banner read before its advertiser id was learned (in the same run) gets the brand now."""
    for b in banners:
        if b.get("brand_source") in (None, "label, unsure") and b.get("advertiser_ids"):
            known = next((guids[g] for g in b["advertiser_ids"] if g in guids), None)
            if known:
                b["advertiser"], b["brand_source"] = known, "advertiser id"
