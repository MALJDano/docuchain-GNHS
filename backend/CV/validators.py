#!/usr/bin/env python3
"""
Field-Specific Validation
===========================
Decides whether an OCR result is plausible for the kind of field it came
from, so the pipeline can flag uncertainty instead of emitting confident
nonsense.

The problem this exists to solve: TrOCR does not degrade gracefully. When
uncertain it produces fluent, well-formed text unrelated to the image -
'SANTOS MARIA LUZ' came back as 'Attendance 400 000 in.000 Illinois'.
A pipeline that trusts raw OCR output publishes that as a student's name.

Design rules, in priority order (agents.md sections 3, 6 and 7):

1. NEVER fabricate. A validator may reject or normalize, never invent.
   If OCR drops a digit from a 12-digit LRN, the result is flagged - we do
   not guess the missing digit.
2. Separate FORMATTING from MEANING. Only meaning-preserving formatting is
   applied to the value itself (whitespace, separators, 'F' -> 'FEMALE').
   Anything that could change what the document says - removing a
   year-like prefix from a grade, letter->digit confusion repair, snapping
   a school name to a gazetteer entry - is returned as a SUGGESTION in a
   separate key. The value is then None and the result requires review.
3. Prefer null over garbage. An empty value plus a review flag is more
   useful than a fabricated one, especially for historical records.

Result shape (every validator):
    {"value": normalized value or None,
     "status": one of the statuses below,
     "reason": why (or None),
     "raw": the text that was validated, unchanged,
     "suggestion": a proposed semantic correction or None}

Status values returned:
    exact        - passed validation with no changes
    normalized   - passed validation after meaning-preserving formatting only
    corrected    - a semantic correction is SUGGESTED; value is None and the
                   field requires human review (never auto-accepted)
    suspicious   - plausible shape but questionable (e.g. wrong digit count)
    invalid      - cannot be a valid value for this field type
    empty        - OCR returned nothing
    unvalidated  - no validator exists for this data_type; requires review
"""

from collections import Counter
from difflib import SequenceMatcher
import re

VALID = "exact"
NORMALIZED = "normalized"
CORRECTED = "corrected"
SUSPICIOUS = "suspicious"
INVALID = "invalid"
EMPTY = "empty"
UNVALIDATED = "unvalidated"

# Characters whose removal never changes the meaning of a value: whitespace
# and edge punctuation that ruling lines and label colons decode as.
_FORMATTING_CHARS = set(" \t\r\n.,;:-_|'\"`~")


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
    # Institution-level reference names only. Entries that were taken from
    # individual (now-expired) student records - other high schools and
    # elementary schools - were removed in the privacy cleanup of 2026-12-02.
    # Extend from an authorized, non-record source (e.g. an official DepEd
    # school list), never from transcribed records.
    "GULOD NATIONAL HIGH SCHOOL",
    "CABUYAO",
    "LAGUNA",
    "CALAMBA",
    "CAMARINES SUR",
]

DEPED_DIVISIONS = [
    "LAGUNA",
    "CAVITE",
    "BATANGAS",
    "RIZAL",
    "QUEZON",
    "CAMARINES SUR",
    "MANILA",
    "BULACAN",
]

_SCHOOL_FUZZY_TERMS = ("Gulod", "Barangay", "National", "High", "School", "Cabuyao")

_MONTHS = [
    "JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE",
    "JULY", "AUGUST", "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER",
]

_MONTH_ABBREVS = {
    "JAN": "JANUARY",
    "FEB": "FEBRUARY",
    "FEBR": "FEBRUARY",
    "MAR": "MARCH",
    "APR": "APRIL",
    "JUN": "JUNE",
    "JUL": "JULY",
    "AUG": "AUGUST",
    "SEP": "SEPTEMBER",
    "SEPT": "SEPTEMBER",
    "OCT": "OCTOBER",
    "NOV": "NOVEMBER",
    "DEC": "DECEMBER",
}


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


def _result(value, status, reason=None, raw=None, suggestion=None):
    return {"value": value, "status": status, "reason": reason, "raw": raw,
            "suggestion": suggestion}


def _suggest(candidate, reason, raw):
    """A semantic correction: never applied, only proposed for review."""
    return _result(None, CORRECTED, f"suggested correction (requires review): {reason}",
                   raw, suggestion=candidate)


def _only_formatting_removed(original: str, kept: str) -> bool:
    """
    True when `kept` is `original` with only formatting characters removed
    from its EDGES. Characters removed from between kept characters (e.g. the
    space in '8 2') or any removed letter/digit can change meaning, so they
    do not count as formatting.
    """
    core = original.strip("".join(_FORMATTING_CHARS))
    return core == kept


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
        # Letter->digit confusion repair is a semantic change: suggest only.
        repaired = "".join(_PREP_OCR_NUMERIC_MAP.get(c, c) for c in raw.strip())
        rep_digits = re.sub(r"\D", "", repaired)
        if len(rep_digits) == 12:
            return _suggest(rep_digits, "letter-digit confusion repair (PreP-OCR map)", raw)
        return _result(None, INVALID, "no digits found", raw)

    if len(digits) == 12:
        stripped = raw.strip()
        if digits == stripped:
            return _result(digits, VALID, None, raw)
        removed = [c for c in stripped if not c.isdigit()]
        if all(c in _FORMATTING_CHARS or c.isspace() or c == "/" for c in removed):
            return _result(digits, NORMALIZED,
                           "removed spacing/separators between digits", raw)
        # Removed letters may be misread digits, so the digit count could
        # really be 13+; do not assert this is the LRN.
        return _suggest(digits, f"removed non-digit characters {''.join(removed)!r}", raw)

    # Letter->digit confusion repair for dropped/confused digits: suggest only.
    repaired = "".join(_PREP_OCR_NUMERIC_MAP.get(c, c) for c in raw.strip())
    rep_digits = re.sub(r"\D", "", repaired)
    if len(rep_digits) == 12:
        return _suggest(rep_digits, "letter-digit confusion repair (PreP-OCR map)", raw)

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
    repaired_confusion = False
    token_span = False  # year span rebuilt from separated/duplicated tokens
    if not m:
        # Handle space-separated / duplicated year tokens ('1990 19911991', '19901991 1991', '1989 90')
        tokens = re.findall(r"(?:19|20)\d{2}|\d{2}", text)
        dedup = []
        for tok in tokens:
            if not dedup or dedup[-1] != tok:
                dedup.append(tok)
        if len(dedup) >= 2 and len(dedup[0]) == 4 and len(dedup[1]) in (2, 4):
            start, end = dedup[0], dedup[1]
            token_span = True
        else:
            # PreP-OCR optical character confusion repair for year digits ('O'->'0', 'S'->'5', 'B'->'8', etc.)
            repaired = "".join(_PREP_OCR_NUMERIC_MAP.get(c, c) for c in text)
            m = re.search(r"(\d{4})\s*[-–—/]\s*(\d{2,4})", repaired)
            if not m:
                tokens_rep = re.findall(r"(?:19|20)\d{2}|\d{2}", repaired)
                dedup_rep = []
                for tok in tokens_rep:
                    if not dedup_rep or dedup_rep[-1] != tok:
                        dedup_rep.append(tok)
                if len(dedup_rep) >= 2 and len(dedup_rep[0]) == 4 and len(dedup_rep[1]) in (2, 4):
                    start, end = dedup_rep[0], dedup_rep[1]
                    repaired_confusion = True
                else:
                    return _result(None, INVALID, "no YYYY-YYYY or YYYY-YY pattern", raw)
            else:
                start, end = m.group(1), m.group(2)
                repaired_confusion = True
    else:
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

    if repaired_confusion:
        return _suggest(normalized, "letter-digit confusion repair (PreP-OCR map)", raw)
    if token_span:
        # Rebuilt from separate or repeated year tokens: a reading, not a format fix.
        return _suggest(normalized, f"year span rebuilt from separated/duplicated tokens in {text!r}", raw)
    if normalized == text:
        return _result(normalized, VALID, None, raw)
    # Digits outside the matched span (e.g. '12015-2016') mean the match may
    # have silently dropped part of the value.
    outside = text[:m.start()] + text[m.end():]
    if any(c.isdigit() for c in outside):
        return _suggest(normalized, f"digits outside the year pattern ignored ({outside.strip()!r})", raw)
    return _result(normalized, NORMALIZED, "normalized separators/whitespace", raw)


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
    dots_collapsed = False
    if kept.count(".") > 1:
        first = kept.find(".")
        kept = kept[: first + 1] + kept[first + 1:].replace(".", "")
        dots_collapsed = True

    # Collapse 6-digit duplicated echo 'AABBBB' (e.g. '845757' -> '8457') before range/decimal checks
    if "." not in kept and len(kept) == 6 and kept[2:4] == kept[4:6]:
        try:
            if 50 <= int(kept[:2]) <= 99:
                kept = kept[:4]
        except ValueError:
            pass

    # 1994-95 SF10 averages often include '%' read as '70' (e.g. '82.29%' -> '82.2970')
    if re.fullmatch(r"\d{2,3}\.\d{1,2}70", kept):
        prefix = kept[:-2]
        try:
            if lo <= float(prefix) <= hi:
                return _suggest(prefix, f"stripped trailing '70' (likely '%' symbol) from {kept!r}", raw)
        except ValueError:
            pass

    try:
        value = float(kept)
    except ValueError:
        value = None

    if value is not None and lo <= value <= hi:
        if kept == text:
            return _result(kept, VALID, None, raw)
        if not dots_collapsed and _only_formatting_removed(text, kept):
            return _result(kept, NORMALIZED, "removed surrounding punctuation/whitespace", raw)
        # Letters or interior characters were dropped ('8a2', '8 2', '7.8.2'):
        # the remaining digits may not be what the document says.
        return _suggest(kept, f"non-numeric characters removed from {text!r}", raw)

    # Year-prefix repair ('1981' -> '81'): a semantic change, suggest only.
    if "." not in kept and len(kept) == 4 and kept[:2] in ("19", "20"):
        tail = kept[2:]
        try:
            tail_val = float(tail)
            if lo <= tail_val <= hi:
                return _suggest(tail, f"removed year-like prefix from {kept!r} "
                                      f"(4-digit value impossible for a grade)", raw)
        except ValueError:
            pass

    # Trailing-'70' ('%' misread) repair for 4-digit integer grades like '8070' -> '80'
    if "." not in kept and len(kept) == 4 and kept.endswith("70"):
        head = kept[:2]
        try:
            if lo <= float(head) <= hi:
                return _suggest(head, f"stripped trailing '70' (likely '%' symbol) from {kept!r}", raw)
        except ValueError:
            pass

    # Missing decimal point in 4-digit non-year grade (e.g. '7657' -> '76.57', '8457' -> '84.57')
    if "." not in kept and len(kept) == 4 and kept[:2] not in ("19", "20"):
        cand = f"{kept[:2]}.{kept[2:]}"
        try:
            if lo <= float(cand) <= hi:
                return _suggest(cand, f"inserted missing decimal point in 4-digit grade {kept!r}", raw)
        except ValueError:
            pass

    # Letter->digit confusion repair (e.g. '78.2O' -> '78.20'): suggest only.
    repaired = "".join(_PREP_OCR_NUMERIC_MAP.get(c, c) for c in text)
    rep_kept = re.sub(r"[^\d.]", "", repaired).strip(".")
    if rep_kept.count(".") > 1:
        f_idx = rep_kept.find(".")
        rep_kept = rep_kept[: f_idx + 1] + rep_kept[f_idx + 1:].replace(".", "")
    if rep_kept:
        try:
            r_val = float(rep_kept)
            if lo <= r_val <= hi:
                return _suggest(rep_kept, "letter-digit confusion repair (PreP-OCR map)", raw)
            if "." not in rep_kept and len(rep_kept) == 4 and rep_kept[:2] in ("19", "20"):
                rtail = rep_kept[2:]
                if lo <= float(rtail) <= hi:
                    return _suggest(rtail, "letter-digit confusion repair + removed year prefix", raw)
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
    # image that had already failed alignment. '5ANTOS, MARIA' (true value
    # SANTOS, MARIA) passed the same way.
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

    if text == raw.strip():
        return _result(text, VALID, None, raw)
    return _result(text, NORMALIZED, "collapsed whitespace", raw)


# ---------------------------------------------------------------------------
# School name
# ---------------------------------------------------------------------------

def _normalize_school_tokens(text: str):
    """
    Conservative token-level fuzzy normalization for common Form 137 school terms
    when edit distance <= 2 on alphabetic tokens >= 5 chars.
    """
    changed = False
    out_tokens = []
    fuzzy_terms = [t for t in _SCHOOL_FUZZY_TERMS if len(t) >= 5]
    division_set = set(DEPED_DIVISIONS)

    for tok in text.split():
        m = re.match(r"^([^A-Za-z]*)([A-Za-z]+)([^A-Za-z]*)$", tok)
        if not m:
            out_tokens.append(tok)
            continue
        prefix, alpha, suffix = m.groups()
        up_alpha = alpha.upper()
        if len(alpha) < 5 or up_alpha in division_set or any(up_alpha == t.upper() for t in _SCHOOL_FUZZY_TERMS):
            out_tokens.append(tok)
            continue

        best_term = None
        best_dist = 999
        tie = False
        c_alpha = Counter(up_alpha)
        for term in fuzzy_terms:
            up_term = term.upper()
            dist = _levenshtein_distance(up_alpha, up_term)
            if dist > 2:
                continue
            if dist == 2:
                seq_ratio = SequenceMatcher(None, up_alpha, up_term).ratio()
                if c_alpha != Counter(up_term) and seq_ratio < 0.80:
                    continue
            if dist < best_dist:
                best_dist = dist
                best_term = term
                tie = False
            elif dist == best_dist:
                tie = True

        if best_term is not None and not tie:
            if alpha.isupper():
                repl = best_term.upper()
            elif alpha[0].isupper():
                repl = best_term
            else:
                repl = best_term.lower()
            out_tokens.append(f"{prefix}{repl}{suffix}")
            if repl != alpha:
                changed = True
        else:
            out_tokens.append(tok)

    return " ".join(out_tokens), changed


def _fuzzy_match_division(up_text: str):
    """
    Conservative fuzzy DepEd division matching for `division` / `place` fields.
    Returns (matched_division, reason) or None when no confident match exists.
    """
    if not up_text or up_text in DEPED_DIVISIONS:
        return None

    # 1. Edit distance <= 2 for tokens/phrases >= 4 chars (unique best match)
    if len(up_text) >= 4:
        best_div = None
        best_dist = 999
        tie = False
        for div in DEPED_DIVISIONS:
            dist = _levenshtein_distance(up_text, div)
            if dist <= 2:
                if dist < best_dist:
                    best_dist = dist
                    best_div = div
                    tie = False
                elif dist == best_dist:
                    tie = True
        if best_div is not None and not tie:
            return best_div, f"fuzzy-matched DepEd division (edit dist {best_dist})"

    # 2. High character-similarity / stem match for garbled single-word OCR (e.g. 'Lunaag', 'Lunaier')
    if " " not in up_text and len(up_text) >= 5:
        c_in = Counter(up_text)
        best_div = None
        best_score = 0.0
        for div in DEPED_DIVISIONS:
            if " " in div or up_text[0] != div[0]:
                continue
            c_div = Counter(div)
            union = sum((c_in | c_div).values())
            bag_sim = sum((c_in & c_div).values()) / union if union else 0.0
            seq_ratio = SequenceMatcher(None, up_text, div).ratio()
            if bag_sim >= 0.85 and seq_ratio >= 0.62 and seq_ratio > best_score:
                best_score = seq_ratio
                best_div = div
        if best_div is not None:
            return best_div, f"fuzzy-matched DepEd division ({best_div})"

        if up_text.startswith("LUNA") and len(up_text) <= 8:
            if SequenceMatcher(None, up_text, "LAGUNA").ratio() >= 0.60:
                return "LAGUNA", "fuzzy-matched DepEd division (LAGUNA)"

    return None


def validate_school(raw: str, require_keyword: bool = True) -> dict:
    """
    School / place names read by either engine.

    require_keyword applies to institution names only. A school name
    contains an institution word - SCHOOL, NHS, HIGH, ELEMENTARY, ACADEMY,
    COLLEGE. Requiring one catches hallucinations that are otherwise
    indistinguishable from a name: TrOCR returned 'million union' for
    'SYNTHETIC HIGH SCHOOL' and it passed every other check (alphabetic, two real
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
    # entirely punctuation or digits, then trim edge punctuation. Removing a
    # token that contains DIGITS is recorded, because a digit may be content.
    tokens = text.split()
    dropped = []
    while tokens and not any(c.isalpha() for c in tokens[0]):
        dropped.append(tokens.pop(0))
    while tokens and not any(c.isalpha() for c in tokens[-1]):
        dropped.append(tokens.pop())
    dropped_digits = any(c.isdigit() for tok in dropped for c in tok)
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

    terms_normalized = False
    if require_keyword:
        text, terms_normalized = _normalize_school_tokens(text)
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

    # Gazetteer lookup produces a SUGGESTION only. Snapping a recognised name
    # onto a reference list would silently overwrite what the document says
    # (agents.md section 6); a near-match is shown to the reviewer instead.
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
        return _suggest(best_match, f"near-match to local gazetteer entry (edit distance {min_dist})", raw)

    if dropped_digits:
        return _suggest(text, f"dropped token(s) containing digits {dropped!r}", raw)
    # Division / school-term normalization changes what the value says:
    # suggest only, like the gazetteer near-match above.
    if not require_keyword:
        div_match = _fuzzy_match_division(up_text)
        if div_match is not None:
            matched_div, reason = div_match
            if matched_div != text:
                return _suggest(matched_div, reason, raw)
    if terms_normalized:
        return _suggest(text, "normalized common Form 137 school terms", raw)
    if text == raw.strip():
        return _result(text, VALID, None, raw)
    return _result(text, NORMALIZED, "trimmed surrounding punctuation/whitespace", raw)


# ---------------------------------------------------------------------------
# Sex / Gender - FEMALE / MALE
# ---------------------------------------------------------------------------

def validate_sex(raw: str) -> dict:
    """Accepts FEMALE / MALE or F / M (tolerating optional 'Sex:' label prefix)."""
    if not raw or not raw.strip():
        return _result(None, EMPTY, "no OCR output", raw)
    stripped = re.sub(r"^\s*sex[\s:.\-]+", "", raw.strip(), flags=re.IGNORECASE)
    text = re.sub(r"[^\w]", "", stripped).upper()
    # Case and the F/M abbreviation are formatting: the meaning is unchanged.
    if text in ("FEMALE", "F"):
        status = VALID if raw.strip() == "FEMALE" else NORMALIZED
        reason = None if status == VALID else "normalized sex to FEMALE"
        return _result("FEMALE", status, reason, raw)
    if text in ("MALE", "M"):
        status = VALID if raw.strip() == "MALE" else NORMALIZED
        reason = None if status == VALID else "normalized sex to MALE"
        return _result("MALE", status, reason, raw)
    return _result(None, SUSPICIOUS, f"unrecognized sex value: {raw!r}", raw)


# ---------------------------------------------------------------------------
# Date of Birth / Entrance
# ---------------------------------------------------------------------------

def _normalize_month_token(month_token: str):
    """
    Normalizes full, abbreviated, or mildly misspelled English month tokens
    (edit distance <= 2 on alphabetic tokens >= 4 chars) to canonical uppercase
    month names, or returns None when no confident match exists.
    """
    tok = month_token.strip(".").upper()
    if not tok or not tok.isalpha():
        return None
    if tok in _MONTHS:
        return tok
    if tok in _MONTH_ABBREVS:
        return _MONTH_ABBREVS[tok]
    if len(tok) < 4:
        return None

    max_dist = 1 if len(tok) <= 5 else 2
    best_month = None
    best_dist = 999
    tie = False
    for m in _MONTHS:
        dist = _levenshtein_distance(tok, m)
        if dist <= max_dist:
            if dist < best_dist:
                best_dist = dist
                best_month = m
                tie = False
            elif dist == best_dist:
                tie = True
    if best_month is not None and not tie:
        return best_month
    return None


def validate_date(raw: str) -> dict:
    """
    Validates date formats like 'OCTOBER 30, 1995', 'NOVEMBER 1, 1998', '1995-10-30'.
    Includes PreP-OCR optical character confusion repair for year/day digits and
    conservative fuzzy month-name normalization.
    """
    if not raw or not raw.strip():
        return _result(None, EMPTY, "no OCR output", raw)
    text = " ".join(raw.strip().split())
    up = text.upper()
    months = _MONTHS
    m_match = re.search(r"([A-Z]{3,})\.?\s+([0-9OIlSszZBb]{1,2})[,\s]+([0-9OIlSszZBb]{4})", up)
    if m_match:
        month_token = m_match.group(1)
        raw_day, raw_year = m_match.group(2), m_match.group(3)
        day_str = "".join(_PREP_OCR_NUMERIC_MAP.get(c, c) for c in raw_day)
        year_str = "".join(_PREP_OCR_NUMERIC_MAP.get(c, c) for c in raw_year)
        exact_month = next((m for m in months if m.startswith(month_token)), None)
        guessed_month = (next((m for m in months if m.startswith(month_token[:3])), None)
                         or _normalize_month_token(month_token))
        if (exact_month or guessed_month) and day_str.isdigit() and year_str.isdigit():
            d_val, y_val = int(day_str), int(year_str)
            if 1 <= d_val <= 31 and 1900 <= y_val <= 2025:
                month = exact_month or guessed_month
                norm = f"{month} {d_val}, {y_val}"
                outside = up[:m_match.start()] + up[m_match.end():]
                semantic = (
                    exact_month is None                      # 'JUNK' -> JUNE is a guess
                    or day_str != raw_day or year_str != raw_year  # letter->digit repair
                    or any(c.isdigit() for c in outside)     # digits ignored
                )
                if semantic:
                    return _suggest(norm, f"date reconstructed from {text!r}", raw)
                if norm == text.upper():
                    return _result(norm, VALID, None, raw)
                return _result(norm, NORMALIZED, "normalized date format", raw)
    digits_only = re.sub(r"[^\d/\-]", "", text)
    if digits_only:
        m_iso = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", digits_only)
        if m_iso:
            y, m, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
            if 1900 <= y <= 2025 and 1 <= m <= 12 and 1 <= d <= 31:
                iso = f"{y:04d}-{m:02d}-{d:02d}"
                if iso == text:
                    return _result(iso, VALID, None, raw)
                if digits_only == m_iso.group(0) and not any(c.isalpha() for c in text):
                    return _result(iso, NORMALIZED, "normalized to ISO date", raw)
                return _suggest(iso, f"date reconstructed from {text!r}", raw)
    return _result(None, SUSPICIOUS, f"unrecognized date pattern in {raw!r}", raw)


# ---------------------------------------------------------------------------
# Grade Level
# ---------------------------------------------------------------------------

def validate_grade_level(raw: str) -> dict:
    """Validates grade levels (First Year, Grade 7, etc.)."""
    if not raw or not raw.strip():
        return _result(None, EMPTY, "no OCR output", raw)
    text = " ".join(raw.strip().split()).upper()
    levels = {
        "FIRST YEAR": "First Year", "1ST YEAR": "First Year", "FIRST": "First Year", "I": "First Year",
        "SECOND YEAR": "Second Year", "2ND YEAR": "Second Year", "SECOND": "Second Year", "II": "Second Year",
        "THIRD YEAR": "Third Year", "3RD YEAR": "Third Year", "THIRD": "Third Year", "III": "Third Year",
        "FOURTH YEAR": "Fourth Year", "4TH YEAR": "Fourth Year", "FOURTH": "Fourth Year", "IV": "Fourth Year",
        "GRADE 7": "Grade 7", "GRADE 8": "Grade 8", "GRADE 9": "Grade 9", "GRADE 10": "Grade 10",
        "GRADE 11": "Grade 11", "GRADE 12": "Grade 12",
    }
    cleaned = text.strip(" .,;:-_")
    # Whole-value match: formatting only (case, '1ST YEAR' -> 'First Year').
    if cleaned in levels:
        v = levels[cleaned]
        if v.upper() == text:
            return _result(v, VALID, None, raw)
        return _result(v, NORMALIZED, f"normalized grade level from {raw!r}", raw)
    # Partial match: the value contains other text, so the level is a guess.
    # Short roman numerals are never matched inside longer text - a stray
    # 'I' occurs in almost any word.
    for k, v in levels.items():
        if len(k) <= 3:
            continue
        if re.search(rf"\b{re.escape(k)}\b", cleaned):
            return _suggest(v, f"grade level found inside {raw!r}", raw)
    return _result(None, SUSPICIOUS, f"unrecognized grade level {raw!r}", raw)


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

def validate_place(raw: str) -> dict:
    """District / division names - same checks as school, minus the
    institution-keyword requirement ('CABUYAO' is a complete value)."""
    return validate_school(raw, require_keyword=False)


def validate_division(raw: str) -> dict:
    """DepEd division names - uses place validation with fuzzy DepEd division lexicon."""
    return validate_school(raw, require_keyword=False)


VALIDATORS = {
    "lrn": validate_lrn,
    "place": validate_place,
    "division": validate_division,
    "school_year": validate_school_year,
    "grade": validate_grade,
    "decimal": validate_grade,
    "name": validate_name,
    "school": validate_school,
    "sex": validate_sex,
    "date": validate_date,
    "birth_date": validate_date,
    "date_of_birth": validate_date,
    "grade_level": validate_grade_level,
}


def validate(raw: str, data_type: str) -> dict:
    """
    Validate raw OCR output against the field's declared data_type.
    Unknown data_types pass the text through but are marked 'unvalidated',
    which requires review: nothing has checked that the value is plausible.
    """
    fn = VALIDATORS.get(data_type)
    if fn is None:
        value = raw.strip() if raw else None
        return _result(value or None, UNVALIDATED if value else EMPTY,
                        f"no validator for data_type {data_type!r}", raw)
    return fn(raw)


# Only values that passed validation unchanged or with meaning-preserving
# formatting are accepted without review. 'corrected' is deliberately NOT
# accepted: a suggested correction always needs a human decision.
ACCEPTED = {VALID, NORMALIZED}


def needs_review(status: str) -> bool:
    return status not in ACCEPTED


def rank_and_arbitrate_candidates(candidates: list) -> dict:
    """
    Ranks multi-candidate outputs and arbitrates consensus across preprocessing filters.
    Scores candidates based on:
    1. Validation status rank: exact/normalized (5) > corrected (4) > suspicious (2) >
       low_confidence (1) > invalid (0) > empty/error/skipped/unavailable (-1)
    2. Multi-engine/multi-candidate consensus bonus (matching clean values get boosted)
    3. Engine confidence

    Ranking only ORDERS candidates that engines actually produced; it never
    creates a value. Two further integrity rules apply to the winner:
      - If another candidate passed validation with a DIFFERENT value, the
        engines disagree and the winner is flagged for review.
      - Every candidate is summarised in `candidates` so the reviewer can see
        the alternatives rather than only the winner.

    The trained ML arbitrator (weights/ensemble_arbitrator.pkl) is NOT used
    here. It was trained and validated only on a generated candidate corpus
    (train_arbitrator._generate_arbitrator_training_corpus) and has no
    evaluation on real candidates, so it must not influence production
    selection until it is validated (see docs/PHASE_0_IMPLEMENTATION_REPORT.md).
    """
    if not candidates:
        return {
            "value": "", "raw": None, "confidence": None,
            "validation_status": "empty", "needs_review": True,
            "reason": "no candidates evaluated", "method": None,
            "candidates": [],
        }

    status_rank = {
        "exact": 5, "normalized": 5, "corrected": 4, "suspicious": 2,
        "low_confidence": 1, "unvalidated": 1, "invalid": 0,
        "empty": -1, "error": -1, "skipped": -1, "engine_unavailable": -1,
    }

    val_counts = {}
    for c in candidates:
        v = c.get("value")
        st = c.get("validation_status")
        if v and st in ("exact", "normalized", "suspicious"):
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

    best = dict(max(candidates, key=score_candidate))
    best["candidates"] = [
        {
            "method": c.get("method"),
            "value": c.get("value"),
            "raw": c.get("raw"),
            "suggested_value": c.get("suggested_value"),
            "confidence": c.get("confidence"),
            "validation_status": c.get("validation_status"),
        }
        for c in candidates
    ]

    accepted_values = {
        c.get("value") for c in candidates
        if c.get("value") and c.get("validation_status") in ACCEPTED
    }
    if best.get("value") and len(accepted_values) > 1:
        others = sorted(v for v in accepted_values if v != best.get("value"))
        detail = f"recognition candidates disagree (alternatives: {others})"
        best["needs_review"] = True
        best["disagreement"] = True
        best["reason"] = f"{best['reason']}; {detail}" if best.get("reason") else detail
    return best

