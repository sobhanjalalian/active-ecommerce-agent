"""Promotion intelligence: turns normalized price observations into promotions with a history.

Displayed discount (what the shopper sees on the platform) is kept separate from the brand's approved
cap (`discount_policies`). Events per offer:

  STARTED            a displayed discount appears and no promotion is open
  DISCOUNT_CHANGED   the displayed discount of an open promotion moves by ≥ 0.1 percentage point
  ENDED              a fresh observation shows no discount (an observation without a reference price
                     cannot end a promotion: "unknown" is not "no discount")
  SUSPICIOUS_PRICE   the reference price jumped ≥ 20 % while a discount is shown (possible inflated
                     reference price), flagged for review, not judged

Processing is idempotent: observations at or before a promotion's last_seen_at are ignored and the
event table is unique per (promotion, type, observation).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import and_, insert, or_, select, update
from sqlalchemy.engine import Connection

from app.config import Settings
from app.db import as_utc, discount_policies, product_observations, promotion_events, promotions, utcnow

MIN_DISCOUNT = 0.005          # below half a percent is rounding, not a promotion
CHANGE_EPS = 0.001
SUSPICIOUS_LIST_JUMP = 0.20


def _open_promo(conn, platform, ppid):
    return conn.execute(select(promotions).where(and_(
        promotions.c.platform == platform, promotions.c.platform_product_id == ppid,
        promotions.c.status == "ACTIVE"))).mappings().first()


def _prev_observation(conn, o):
    t = product_observations
    return conn.execute(select(t).where(and_(t.c.platform == o["platform"], t.c.platform_product_id == o["platform_product_id"],
                                             t.c.observed_at < o["observed_at"]))
                        .order_by(t.c.observed_at.desc()).limit(1)).mappings().first()


def _event(conn, pid, etype, at, old, new, oid):
    exists = conn.execute(select(promotion_events.c.event_id).where(and_(
        promotion_events.c.promotion_id == pid, promotion_events.c.event_type == etype,
        promotion_events.c.observation_id == oid))).first()
    if not exists:
        conn.execute(insert(promotion_events).values(promotion_id=pid, event_type=etype, at=at, old_value=old,
                                                     new_value=new, observation_id=oid))
        return 1
    return 0


def process_observations(conn: Connection, observation_ids: list[int], settings: Settings | None = None) -> dict:
    t = product_observations
    obs = conn.execute(select(t).where(t.c.observation_id.in_(observation_ids))
                       .order_by(t.c.observed_at, t.c.observation_id)).mappings().all()
    n = 0
    for o in obs:
        at = as_utc(o["observed_at"])
        promo = _open_promo(conn, o["platform"], o["platform_product_id"])
        if promo and at <= as_utc(promo["last_seen_at"]):
            continue                                    # older or already processed
        disc = o["discount_pct"]
        prev = _prev_observation(conn, o)
        if (disc is not None and disc >= MIN_DISCOUNT and prev and prev["list_price"] and o["list_price"]
                and o["list_price"] >= prev["list_price"] * (1 + SUSPICIOUS_LIST_JUMP)):
            target = promo["promotion_id"] if promo else None
            if target is None:
                target = _start(conn, o, at)
                n += 1
                promo = _open_promo(conn, o["platform"], o["platform_product_id"])
            n += _event(conn, target, "SUSPICIOUS_PRICE", at, prev["list_price"], o["list_price"], o["observation_id"])
        if disc is not None and disc >= MIN_DISCOUNT:
            if promo is None:
                _start(conn, o, at)
                n += 1
            else:
                if abs((promo["discount_pct"] or 0) - disc) >= CHANGE_EPS:
                    n += _event(conn, promo["promotion_id"], "DISCOUNT_CHANGED", at, promo["discount_pct"], disc,
                                o["observation_id"])
                conn.execute(update(promotions).where(promotions.c.promotion_id == promo["promotion_id"]).values(
                    last_seen_at=at, discount_pct=disc, original_price=o["list_price"], displayed_price=o["sale_price"],
                    discount_amount=o["list_price"] - o["sale_price"], last_observation_id=o["observation_id"],
                    product_id=o["product_id"] or promo["product_id"]))
        elif disc is not None and promo is not None:     # known list price, no discount: promotion ended
            conn.execute(update(promotions).where(promotions.c.promotion_id == promo["promotion_id"]).values(
                status="ENDED", ended_at=at, last_seen_at=at, last_observation_id=o["observation_id"]))
            n += _event(conn, promo["promotion_id"], "ENDED", at, promo["discount_pct"], 0.0, o["observation_id"])
    return {"events": n}


def _start(conn, o, at) -> int:
    pid = conn.execute(insert(promotions).values(
        platform=o["platform"], platform_product_id=o["platform_product_id"], product_id=o["product_id"],
        status="ACTIVE", original_price=o["list_price"], displayed_price=o["sale_price"],
        discount_amount=(o["list_price"] - o["sale_price"]) if o["list_price"] else None,
        discount_pct=o["discount_pct"], first_seen_at=at, last_seen_at=at, last_observation_id=o["observation_id"],
        origin=o["origin"])).inserted_primary_key[0]
    _event(conn, pid, "STARTED", at, None, o["discount_pct"], o["observation_id"])
    return pid


# ------------------------------------------------------------------ policy check & queries
def applicable_cap(conn: Connection, platform: str, product_id: str | None, on: date) -> dict | None:
    """Most specific, then highest-priority approved cap valid on `on`. None = no policy (cap unknown)."""
    if not product_id:
        return None
    p = discount_policies
    rows = conn.execute(select(p).where(and_(
        or_(p.c.platform == platform, p.c.platform == "*"), or_(p.c.product_id == product_id, p.c.product_id == "*"),
        p.c.valid_from <= on, p.c.valid_to >= on))).mappings().all()
    if not rows:
        return None
    best = max(rows, key=lambda r: ((r["product_id"] != "*") + (r["platform"] != "*"), r["priority"]))
    return dict(best)


def freshness(last_seen: datetime, settings: Settings, now: datetime | None = None) -> str:
    return "STALE" if (now or utcnow()) - last_seen > timedelta(hours=settings.stale_after_hours) else "FRESH"


def _simulated_now(conn: Connection) -> datetime | None:
    """Simulated data has its own clock: its 'now' is its latest observation, not today's date
    (otherwise every sample promotion would look stale and none would be judged)."""
    from sqlalchemy import func
    t = conn.execute(select(func.max(product_observations.c.observed_at))
                     .where(product_observations.c.origin == "SIMULATED")).scalar()
    return as_utc(t) if t is not None else None


def list_promotions(conn: Connection, settings: Settings, *, platform=None, status=None, product_id=None,
                    breach_only=False, limit=50, offset=0, sort="-last_seen_at") -> dict:
    q = select(promotions)
    if platform:
        q = q.where(promotions.c.platform == platform)
    if status:
        q = q.where(promotions.c.status == status)
    if product_id:
        q = q.where(promotions.c.product_id == product_id)
    col = sort.lstrip("-")
    if col not in ("last_seen_at", "first_seen_at", "discount_pct", "platform"):
        col = "last_seen_at"
    q = q.order_by(promotions.c[col].desc() if sort.startswith("-") else promotions.c[col])
    out = []
    sim_now = _simulated_now(conn)
    titles = dict(conn.execute(select(product_observations.c.observation_id, product_observations.c.title)).all())
    for r in conn.execute(q).mappings():
        d = dict(r)
        d["title"] = titles.get(d["last_observation_id"])
        d["first_seen_at"], d["last_seen_at"], d["ended_at"] = (as_utc(d["first_seen_at"]), as_utc(d["last_seen_at"]),
                                                                as_utc(d["ended_at"]))
        cap = applicable_cap(conn, d["platform"], d["product_id"], d["last_seen_at"].date())
        d["policy_cap"] = cap["max_discount"] if cap else None
        d["policy_id"] = cap["policy_id"] if cap else None
        d["compliance"] = ("UNKNOWN_NO_POLICY" if cap is None or d["discount_pct"] is None else
                           "BREACH" if d["discount_pct"] > cap["max_discount"] + 1e-9 else "COMPLIANT")
        d["freshness"] = (freshness(d["last_seen_at"], settings, sim_now if d["origin"] == "SIMULATED" else None)
                          if d["status"] == "ACTIVE" else None)
        if not breach_only or d["compliance"] == "BREACH":
            out.append(d)
    return {"total": len(out), "items": out[offset:offset + limit]}


def history(conn: Connection, promotion_id: int) -> dict:
    p = conn.execute(select(promotions).where(promotions.c.promotion_id == promotion_id)).mappings().first()
    if p is None:
        raise KeyError(promotion_id)
    ev = conn.execute(select(promotion_events).where(promotion_events.c.promotion_id == promotion_id)
                      .order_by(promotion_events.c.at, promotion_events.c.event_id)).mappings().all()
    obs = conn.execute(select(product_observations).where(and_(
        product_observations.c.platform == p["platform"],
        product_observations.c.platform_product_id == p["platform_product_id"]))
        .order_by(product_observations.c.observed_at)).mappings().all()
    return {"promotion": dict(p), "events": [{**dict(e), "at": as_utc(e["at"])} for e in ev],
            "observations": [{"at": as_utc(o["observed_at"]), "sale_price": o["sale_price"], "list_price": o["list_price"],
                              "discount_pct": o["discount_pct"], "availability": o["availability"], "title": o["title"]}
                             for o in obs]}


def cross_platform(conn: Connection, product_id: str) -> list[dict]:
    """Latest active displayed discount of one internal product on each platform."""
    rows = conn.execute(select(promotions).where(and_(promotions.c.product_id == product_id,
                                                      promotions.c.status == "ACTIVE"))).mappings().all()
    return [{"platform": r["platform"], "platform_product_id": r["platform_product_id"],
             "discount_pct": r["discount_pct"], "displayed_price": r["displayed_price"],
             "last_seen_at": as_utc(r["last_seen_at"]), "origin": r["origin"]} for r in rows]
