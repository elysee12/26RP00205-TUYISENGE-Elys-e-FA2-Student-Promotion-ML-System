"""Pure, unit-testable parsing/normalisation helpers for the raw dirty tables.
Every function reports WHAT it did so the notebook can count issues before/after."""
import difflib
import math
import re
from datetime import datetime

import numpy as np

from .schema import APPROVED_PROGRAMMES

MISSING_TOKENS = {"", "n/a", "na", "unknown", "?", "-", "--", "null", "none", "nan"}
LEVEL_WORDS = {"five": 5, "six": 6, "seven": 7}
LABEL_MAP = {"PROMOTED": "PROMOTED", "PROMOTE": "PROMOTED", "PASS": "PROMOTED",
             "REPEAT": "REPEAT", "REVIEW": "REVIEW"}
GENDER_MAP = {"f": "F", "female": "F", "m": "M", "male": "M"}
PROGRAMME_ALIASES = {"it": "Information Technology", "info tech": "Information Technology",
                     "ict": "Information Technology"}


def is_missing_token(v):
    return v is None or (isinstance(v, float) and math.isnan(v)) or str(v).strip().lower() in MISSING_TOKENS


def parse_number(v):
    """-> (float|nan, status). status: ok | missing | decimal_comma | percent | fraction | invalid_text"""
    if is_missing_token(v):
        return np.nan, "missing"
    s = str(v).strip()
    status = "ok"
    if s.endswith("%"):
        s, status = s[:-1].strip(), "percent"
    m = re.fullmatch(r"(-?\d+(?:[.,]\d+)?)\s*/\s*(\d+(?:[.,]\d+)?)", s)      # '30/40' -> 30
    if m:
        return float(m.group(1).replace(",", ".")), "fraction"
    if re.fullmatch(r"-?\d+,\d+", s):
        s, status = s.replace(",", "."), "decimal_comma"
    if re.fullmatch(r"-?\d+(\.\d+)?", s):
        return float(s), status
    return np.nan, "invalid_text"            # e.g. 'seventy', '12O' (letter O) -> never guessed


def normalise_student_id(v):
    """-> (canonical_id|None, status). status: ok | trimmed | leading_zeros | missing | malformed"""
    if is_missing_token(v):
        return None, "missing"
    raw = str(v)
    s = raw.strip().upper()
    if re.fullmatch(r"\d{2}RP\d{5}", s):
        return s, ("ok" if raw == s else "trimmed")
    m = re.fullmatch(r"0+(\d{2}RP\d{5})", s)
    if m:
        return m.group(1), "leading_zeros"
    return None, "malformed"


def normalise_year(v):
    """-> (canonical 'YYYY/YYYY'|None, status). Reversed years are flagged, not guessed."""
    if is_missing_token(v):
        return None, "missing"
    s = str(v).strip()
    m = re.fullmatch(r"(\d{4})\s*[/-]\s*(\d{4}|\d{2})", s)
    if not m:
        return None, "malformed"
    a = int(m.group(1)); b = m.group(2)
    b = int(b) if len(b) == 4 else (a // 100) * 100 + int(b)
    if b != a + 1:
        return None, "reversed_or_invalid"
    status = "ok" if s == f"{a}/{b}" else "reformatted"
    return f"{a}/{b}", status


def normalise_programme(v):
    if is_missing_token(v):
        return None, "missing"
    s = re.sub(r"\s+", " ", str(v).strip().lower())
    for canon in APPROVED_PROGRAMMES:
        if s == canon.lower():
            return canon, ("ok" if str(v) == canon else "case_or_space")
    if s in PROGRAMME_ALIASES:
        return PROGRAMME_ALIASES[s], "alias"
    close = difflib.get_close_matches(s, [c.lower() for c in APPROVED_PROGRAMMES], n=1, cutoff=0.85)
    if close:
        return next(c for c in APPROVED_PROGRAMMES if c.lower() == close[0]), "typo_fixed"
    return None, "unknown_programme"


def normalise_level(v):
    if is_missing_token(v):
        return None, "missing"
    s = str(v).strip().lower()
    if s in LEVEL_WORDS:
        return LEVEL_WORDS[s], "word"
    m = re.fullmatch(r"(?:l|level)?\s*(\d)", s)
    if m and int(m.group(1)) in (5, 6, 7):
        return int(m.group(1)), ("ok" if s.isdigit() else "prefixed")
    return None, "invalid"


def normalise_label(v):
    """Target label: never imputed. Unknown/missing -> None (row excluded from supervised learning)."""
    if is_missing_token(v):
        return None, "missing"
    k = str(v).strip().upper()
    if k in LABEL_MAP:
        return LABEL_MAP[k], ("ok" if str(v) == LABEL_MAP[k] else "variant")
    return None, "unknown_label"


def normalise_gender(v):
    if is_missing_token(v):
        return "UNSPECIFIED"
    return GENDER_MAP.get(str(v).strip().lower(), "UNSPECIFIED")


_DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%m-%d-%Y", "%Y/%m/%d", "%d-%m-%Y"]


def parse_date(v):
    """-> (datetime|None, status). Impossible calendar dates (2024-02-30) are rejected."""
    if is_missing_token(v):
        return None, "missing"
    s = str(v).strip()
    for f in _DATE_FORMATS:
        try:
            return datetime.strptime(s, f), ("ok" if f == "%Y-%m-%d" else "reformatted")
        except ValueError:
            continue
    return None, "invalid_date"


def normalise_result(v):
    if is_missing_token(v):
        return None
    k = str(v).strip().upper()
    return {"PASS": "PASS", "PASSED": "PASS", "P": "PASS", "FAIL": "FAIL", "FAILED": "FAIL", "F": "FAIL"}.get(k)


def normalise_module_code(v):
    if is_missing_token(v):
        return None
    s = str(v).strip().upper()
    return s if re.fullmatch(r"[A-Z]{3}[A-Z]{2}\d{3}", s) else None
