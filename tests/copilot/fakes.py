"""A fake backend with fixed data and the same read methods as app.copilot.backend.DbBackend.

It has no method that writes, so a tool that tried to write would fail with AttributeError.
"""

from datetime import datetime, timezone

T = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)


class FakeBackend:
    def __init__(self, **over):
        self.d = {
            "runs": [
                {"run_id": "RUN-1", "platform": "digikala", "dataset": "product_observations", "origin": "IMPORTED",
                 "status": "ok", "fetched": 100, "valid": 90, "rejected": 10, "started_at": T},
                {"run_id": "RUN-2", "platform": "okala", "dataset": "keyword_rankings", "origin": "IMPORTED",
                 "status": "ok", "fetched": 50, "valid": 50, "rejected": 0, "started_at": T}],
            "quarantine": {"product_observations": 10},
            "promos": [
                {"promotion_id": 1, "platform": "digikala", "title": "کفی طبی A", "discount_pct": 0.35, "policy_cap": 0.20,
                 "compliance": "BREACH", "freshness": "FRESH", "origin": "IMPORTED", "last_seen_at": T},
                {"promotion_id": 2, "platform": "okala", "title": "کفی B", "discount_pct": 0.30, "policy_cap": 0.20,
                 "compliance": "BREACH", "freshness": "FRESH", "origin": "IMPORTED", "last_seen_at": T},
                {"promotion_id": 3, "platform": "snappmarket", "title": "کفی C", "discount_pct": 0.10, "policy_cap": 0.20,
                 "compliance": "COMPLIANT", "freshness": "FRESH", "origin": "IMPORTED", "last_seen_at": T},
                {"promotion_id": 4, "platform": "digikala", "title": "کفی D", "discount_pct": 0.25, "policy_cap": None,
                 "compliance": "UNKNOWN_NO_POLICY", "freshness": "FRESH", "origin": "IMPORTED", "last_seen_at": T}],
            "keywords": [
                {"platform": "digikala", "keyword": "کفی طبی", "own_best": 3, "own_best_organic": 5, "own_sponsored": True,
                 "leader_brand": "برند X", "snapshots": 2, "changes": [{"kind": "DROPPED"}], "observed_at": T, "origin": "IMPORTED"},
                {"platform": "digikala", "keyword": "کفش راحتی", "own_best": None, "own_best_organic": None,
                 "own_sponsored": False, "leader_brand": "برند Y", "snapshots": 1, "changes": None, "observed_at": T,
                 "origin": "IMPORTED"},
                {"platform": "okala", "keyword": "کفی طبی", "own_best": 1, "own_best_organic": 1, "own_sponsored": False,
                 "leader_brand": "اکتیو", "snapshots": 3, "changes": [], "observed_at": T, "origin": "IMPORTED"}],
            "placements": [
                {"platform": "digikala", "slots": 20, "own": 4, "own_share": 0.2, "unknown_advertiser": 2, "looks": 3,
                 "changes": [{"kind": "LOST_TO_RIVAL"}], "observed_at": T, "origin": "IMPORTED"},
                {"platform": "okala", "slots": 10, "own": 0, "own_share": 0.0, "unknown_advertiser": 0, "looks": 1,
                 "changes": None, "observed_at": T, "origin": "IMPORTED"}],
            "kpis": [
                {"platform": "digikala", "spend": 5_000_000.0, "attributed_revenue": 20_000_000.0, "roas": 4.0, "ctr": 0.02,
                 "cpc": 500.0, "cpa": 800.0, "mixed_attribution": False, "estimated_rows": 0, "data_origins": ["IMPORTED"],
                 "date_from": "2026-10-01", "date_to": "2026-10-28"},
                {"platform": "okala", "spend": 3_000_000.0, "attributed_revenue": None, "roas": None, "ctr": None,
                 "cpc": None, "cpa": None, "mixed_attribution": False, "estimated_rows": 0, "data_origins": ["IMPORTED"],
                 "date_from": "2026-10-01", "date_to": "2026-10-28"}],
            "budget_runs": [{"opt_id": "OPT-1", "created_at": T, "total_budget": 9_000_000.0, "status": "OPTIMAL",
                             "origin": "IMPORTED",
                             "result": {"chosen": {"scenario": "balanced", "totals": {"allocated": 8_500_000.0,
                                                                                       "expected_roas": 3.2},
                                                   "risk_level": "medium", "forecast_confidence": 0.7}}}],
            "recs": [
                {"recommendation_id": "REC-aaaaaa0001", "agent": "budget", "entity_type": "budget", "entity_id": "x",
                 "finding": "بودجه‌ی اسنپ‌مارکت از سقف تعهد بیشتر شده است", "severity": "high", "priority": 9.0,
                 "evidence": [{"type": "kpi", "note": "ROAS اسنپ‌مارکت 1.2"}, {"type": "tool_trace", "calls": []}],
                 "suggested_action": "بودجه را بین پلتفرم‌ها جابه‌جا کنید", "expected_impact": None,
                 "risk": "داده‌ی ۲۸ روزه است", "origin": "IMPORTED", "created_at": T, "approval_status": "PENDING",
                 "data_freshness": "FRESH", "decision_note": None},
                {"recommendation_id": "REC-bbbbbb0002", "agent": "media", "entity_type": "banner", "entity_id": "y",
                 "finding": "بنر اسلایدر دوم از برند گرفته شد", "severity": "medium", "priority": 5.0, "evidence": [],
                 "suggested_action": "بنر جدید ثبت شود", "expected_impact": None, "risk": None, "origin": "SIMULATED",
                 "created_at": T, "approval_status": "PENDING", "data_freshness": "FRESH", "decision_note": None}],
            "avail": [
                {"platform": "digikala", "products": 10, "in_stock": 7, "out_of_stock": 2, "unknown": 1,
                 "out_titles": ["شامپو ۴۰۰ گرمی اکتیو", "کفی طبی"], "observed_at": T, "origin": "IMPORTED", "freshness": "FRESH"},
                {"platform": "okala", "products": 5, "in_stock": 5, "out_of_stock": 0, "unknown": 0, "out_titles": [],
                 "observed_at": T, "origin": "IMPORTED", "freshness": "FRESH"}],
            "matching": {"مطابق": 120, "نیاز به بررسی": 8},
            "cases": {"by_status": {"باز": 5, "بسته": 12}, "pending": 3},
            "audit": [{"audit_id": 2, "at": T, "actor": "مدیر ایکامرس (a@b.c)", "action": "recommendation.approved",
                       "entity_id": "REC-1"}, {"audit_id": 1, "at": T, "actor": "agent:budget",
                                               "action": "recommendation.created", "entity_id": "REC-1"}],
        }
        self.d.update(over)

    def data_health(self):
        return {"runs": self.d["runs"], "quarantined_by_dataset": self.d["quarantine"]}

    def promotions(self, platform=None):
        return [p for p in self.d["promos"] if platform in (None, p["platform"])]

    def keywords(self, platform=None):
        return [k for k in self.d["keywords"] if platform in (None, k["platform"])]

    def placements(self, platform=None):
        return [p for p in self.d["placements"] if platform in (None, p["platform"])]

    def media_kpis(self, platform=None):
        return [k for k in self.d["kpis"] if platform in (None, k["platform"])]

    def budget_runs(self, limit=3):
        return self.d["budget_runs"][:limit]

    def budget_whatif(self, total, scenario):
        if self.d.get("whatif_insufficient"):
            return {"status": "INSUFFICIENT_DATA", "totals": {}, "by_platform": {}, "risk_level": "high",
                    "forecast_confidence": 0.0,
                    "lines": [{"platform": "okala", "status": "INSUFFICIENT_DATA", "reasons": ["حاشیه‌ی سود ثبت نشده"]}]}
        return {"status": "OPTIMAL", "history_spend_total": 8_000_000.0, "totals": {"allocated": total * 0.9, "unallocated": total * 0.1, "expected_roas": 3.1,
                                                "expected_attributed_revenue": total * 0.9 * 3.1},
                "by_platform": {"digikala": total * 0.6, "okala": total * 0.3}, "risk_level": "medium",
                "forecast_confidence": 0.7, "lines": []}

    def recommendations(self, status="PENDING", limit=5):
        items = [r for r in self.d["recs"] if r["approval_status"] == status]
        return {"total": len(items), "items": items[:limit]}

    def recommendation(self, rid):
        for r in self.d["recs"]:
            if r["recommendation_id"] == rid:
                return r
        raise KeyError(rid)

    def availability(self, platform=None):
        return [x for x in self.d["avail"] if platform in (None, x["platform"])]

    def matching_summary(self):
        return self.d["matching"]

    def cases_counts(self):
        return self.d["cases"]

    def audit(self, limit=5):
        return self.d["audit"][:limit]

    def last_decision(self):
        done = [x for x in self.d["audit"] if x["action"] in ("recommendation.approved", "recommendation.edited",
                                                              "recommendation.rejected")]
        return max(done, key=lambda x: x["audit_id"]) if done else None

    def as_of(self):
        return "روز 135 ساعت 18"
