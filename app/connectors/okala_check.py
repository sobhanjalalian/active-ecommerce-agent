"""Shortcut: `python -m app.connectors.okala_check --category textile-detergent --brand اکتیو`
is the same as `python -m app.connectors.market_check okala ...` (see that module)."""

import sys

from app.connectors.market_check import main

if __name__ == "__main__":
    raise SystemExit(main(["okala", *sys.argv[1:]]))
