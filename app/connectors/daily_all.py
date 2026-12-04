"""Everything the daily web scraping does, in one command (what run_daily.bat and the scheduled tasks call).

    python -m app.connectors.daily_all                    # one full run now
    python -m app.connectors.daily_all --trigger schedule # how the scheduled tasks call it (two runs a day by default)
    python -m app.connectors.daily_all --skip active_site --no-db
    python -m app.connectors.daily_all --only agent       # read today's files again and let the agent look (no scraping)

Steps, in this order (a failing step is reported and the next ones still run):
  1. brands      app.connectors.daily_collect      shelves, prices, discounts, stock, search ranks, suggestions
  2. banners     app.connectors.placements_collect sliders A/B/C, store and search banners, brand rows, sponsored rows
  3. active_site app.connectors.active_site        Active's own product list (a hint, not the reference)
     check       app.intelligence.run_health       every part's outcome -> problems in plain Persian; a part that
                                                   failed for a passing reason (site down, 429, empty) is run once more
                                                   after --retry-wait seconds, and the problem is marked solved or not
  4. compare     app.intelligence.daily_compare    today against the day before -> compare.json + compare.md
  5. agent       app.agents.market_agent           the run is stored (table scrape_runs) and the market agent puts
                                                   what needs a decision, and the problems it could not solve, in the
                                                   manager's approval queue; its brief -> brief.json

Banners come after brands because Digikala's «sponsored brand» rows are read from that day's brand file.
With the database on (default), search ranks and banners are also stored in keyword_rankings / media_placements.
Several runs a day are fine: the day's files hold the latest run, the database keeps every run, and the agent never
proposes the same thing twice (one pending item per subject).

Output: market_checks/<date>/... (see each module), market_checks/<date>/runs/<run_id>.json for every run,
market_checks/<date>/run.json (the latest run, shown in the panel), the log market_checks/logs/<date>.log.
Exit code: 0 everything collected · 2 partly (see the problems) · 1 nothing collected.
Polite throughout: anonymous, no login, robots.txt, HTTP_MIN_INTERVAL_S (default 5 s) between requests to one site.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import socket
import sys
import time
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SNAP_DIR = ROOT / "market_checks"
LOG_DIR = SNAP_DIR / "logs"
STEPS = ["brands", "banners", "active_site", "compare", "agent"]
DATA_STEPS = ("brands", "banners", "active_site")
RETRY_WAIT_S = 180


class _Tee(io.TextIOBase):
    def __init__(self, *streams):
        self.streams = streams

    def write(self, s):
        for st in self.streams:
            try:
                st.write(s)
                st.flush()
            except (UnicodeEncodeError, ValueError):
                pass
        return len(s)


def _step(name: str, fn) -> dict:
    t = time.monotonic()
    print(f"\n=== {name} ===")
    try:
        code = fn()
        ok = code in (0, None)
        err = None if ok else f"exit code {code}"
    except Exception as e:                              # noqa: BLE001 - one step never stops the next
        ok, err = False, f"{type(e).__name__}: {e}"
        print(f"failed: {err}")
    return {"step": name, "ok": ok, "error": err, "seconds": round(time.monotonic() - t, 1)}


def previous_run(day: str, base: Path | None = None) -> dict | None:
    """The newest run saved before this one (any day), for the volume check."""
    base = base or SNAP_DIR
    files = sorted(base.glob("????-??-??/runs/*.json"), key=lambda f: f.name)
    for f in reversed(files):
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if doc.get("status") in ("running", "interrupted"):           # no counts: never finished
            continue
        return doc
    return None


def _parts(day, db, raw, samples):
    """Each data part as fn(platforms, report) -> exit code."""
    from app.connectors import active_site, daily_collect, placements_collect
    from app.intelligence import run_health as rh

    def site(platforms, report):
        code = active_site.run(day)
        report.append(rh.outcome("active_site", "active", "ok" if code == 0 else "ERROR",
                                 None if code == 0 else "active.ir could not be read", rows=1 if code == 0 else 0))
        return code
    return {
        "brands": (lambda platforms, report: daily_collect.run(day, platforms, raw, db=db, report=report), daily_collect.ORDER),
        "banners": (lambda platforms, report: placements_collect.run(day, platforms, samples, raw, db, report=report),
                    placements_collect.ORDER),
        "active_site": (site, ["active"]),
    }


def run(day: str, steps: list[str], db: bool = True, raw: bool = False, samples: int = 4, trigger: str = "manual",
        retry_wait: float = RETRY_WAIT_S, parts: dict | None = None, sleep=time.sleep) -> int:
    from app.intelligence import daily_compare
    from app.intelligence import run_health as rh
    started_dt = datetime.now().astimezone()
    run_id = "RUN-" + started_dt.strftime("%Y%m%d-%H%M%S")
    started = started_dt.isoformat(timespec="seconds")
    print(f"daily web scraping {day} · {run_id} · trigger {trigger} (database {'on' if db else 'off'})")
    _mark_running(day, {"run_id": run_id, "date": day, "trigger": trigger, "started_at": started, "database": db,
                        "status": "running", "steps": [], "outcomes": [], "issues": [], "counts": {}}, db)
    parts = parts or _parts(day, db, raw, samples)
    outcomes: list[dict] = []
    results = []
    for s in DATA_STEPS:
        if s in steps:
            fn, platforms = parts[s]
            n = len(outcomes)
            results.append(_step(s, lambda fn=fn, platforms=platforms: fn(platforms, outcomes)))
            if not results[-1]["ok"] and len(outcomes) == n:          # the whole step broke before any platform
                outcomes.append(rh.outcome(s, "all", "ERROR", results[-1]["error"]))

    # ---- check: problems in plain words, one retry of the parts that failed for a passing reason
    prev = previous_run(day)
    found = rh.issues(outcomes, (prev or {}).get("counts"))
    retry = {}
    for i in found:
        if i["auto_fix"] == "retry" and i["part"] in parts and i["part"] in DATA_STEPS:
            retry.setdefault(i["part"], []).append(i["platform"])
    if retry:
        print(f"\n=== check ===\n{len(found)} problem(s); trying again in {retry_wait:.0f} s: "
              + ", ".join(f"{p} {','.join(v)}" for p, v in retry.items()))
        sleep(retry_wait)
        for part, platforms in retry.items():
            again: list[dict] = []
            fn, default = parts[part]
            platforms = list(default) if "all" in platforms else platforms
            r2 = _step(f"{part} (again)", lambda fn=fn, platforms=platforms: fn(platforms, again))
            if not again:
                again = [rh.outcome(part, "all", "ERROR" if not r2["ok"] else "ok", r2["error"])]
            elif any(i["part"] == part and i["platform"] == "all" for i in found):   # the step broke as a whole before
                ok = all(o["status"] == "ok" for o in again)
                found = [rh.after_retry(i, rh.outcome(part, "all", "ok" if ok else "ERROR",
                                                      None if ok else "some sites failed again",
                                                      rows=sum(o["rows"] for o in again)))
                         if i["part"] == part and i["platform"] == "all" else i for i in found]
                outcomes = [o for o in outcomes if not (o["part"] == part and o["platform"] == "all")]
                found += [i for i in rh.issues([o for o in again if o["status"] != "ok"])]
            for new in again:
                for k, i in enumerate(found):
                    if i["part"] == part and i["platform"] == new["platform"] and i["auto_fix"] == "retry" and not i["resolved"]:
                        found[k] = rh.after_retry(i, new)
                outcomes = [o for o in outcomes if not (o["part"] == part and o["platform"] == new["platform"])] + [new]
        for r in results:                                           # a step whose failures were all solved is ok now
            if not r["ok"] and not any(i["part"] == r["step"] and not i["resolved"] for i in found):
                r.update(ok=True, error=None, note="solved by the retry")
        found = rh.sort(found)
    elif found:
        print(f"\n=== check ===\n{len(found)} problem(s), none that a retry would solve")
    for i in found:
        print(f"  [{i['severity']}{', solved' if i['resolved'] else ''}] {i['title']}")

    if "compare" in steps:
        r = _step("compare", lambda: (daily_compare.write(day), 0)[1])
        results.append(r)
        if not r["ok"]:
            found.append(rh.issues([rh.outcome("compare", "all", "ERROR", r["error"])])[0])

    doc = {"run_id": run_id, "date": day, "trigger": trigger, "started_at": started, "database": db, "steps": results,
           "outcomes": outcomes, "issues": rh.sort(found), "counts": {**(prev or {}).get("counts", {}), **rh.counts(outcomes)},
           "status": rh.status(outcomes, found) if outcomes else ("ok" if all(r["ok"] for r in results) else "partial")}

    if "agent" in steps:
        results.append(_step("agent", lambda: _agent(day, doc, db)))
    doc["finished_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    _save(day, doc)
    if db and "agent" in steps:
        try:
            _record(doc)
        except Exception as e:                                       # noqa: BLE001 - the files are saved anyway
            print(f"run not stored in the database: {type(e).__name__}: {e}")
    bad = [r["step"] for r in results if not r["ok"]]
    print(f"\ndone: {run_id} {doc['status']}; {len(results) - len(bad)} of {len(results)} steps ok"
          + (f"; failed: {', '.join(bad)}" if bad else ""))
    if (SNAP_DIR / day / "compare.md").exists():
        print(f"report: market_checks/{day}/compare.md · agent brief: market_checks/{day}/brief.json")
    return {"ok": 0, "partial": 2, "failed": 1}[doc["status"]]


def _agent(day: str, doc: dict, db: bool) -> int:
    """The agents of the run: the market agent (banners, search words, collection problems) and the brand agent
    (Active against its rivals: share, price, discounts, stock, shelf, Okala stores). Each one on its own: if one
    fails, the other still runs."""
    from app.agents import brand_agent, market_agent
    from app.intelligence import brand_report, daily_compare
    if not db:
        print("database off: the agents need it for the approval queue; skipped")
        return 0
    try:
        report = daily_compare.report(day)
    except FileNotFoundError:
        report = {"date": day, "banners": {}, "keywords": {}, "insights": [], "kpi": None}
    from app.db import get_engine
    from app.intelligence import run_store
    failed = 0
    doc["agent"] = {}
    with get_engine().begin() as conn:
        doc_now = {**doc, "finished_at": datetime.now().astimezone().isoformat(timespec="seconds")}
        run_store.record(conn, doc_now)
        brief = market_agent.run(conn, report, doc_now)
        doc["agent"]["market"] = json.loads(market_agent.dumps(brief))
        run_store.set_agent(conn, doc["run_id"], doc["agent"]["market"], "market")
    (SNAP_DIR / day).mkdir(parents=True, exist_ok=True)
    (SNAP_DIR / day / "brief.json").write_text(market_agent.dumps(brief), encoding="utf-8")
    print("market agent: " + brief["headline"])
    for c in brief["created"]:
        print(f"  new [{c['severity']}] {c['finding']}")
    try:
        brep = brand_report.report(day)
    except FileNotFoundError:
        print("brand agent: no brand files for this day; skipped")
        return failed
    try:
        with get_engine().begin() as conn:
            bb = brand_agent.run(conn, brep, doc)
            doc["agent"]["brand"] = json.loads(market_agent.dumps(bb))
            run_store.set_agent(conn, doc["run_id"], doc["agent"]["brand"], "brand")
        (SNAP_DIR / day / "brand_brief.json").write_text(market_agent.dumps(bb), encoding="utf-8")
        print("brand agent: " + bb["headline"])
    except Exception as e:                                         # noqa: BLE001 - reported; the market agent's work stands
        print(f"brand agent failed: {type(e).__name__}: {e}")
        failed = 1
    return failed


def _record(doc: dict) -> None:
    from app.db import get_engine
    from app.intelligence import run_store
    with get_engine().begin() as conn:
        run_store.record(conn, doc)


def _save(day: str, doc: dict) -> None:
    d = SNAP_DIR / day
    (d / "runs").mkdir(parents=True, exist_ok=True)
    text = json.dumps(doc, ensure_ascii=False, indent=1, default=str)
    (d / "runs" / f"{doc['run_id']}.json").write_text(text, encoding="utf-8")
    (d / "run.json").write_text(text, encoding="utf-8")


def _mark_running(day: str, doc: dict, db: bool) -> None:
    """Record the run as `running` before any scraping, so that a run cut off half-way (computer off or asleep,
    window closed, Docker stopped) is not lost: app.connectors.collector finds it later and marks it `interrupted`."""
    d = SNAP_DIR / day / "runs"
    try:
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{doc['run_id']}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError as e:
        print(f"run start not saved: {e}")
    if db:
        try:
            _record(doc)
        except Exception as e:                                       # noqa: BLE001 - the run goes on without it
            print(f"run start not stored in the database: {type(e).__name__}: {e}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"))
    ap.add_argument("--only", nargs="+", choices=STEPS, help="run only these steps")
    ap.add_argument("--skip", nargs="+", choices=STEPS, default=[], help="skip these steps")
    ap.add_argument("--no-db", action="store_true", help="no database: no ranks, banners, run record or agent")
    ap.add_argument("--raw", action="store_true", help="also keep the sites' answers (gzipped)")
    ap.add_argument("--samples", type=int, default=4, help="Okala: loads per banner page (B and C banners rotate)")
    ap.add_argument("--trigger", default="manual", help="who started the run: manual | schedule | retry | panel | test")
    ap.add_argument("--retry-wait", type=float, default=RETRY_WAIT_S, help="seconds before a failed part is tried again")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    steps = [s for s in (a.only or STEPS) if s not in a.skip]
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    if not _lock():
        print(f"another run started less than {LOCK_HOURS} hours ago is still going ({LOCK}); this one is skipped")
        return 3
    try:
        with open(LOG_DIR / f"{a.date}.log", "a", encoding="utf-8") as log:
            with redirect_stdout(_Tee(sys.stdout, log)):
                return run(a.date, steps, db=not a.no_db, raw=a.raw, samples=a.samples, trigger=a.trigger,
                           retry_wait=a.retry_wait)
    finally:
        LOCK.unlink(missing_ok=True)


LOCK = SNAP_DIR / ".run.lock"
LOCK_HOURS = 2


def lock_info() -> dict | None:
    """Who holds the run lock: {pid, host, started, age_s}, or None when no run holds it."""
    try:
        text, age = LOCK.read_text(encoding="utf-8"), time.time() - LOCK.stat().st_mtime
    except OSError:
        return None
    try:
        info = json.loads(text)
        if not isinstance(info, dict):
            raise ValueError
    except ValueError:                                  # a lock written before the owner was recorded
        info = {"started": text.strip()}
    return {**info, "age_s": round(age)}


def lock_alive(info: dict | None = None) -> bool:
    """The lock belongs to a run that is still going. A lock older than LOCK_HOURS is stale. On the same Linux
    host (the Docker service) a lock whose process has ended is stale at once; a lock written by another host
    (Windows next to Docker share market_checks) is trusted until LOCK_HOURS."""
    info = info if info is not None else lock_info()
    if not info or info.get("age_s", 0) >= LOCK_HOURS * 3600:
        return False
    if os.name == "posix" and info.get("pid") and info.get("host") == socket.gethostname():
        try:
            os.kill(int(info["pid"]), 0)
        except ProcessLookupError:
            return False
        except OSError:                                 # exists, owned by someone else
            return True
    return True


def _lock() -> bool:
    """One run at a time (a manual run during a scheduled one, the panel button, the Docker service)."""
    try:
        LOCK.parent.mkdir(parents=True, exist_ok=True)
        if lock_alive():
            return False
        LOCK.write_text(json.dumps({"pid": os.getpid(), "host": socket.gethostname(),
                                    "started": datetime.now().astimezone().isoformat(timespec="seconds")}),
                        encoding="utf-8")
        return True
    except OSError:
        return True


if __name__ == "__main__":
    raise SystemExit(main())
