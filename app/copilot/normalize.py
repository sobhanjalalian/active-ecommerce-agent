"""Persian-aware text normalisation. Pure functions, no imports from the rest of the app."""

from __future__ import annotations

import re
import unicodedata

MAX_QUESTION = 500
ZWNJ = "‌"

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_LETTERS = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ۀ": "ه", "ة": "ه", "ؤ": "و", "أ": "ا", "إ": "ا", "ٱ": "ا"})
_DIACRITICS = re.compile("[ً-ٰٟـ]")
_SPACE = re.compile(r"\s+")
_DROP = {"Cc", "Cf", "Cs", "Co", "Cn"}          # controls, format (bidi marks), surrogates, private use, unassigned


def strip_controls(s: str) -> str:
    """Remove control and invisible formatting characters; keep ZWNJ (it is a real Persian letter break)."""
    out = []
    for ch in s:
        if ch in "\n\r\t\f\v":
            out.append(" ")
        elif ch == ZWNJ or unicodedata.category(ch) not in _DROP:
            out.append(ch)
    return "".join(out)


def clean_text(s, limit: int = MAX_QUESTION) -> str:
    """Display form: Unicode NFKC, Arabic ي/ك -> Persian ی/ک, no control or bidi characters, one-space gaps."""
    s = unicodedata.normalize("NFKC", "" if s is None else str(s)).translate(_LETTERS)
    return _SPACE.sub(" ", strip_controls(s)).strip()[:limit]


def to_latin_digits(s: str) -> str:
    return str(s).translate(_DIGITS).replace("٫", ".").replace("٬", ",")


def match_form(s) -> str:
    """Form used for keyword matching: lower case, Latin digits, no diacritics, ZWNJ read as a space."""
    t = to_latin_digits(clean_text(s)).lower()
    return _SPACE.sub(" ", _DIACRITICS.sub("", t).replace(ZWNJ, " ")).strip()


_NUM = re.compile(r"\d+(?:\.\d+)?")
# tokens whose digits are identifiers, dates or clock times, not figures
_IDENT = re.compile(r"[A-Za-z][A-Za-z0-9_]*[-_:][A-Za-z0-9_\-:.]+|#\d+|\d{4}-\d{2}-\d{2}|\d{1,2}:\d{2}")


def numbers_in(text, *, skip_identifiers: bool = True) -> list[float]:
    t = to_latin_digits(text)
    if skip_identifiers:
        t = _IDENT.sub(" ", t)
    t = re.sub(r"(?<=\d),(?=\d{3})", "", t)
    return [float(n) for n in _NUM.findall(t)]


_AMOUNT = re.compile(r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(میلیارد|میلیون|هزار)?")
_MULT = {"میلیارد": 1e9, "میلیون": 1e6, "هزار": 1e3}


def parse_toman(text, minimum: float = 1000.0) -> float | None:
    """The largest money-like amount in a question («9 میلیون تومان», «9,000,000»); None if there is none."""
    best = None
    for m in _AMOUNT.finditer(match_form(text)):
        v = float(m.group(1).replace(",", "")) * _MULT.get(m.group(2), 1.0)
        if v >= minimum and (best is None or v > best):
            best = v
    return best
