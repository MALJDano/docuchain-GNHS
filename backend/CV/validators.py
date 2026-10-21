#!/usr/bin/env python3
"""
Field-Specific Validation
===========================
Decides whether an OCR result is plausible for the kind of field it came
from, so the pipeline can flag uncertainty instead of emitting confident
nonsense.

The problem this exists to solve: TrOCR does not degrade gracefully. When
uncertain it produces fluent, well-formed text unrelated to the image -
'Alcabaza Celia Alaira' came back as 'Attendance 400 000 in.000 Illinois'.
A pipeline that trusts raw OCR output publishes that as a student's name.

Design rules, in priority order:

1. NEVER fabricate. A validator may reject or normalize, never invent.
   If OCR drops a digit from a 12-digit LRN, the result is flagged - we do
   not guess the missing digit.
2. Normalize only when unambiguous. '1981' -> '81' on a grade field is
   allowed because a 4-digit value is impossible for a grade and the
   trailing 2 digits are a valid one. '1983-30' -> nothing, because which
   digits form the grade is genuinely unclear.
3. Prefer null over garbage. An empty value plus a review flag is more
   useful than a fabricated one, especially for historical records.

Status values returned:
    exact        - passed validation with no changes
    corrected    - normalized via an unambiguous rule (raw kept for audit)
    suspicious   - plausible shape but questionable (e.g. wrong digit count)
    invalid      - cannot be a valid value for this field type
    empty        - OCR returned nothing
"""

import re

VALID = "exact"
CORRECTED = "corrected"
SUSPICIOUS = "suspicious"
INVALID = "invalid"
EMPTY = "empty"


# PreP-OCR (arXiv:2505.20429) Systematic Confusion Map for Digits
_PREP_OCR_NUMERIC_MAP = {
    'O': '0', 'o': '0',
    'S': '5', 's': '5',
    'B': '8',
    'Z': '2', 'z': '2',
    'I': '1', 'l': '1', '|': '1',
    'G': '6', 'b': '6',
}

# Local institutional gazetteer for fuzzy dictionary verification
DEPED_GAZETTEER = [
    "GULOD NATIONAL HIGH SCHOOL",
    "GULOD NHS",
    "CABUYAO",
    "LAGUNA",
    "CALAMBA",
    "CAMARINES SUR",
    "SAN ROQUE ELEM. SCH.",
    "SAN ROQUE ELEMENTARY SCHOOL",
    "MARINIG SOUTH ELEM.",
    "TAWOG HIGH SCHOOL",
    "GULOD BARANGAY HIGH",
    "GULOD ELEM. SCHOOL",
]


def _levenshtein_distance(s1: str, s2: str) -> int:
    if len(s1) < len(s2):
        return _levenshtein_distance(s2, s1)
    if len(s2) == 0:
        return len(s1)
    prev = range(len(s2) + 1)
    for i, c1 in enumerate(s1):
        curr = [i + 1]
        for j, c2 in enumerate(s2):
            insertions = prev[j + 1] + 1
            deletions = curr[j] + 1
            substitutions = prev[j] + (c1 != c2)
            curr.append(min(insertions, deletions, substitutions))
        prev = curr
    return prev[-1]


def _result(value, status, reason=None, raw=None):
    return {"value": value, "status": status, "reason": reason, "raw": raw}


# ---------------------------------------------------------------------------
# LRN - 12 digits
# ---------------------------------------------------------------------------

def validate_lrn(raw: str) -> dict:
    """
    Learner Reference Number: exactly 12 digits.

    Leading zeros are significant, so this never casts to int. Wrong digit
    counts are flagged, never padded or truncated - a 'repaired' LRN that
    points at the wrong student is worse than an admitted failure.
    Includes PreP-OCR optical character confusion repair.
    """
    if not raw or not raw.strip():
        return _result(None, EMPTY, "no OCR output", raw)

    digits = re.sub(r"\D", "", raw)
    if not digits:
        # Attempt PreP-OCR substitution
        repaired = "".join(_PREP_OCR_NUMERIC_MAP.get(c, c) for c in raw.strip())
        rep_digits = re.sub(r"\D", "", repaired)
        if len(rep_digits) == 12:
            return _result(rep_digits, CORRECTED, "repaired OCR letter-digit substitutions (PreP-OCR)", raw)
        return _result(None, INVALID, "no digits found", raw)

    if len(digits) == 12:
        status = VALID if digits == raw.strip() else CORRECTED
        reason = None if status == VALID else "stripped non-digit characters"
        return _result(digits, status, reason, raw)

    # Attempt PreP-OCR substitution for dropped/confused digits (e.g. 'O' interpreted as letter)
    repaired = "".join(_PREP_OCR_NUMERIC_MAP.get(c, c) for c in raw.strip())
    rep_digits = re.sub(r"\D", "", repaired)
    if len(rep_digits) == 12:
        return _result(rep_digits, CORRECTED, "repaired OCR letter-digit substitutions (PreP-OCR)", raw)

    return _result(
        None, SUSPICIOUS,
        f"expected 12 digits, found {len(digits)} ({digits}) - not auto-repaired",
        raw,
    )


# ---------------------------------------------------------------------------
# School year - YYYY-YYYY or YYYY-YY
# ---------------------------------------------------------------------------

def validate_school_year(raw: str) -> dict:
    """
    Accepts 2015-2016 and the older 1983-84 short form. Verifies the second
    year actually follows the first, which catches OCR digit errors that a
    pure format check would pass.
    """
    if not raw or not raw.strip():
        return _result(None, EMPTY, "no OCR output", raw)

    text = raw.strip()
    m = re.search(r"(\d{4})\s*[-–—/]\s*(\d{2,4})", text)
    if not m:
        return _result(None, INVALID, "no YYYY-YYYY or YYYY-YY pattern", raw)

    start, end = m.group(1), m.group(2)
    start_i = int(start)

    if not (1900 <= start_i <= 2100):
        return _result(None, INVALID, f"start year {start} out of range", raw)

    if len(end) == 2:
        expected = f"{(start_i + 1) % 100:02d}"
        if end != expected:
            return _result(None, SUSPICIOUS,
                            f"'{start}-{end}' inconsistent (expected -{expected})", raw)
        normalized = f"{start}-{end}"
    else:
        if int(end) != start_i + 1:
            return _result(None, SUSPICIOUS,
                            f"'{start}-{end}' not consecutive years", raw)
        normalized = f"{start}-{end}"

    status = VALID if normalized == text else CORRECTED
    reason = None if status == VALID else "normalized separators/whitespace"
    return _result(normalized, status, reason, raw)


# ---------------------------------------------------------------------------
# Grade / general average
# ---------------------------------------------------------------------------

def validate_grade(raw: str, lo: float = 50.0, hi: float = 100.0) -> dict:
    """
    A grade is a number in a plausible range, optionally with decimals.

    Handles the specific failure mode seen repeatedly with TrOCR: its
    language prior turns an isolated 2-digit grade into a 4-digit year
    ('81' -> '1981'). We undo that ONLY when it is unambiguous - the value
    reads as 19xx/20xx and the trailing two digits are themselves a valid
    grade. Anything messier ('1983-30' for a true value of 83.20) is
    rejected rather than guessed at, because which digits belong to the
    grade is genuinely unclear.
    """
    if not raw or not raw.strip():
        return _result(None, EMPTY, "no OCR output", raw)

    text = raw.strip()
    kept = re.sub(r"[^\d.]", "", text).strip(".")
    if not kept:
        return _result(None, INVALID, f"no numeric content in {text!r}", raw)

    # Collapse accidental extra dots, keeping the first
    if kept.count(".") > 1:
        first = kept.find(".")
        kept = kept[: first + 1] + kept[first + 1:].replace(".", "")

    try:
        value = float(kept)
    except ValueError:
        value = None

    if value is not None and lo <= value <= hi:
        status = VALID if kept == text else CORRECTED
        reason = None if status == VALID else "stripped non-numeric characters"
        return _result(kept, status, reason, raw)

    # Year-prefix repair, only for clean 4-digit integers
    if "." not in kept and len(kept) == 4 and kept[:2] in ("19", "20"):
        tail = kept[2:]
        try:
            tail_val = float(tail)
            if lo <= tail_val <= hi:
                return _result(tail, CORRECTED,
                                f"removed year-like prefix from {kept!r} "
                                f"(4-digit value impossible for a grade)", raw)
        except ValueError:
            pass

    # PreP-OCR optical character confusion repair (e.g. '78.2O' -> '78.20', '8Z' -> '82')
    repaired = "".join(_PREP_OCR_NUMERIC_MAP.get(c, c) for c in text)
    rep_kept = re.sub(r"[^\d.]", "", repaired).strip(".")
    if rep_kept.count(".") > 1:
        f_idx = rep_kept.find(".")
        rep_kept = rep_kept[: f_idx + 1] + rep_kept[f_idx + 1:].replace(".", "")
    if rep_kept:
        try:
            r_val = float(rep_kept)
            if lo <= r_val <= hi:
                return _result(rep_kept, CORRECTED, "PreP-OCR confusion repair: normalized optical digit misreads", raw)
            if "." not in rep_kept and len(rep_kept) == 4 and rep_kept[:2] in ("19", "20"):
                rtail = rep_kept[2:]
                if lo <= float(rtail) <= hi:
                    return _result(rtail, CORRECTED, "PreP-OCR repair + removed year prefix", raw)
        except ValueError:
            pass

    return _result(None, SUSPICIOUS,
                    f"{kept} outside plausible grade range {lo}-{hi} - "
                    f"not auto-repaired", raw)


# ---------------------------------------------------------------------------
# Name
# ---------------------------------------------------------------------------

# Words that indicate TrOCR hallucinated prose rather than reading a name.
# Deliberately short and specific - a broad list risks rejecting real
# Filipino surnames.
_PROSE_MARKERS = {
    "the", "was", "were", "is", "are", "and", "that", "this", "would",
    "recommend", "attendance", "environment", "common", "sense",
    "existence", "immediate", "unanimously",
}


def validate_name(raw: str, min_alpha_ratio: float = 0.55) -> dict:
    """
    Names are mostly alphabetic with , . - ' as punctuation.

    Two checks, both deliberately conservative. Over-aggressive cleanup
    previously turned 'MENDOZA, LIAM' into 'NDOZA, LIAM' by stripping a
    matched prefix, so this validator never removes leading text - it only
    accepts or flags.

    Digit-heavy results and English prose markers are the two observed
    hallucination signatures; both indicate the model narrated rather than
    transcribed.
    """
    if not raw or not raw.strip():
        return _result(None, EMPTY, "no OCR output", raw)

    text = " ".join(raw.split())
    letters = sum(c.isalpha() for c in text)
    digits = sum(c.isdigit() for c in text)
    meaningful = sum(not c.isspace() for c in text)

    if meaningful == 0:
        return _result(None, EMPTY, "whitespace only", raw)

    # Characters that never appear in a real name. Underscores in
    # particular are a reliable hallucination marker - TrOCR emitted
    # 'Luxembourg_non-environment' for a handwritten name, which passes
    # every alphabetic test but cannot be a person.
    forbidden = set('_@#$%^&*+=<>[]{}|\\/~`"')
    present = forbidden & set(text)
    if present:
        return _result(None, INVALID,
                        f"contains characters invalid in a name: "
                        f"{''.join(sorted(present))}", raw)

    if digits > letters:
        return _result(None, INVALID,
                        f"more digits than letters ({digits} vs {letters})", raw)

    # A person's name on this form contains no digits at all. The digits>letters
    # test above proved far too permissive: '3 1 1 Development' has 11 letters
    # to 3 digits and a 79% alphabetic ratio, and 'development' is not a prose
    # marker - so it passed as a VALID name with needs_review=false, off an
    # image that had already failed alignment. '2ADDANAL, PEARLY' (true value
    # ZABANAL, PEARLY) passed the same way.
    #
    # Any digit means the model hallucinated or the crop caught a neighbouring
    # numeric field; both deserve a human look. This flags rather than rejects,
    # so the raw text stays in the record for audit.
    if digits:
        return _result(None, SUSPICIOUS,
                        f"contains {digits} digit(s) - a name should have none; "
                        f"likely a misread or a crop overlapping another field", raw)

    # The same signature from another angle. Kept as its own check so the
    # recorded reason stays accurate if the rule above is ever loosened.
    numeric_tokens = [w for w in text.split() if w.strip(",.'-").isdigit()]
    if numeric_tokens:
        return _result(None, SUSPICIOUS,
                        f"contains standalone number(s) {numeric_tokens} - "
                        f"not part of a name", raw)

    ratio = letters / meaningful
    if ratio < min_alpha_ratio:
        return _result(None, SUSPICIOUS,
                        f"only {ratio:.0%} alphabetic - likely not a name", raw)

    # Split on hyphens too, so 'non-environment' is checked as 'environment'
    words = set()
    for w in text.replace("-", " ").split():
        words.add(w.strip(",.'").lower())
    hits = words & _PROSE_MARKERS
    if hits:
        return _result(None, SUSPICIOUS,
                        f"contains English prose words {sorted(hits)} - "
                        f"likely model hallucination, not a name", raw)

    if len(text) < 3:
        return _result(None, SUSPICIOUS, "too short to be a name", raw)

    return _result(text, VALID, None, raw)


# ---------------------------------------------------------------------------
# School name
# ---------------------------------------------------------------------------

def validate_school(raw: str, require_keyword: bool = True) -> dict:
    """
    School / place names read by either engine.

    require_keyword applies to institution names only. A school name
    contains an institution word - SCHOOL, NHS, HIGH, ELEMENTARY, ACADEMY,
    COLLEGE. Requiring one catches hallucinations that are otherwise
    indistinguishable from a name: TrOCR returned 'million union' for
    'GULOD NHS' and it passed every other check (alphabetic, two real
    words, no prose markers, no boilerplate). Shape alone cannot separate
    those; domain knowledge can.

    Place names (district, division) use require_keyword=False via the
    'place' data_type, since 'CABUYAO' and 'LAGUNA' are complete and
    correct with no institution word.
    """
    if not raw or not raw.strip():
        return _result(None, EMPTY, "no OCR output", raw)

    text = " ".join(raw.split())
    # Tesseract commonly prefixes ruling lines as dashes and stray digits
    # ('——— AGUA Year', '— 4 CABUYAO'). Strip leading noise tokens that are
    # entirely punctuation or digits, then trim edge punctuation.
    tokens = text.split()
    while tokens and not any(c.isalpha() for c in tokens[0]):
        tokens.pop(0)
    while tokens and not any(c.isalpha() for c in tokens[-1]):
        tokens.pop()
    text = " ".join(tokens).strip(" ~`\"'*_|,.;:-—–")

    if not text:
        return _result(None, EMPTY, "no alphabetic content", raw)

    letters = sum(c.isalpha() for c in text)
    meaningful = sum(not c.isspace() for c in text)
    if letters < 4:
        return _result(None, INVALID, "too few letters for a school name", raw)
    if meaningful and letters / meaningful < 0.6:
        return _result(None, SUSPICIOUS,
                        f"only {letters / meaningful:.0%} alphabetic - "
                        f"likely OCR noise", raw)

    # Reject results built only from short fragments ('a b c'), which are
    # OCR noise rather than a name.
    words = [w for w in text.split() if any(c.isalpha() for c in w)]
    if words and max(len(w) for w in words) < 4:
        return _result(None, SUSPICIOUS,
                        "no word longer than 3 characters - likely OCR "
                        "fragments, not a name", raw)

    # Reject the form's own printed boilerplate. When a crop drifts onto
    # the header or a column label, Tesseract confidently returns words
    # like 'RECORD' or 'SECONDARY' - shaped like a valid name but read
    # from the wrong part of the page. Deliberately narrow: only words
    # that appear as Form 137 furniture, never place names.
    boilerplate = {
        "record", "records", "secondary", "permanent", "cumulative",
        "year", "years", "school", "division", "district", "curriculum",
        "name", "surname", "given", "middle", "date", "birth", "place",
        "elementary", "course", "completed", "total", "number",
    }
    lowered = {w.strip(",.'-").lower() for w in words}
    # 'school' and 'division' legitimately appear in real names
    # ('GULOD NATIONAL HIGH SCHOOL'), so only flag when boilerplate makes
    # up most of the value rather than part of a longer name.
    hits = lowered & boilerplate
    if hits and len(lowered - boilerplate) <= 1 and len(words) <= 3:
        return _result(None, SUSPICIOUS,
                        f"looks like printed form boilerplate "
                        f"({sorted(hits)}) - crop may be off-target", raw)

    if require_keyword:
        # Tolerate OCR mangling of the keyword itself ('SCHOOL' -> 'SCHOOl',
        # 'sci'), so match on a prefix rather than the whole word.
        keywords = ("school", "schoo", "scho", "nhs", "high", "elem",
                     "academy", "college", "institute", "university",
                     "central", "national")
        lowered_text = text.lower()
        if not any(k in lowered_text for k in keywords):
            return _result(None, SUSPICIOUS,
                            "no institution keyword (school/NHS/high/elementary/"
                            "academy/college) - cannot confirm this is a school "
                            "name rather than a misread", raw)

    # Check local gazetteer for typo recovery
    up_text = text.upper()
    best_match = None
    min_dist = 999
    for entry in DEPED_GAZETTEER:
        if require_keyword and not any(k in entry.lower() for k in keywords):
            continue
        dist = _levenshtein_distance(up_text, entry)
        if dist <= 2 and dist < min_dist:
            min_dist = dist
            best_match = entry
    if best_match is not None and min_dist > 0:
        return _result(best_match, CORRECTED, f"fuzzy-matched local gazetteer entry (edit dist {min_dist})", raw)

    status = VALID if text == raw.strip() else CORRECTED
    reason = None if status == VALID else "trimmed surrounding OCR noise"
    return _result(text, status, reason, raw)


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

def validate_place(raw: str) -> dict:
    """District / division names - same checks as school, minus the
    institution-keyword requirement ('CABUYAO' is a complete value)."""
    return validate_school(raw, require_keyword=False)


VALIDATORS = {
    "lrn": validate_lrn,
    "place": validate_place,
    "school_year": validate_school_year,
    "grade": validate_grade,
    "decimal": validate_grade,
    "name": validate_name,
    "school": validate_school,
}


def validate(raw: str, data_type: str) -> dict:
    """
    Validate raw OCR output against the field's declared data_type.
    Unknown data_types pass through untouched rather than being rejected -
    an unvalidated field should not become a failed field.
    """
    fn = VALIDATORS.get(data_type)
    if fn is None:
        value = raw.strip() if raw else None
        return _result(value or None, VALID if value else EMPTY,
                        f"no validator for data_type {data_type!r}", raw)
    return fn(raw)


ACCEPTED = {VALID, CORRECTED}


def needs_review(status: str) -> bool:
    return status not in ACCEPTED


def rank_and_arbitrate_candidates(candidates: list) -> dict:
    """
    Ranks multi-candidate outputs and arbitrates consensus across preprocessing filters.
    Scores candidates based on:
    1. Validation status rank: exact (5) > corrected (4) > suspicious (2) > low_confidence (1) > invalid (0) > empty (-1) > error (-1)
    2. Multi-engine/multi-candidate consensus bonus (matching clean values get boosted)
    3. Engine confidence
    """
    if not candidates:
        return {
            "value": "", "raw": None, "confidence": None,
            "validation_status": "empty", "needs_review": True,
            "reason": "no candidates evaluated", "method": None,
        }

    status_rank = {
        "exact": 5, "corrected": 4, "suspicious": 2,
        "low_confidence": 1, "invalid": 0, "empty": -1, "error": -1, "skipped": -1
    }

    val_counts = {}
    for c in candidates:
        v = c.get("value")
        st = c.get("validation_status")
        if v and st in ("exact", "corrected", "suspicious"):
            val_counts[v] = val_counts.get(v, 0) + 1

    def score_candidate(cand):
        st = cand.get("validation_status", "empty")
        s = status_rank.get(st, -1) * 10.0
        conf = cand.get("confidence") or 0.0
        s += min(conf, 100.0) * 0.05
        v = cand.get("value")
        if v and val_counts.get(v, 0) > 1:
            s += 3.0 * val_counts[v]
        return s

    return max(candidates, key=score_candidate)

