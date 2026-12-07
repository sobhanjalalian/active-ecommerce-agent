"""The real data backend: V2 tables through a read-only SQLAlchemy engine, V1 views through api.ops.

Every method only reads. Tests use a fake with the same methods (tests/copilot/conftest.py).
"""

from __future__ import annotations


class DbBackend:
    def __init__(self, engine, settings=None, ops=None):
        self.engine = engine
        self._settings = settings
        self._ops_mod = ops

    # -- helpers
    def _cfg(self):
        if self._settings is None:
            from app.config import load_settings
            self._settings = load_settings()
        return self._settings

    def _ops(self):
        if self._ops_mod is None:
            from api import ops
            self._ops_mod = ops
        return self._ops_mod

    # -- V2 (database)
    def data_health(self) -> dict:
        from sqlalchemy import func, select
        from app.db import as_utc, ingestion_runs, quarantined_records
        with self.engine.connect() as c:
            rows = [dict(r) for r in c.execute(
                select(ingestion_runs).order_by(ingestion_runs.c.started_at.desc()).limit(50)).mappings()]
            q = {d: n for d, n in c.execute(select(quarantined_records.c.dataset, func.count())
                                            .group_by(quarantined_records.c.dataset)).all()}
        runs = [{"run_id": r["run_id"], "platform": r["platform"], "dataset": r["dataset"], "origin": r["origin"],
                 "status": r["status"], "fetched": r["records_fetched"], "valid": r["records_valid"],
                 "rejected": r["records_rejected"], "started_at": as_utc(r["started_at"])} for r in rows]
        return {"runs": runs, "quarantined_by_dataset": q}

    def availability(self, platform=None) -> list[dict]:
        """Latest availability of every product seen, counted per shop. Availability is a status
        (in_stock / out_of_stock / unknown); the data has no unit counts."""
        from collections import Counter
        from sqlalchemy import and_, select
        from sqlalchemy import func
        from app.db import as_utc, product_observations as po
        from app.intelligence.promotions import freshness
        newest = select(po.c.platform, po.c.platform_product_id, func.max(po.c.observed_at).label("m"))
        if platform:
            newest = newest.where(po.c.platform == platform)
        newest = newest.group_by(po.c.platform, po.c.platform_product_id).subquery()
        q = (select(po.c.platform, po.c.platform_product_id, po.c.title, po.c.availability, po.c.observed_at, po.c.origin)
             .join(newest, and_(po.c.platform == newest.c.platform,
                                po.c.platform_product_id == newest.c.platform_product_id,
                                po.c.observed_at == newest.c.m)))
        with self.engine.connect() as c:
            rows = [dict(r) for r in c.execute(q).mappings()]
        shops: dict[str, dict] = {}
        for r in rows:
            s = shops.setdefault(r["platform"], {"platform": r["platform"], "products": 0, "in_stock": 0, "out_of_stock": 0,
                                                 "unknown": 0, "out_titles": [], "observed_at": None, "origins": set()})
            s["products"] += 1
            key = r["availability"] if r["availability"] in ("in_stock", "out_of_stock") else "unknown"
            s[key] += 1
            if key == "out_of_stock":
                s["out_titles"].append(r["title"] or r["platform_product_id"])
            at = as_utc(r["observed_at"])
            s["observed_at"] = at if s["observed_at"] is None or at > s["observed_at"] else s["observed_at"]
            s["origins"].add(r["origin"])
        out = []
        for s in sorted(shops.values(), key=lambda x: x["platform"]):
            sim = s["origins"] == {"SIMULATED"}
            titles = Counter(s["out_titles"])                 # the same title can belong to several listings
            shown = [t if n == 1 else f"{t} ({n} مورد)" for t, n in sorted(titles.items())][:5]
            out.append({**s, "out_titles": shown, "origin": "SIMULATED" if sim else "|".join(sorted(s["origins"])),
                        "freshness": None if sim else freshness(s["observed_at"], self._cfg())})
        return out

    def promotions(self, platform=None) -> list[dict]:
        from app.intelligence import promotions as promo
        with self.engine.connect() as c:
            return promo.list_promotions(c, self._cfg(), platform=platform, status="ACTIVE", limit=10_000)["items"]

    def keywords(self, platform=None) -> list[dict]:
        from app.intelligence import keyword_store
        with self.engine.connect() as c:
            return keyword_store.overview(c, platform=platform)

    def placements(self, platform=None) -> list[dict]:
        from app.intelligence import placement_store
        with self.engine.connect() as c:
            return placement_store.overview(c, platform=platform)

    def media_kpis(self, platform=None) -> list[dict]:
        from app.analytics.kpi import media_kpis
        with self.engine.connect() as c:
            return media_kpis(c, group_by="platform", platform=platform)

    def budget_runs(self, limit=3) -> list[dict]:
        from sqlalchemy import select
        from app.db import as_utc, budget_optimization_runs as t
        with self.engine.connect() as c:
            rows = [dict(r) for r in c.execute(select(t).order_by(t.c.created_at.desc()).limit(limit)).mappings()]
        for r in rows:
            r["created_at"] = as_utc(r["created_at"])
        return rows

    def budget_whatif(self, total: float, scenario: str) -> dict:
        """The pure optimizer on the stored history, in memory. Nothing is written."""
        from app.config import PLATFORMS
        from app.optimization.budget import optimize
        from app.optimization.inputs import lines_from_history
        with self.engine.connect() as c:
            lines = lines_from_history(c, level="platform", platforms=list(PLATFORMS))
        res = optimize(lines, total, scenario)
        res["history_spend_total"] = sum(x.historical_spend or 0.0 for x in lines)     # to tell when the question is far from the data
        return res

    def recommendations(self, status="PENDING", limit=5) -> dict:
        from app.agents import recommendations as reco
        with self.engine.connect() as c:
            return reco.list_recommendations(c, status=status, limit=limit)

    def recommendation(self, rid: str) -> dict:
        from app.agents import recommendations as reco
        with self.engine.connect() as c:
            return reco.get(c, rid)                 # KeyError when it does not exist

    def audit(self, limit=5) -> list[dict]:
        from app.governance import list_audit
        with self.engine.connect() as c:
            return list_audit(c, limit=limit)

    def last_decision(self) -> dict | None:
        """The latest approve / edit / reject by a person (the agents only create recommendations)."""
        from app.governance import list_audit
        rows = []
        with self.engine.connect() as c:
            for action in ("recommendation.approved", "recommendation.edited", "recommendation.rejected"):
                rows += list_audit(c, limit=1, action=action)
        return max(rows, key=lambda r: r["audit_id"]) if rows else None

    # -- V1 (sample workbook + case store)
    def matching_summary(self) -> dict:
        return self._ops().matching_view()["summary"]

    def cases_counts(self) -> dict:
        return self._ops().counts()

    def as_of(self) -> str | None:
        h = float(self._ops().cutoff())
        return f"روز {int(h // 24) + 1} ساعت {int(h % 24)}"
