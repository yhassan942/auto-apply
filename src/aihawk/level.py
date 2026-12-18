"""Whether a job is above the person's level: by the level its title names, and by the years of experience its description
asks for.

A search finds titles by their words, so "Software Engineer" also finds "Senior Software Engineer" and "Software Engineer
III". Before a job is scored it is set aside as "too_senior" when:

- its title names a level above the person's (`title_rank`): Senior, Staff, Lead, Principal, Manager, Director,
  Architect or Vice President; Experienced or Mid; or a numbered level such as II, III or 4;
- its description asks for more years than the person has, by more than YEARS_ALLOWANCE (`years_asked`).

A title that names no level, and a description that names no years, never set a job aside.
"""

from __future__ import annotations

import re

# The levels a person can choose, lowest first, and the highest title rank each one keeps.
LEVELS = {"entry": 0, "early": 1, "mid": 2, "senior": 3, "any": 99}
# Rank 0 is entry (Junior, Associate, I), 1 early career (II), 2 mid (III), 3 senior and above.
SENIOR_WORDS = frozenset({
    "senior", "sr", "staff", "principal", "lead", "manager", "director", "architect", "head", "vp", "president", "chief", "distinguished",
})
# Words that put a title at mid level: "Experienced Software Engineer" is not for someone starting out.
MID_WORDS = frozenset({"experienced", "mid", "intermediate"})
ENTRY_WORDS = frozenset({"junior", "jr", "associate", "entry", "graduate", "grad", "intern", "internship", "apprentice", "trainee"})
# A level by number or Roman numeral, after the role it ranks ("Software Engineer II", "Engineer 3", "SDE-2"), or a Roman
# numeral of two letters or more anywhere ("III - Java"). A lone "I" or digit elsewhere is not read as a level.
ROLE_NOUN = r"(?:engineer|developer|programmer|swe|sde|analyst|scientist|consultant)"
NUMBERED = re.compile(rf"\b{ROLE_NOUN}\s*[-,]?\s*(iv|v|iii|ii|i|[1-6])\b|\b(iv|iii|ii)\b", re.IGNORECASE)
NUMBER_RANKS = {"i": 0, "1": 0, "ii": 1, "2": 1, "iii": 2, "3": 2, "iv": 3, "4": 3, "v": 3, "5": 3, "6": 3}
# How many more years than the person has a description may ask for and still be in reach, unless years_allowance says: under a year of experience
# keeps "2 years" and leaves out "3+ years".
YEARS_ALLOWANCE = 2
# "3+ years of experience", "5-7 years' professional experience", "minimum of 4 years in software development",
# "experience: 6 years". The number is read only near the word experience, so "founded 20 years ago" is not.
YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:(?:-|–|to)\s*\d{1,2}\s*\+?\s*)?(?:years?|yrs?)\b", re.IGNORECASE)
NEAR = 60


def _words(title: str) -> list[str]:
    return re.sub(r"[^\w]+", " ", title.lower()).split()


def title_rank(title: str) -> int | None:
    """The level a title names, 0 (entry) to 3 (senior and above), or None when it names none. The highest it names wins:
    "Lead Software Engineer II" is senior."""
    words = set(_words(title))
    ranks = []
    if words & SENIOR_WORDS:
        ranks.append(3)
    if words & MID_WORDS:
        ranks.append(2)
    for found in NUMBERED.finditer(title):
        number = (found.group(1) or found.group(2)).lower()
        ranks.append(NUMBER_RANKS[number])
    if ranks:
        return max(ranks)
    return 0 if words & ENTRY_WORDS else None


def years_asked(description: str) -> int | None:
    """The fewest years of experience a description asks for, or None when it names none. The fewest, because a posting
    that asks "3+ years, 5 preferred" is open to someone with three."""
    found = []
    for match in YEARS.finditer(description):
        around = description[max(0, match.start() - NEAR) : match.end() + NEAR].lower()
        if "experience" in around:
            found.append(int(match.group(1)))
    # Fewer than one is not a requirement, and more than 25 is not a number of years anyone is asked for.
    found = [years for years in found if 1 <= years <= 25]
    return min(found) if found else None


def above_level(title: str, description: str, level: str, experience_years: int | None, allowance: int = YEARS_ALLOWANCE) -> str:
    """Why a job is above the person, in a few words, or empty when it is not (or nothing says so). `level` "any" and
    experience_years None leave the job in."""
    rank = title_rank(title)
    if rank is not None and rank > LEVELS.get(level, 99):
        return "the title is above your level"
    asked = years_asked(description)
    if experience_years is not None and asked is not None and asked > experience_years + allowance:
        return f"it asks for {asked}+ years of experience"
    return ""
