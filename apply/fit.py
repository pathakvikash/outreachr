"""Fit rules in code, no LLM. Every rule returns a result that carries its reason."""
import re
from dataclasses import dataclass, field
from typing import List, Optional

from apply.config import ApplyConfig
from apply.jobs import Job

NIGHT_PHRASES = (
    "night shift", "night-shift", "us hours", "us time zone", "us timezone", "us shift",
    "est hours", "pst hours", "pacific time", "overlap with us", "graveyard shift",
    "night shifts", "rotational shift", "uk shift", "uk hours",
)
_NEGATION = re.compile(r"\b(no|not|never|without)\b|n't", re.I)

_UNIT = r"\s*(?:years?|yrs?)"
_RANGE = re.compile(rf"(\d+)\s*(?:-|–|to)\s*(\d+)\s*\+?{_UNIT}", re.I)
_SINGLE = re.compile(rf"(\d+)\s*\+?{_UNIT}", re.I)
# the tracker cell is short ("2-4", "3+"), so the unit is optional there
_RANGE_BARE = re.compile(r"(\d+)\s*(?:-|–|to)\s*(\d+)", re.I)
_SINGLE_BARE = re.compile(r"(\d+)", re.I)
# career pages often print a label and a bare number: "Experience 2-4", "Experience: 3+"
_LABELLED = re.compile(
    r"experience\s*:?\s*(\d+)(?!\d)(?!\s*%)(?:\s*(?:-|–|to)\s*(\d+)(?!\d)(?!\s*%))?", re.I
)
MAX_YEARS_SEEN = 40


@dataclass
class RuleResult:
    name: str
    ok: bool
    detail: str
    unsure: bool = False  # failed because the posting does not say, not because it says no


@dataclass
class Verdict:
    results: List[RuleResult] = field(default_factory=list)
    stretch: Optional[str] = None

    @property
    def ok(self) -> bool:
        return all(r.ok for r in self.results)

    @property
    def reason(self) -> str:
        return "; ".join(r.detail for r in self.results if not r.ok) or "all rules passed"


_NUM_WORDS = {w: str(i) for i, w in enumerate("one two three four five six seven eight nine ten".split(), 1)}
_WORD_YEARS = re.compile(rf"\b({'|'.join(_NUM_WORDS)})(?=\s*\+?{_UNIT}\b)", re.I)
_SENTENCES = re.compile(r"(?<!\d)\.|\.(?!\d)|[!?\n]")  # a dot between digits is not a sentence end
_CLAUSE_SEP = re.compile(r"[;:,()]")
_AGE = re.compile(
    r"\b(?:old|ago|founded|established|runway|growth|grew|history|launched|funding|the last|the past|anniversary)\b", re.I
)
_OPTIONAL = re.compile(r"\b(?:nice to have|preferred|bonus|a plus|ideally)\b", re.I)
_SENIOR = re.compile(r"\b(?:senior|lead)\b", re.I)
_CUE = re.compile(
    r"\b(?:experience|exp|minimum|at least|must|need|hands[- ]on|professional|worked|background)\b|\brequir", re.I
)
_FOLLOWED_BY = re.compile(r"\s*(?:of|in|as|with|building|developing|working|writing|designing|shipping)\b", re.I)


def _figures(text: str) -> list:
    """(low, high, kind) per years figure in text order. kind: cued, uncued or optional; age figures are dropped."""
    text = _WORD_YEARS.sub(lambda m: _NUM_WORDS[m.group(0).lower()], text)
    out = []
    for sent in _SENTENCES.split(text):
        covered, found = [], []
        for rx, grouped in ((_RANGE, True), (_SINGLE, False), (_LABELLED, True)):
            for m in rx.finditer(sent):
                if any(m.start() < e and s < m.end() for s, e in covered):
                    continue
                if rx is _LABELLED and re.match(r"\s*\+?\s*(?:years?|yrs?)", sent[m.end():], re.I):
                    continue
                covered.append((m.start(), m.end()))
                lo = int(m.group(1))
                hi = int(m.group(2) or lo) if grouped else lo
                if max(lo, hi) <= MAX_YEARS_SEEN:
                    found.append((m, lo, hi))
        # clauses end at , ; : ( ) but not at the colon of "Experience:"; the ; also bounds the nice-to-have stretch
        seps = [
            c.start() for c in _CLAUSE_SEP.finditer(sent)
            if not (c.group() == ":" and re.search(r"experience\s*$", sent[:c.start()], re.I))
        ]
        for m, lo, hi in sorted(found, key=lambda f: f[0].start()):
            def bounds(cuts):
                return (
                    max((c + 1 for c in cuts if c < m.start()), default=0),
                    min((c for c in cuts if c >= m.end()), default=len(sent)),
                )
            a, b = bounds(seps)
            clause = sent[a:b]
            a, b = bounds([c for c in seps if sent[c] == ";"])
            if _AGE.search(clause):
                continue
            if _OPTIONAL.search(sent[a:b]) or _SENIOR.search(clause):
                kind = "optional"
            elif _CUE.search(clause) or _FOLLOWED_BY.match(sent[m.end():]):
                kind = "cued"
            else:
                kind = "uncued"
            out.append((lo, hi, kind))
    return out


def years_asked(text: str, bare: bool = False) -> Optional[tuple]:
    """Return (minimum asked, highest number seen) from the years in the text, or None. bare: the short tracker cell."""
    if bare:
        ranges = _RANGE_BARE.findall(text)
        singles = _SINGLE_BARE.findall(_RANGE_BARE.sub(" ", text))
        pairs = [(int(a), int(b)) for a, b in ranges] + [(int(a), int(a)) for a in singles]
        pairs = [p for p in pairs if p[0] <= MAX_YEARS_SEEN and p[1] <= MAX_YEARS_SEEN]
        return (max(p[0] for p in pairs), max(p[1] for p in pairs)) if pairs else None
    figures = _figures(text)
    # ponytail: clause heuristic, not a parser. First cued figure (else first uncued) is the requirement; the tracker's
    # "Experience asked" cell overrides it and the reason is always shown.
    first = next((f for f in figures if f[2] == "cued"), None) or next((f for f in figures if f[2] == "uncued"), None)
    return (first[0], max(f[1] for f in figures)) if first else None


def _years_rule(job: Job, text: str, limit: int) -> tuple:
    """Tracker's 'Experience asked' wins when it has a number; else the posting text."""
    asked = job.experience_asked or ""
    found = years_asked(asked, bare=True) if re.search(r"\d", asked) else years_asked(text)
    if not found:
        return RuleResult("years", True, "years not stated"), None
    low, high = found
    if low > limit:
        return RuleResult("years", False, f"asks at least {low} years, limit is {limit}"), None
    stretch = f"asks up to {high} years, stretch (minimum {low})" if high > limit + 1 else None
    return RuleResult("years", True, f"minimum {low} years, limit {limit}"), stretch


def _has(term: str, text: str) -> bool:
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(term.strip())}(?![A-Za-z0-9])", text, re.I) is not None


def _location_rule(job: Job, text: str, allowed: List[str]) -> RuleResult:
    if not allowed:
        return RuleResult("location", True, "no location allowlist")
    where = f"{job.city} {job.work_mode}".strip()
    hit = next((a for a in allowed if _has(a, where or text)), None)
    if hit:
        return RuleResult("location", True, f"matches {hit}")
    if where:
        return RuleResult("location", False, f"location '{where[:60]}' not in allowlist")
    return RuleResult(
        "location", False, "no allowed location found in the posting; add the city or check the posting", unsure=True
    )


def _night_rule(text: str) -> RuleResult:
    for phrase in NIGHT_PHRASES:
        for m in re.finditer(rf"\b{re.escape(phrase)}\b", text, re.I):
            # negation only counts inside the phrase's own sentence
            window = re.split(r"[.!?:;\n]", text[max(0, m.start() - 40):m.start()])[-1]
            if not _NEGATION.search(window):
                return RuleResult("night shift", False, f'mentions "{phrase}"')
    return RuleResult("night shift", True, "no night or US-hours phrase")


def _skip_rule(company: str, skip: List[str]) -> RuleResult:
    name = company.strip().lower()
    for entry in skip:
        e = entry.strip().lower()
        if len(e) >= 3 and len(name) >= 3 and (_has(e, name) or _has(name, e)):
            return RuleResult("skip list", False, f"{company} is on the skip list ({entry.strip()})")
    return RuleResult("skip list", True, "not on the skip list")


def check_fit(job: Job, config: ApplyConfig) -> Verdict:
    text = job.text or ""
    years, stretch = _years_rule(job, text, config.max_minimum_years)
    return Verdict(
        results=[
            years,
            _location_rule(job, text, config.allowed_locations),
            _night_rule(text),
            _skip_rule(job.company, config.skip_companies),
        ],
        stretch=stretch,
    )
