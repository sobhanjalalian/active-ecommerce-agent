"""The collector: decides on its own when the daily web scraping is due, runs it, and makes up for what was missed.

    python -m app.connectors.collector loop      # what the Docker service runs: looks every minute, never stops
    python -m app.connectors.collector check     # look once and run if due (Windows Task Scheduler, cron)
    python -m app.connectors.collector status    # what it would do now, and why
    python -m app.connectors.collector request   # ask for a run now (what the panel button does)
    python -m app.connectors.collector backup    # zip the last 7 days of files and every database table

Rules (times and numbers in market_checks/daily.json, "schedule"; COLLECT_TIMES in .env overrides the times):
  * Each time slot (default 08:30, 13:00, 19:00) needs one complete run. A run started up to `count_from_min`
    (90) minutes before the slot counts for it, so a late catch-up run is not followed by another one at once.
  * A slot whose time passed while the computer was off or asleep is made up as soon as the collector runs again.
  * A run with problems (partial, failed) or cut off half-way (interrupted) is tried again after `retry_after_min`
    (30) minutes, at most `retries` (2) more times per slot; after that the problems stay in the panel.
  * A run still marked `running` without a live lock was cut off (computer off, window closed, Docker stopped):
    it is marked `interrupted`, with a problem for the panel, in its file and in the database.
  * The panel button leaves a request file (.run_request); the collector starts that run within a minute.
  * Once a week (BACKUP_EVERY_DAYS) a zip of the last 7 days goes to BACKUP_DIR (default backups/), newest 8 kept.

The decision is made from the run files in market_checks/<date>/runs/, which every way of running shares (Windows,
Docker, the panel), so two of them never collect the same slot twice; the run lock keeps them from running at once.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import traceback
import zipfile
from datetime import datetime, time as dtime, timedelta
from pathlib import Path

from app.connectors import daily_all as da

DEFAULTS = {"times": ["08:30", "13:00", "19:00"], "retries": 2, "retry_after_min": 30, "count_from_min": 90}
FAILED = ("partial", "failed", "interrupted")
REQUEST_NAME, BEAT_NAME = ".run_request", ".collector.json"
BEAT_FRESH_S = 180


# ---------------------------------------------------------------- settings
def settings() -> dict:
    s = dict(DEFAULTS)
    try:
        s.update(json.loads((da.SNAP_DIR / "daily.json").read_text(encoding="utf-8")).get("schedule") or {})
    except (OSError, ValueError):
        pass
    env = os.environ.get("COLLECT_TIMES", "").strip()
    if env:
        s["times"] = [t.strip() for t in env.replace(";", ",").split(",") if t.strip()]
    s["times"] = sorted(parse_time(t) for t in s["times"])
    return s


def parse_time(t) -> dtime:
    if isinstance(t, dtime):
        return t
    h, m = str(t).strip().split(":")
    return dtime(int(h), int(m))


def now() -> datetime:
    return datetime.now().astimezone()


def _dt(x) -> datetime | None:
    if not x:
        return None
    d = datetime.fromisoformat(str(x))
    return d if d.tzinfo else d.astimezone()


# ---------------------------------------------------------------- the decision
def last_slot(at: datetime, times: list[dtime]) -> tuple[datetime, datetime]:
    """(the newest slot at or before `at`, the slot before it), looking back over yesterday."""
    cands = sorted(datetime.combine(at.date() - timedelta(days=d), t, tzinfo=at.tzinfo) for d in (2, 1, 0) for t in times)
    past = [c for c in cands if c <= at]
    return past[-1], past[-2]


def next_slot(at: datetime, times: list[dtime]) -> datetime:
    return min(c for c in (datetime.combine(at.date() + timedelta(days=d), t, tzinfo=at.tzinfo)
                           for d in (0, 1) for t in times) if c > at)


def decide(at: datetime, runs: list[dict], s: dict | None = None, *, requested: dict | None = None,
           running: bool = False) -> dict:
    """Whether to run now: {"run": bool, "trigger", "why", "slot", "next_try"}. `runs` are run files
    (run_id, started_at, finished_at, status); `running` says a run holds the lock right now."""
    s = s or settings()
    slot, before = last_slot(at, s["times"])
    out = {"slot": slot.isoformat(timespec="minutes"), "next_try": None}
    if running:
        return {**out, "run": False, "trigger": None, "why": "a run is going now", "why_fa": "یک جمع‌آوری همین الان در جریان است"}
    if requested:
        return {**out, "run": True, "trigger": "panel", "why": "asked for in the panel", "why_fa": "به درخواست شما در پنل"}
    since = max(slot - timedelta(minutes=s["count_from_min"]), before)
    mine = [r for r in runs if (_dt(r.get("started_at")) or datetime.min.replace(tzinfo=at.tzinfo)) >= since]
    if any(r.get("status") == "ok" for r in mine):
        return {**out, "run": False, "trigger": None, "why": f"the {slot:%H:%M} slot is done",
                "why_fa": f"نوبت {slot:%H:%M} انجام شده است"}
    if not mine:
        late = (at - slot).total_seconds() > 600
        return {**out, "run": True, "trigger": "schedule",
                "why": f"the {slot:%H:%M} slot was missed; making it up now" if late else f"the {slot:%H:%M} slot",
                "why_fa": f"نوبت {slot:%H:%M} جا مانده بود؛ همین الان جبران می‌شود" if late else f"نوبت {slot:%H:%M}"}
    tries = [r for r in mine if r.get("status") in FAILED]
    if len(tries) > s["retries"]:
        return {**out, "run": False, "trigger": None,
                "why": f"the {slot:%H:%M} slot failed {len(tries)} times; the problems are in the panel",
                "why_fa": f"نوبت {slot:%H:%M} {len(tries)} بار با مشکل تمام شد؛ مشکل‌ها در پنل آمده است"}
    last = max(_dt(r.get("finished_at")) or _dt(r.get("started_at")) for r in tries) if tries else None
    if last is None:                                    # only runs still marked running, none alive: swept next time
        return {**out, "run": False, "trigger": None, "why": "waiting for the last run to be checked",
                "why_fa": "منتظر بررسی آخرین اجرا"}
    nxt = last + timedelta(minutes=s["retry_after_min"])
    if at < nxt:
        return {**out, "run": False, "trigger": None, "next_try": nxt.isoformat(timespec="minutes"),
                "why": f"the last run of the {slot:%H:%M} slot had problems; trying again at {nxt:%H:%M}",
                "why_fa": f"آخرین اجرای نوبت {slot:%H:%M} مشکل داشت؛ ساعت {nxt:%H:%M} دوباره امتحان می‌شود"}
    return {**out, "run": True, "trigger": "retry",
            "why": f"the last run of the {slot:%H:%M} slot had problems; try {len(tries) + 1} of {s['retries'] + 1}",
            "why_fa": f"آخرین اجرای نوبت {slot:%H:%M} مشکل داشت؛ تلاش {len(tries) + 1} از {s['retries'] + 1}"}


# ---------------------------------------------------------------- run files
def run_files(days: int = 3) -> list[tuple[Path, dict]]:
    out = []
    for d in sorted(p for p in da.SNAP_DIR.glob("????-??-??") if p.is_dir())[-days:]:
        for f in sorted((d / "runs").glob("RUN-*.json")):
            try:
                out.append((f, json.loads(f.read_text(encoding="utf-8"))))
            except (OSError, ValueError):
                continue
    return out


def sweep(at: datetime | None = None) -> list[str]:
    """Mark runs left `running` by a process that is gone as `interrupted` (file and, when reachable, database)."""
    from app.intelligence import run_health as rh
    at = at or now()
    info = da.lock_info()
    alive = da.lock_alive(info)
    held_since = _dt((info or {}).get("started")) if alive else None
    done = []
    for f, doc in run_files():
        if doc.get("status") != "running":
            continue
        started = _dt(doc.get("started_at")) or at
        if alive and (held_since is None or started >= held_since - timedelta(minutes=2)):
            continue                                    # this is the run that holds the lock
        issue = rh._issue("INTERRUPTED", "medium", rh.outcome("run", "all", "INTERRUPTED"),
                          f"اجرای ساعت {started:%H:%M} نیمه‌کاره ماند",
                          "برنامه وسط کار بسته شد: کامپیوتر خاموش شد یا به خواب رفت، پنجره بسته شد یا Docker متوقف شد. "
                          "داده‌های همین اجرا ممکن است ناقص باشد.",
                          "کاری لازم نیست: جمع‌آوری خودکار همین نوبت را دوباره انجام می‌دهد.")
        doc.update(status="interrupted", issues=[issue], interrupted_found_at=at.isoformat(timespec="seconds"))
        f.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
        if doc.get("database"):
            try:
                da._record(doc)
            except Exception as e:                      # noqa: BLE001 - the file is the record that counts
                print(f"interrupted run {doc['run_id']} not updated in the database: {type(e).__name__}: {e}")
        done.append(doc["run_id"])
    return done


# ---------------------------------------------------------------- panel request and heartbeat
def request(by: str = "manual") -> Path:
    p = da.SNAP_DIR / REQUEST_NAME
    p.write_text(json.dumps({"by": by, "at": now().isoformat(timespec="seconds")}, ensure_ascii=False), encoding="utf-8")
    return p


def pending_request() -> dict | None:
    try:
        return json.loads((da.SNAP_DIR / REQUEST_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _beat(**extra) -> None:
    doc = {"host": socket.gethostname(), "pid": os.getpid(), "checked_at": now().isoformat(timespec="seconds"), **extra}
    try:
        (da.SNAP_DIR / BEAT_NAME).write_text(json.dumps(doc, ensure_ascii=False, default=str), encoding="utf-8")
    except OSError:
        pass


def heartbeat() -> dict | None:
    """The collector's last look: {checked_at, decision, ..., alive}; alive when it looked in the last 3 minutes."""
    p = da.SNAP_DIR / BEAT_NAME
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["alive"] = time.time() - p.stat().st_mtime < BEAT_FRESH_S
        return doc
    except (OSError, ValueError):
        return None


def state(at: datetime | None = None) -> dict:
    """Everything the panel shows about collecting: running run, request, collector, schedule, next decision."""
    at = at or now()
    s = settings()
    info = da.lock_info()
    running = da.lock_alive(info)
    runs = [d for _, d in run_files()]
    req = pending_request()
    return {"now": at.isoformat(timespec="seconds"), "times": [t.strftime("%H:%M") for t in s["times"]],
            "running": ({k: info.get(k) for k in ("host", "started")} if running else None),
            "current_run": next((d["run_id"] for d in reversed(runs) if d.get("status") == "running"), None) if running else None,
            "next_slot": next_slot(at, s["times"]).isoformat(timespec="minutes"),
            "requested": req, "collector": heartbeat(),
            "decision": decide(at, runs, s, requested=req, running=running)}


# ---------------------------------------------------------------- one look
def _run_subprocess(trigger: str) -> int:
    cmd = [sys.executable, "-m", "app.connectors.daily_all", "--trigger", trigger]
    return subprocess.run(cmd, cwd=str(da.ROOT), timeout=da.LOCK_HOURS * 3600).returncode


def check(runner=_run_subprocess, at: datetime | None = None, log=print) -> int | None:
    """Look once: sweep cut-off runs, decide, run if due. Returns the run's exit code, or None when nothing ran."""
    at = at or now()
    for rid in sweep(at):
        log(f"{at:%H:%M} {rid} was cut off half-way; marked interrupted")
    info = da.lock_info()
    running = da.lock_alive(info)
    req = pending_request()
    d = decide(at, [doc for _, doc in run_files()], requested=req, running=running)
    _beat(decision=d)
    if not d["run"]:
        return None
    if req:
        (da.SNAP_DIR / REQUEST_NAME).unlink(missing_ok=True)
    log(f"{at:%H:%M} starting a run: {d['why']}")
    _beat(decision=d, started=at.isoformat(timespec="seconds"))
    code = runner(d["trigger"])
    log(f"{now():%H:%M} run finished, exit code {code}")
    _beat(decision=d, last_exit=code)
    return code


def loop(every: float = 60, runner=_run_subprocess) -> None:
    print(f"collector on {socket.gethostname()}: slots {', '.join(t.strftime('%H:%M') for t in settings()['times'])}, "
          f"looking every {every:g} s; files in {da.SNAP_DIR}", flush=True)
    while True:
        try:
            if check(runner, log=lambda m: print(m, flush=True)) is None:
                maybe_backup(log=lambda m: print(m, flush=True))
        except Exception:                               # noqa: BLE001 - the service never stops on one bad look
            traceback.print_exc()
        time.sleep(every)


# ---------------------------------------------------------------- weekly backup
def backup_dir() -> Path:
    return Path(os.environ.get("BACKUP_DIR") or (da.ROOT / "backups"))


def backup(dest: Path | None = None, days: int = 7, keep: int | None = None, engine=None, at: datetime | None = None) -> Path:
    """One zip: market_checks files of the last `days` days, the settings files, and every database table as JSON
    lines (works the same for SQLite and PostgreSQL). Older zips beyond `keep` are removed."""
    from sqlalchemy import select

    from app.db import get_engine, metadata
    at = at or now()
    dest = Path(dest or backup_dir())
    dest.mkdir(parents=True, exist_ok=True)
    keep = keep or int(os.environ.get("BACKUP_KEEP", "8"))
    out = dest / f"active-backup-{at:%Y-%m-%d-%H%M}.zip"
    tmp = out.with_suffix(".tmp")
    snap = da.SNAP_DIR
    day_dirs = sorted(p for p in snap.glob("????-??-??") if p.is_dir())[-days:]
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for f in snap.glob("*.json"):
            z.write(f, f"market_checks/{f.name}")
        for d in day_dirs:
            for f in d.rglob("*"):
                if f.is_file():
                    z.write(f, f"market_checks/{f.relative_to(snap).as_posix()}")
        for f in sorted((snap / "active_site").glob("*.json"))[-days:]:
            z.write(f, f"market_checks/active_site/{f.name}")
        eng = engine or get_engine()
        with eng.connect() as c:
            for t in metadata.sorted_tables:
                lines = [json.dumps(dict(r), ensure_ascii=False, default=str) for r in c.execute(select(t)).mappings()]
                z.writestr(f"database/{t.name}.jsonl", "\n".join(lines))
        z.writestr("README.txt", f"Active backup {at.isoformat(timespec='seconds')}: market_checks files of "
                                 f"{', '.join(d.name for d in day_dirs) or 'no day'} and every database table "
                                 "(database/<table>.jsonl, one row per line).\n")
    tmp.replace(out)
    for old in sorted(dest.glob("active-backup-*.zip"))[:-keep]:
        old.unlink(missing_ok=True)
    return out


def maybe_backup(log=print, at: datetime | None = None) -> Path | None:
    at = at or now()
    every = float(os.environ.get("BACKUP_EVERY_DAYS", "7"))
    if every <= 0:
        return None
    zips = sorted(backup_dir().glob("active-backup-*.zip"))
    if zips and time.time() - zips[-1].stat().st_mtime < every * 86400:
        return None
    try:
        out = backup(at=at)
        log(f"backup -> {out}")
        return out
    except Exception as e:                              # noqa: BLE001 - tried again next look
        log(f"backup failed: {type(e).__name__}: {e}")
        return None


# ---------------------------------------------------------------- command line
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    lp = sub.add_parser("loop", help="look every --every seconds and run when due (the Docker service)")
    lp.add_argument("--every", type=float, default=60)
    sub.add_parser("check", help="look once and run if due")
    sub.add_parser("status", help="what the collector would do now, and why")
    rp = sub.add_parser("request", help="ask for a run now")
    rp.add_argument("--by", default="manual")
    bp = sub.add_parser("backup", help="zip the last days of files and the database now")
    bp.add_argument("--dest")
    bp.add_argument("--days", type=int, default=7)
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if a.cmd == "loop":
        loop(a.every)
        return 0
    if a.cmd == "check":
        code = check()
        if code is None:
            maybe_backup()
        return 0 if code is None else code
    if a.cmd == "status":
        print(json.dumps(state(), ensure_ascii=False, indent=1, default=str))
        return 0
    if a.cmd == "request":
        print(f"requested: {request(a.by)}")
        return 0
    print(f"backup -> {backup(Path(a.dest) if a.dest else None, a.days)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
