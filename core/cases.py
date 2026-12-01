"""Case store (SQLite) with an explicit state machine.

States: باز -> در حال پیگیری -> در انتظار بازبینی -> بسته
Rules enforced here (not by the agent):
  * one open case per (issue type, account, offer/commitment); a repeat finding attaches to it
  * the same evidence is never attached twice (re-running the same data changes nothing)
  * rejecting a draft creates NO referral; only an approved draft creates one
  * a fetch-error observation is never resolution evidence
  * only a fresh observation of the SAME offer showing the issue gone counts as resolution
  * closing needs resolution evidence AND a human (the case owner)
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pandas as pd

from . import rules
from .monitor import ISSUE_DISCOUNT, ISSUE_OOS, Finding

OPEN = "باز"
FOLLOWING = "در حال پیگیری"
REVIEW = "در انتظار بازبینی"
CLOSED = "بسته"

EV_OPEN = "ثبت مسئله"
EV_DRAFT = "پیش‌نویس پیگیری"
EV_REJECT = "رد پیشنهاد"
EV_APPROVE = "تأیید بررسی داخلی"
EV_REFERRAL = "ارجاع داخلی"
EV_FETCH_ERROR = "دریافت خطادار"
EV_RESOLVED = "دریافت شاهد رفع"
EV_NEW_EVIDENCE = "دریافت شاهد جدید"
EV_CLOSE = "بستن توسط مسئول"

PENDING = "در انتظار تأیید"
APPROVED = "تأیید"
EDITED = "ویرایش و تأیید"
REJECTED = "رد"
SUPERSEDED = "جایگزین‌شده"     # a newer draft (or closing the case) made this pending draft obsolete

OWNERS = {"ACC-OKALA": "کارشناس اکالا", "ACC-SNAPP": "کارشناس اسنپ", "ACC-DIGI": "کارشناس دیجی‌کالا"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (
  case_id TEXT PRIMARY KEY, issue_type TEXT, account_id TEXT, product_id TEXT, scope_id TEXT, location TEXT,
  opened_hour REAL, status TEXT, owner TEXT, closed_hour REAL, origin TEXT, details TEXT);
CREATE TABLE IF NOT EXISTS events (
  event_id TEXT PRIMARY KEY, case_id TEXT, hour REAL, event_type TEXT, status_after TEXT, approval TEXT,
  evidence_ref TEXT, actor TEXT, note TEXT, uri TEXT, seq INTEGER);
CREATE TABLE IF NOT EXISTS drafts (
  draft_id TEXT PRIMARY KEY, case_id TEXT, hour REAL, decision TEXT, action TEXT, reason TEXT,
  priority REAL, evidence TEXT, missing TEXT, trace TEXT, approval_status TEXT, decided_by TEXT,
  decided_hour REAL, final_action TEXT, run_id TEXT);
CREATE TABLE IF NOT EXISTS referrals (
  referral_id TEXT PRIMARY KEY, case_id TEXT, draft_id TEXT, hour REAL, assignee TEXT, action TEXT, status TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS ev_unique ON events(case_id, event_type, evidence_ref)
  WHERE event_type IN ('دریافت شاهد جدید', 'دریافت خطادار', 'دریافت شاهد رفع', 'ثبت مسئله');
"""


class CaseError(Exception):
    pass


class CaseStore:
    def __init__(self, path: str | Path = ":memory:"):
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(drafts)")}
        for col in ("impact", "llm"):     # added after the first release; old databases get the columns here
            if col not in cols:
                self.db.execute(f"ALTER TABLE drafts ADD COLUMN {col} TEXT")

    # ------------------------------------------------------------ ids & low level
    def _next(self, table: str, col: str, prefix: str, width: int = 3) -> str:
        rows = self.db.execute(f"SELECT {col} FROM {table} WHERE {col} LIKE ?", (prefix + "%",)).fetchall()
        nums = [int(r[0][len(prefix):]) for r in rows if r[0][len(prefix):].isdigit()]
        return f"{prefix}{(max(nums) + 1) if nums else 1:0{width}d}"

    def has_evidence(self, case_id: str, evidence_ref: str) -> bool:
        return self.db.execute("SELECT 1 FROM events WHERE case_id=? AND evidence_ref=? AND event_type IN (?,?,?,?)",
                               (case_id, evidence_ref, EV_OPEN, EV_NEW_EVIDENCE, EV_FETCH_ERROR, EV_RESOLVED)
                               ).fetchone() is not None

    def _event(self, case_id, hour, etype, status_after, approval, evidence_ref, actor, note, uri=None,
               event_id=None) -> str | None:
        if etype in (EV_OPEN, EV_NEW_EVIDENCE, EV_FETCH_ERROR, EV_RESOLVED) and self.has_evidence(case_id, evidence_ref):
            return None          # same evidence already attached: idempotent
        eid = event_id or self._next("events", "event_id", "EV-")
        seq = self.db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        try:
            self.db.execute("INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                            (eid, case_id, float(hour), etype, status_after, approval, evidence_ref, actor, note,
                             uri or f"fixture://case-event/{eid}", seq))
        except sqlite3.IntegrityError:
            return None          # same evidence already attached: idempotent
        self.db.execute("UPDATE cases SET status=? WHERE case_id=?", (status_after, case_id))
        if status_after == CLOSED:
            self.db.execute("UPDATE cases SET closed_hour=? WHERE case_id=?", (float(hour), case_id))
        self.db.commit()
        return eid

    def case(self, case_id: str) -> dict:
        r = self.db.execute("SELECT * FROM cases WHERE case_id=?", (case_id,)).fetchone()
        if r is None:
            raise CaseError(f"پرونده {case_id} وجود ندارد")
        c = dict(r)
        c["details"] = json.loads(c["details"] or "{}")
        c["events"] = [dict(e) for e in self.db.execute(
            "SELECT * FROM events WHERE case_id=? ORDER BY hour, seq", (case_id,))]
        c["drafts"] = [self._draft_row(d) for d in self.db.execute(
            "SELECT * FROM drafts WHERE case_id=? ORDER BY hour, draft_id", (case_id,))]
        c["referrals"] = [dict(x) for x in self.db.execute(
            "SELECT * FROM referrals WHERE case_id=? ORDER BY hour", (case_id,))]
        return c

    @staticmethod
    def _draft_row(d) -> dict:
        d = dict(d)
        for k in ("evidence", "missing", "trace"):
            d[k] = json.loads(d[k] or "[]")
        d["impact"] = json.loads(d["impact"]) if d.get("impact") else None
        d["llm"] = json.loads(d["llm"]) if d.get("llm") else None
        d["author"] = "model" if (d["llm"] or {}).get("used") else "rules"
        return d

    def cases(self, status: str | None = None, only_open: bool = False) -> list[dict]:
        q, args = "SELECT * FROM cases", []
        if status:
            q, args = q + " WHERE status=?", [status]
        elif only_open:
            q += f" WHERE status != '{CLOSED}'"
        out = []
        for r in self.db.execute(q + " ORDER BY case_id", args):
            c = dict(r)
            c["details"] = json.loads(c["details"] or "{}")
            last = self.db.execute("SELECT * FROM drafts WHERE case_id=? ORDER BY hour DESC, draft_id DESC LIMIT 1",
                                   (c["case_id"],)).fetchone()
            c["last_draft"] = self._draft_row(last) if last else None
            c["n_events"] = self.db.execute("SELECT COUNT(*) FROM events WHERE case_id=?", (c["case_id"],)).fetchone()[0]
            out.append(c)
        return out

    def open_case_for(self, key: tuple) -> dict | None:
        r = self.db.execute(f"SELECT case_id FROM cases WHERE issue_type=? AND account_id=? AND scope_id=? "
                            f"AND status != '{CLOSED}'", key).fetchone()
        return self.case(r[0]) if r else None

    def counts(self) -> dict:
        n = lambda q: self.db.execute(q).fetchone()[0]
        return {"cases": n("SELECT COUNT(*) FROM cases"), "open": n(f"SELECT COUNT(*) FROM cases WHERE status!='{CLOSED}'"),
                "events": n("SELECT COUNT(*) FROM events"), "drafts": n("SELECT COUNT(*) FROM drafts"),
                "referrals": n("SELECT COUNT(*) FROM referrals")}

    # ------------------------------------------------------------ history replay
    def replay_history(self, wb) -> list[dict]:
        """Rebuild the workbook's historical cases from their events (up to the cutoff) and
        check every transition against the rules. Returns one row per case with the comparison."""
        cases = wb["cases"]
        ev = wb["case_events"].sort_values(["event_hour", "event_id"])
        obs = wb["observations"].set_index("observation_id")
        report = []
        for _, c in cases.iterrows():
            cid = c["case_id"]
            self.db.execute("INSERT OR REPLACE INTO cases VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (cid, c["issue_type"], c["account_id"], None if pd.isna(c["product_id"]) else c["product_id"],
                             c["scope_id"], None, float(c["opened_hour"]), OPEN, c["owner"], None, "سابقه اکسل", "{}"))
            approved = referred = resolved = False
            violations = []
            for _, e in ev[ev["case_id"] == cid].iterrows():
                t, ref = e["event_type"], e["evidence_ref"]
                status = self._status(cid)
                if t == EV_OPEN:
                    new = OPEN
                elif t == EV_DRAFT:
                    new = status
                elif t.startswith("رد"):
                    new = status          # rejection: no referral
                elif t == EV_APPROVE:
                    approved, new = True, FOLLOWING
                elif t == EV_REFERRAL:
                    if not approved:
                        violations.append(f"{e['event_id']}: ارجاع بدون تأیید")
                    referred, new = True, FOLLOWING
                elif t == EV_FETCH_ERROR:
                    new = status          # never resolution
                elif t == EV_RESOLVED:
                    if ref in obs.index and obs.at[ref, "availability"] == rules.FETCH_ERROR:
                        violations.append(f"{e['event_id']}: خطای دریافت به‌عنوان رفع")
                    if ref in obs.index and obs.at[ref, "offer_id"] != c["scope_id"]:
                        violations.append(f"{e['event_id']}: شاهد رفع از عرضه دیگر")
                    resolved, new = True, REVIEW
                elif t == EV_NEW_EVIDENCE:
                    new = OPEN
                elif t == EV_CLOSE:
                    if not resolved:
                        violations.append(f"{e['event_id']}: بستن بدون شاهد رفع")
                    new = CLOSED
                else:
                    violations.append(f"{e['event_id']}: نوع رویداد ناشناخته {t}")
                    new = status
                if new != e["status_after"]:
                    violations.append(f"{e['event_id']}: وضعیت محاسبه‌شده «{new}» ≠ ثبت‌شده «{e['status_after']}»")
                self.db.execute("INSERT OR REPLACE INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                                (e["event_id"], cid, float(e["event_hour"]), t, new, e["approval_status"], ref, e["مسئول"],
                                 e["شرح رویداد"], e["نشانی سند رویداد"], self.db.execute("SELECT COUNT(*) FROM events").fetchone()[0]))
                self.db.execute("UPDATE cases SET status=? WHERE case_id=?", (new, cid))
                if new == CLOSED:
                    self.db.execute("UPDATE cases SET closed_hour=? WHERE case_id=?", (float(e["event_hour"]), cid))
                if t == EV_REFERRAL:
                    self.db.execute("INSERT OR REPLACE INTO referrals VALUES (?,?,?,?,?,?,?)",
                                    (f"REF-{e['event_id']}", cid, None, float(e["event_hour"]), e["مسئول"],
                                     e["شرح رویداد"], "انجام‌شده" if resolved else "باز"))
            self.db.commit()
            report.append({"case_id": cid, "rebuilt_status": self._status(cid),
                           "sheet_status": c["status"], "violations": violations})
        return report

    def _status(self, case_id) -> str:
        return self.db.execute("SELECT status FROM cases WHERE case_id=?", (case_id,)).fetchone()[0]

    # ------------------------------------------------------------ monitoring -> cases
    def apply_findings(self, findings: list[Finding], hour: float) -> dict:
        created, attached, unchanged = [], [], []
        for f in findings:
            existing = self.open_case_for(f.key)
            if existing:
                eid = self._event(existing["case_id"], hour, EV_NEW_EVIDENCE,
                                  FOLLOWING if existing["status"] == FOLLOWING else OPEN, PENDING,
                                  f.evidence_ref, "پایش خودکار", "مشاهده دوباره همان مسئله؛ به همان پرونده اضافه شد")
                (attached if eid else unchanged).append(existing["case_id"])
                continue
            cid = self._next("cases", "case_id", "CASE-")
            self.db.execute("INSERT INTO cases VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (cid, f.issue_type, f.account_id, f.product_id, f.scope_id, f.location, float(hour), OPEN,
                             OWNERS.get(f.account_id, "کارشناس اکانت"), None, "پایش خودکار",
                             json.dumps(f.details, ensure_ascii=False, default=float)))
            self._event(cid, hour, EV_OPEN, OPEN, PENDING, f.evidence_ref, "پایش خودکار",
                        "مسئله فقط در دامنه همان عرضه یا تعهد ثبت شد")
            created.append(cid)
        return {"created": created, "attached": attached, "unchanged": unchanged}

    def follow_up(self, wb, hour: float) -> list[dict]:
        """Attach observations of the same offer that arrived after the case's last event."""
        obs = rules.observation_status(wb["observations"], wb.config)
        changes = []
        for c in self.cases(only_open=True):
            if c["issue_type"] not in (ISSUE_DISCOUNT, ISSUE_OOS):
                continue
            last = max(e["hour"] for e in self.case(c["case_id"])["events"])
            new = obs[(obs["offer_id"] == c["scope_id"]) & (obs["observed_hour"] > last)
                      & (obs["observed_hour"] <= hour)].sort_values("observed_hour")
            for _, o in new.iterrows():
                changes.append(self.record_observation(c["case_id"], o, hour, wb))
        return changes

    def record_observation(self, case_id: str, o: pd.Series, hour: float, wb) -> dict:
        c = self.case(case_id)
        has_referral = bool(c["referrals"])
        keep = FOLLOWING if has_referral else OPEN
        if o["time_status"] == rules.FETCH_ERROR or o["availability"] == rules.FETCH_ERROR:
            etype, status, note = EV_FETCH_ERROR, c["status"], "خطای دریافت، رفع مسئله نیست؛ پرونده باز ماند"
        elif o["time_status"] == rules.STALE:
            etype, status, note = EV_NEW_EVIDENCE, keep, "شاهد کهنه؛ برای تصمیم کافی نیست"
        elif self._resolves(c, o, wb):
            etype, status, note = EV_RESOLVED, REVIEW, "شاهد تازه همان عرضه رفع مسئله را نشان می‌دهد؛ بستن پس از بازبینی انسانی"
        else:
            etype, status, note = EV_NEW_EVIDENCE, keep, "مسئله در مشاهده تازه همچنان دیده می‌شود"
        eid = self._event(case_id, hour, etype, status, APPROVED if has_referral else PENDING,
                          o["observation_id"], "پایش خودکار", note)
        if eid and etype == EV_RESOLVED:
            self.db.execute("UPDATE referrals SET status='انجام‌شده' WHERE case_id=? AND status='باز'", (case_id,))
            self.db.commit()
        return {"case_id": case_id, "event_id": eid, "event_type": etype, "observation_id": o["observation_id"]}

    def _resolves(self, c: dict, o: pd.Series, wb) -> bool:
        if o["offer_id"] != c["scope_id"] or o["time_status"] != rules.FRESH:
            return False
        if c["issue_type"] == ISSUE_OOS:
            return o["availability"] == rules.ORDERABLE
        if c["issue_type"] == ISSUE_DISCOUNT:
            if pd.isna(o["observed_discount"]):
                return False
            loc = f"{o['city']} / {o['location']}"
            _, cap = rules.resolve_policy(wb["policies"], o["account_id"], o["product_id"], o["offer_id"], loc,
                                          int(o["day"]))
            return not pd.isna(cap) and o["observed_discount"] <= cap + 1e-9
        return False

    # ------------------------------------------------------------ drafts & human decisions
    def save_draft(self, case_id: str, hour: float, decision: str, action: str, reason: str, priority: float,
                   evidence: list, missing: list, trace: list, run_id: str, impact: dict | None = None,
                   llm: dict | None = None) -> str:
        did = self._next("drafts", "draft_id", "DRAFT-", 4)
        self._supersede_pending(case_id)
        self.db.execute("INSERT INTO drafts (draft_id, case_id, hour, decision, action, reason, priority, evidence, missing, "
                        "trace, approval_status, decided_by, decided_hour, final_action, run_id, impact, llm) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (did, case_id, float(hour), decision, action, reason, float(priority),
                         json.dumps(evidence, ensure_ascii=False, default=str),
                         json.dumps(missing, ensure_ascii=False), json.dumps(trace, ensure_ascii=False, default=str),
                         PENDING, None, None, None, run_id,
                         json.dumps(impact, ensure_ascii=False) if impact else None,
                         json.dumps(llm, ensure_ascii=False, default=str) if llm else None))
        self._event(case_id, hour, EV_DRAFT, self._status(case_id), PENDING, did, "عامل",
                    f"{decision}: {action} (بدون اقدام بیرونی)")
        return did

    def set_draft_llm(self, draft_id: str, llm: dict | None) -> None:
        """Record the latest model review on a draft that a re-run kept unchanged (metadata only, not content)."""
        if llm:
            self.db.execute("UPDATE drafts SET llm=? WHERE draft_id=?",
                            (json.dumps(llm, ensure_ascii=False, default=str), draft_id))
            self.db.commit()

    def _supersede_pending(self, case_id: str) -> None:
        """Retire the case's still-pending drafts so only the latest one can be approved."""
        self.db.execute("UPDATE drafts SET approval_status=? WHERE case_id=? AND approval_status=?",
                        (SUPERSEDED, case_id, PENDING))

    def _pending_draft(self, draft_id: str) -> dict:
        d = self.db.execute("SELECT * FROM drafts WHERE draft_id=?", (draft_id,)).fetchone()
        if d is None:
            raise CaseError(f"پیش‌نویس {draft_id} وجود ندارد")
        if d["approval_status"] != PENDING:
            raise CaseError(f"پیش‌نویس {draft_id} قبلاً تصمیم‌گیری شده است ({d['approval_status']})")
        return dict(d)

    def approve(self, draft_id: str, actor: str, hour: float, edited_action: str | None = None) -> str:
        d = self._pending_draft(draft_id)
        current = self._status(d["case_id"])
        if current == CLOSED:
            raise CaseError("پرونده بسته شده است؛ پیش‌نویس آن قابل تأیید نیست")
        # a case already in review (resolution seen) stays in review, so the owner can still close it
        after = REVIEW if current == REVIEW else FOLLOWING
        final = edited_action.strip() if edited_action and edited_action.strip() else d["action"]
        status = EDITED if final != d["action"] else APPROVED
        self.db.execute("UPDATE drafts SET approval_status=?, decided_by=?, decided_hour=?, final_action=? "
                        "WHERE draft_id=?", (status, actor, float(hour), final, draft_id))
        self._event(d["case_id"], hour, EV_APPROVE, after, APPROVED, draft_id, actor,
                    "تأیید فقط برای پیگیری داخلی شبیه‌سازی‌شده است" + ("؛ متن اقدام ویرایش شد" if status == EDITED else ""))
        rid = self._next("referrals", "referral_id", "REF-", 4)
        assignee = self.db.execute("SELECT owner FROM cases WHERE case_id=?", (d["case_id"],)).fetchone()[0]
        self.db.execute("INSERT INTO referrals VALUES (?,?,?,?,?,?,?)",
                        (rid, d["case_id"], draft_id, float(hour), assignee, final, "باز"))
        self._event(d["case_id"], hour + 0.01, EV_REFERRAL, after, APPROVED, rid, actor,
                    "ارجاع پس از تأیید ثبت شد؛ مسئله هنوز رفع‌شده محسوب نمی‌شود")
        return rid

    def reject(self, draft_id: str, actor: str, hour: float, reason: str = "") -> None:
        d = self._pending_draft(draft_id)
        self.db.execute("UPDATE drafts SET approval_status=?, decided_by=?, decided_hour=? WHERE draft_id=?",
                        (REJECTED, actor, float(hour), draft_id))
        self._event(d["case_id"], hour, EV_REJECT, self._status(d["case_id"]), REJECTED, draft_id, actor,
                    "پیشنهاد رد شد؛ ارجاعی ساخته نشد" + (f" ({reason})" if reason else ""))

    def close(self, case_id: str, actor: str, hour: float) -> None:
        c = self.case(case_id)
        if c["status"] == CLOSED:
            raise CaseError("پرونده قبلاً بسته شده است")
        if c["status"] != REVIEW:
            raise CaseError("بستن فقط پس از دریافت شاهد رفعِ همان عرضه ممکن است؛ خطای دریافت یا شاهد کهنه رفع نیست")
        if actor in ("عامل", "پایش خودکار"):
            raise CaseError("بستن پرونده با انسان (مسئول پرونده) است، نه عامل")
        last_res = [e for e in c["events"] if e["event_type"] == EV_RESOLVED][-1]
        self._supersede_pending(case_id)       # committed by the close event below
        self._event(case_id, hour, EV_CLOSE, CLOSED, APPROVED, last_res["evidence_ref"], actor,
                    "بستن پس از مشاهده شاهد همان دامنه؛ اثر فروش اندازه‌گیری نشده است")
