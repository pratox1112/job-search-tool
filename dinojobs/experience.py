"""Parse how many years of experience a posting requires, for a given degree.

Rules (each has a test in tests/test_experience.py):
- Only numbers within ~50 characters before or ~90 after the word "experience" count.
- Ranges use the minimum ("3-5 years" -> 3). Word numbers work ("Two (2) years" -> 2).
- Numbers tied to a degree the candidate doesn't hold are skipped
  ("MS or PhD with 6+ years (PhD with 3+)" -> 6 for MS, 3 for PhD).
- Degree alternatives take the easiest qualifying path ("BS + 5 years, or MS + 3 years" -> 3 for MS).
  Holding a higher degree qualifies for lower-degree paths.
- Requirements with no degree attached stack ("2+ years Python, 4+ years ML" -> 4).
- Numbers under Preferred / Nice-to-have headings, or followed by "is a plus", only count
  if nothing is required.
- "founded 10 years ago" isn't experience; "10 ms latency" isn't a Master's.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

DEGREES = ("bs", "ms", "phd")
LEVEL = {"bs": 1, "ms": 2, "phd": 3}

BEFORE_WINDOW = 50  # max chars between the end of "N years" and a following "experience"
AFTER_WINDOW = 90   # max chars between "experience" and a following number
MAX_PLAUSIBLE = 25

WORD_NUMS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
}
_NUM = r"(?:\d{1,2}(?:\.\d)?|" + "|".join(WORD_NUMS) + r")"
_PAREN_NUM = r"(?:\s*\(\s*\d{1,2}\s*\+?\s*\))?"

YEARS_RE = re.compile(
    rf"(?<![\w.$#])(?P<a>{_NUM}){_PAREN_NUM}\s*(?:\+|plus\b)?\s*"
    rf"(?:(?:-|–|—|to)\s*(?P<b>{_NUM}){_PAREN_NUM}\s*\+?\s*)?"
    r"(?:or\s+more\s+|or\s+greater\s+)?"
    r"(?:(?:full[\s-]time|professional|relevant|industry|industrial|hands[\s-]on|post[\s-]?graduate"
    r"|related|additional|practical|working)\s+)*"
    r"(?:years?|yrs?)\b(?!\s+(?:ago|old)\b)",
    re.I,
)
# "(PhD with 3+)": a bare "N+" only counts inside a degree-qualified chunk of a sentence that
# already talks about years.
PLUS_RE = re.compile(r"(?<![\w.$#])(?P<a>\d{1,2})\s*\+(?!\s*(?:years?|yrs?)\b)", re.I)
EXP_RE = re.compile(r"\bexperien(?:ce|ced)\b", re.I)

# Short degree tokens are case-sensitive so "10 ms latency" is not a Master's.
_DEG_PATTERNS = {
    "bs": [re.compile(r"\b(?:BS|BSc|BA|BEng|BTech|BSEE|BSCS)\b"),
           re.compile(r"\bbachelor|\bundergraduate\s+degree", re.I)],
    "ms": [re.compile(r"\b(?:MS|MSc|MEng|MASc|MSEE|MSCS)\b"),
           re.compile(r"\bmaster(?:'s|’s|s)\b|\bmaster\s+(?:of|degree)\b", re.I)],
    "phd": [re.compile(r"\bPhD\b", re.I), re.compile(r"\bdoctor(?:ate|al)\b", re.I)],
}

_PREF_WORDS = (r"preferred|nice[\s-]to[\s-]haves?|bonus(?:\s+points)?|pluses|desired|desirable"
               r"|good[\s-]to[\s-]haves?|extra\s+credit|ideal(?:ly)?")
PREF_HEAD = re.compile(rf"\b(?:{_PREF_WORDS})\b", re.I)
REQ_HEAD = re.compile(
    r"\b(?:required|requirements|minimum|basic|qualifications|must[\s-]haves?|what you(?:'|’)?ll need"
    r"|what you need|what you bring|what we(?:'|’)?re looking for|who you are|about you|you have"
    r"|responsibilities|what you(?:'|’)?ll do|about the role|the role|benefits|compensation|about us)\b",
    re.I,
)
INLINE_PREF = re.compile(rf"^\s*(?:{_PREF_WORDS})(?:\s+qualifications?)?\s*:\s*\S", re.I)
AFTER_PREF = re.compile(
    r"\b(?:is|are|would\s+be|will\s+be)?\s*(?:a\s+)?(?:big\s+|huge\s+|strong\s+|definite\s+)?"
    r"(?:plus|bonus|advantage)\b|\bpreferred\b|\bnice[\s-]to[\s-]have\b|\bdesired\b|\bdesirable\b",
    re.I,
)
BEFORE_PREF = re.compile(r"\b(?:ideally|preferably)\b", re.I)

_SPLIT = re.compile(r"[;()\[\]]|,?\s+\bor\b\s+(?!more\b|greater\b|equivalent\b|similar\b)", re.I)
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z•])")
_BULLET = re.compile(r"^\s*(?:[•\-*·▪◦]|\d{1,2}[.)])\s*")

SENIOR_RE = re.compile(
    r"\b(?:senior|sr\.?|staff|principal|lead|director|head\s+of|vp|vice\s+president|manager"
    r"|architect|distinguished|chief)\b",
    re.I,
)


@dataclass
class Mention:
    years: int
    upper: int | None
    degrees: tuple[str, ...]
    preferred: bool
    snippet: str


@dataclass
class _Num:
    value: int
    upper: int | None
    start: int
    end: int
    plus_only: bool


def normalize(text: str) -> str:
    """Collapse dotted degree abbreviations so sentence splitting doesn't break on them."""
    text = re.sub(r"\bPh\.?\s?D\b\.?", "PhD", text, flags=re.I)
    text = re.sub(r"\b([BM])\.\s?(Sc|S|A|Eng)\.?(?=[\s,;:)/]|$)", lambda m: m[1] + m[2], text)
    return text


def _to_int(token: str | None) -> int | None:
    if token is None:
        return None
    token = token.lower()
    if token in WORD_NUMS:
        return WORD_NUMS[token]
    try:
        return int(float(token))
    except ValueError:
        return None


def degrees_in(text: str) -> tuple[str, ...]:
    found = [d for d, pats in _DEG_PATTERNS.items() if any(p.search(text) for p in pats)]
    return tuple(found)


def _applies(degrees: tuple[str, ...], holder: str) -> bool:
    """A chunk applies if it names no degree, or a degree at or below the one held."""
    return not degrees or any(LEVEL[d] <= LEVEL[holder] for d in degrees)


def _numbers(sentence: str) -> list[_Num]:
    exps = [(m.start(), m.end()) for m in EXP_RE.finditer(sentence)]
    if not exps:
        return []

    def near(start: int, end: int) -> bool:
        for xs, xe in exps:
            if xs >= end and xs - end <= BEFORE_WINDOW:
                return True
            if start >= xe and start - xe <= AFTER_WINDOW:
                return True
            if start <= xs and end >= xe:
                return True
        return False

    out: list[_Num] = []
    taken: list[tuple[int, int]] = []
    for m in YEARS_RE.finditer(sentence):
        a = _to_int(m["a"])
        if a is None or a > MAX_PLAUSIBLE or not near(m.start(), m.end()):
            continue
        out.append(_Num(a, _to_int(m["b"]), m.start(), m.end(), False))
        taken.append((m.start(), m.end()))
    if out:  # bare "N+" only in sentences that already mention N years
        for m in PLUS_RE.finditer(sentence):
            if any(s <= m.start() < e for s, e in taken):
                continue
            a = _to_int(m["a"])
            if a is None or a > MAX_PLAUSIBLE or not near(m.start(), m.end()):
                continue
            out.append(_Num(a, None, m.start(), m.end(), True))
    out.sort(key=lambda n: n.start)
    return out


def _chunks(sentence: str, nums: list[_Num]) -> list[tuple[int, int]]:
    """Split a sentence into alternative clauses; clauses without a number merge into the next one."""
    bounds = [0]
    for m in _SPLIT.finditer(sentence):
        bounds += [m.start(), m.end()]
    bounds.append(len(sentence))
    spans = [(bounds[i], bounds[i + 1]) for i in range(0, len(bounds), 2)]
    merged: list[tuple[int, int]] = []
    pending: int | None = None
    for s, e in spans:
        start = s if pending is None else pending
        if any(s <= n.start < e for n in nums):
            merged.append((start, e))
            pending = None
        else:
            pending = start
    return merged  # trailing number-less clauses are dropped


def _analyze(text: str) -> list[tuple[list[tuple[_Num, tuple[str, ...], bool, tuple[int, int]]], str]]:
    """Return, per sentence, its numbers with (degrees, preferred, chunk span), plus the sentence."""
    text = normalize(text or "")
    results = []
    in_pref = False
    for raw_line in text.splitlines():
        line = _BULLET.sub("", raw_line).strip()
        if not line:
            continue
        is_heading = (len(line) <= 80 and not YEARS_RE.search(line)
                      and (line.endswith(":") or len(line.split()) <= 6))
        if is_heading:
            if PREF_HEAD.search(line):
                in_pref = True
                continue
            if REQ_HEAD.search(line):
                in_pref = False
                continue
        line_pref = in_pref or bool(INLINE_PREF.match(line))
        for sentence in _SENTENCE.split(line):
            nums = _numbers(sentence)
            if not nums:
                continue
            chunks = _chunks(sentence, nums)
            info = []
            for n in nums:
                span = next(((s, e) for s, e in chunks if s <= n.start < e), None)
                if span is None:
                    continue
                chunk = sentence[span[0]:span[1]]
                degrees = degrees_in(chunk)
                if n.plus_only and not degrees:
                    continue
                pref = (line_pref
                        or bool(AFTER_PREF.search(sentence, n.end, span[1]))
                        or bool(BEFORE_PREF.search(sentence, span[0], n.start)))
                info.append((n, degrees, pref, span))
            if info:
                results.append((info, sentence))
    return results


def _sentence_value(items, holder: str) -> int | None:
    if not items:
        return None
    if not any(degrees for _, degrees, _, _ in items):
        return max(n.value for n, _, _, _ in items)  # requirements stack
    by_chunk: dict[tuple[int, int], list] = {}
    for n, degrees, _, span in items:
        by_chunk.setdefault(span, []).append((n, degrees))
    options = []
    for entries in by_chunk.values():
        degrees = tuple(sorted({d for _, ds in entries for d in ds}))
        if _applies(degrees, holder):
            options.append(max(n.value for n, _ in entries))
    return min(options) if options else None  # easiest qualifying path


def required_years(text: str, degree: str = "ms") -> int | None:
    """Minimum years of experience required for someone holding `degree`, or None if not stated."""
    if degree not in LEVEL:
        raise ValueError(f"degree must be one of {DEGREES}")
    required: list[int] = []
    preferred: list[int] = []
    for info, _ in _analyze(text):
        req = _sentence_value([i for i in info if not i[2]], degree)
        pref = _sentence_value([i for i in info if i[2]], degree)
        if req is not None:
            required.append(req)
        if pref is not None:
            preferred.append(pref)
    if required:
        return max(required)
    if preferred:
        return max(preferred)
    return None


def find_mentions(text: str) -> list[Mention]:
    """Every experience number found, with context. Useful for showing evidence."""
    out = []
    for info, sentence in _analyze(text):
        for n, degrees, pref, _ in info:
            lo, hi = max(0, n.start - 40), min(len(sentence), n.end + 40)
            snippet = ("…" if lo else "") + sentence[lo:hi].strip() + ("…" if hi < len(sentence) else "")
            out.append(Mention(n.value, n.upper, degrees, pref, snippet))
    return out


def is_senior_title(title: str) -> bool:
    return bool(SENIOR_RE.search(title or ""))


# Owner (2026-12-17): drop internships and PhD-only roles. Titles only; the LLM fit check reads the body.
INTERN_TITLE_RE = re.compile(
    r"\bintern(?:ship)?s?\b|\bco-?op\b|\bstudent[\s\-]+(?:researcher|worker|research)\b|\bsummer[\s\-]+associate\b",
    re.I)
POSTDOC_TITLE_RE = re.compile(r"\bpost[\s\-]?doc(?:toral)?s?\b", re.I)
FACULTY_TITLE_RE = re.compile(r"\bfaculty\b|\bprofessor\b", re.I)  # PhD / MD roles
PHD_TITLE_RE = re.compile(r"\bPh\.?\s?D\.?(?![a-z])", re.I)
LOWER_DEGREE_TITLE_RE = re.compile(r"\b(?:MS|M\.S\.|MSc|master'?s?|BS|B\.S\.|bachelor'?s?)\b", re.I)


def student_or_phd_title(title: str, degree: str = "ms") -> str | None:
    """A drop reason if the title is an internship / student role, a postdoc, or PhD-only for a non-PhD."""
    t = title or ""
    if INTERN_TITLE_RE.search(t):
        return "internship / student role"
    if POSTDOC_TITLE_RE.search(t):
        return "postdoc"
    if FACULTY_TITLE_RE.search(t):
        return "faculty role"
    if degree != "phd" and PHD_TITLE_RE.search(t) and not LOWER_DEGREE_TITLE_RE.search(t):
        return "PhD-only title"
    return None
