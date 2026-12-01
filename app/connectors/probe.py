"""Probe one public URL politely and save the answer, to learn a platform's current data endpoint.

Use it when a platform changes its data address (the Okala and Snapp Market addresses in
okala_public.py / snappmarket_public.py were found this way). As a shopper: open the site, F12 ->
Network -> Fetch/XHR, find the request whose Response lists the products, Copy URL, then run
    python -m app.connectors.probe --platform snappmarket --url "<that URL>"
and adapt the parser to the saved answer (data/runtime/probe/...json).

Only GET, anonymous, with the app's identifiable User-Agent, robots.txt honoured, no cookies or tokens
are sent even if the copied request had them. If the answer is 401/403 the endpoint needs a login and
is not used.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from app.config import load_settings
from app.connectors.http import CollectionError, PoliteHttpClient

OUT_DIR = Path(__file__).resolve().parents[2] / "data" / "runtime" / "probe"


def check_url(url: str) -> str:
    p = urlsplit(url)
    if p.scheme != "https" or not p.netloc or "@" in p.netloc:
        raise ValueError("give a full https:// address without user:password")
    return url


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--url", required=True, help="full https address of the data request")
    ap.add_argument("--platform", default="unknown", help="label for the saved file (snappmarket, okala, ...)")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        url = check_url(a.url)
    except ValueError as e:
        ap.error(str(e))
    s = load_settings()
    print(f"  GET {url}\nUser-Agent: {s.http_user_agent}\n")
    try:
        r = PoliteHttpClient(s).get(url)
        code, body = r.status_code, r.text
    except CollectionError as e:
        code, body = e.status, e.reason
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    dump = OUT_DIR / f"{a.platform}-{datetime.now():%Y%m%d-%H%M%S}.json"
    dump.write_text(json.dumps({"platform": a.platform, "url": url, "status": code, "body": body},
                               ensure_ascii=False), encoding="utf-8")
    kind = "JSON" if str(body).lstrip()[:1] in "{[" else "not JSON (HTML page, challenge or error)"
    print(f"status   : {code}\nanswer   : {kind}\nbegins   : {str(body)[:600]}\n\nfull answer saved to {dump}")
    return 0 if code == 200 else 1


if __name__ == "__main__":
    raise SystemExit(main())
