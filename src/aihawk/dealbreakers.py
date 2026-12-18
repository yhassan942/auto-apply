"""Dealbreakers: what rules a job out for this person, read from its title and description before any model is paid for it.

Each rule is the person's own setting (or, for sponsorship, their own answer), off until they set it, and reads only what the
posting states: a posting that says nothing on a point is kept. Each returns why the job was set aside, in plain words, or
nothing.

- min_salary: the most the posting offers, by the year, is below it (hourly pay counts 2,080 hours a year).
- sponsorship: the person needs visa sponsorship, and the posting says it will not sponsor.
- avoid_clearance: the posting requires a security clearance.
- exclude_job_types: the posting is an internship, a contract, part-time or temporary, as the person chose.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# The job types a person can rule out, and how a posting says it is one: in its title, or in a sentence of its description.
JOB_TYPES = ("internship", "contract", "part_time", "temporary")
TYPE_WORDS = {
    "internship": "an internship",
    "contract": "a contract job",
    "part_time": "part-time",
    "temporary": "temporary",
}
_TITLE = {
    "internship": re.compile(r"\b(intern|internship|co-?op)\b", re.IGNORECASE),
    "contract": re.compile(r"\b(contract|contractor|c2c|corp[- ]to[- ]corp|1099)\b", re.IGNORECASE),
    "part_time": re.compile(r"\bpart[- ]time\b", re.IGNORECASE),
    "temporary": re.compile(r"\b(temp|temporary|seasonal)\b", re.IGNORECASE),
}
_DESCRIPTION = {
    "internship": re.compile(r"\b(this is an? (paid |unpaid |summer )?internship|internship program|(summer|fall|spring) 20\d\d intern)", re.IGNORECASE),
    "contract": re.compile(r"\b(this is an? (\d+[- ]month )?contract (role|position|job|opportunity)|contract[- ]to[- ]hire|w2 contract|c2c|corp[- ]to[- ]corp|1099 contract|employment type:? ?contract)", re.IGNORECASE),
    "part_time": re.compile(r"\b(this is an? part[- ]time|employment type:? ?part[- ]time|part[- ]time (role|position|job))", re.IGNORECASE),
    "temporary": re.compile(r"\b(this is an? temporary|employment type:? ?temporary|temporary (role|position|assignment))", re.IGNORECASE),
}

# A posting that will not sponsor a visa, said the ways postings say it.
NO_SPONSORSHIP = re.compile(
    r"(no|not|unable to|cannot|can't|will not|won't|does not|do not|are not able to)\s+(offer\s+|provide\s+|support\s+|consider\s+)?"
    r"(visa\s+)?sponsor(ship)?"
    r"|sponsorship\s+(is\s+)?(not\s+available|unavailable|will\s+not\s+be\s+(provided|offered|considered))"
    r"|without\s+(the\s+need\s+for\s+)?(current\s+or\s+future\s+)?(visa\s+)?sponsorship"
    r"|(u\.?s\.?|us)\s+citizens?\s+only"
    r"|must\s+be\s+a\s+(u\.?s\.?|us)\s+citizen",
    re.IGNORECASE,
)
# A security clearance the posting requires (one it only prefers is not a dealbreaker).
CLEARANCE = re.compile(
    r"\b(ts/sci|top secret|secret clearance|security clearance|active clearance|clearance (is )?required|polygraph|"
    r"(must|able to) (obtain|hold|maintain|possess) an? (active )?(\w+ )?clearance)\b",
    re.IGNORECASE,
)
_PREFERRED = re.compile(r"\b(prefer|preferred|a plus|nice to have|bonus)\b", re.IGNORECASE)

# Pay as postings write it: $85,000, $85k, 85K, $40/hr, $40.50 per hour. A range takes its top.
_MONEY = r"\$\s?(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s?(k|K)?(?!\d|[.,]\d|\s?(?i:m\b|mm\b|b\b|bn\b|million|billion))"
_PAY = re.compile(
    rf"{_MONEY}(?:\s*(?:-|–|—|to)\s*{_MONEY})?\s*(?:(?:/|per|an|a)\s*(hour|hr|year|yr|annum|annually))?",
)
HOURS_A_YEAR = 2080
# Below this, a number with a dollar sign is not a yearly or hourly pay ($5 gift card, $1M funding is above the top).
_LOWEST_HOURLY, _LOWEST_YEARLY, _HIGHEST_YEARLY = 7, 15_000, 2_000_000


@dataclass(frozen=True)
class Rules:
    """The person's dealbreakers, as their settings and answers have them."""

    min_salary: int | None = None
    needs_sponsorship: bool = False
    avoid_clearance: bool = False
    exclude_job_types: tuple[str, ...] = ()

    def any(self) -> bool:
        return bool(self.min_salary or self.needs_sponsorship or self.avoid_clearance or self.exclude_job_types)


def _amount(number: str, thousands: str | None) -> float:
    value = float(number.replace(",", ""))
    return value * 1000 if thousands else value


def top_pay(text: str) -> float | None:
    """The most the text offers, by the year, or None when it states no pay that reads as a salary or an hourly rate."""
    best = None
    for match in _PAY.finditer(text):
        low = _amount(match.group(1), match.group(2))
        high = _amount(match.group(3), match.group(4)) if match.group(3) else low
        unit = (match.group(5) or "").lower()
        # A small number is an hourly rate when it says so, or when it is a range ("$25 - $30"): "$50 gift card" is not pay.
        hourly = unit in ("hour", "hr") or (not unit and high < 200 and match.group(3) is not None)
        yearly = high * HOURS_A_YEAR if hourly else high
        if hourly and high < _LOWEST_HOURLY:
            continue
        if not (_LOWEST_YEARLY <= yearly <= _HIGHEST_YEARLY):
            continue
        best = max(best or 0.0, yearly)
    return best


def _requires_clearance(text: str) -> bool:
    for match in CLEARANCE.finditer(text):
        around = text[max(0, match.start() - 80) : match.end() + 80]
        if not _PREFERRED.search(around):
            return True
    return False


def dealbreaker(title: str, description: str, rules: Rules) -> str:
    """Why the person's dealbreakers rule this job out, or empty when none does. With no description, the title alone."""
    for kind in rules.exclude_job_types:
        if kind in _TITLE and (_TITLE[kind].search(title) or _DESCRIPTION[kind].search(description)):
            return f"it is {TYPE_WORDS[kind]}"
    if not description:
        return ""
    if rules.needs_sponsorship and NO_SPONSORSHIP.search(description):
        return "it does not sponsor visas"
    if rules.avoid_clearance and _requires_clearance(description):
        return "it requires a security clearance"
    if rules.min_salary and (pay := top_pay(description)) is not None and pay < rules.min_salary:
        return f"it pays up to ${pay:,.0f} a year, under your ${rules.min_salary:,}"
    return ""
