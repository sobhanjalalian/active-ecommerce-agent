"""Dataset contracts: required fields, types and validation rules for each importable dataset.

`validate(dataset, row)` returns (normalized_row, issues). A row with any issue of level "error"
goes to quarantine; nothing is silently coerced (an empty cell stays None, it never becomes 0).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.config import PLATFORMS, env
from app.media.model import PLACEMENT_TYPES

IMPORT_TZ = ZoneInfo(env("IMPORT_TIMEZONE", "Asia/Tehran"))   # for timestamps without an offset
ATTRIBUTION_METHODS = ("platform_reported", "click_based", "view_based", "campaign_level", "manual", "unknown")
AVAILABILITY = ("in_stock", "out_of_stock", "unknown")


@dataclass
class Issue:
    field: str
    code: str
    message: str

    def as_dict(self):
        return {"field": self.field, "code": self.code, "message": self.message}


class _Row:
    """Typed accessors that record issues instead of raising."""

    def __init__(self, raw: dict):
        self.raw = {str(k).strip().lower(): v for k, v in raw.items()}
        self.issues: list[Issue] = []

    def _get(self, f):
        v = self.raw.get(f)
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        return v.strip() if isinstance(v, str) else v

    def text(self, f, required=False):
        v = self._get(f)
        if v is None and required:
            self.issues.append(Issue(f, "missing", "required field is empty"))
        return None if v is None else str(v)

    def number(self, f, required=False, integer=False, min_value=None):
        v = self._get(f)
        if v is None:
            if required:
                self.issues.append(Issue(f, "missing", "required field is empty"))
            return None
        try:
            x = float(str(v).replace(",", "")) if not isinstance(v, (int, float)) else float(v)
        except ValueError:
            self.issues.append(Issue(f, "type", f"not a number: {v!r}"))
            return None
        if x != x:                                    # NaN
            self.issues.append(Issue(f, "type", "NaN"))
            return None
        if integer and x != int(x):
            self.issues.append(Issue(f, "type", f"not an integer: {v!r}"))
            return None
        if min_value is not None and x < min_value:
            self.issues.append(Issue(f, "range", f"must be ≥ {min_value}, got {x:g}"))
            return None
        return int(x) if integer else x

    def timestamp(self, f, required=False):
        v = self._get(f)
        if v is None:
            if required:
                self.issues.append(Issue(f, "missing", "required field is empty"))
            return None
        try:
            dt = v if isinstance(v, datetime) else datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        except ValueError:
            self.issues.append(Issue(f, "type", f"not an ISO-8601 timestamp: {v!r}"))
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=IMPORT_TZ)
        dt = dt.astimezone(timezone.utc)
        if dt > datetime.now(timezone.utc) + timedelta(minutes=5):
            self.issues.append(Issue(f, "future", f"timestamp is in the future: {dt.isoformat()}"))
            return None
        return dt

    def day(self, f, required=False, allow_future=False):
        v = self._get(f)
        if v is None:
            if required:
                self.issues.append(Issue(f, "missing", "required field is empty"))
            return None
        try:
            d = v.date() if isinstance(v, datetime) else v if isinstance(v, date) else date.fromisoformat(str(v)[:10])
        except ValueError:
            self.issues.append(Issue(f, "type", f"not a date (YYYY-MM-DD): {v!r}"))
            return None
        if not allow_future and d > datetime.now(IMPORT_TZ).date():
            self.issues.append(Issue(f, "future", f"date is in the future: {d}"))
            return None
        return d

    def choice(self, f, options, required=False, default=None):
        v = self.text(f, required=required)
        if v is None:
            return default
        v = v.lower()
        if v not in options:
            self.issues.append(Issue(f, "invalid", f"{v!r} is not one of {', '.join(options)}"))
            return None
        return v

    def platform(self, f="platform", allow_any=False):
        opts = PLATFORMS + (("*",) if allow_any else ())
        return self.choice(f, opts, required=True)


# ------------------------------------------------------------------ dataset validators
def _product_observation(r: _Row, max_discount: float) -> dict:
    out = {
        "platform": r.platform(),
        "platform_product_id": r.text("platform_product_id", required=True),
        "product_id": r.text("product_id"),
        "title": r.text("title"),
        "list_price": r.number("list_price"),
        "sale_price": r.number("sale_price", required=True),
        "availability": r.choice("availability", AVAILABILITY, default="unknown"),
        "observed_at": r.timestamp("observed_at", required=True),
        "source_url": r.text("source_url"),
    }
    sp, lp = out["sale_price"], out["list_price"]
    if sp is not None and sp <= 0:
        r.issues.append(Issue("sale_price", "range", "price must be positive"))
    if lp is not None and lp <= 0:
        r.issues.append(Issue("list_price", "range", "reference price must be positive (leave empty if not shown)"))
    disc = None
    if sp and lp and sp > 0 and lp > 0:
        if sp > lp * 1.0001:
            r.issues.append(Issue("sale_price", "inconsistent", "sale price above the displayed reference price"))
        else:
            disc = round((lp - sp) / lp, 6)
            if disc > max_discount:
                r.issues.append(Issue("list_price", "implausible", f"discount {disc:.0%} exceeds sanity limit {max_discount:.0%}"))
    out["discount_pct"] = disc
    return out


def _media_performance(r: _Row, _max_discount: float) -> dict:
    out = {
        "platform": r.platform(),
        "campaign_id": r.text("campaign_id", required=True),
        "date": r.day("date", required=True),
        "spend": r.number("spend", required=True, min_value=0),
        "impressions": r.number("impressions", integer=True, min_value=0),
        "clicks": r.number("clicks", integer=True, min_value=0),
        "attributed_orders": r.number("attributed_orders", integer=True, min_value=0),
        "attributed_revenue": r.number("attributed_revenue", min_value=0),
        "attribution_method": r.choice("attribution_method", ATTRIBUTION_METHODS, default="unknown"),
        "gross_margin": r.number("gross_margin"),
        "is_estimated": str(r.text("is_estimated") or "false").lower() in ("1", "true", "yes"),
    }
    if out["clicks"] is not None and out["impressions"] is not None and out["clicks"] > out["impressions"]:
        r.issues.append(Issue("clicks", "inconsistent", "more clicks than impressions"))
    if out["gross_margin"] is not None and not (0 < out["gross_margin"] <= 1):
        r.issues.append(Issue("gross_margin", "range", "gross margin must be a fraction in (0, 1]"))
    if (out["attributed_revenue"] is not None or out["attributed_orders"] is not None) \
            and out["attribution_method"] == "unknown":
        r.issues.append(Issue("attribution_method", "missing",
                              "attributed sales need an attribution method; sales are never attributed without evidence"))
    return out


def _discount_policy(r: _Row, _max_discount: float) -> dict:
    out = {
        "policy_id": r.text("policy_id", required=True),
        "platform": r.platform(allow_any=True),
        "product_id": r.text("product_id", required=True),
        "max_discount": r.number("max_discount", required=True),
        "valid_from": r.day("valid_from", required=True, allow_future=True),
        "valid_to": r.day("valid_to", required=True, allow_future=True),
        "priority": r.number("priority", integer=True) or 0,
    }
    if out["max_discount"] is not None and not (0 <= out["max_discount"] < 1):
        r.issues.append(Issue("max_discount", "range", "cap must be a fraction in [0, 1)"))
    if out["valid_from"] and out["valid_to"] and out["valid_from"] > out["valid_to"]:
        r.issues.append(Issue("valid_to", "range", "valid_to is before valid_from"))
    return out


def _media_placement(r: _Row, _max_discount: float) -> dict:
    out = {
        "platform": r.platform(),
        "placement_type": r.choice("placement_type", tuple(PLACEMENT_TYPES) + ("other",), required=True),
        "page": r.text("page"),
        "position": r.number("position", integer=True, min_value=1),
        "advertiser": r.text("advertiser"),
        "title": r.text("title"),
        "target_url": r.text("target_url"),
        "image_url": r.text("image_url"),
        "evidence_uri": r.text("evidence_uri"),
        "observed_at": r.timestamp("observed_at", required=True),
    }
    if out["advertiser"] is None and out["title"] is None:
        r.issues.append(Issue("advertiser", "missing", "neither advertiser nor banner title: nothing says whose banner it is"))
    return out


def _keyword_ranking(r: _Row, _max_discount: float) -> dict:
    kw = r.text("keyword", required=True)
    out = {
        "platform": r.platform(),
        "keyword": " ".join(kw.split()) if kw else None,
        "platform_product_id": r.text("platform_product_id", required=True),
        "product_id": r.text("product_id"),
        "title": r.text("title"),
        "brand": r.text("brand"),
        "rank": r.number("rank", required=True, integer=True, min_value=1),
        "is_sponsored": str(r.text("is_sponsored") or "false").lower() in ("1", "true", "yes"),
        "observed_at": r.timestamp("observed_at", required=True),
        "source_url": r.text("source_url"),
    }
    if out["keyword"] and len(out["keyword"]) > 200:
        r.issues.append(Issue("keyword", "range", "search word longer than 200 characters"))
    return out


DATASETS = {
    "product_observations": (_product_observation, ("platform", "platform_product_id", "observed_at")),
    "media_placements": (_media_placement, ("platform", "placement_type", "page", "position", "observed_at")),
    "keyword_rankings": (_keyword_ranking, ("platform", "keyword", "platform_product_id", "observed_at")),
    "media_performance": (_media_performance, ("platform", "campaign_id", "date")),
    "discount_policies": (_discount_policy, ("policy_id",)),
}


def validate(dataset: str, raw: dict, max_discount: float = 0.95) -> tuple[dict, list[Issue]]:
    fn, _ = DATASETS[dataset]
    r = _Row(raw)
    out = fn(r, max_discount)
    return out, r.issues


def natural_key(dataset: str, row: dict) -> tuple:
    return tuple(row.get(k) for k in DATASETS[dataset][1])
