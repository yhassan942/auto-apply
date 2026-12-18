"""Postings that repeat others: the same job listed again, and a company's postings past what one search should hold.

The job list gathers many sources, and some companies, staffing agencies above all, post one role once for each city or
week: on 2026-12-18 one search held "Sr Java Developer" ten times from one company, and 66 postings from another. Each
repeat would be checked, scored and applied to on its own. Before a round is scored, a posting is set aside:

- "duplicate" when its company already has a posting of the same title, ignoring where, how and the punctuation;
- "capped" when its company already has max_per_company postings.

The postings already in the list count first, then the round's, the best-ranked first: the one kept is always the better.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable

from aihawk.store import Stored

DUPLICATE, CAPPED = "duplicate", "capped"

# Words in a title that say where or how the job is done, not what it is: "Engineer (Remote)" is "Engineer".
WHERE_WORDS = frozenset({"remote", "hybrid", "onsite", "on", "site", "in", "office", "telework", "partial", "full", "time", "fulltime", "contract"})
# A company's legal form, which sources write or leave out: "Rapinno Tech Inc" is "Rapinno Tech".
LEGAL_FORMS = frozenset({"inc", "llc", "ltd", "limited", "corp", "corporation", "co", "company", "sas", "gmbh", "plc", "lp", "llp", "pvt"})


def _words(text: str) -> list[str]:
    return re.sub(r"[^\w]+", " ", text.lower()).split()


def company_key(company: str) -> str:
    """A company as one name, whatever its legal form and punctuation."""
    return " ".join(word for word in _words(company) if word not in LEGAL_FORMS)


def title_key(title: str) -> str:
    """A title as the job it names: its words, without what is in brackets or where and how it is done."""
    plain = re.sub(r"\([^)]*\)|\[[^]]*\]", " ", title)
    return " ".join(word for word in _words(plain) if word not in WHERE_WORDS)


def repeats(listed: Iterable[Stored], batch: Iterable[Stored], max_per_company: int) -> dict[str, str]:
    """The batch's postings to set aside, by id: DUPLICATE or CAPPED. `listed` are the postings already kept in the list;
    `batch` the round's, best-ranked first. max_per_company 0 sets no limit."""
    titles: set[tuple[str, str]] = set()
    per_company: Counter[str] = Counter()
    for item in listed:
        company = company_key(item.job.company)
        titles.add((company, title_key(item.job.title)))
        per_company[company] += 1
    aside: dict[str, str] = {}
    for item in batch:
        company = company_key(item.job.company)
        same = (company, title_key(item.job.title))
        if not company:
            # A posting that names no company cannot be told apart from another one's: it is kept.
            continue
        if same in titles:
            aside[item.job.id] = DUPLICATE
        elif max_per_company and per_company[company] >= max_per_company:
            aside[item.job.id] = CAPPED
        else:
            titles.add(same)
            per_company[company] += 1
    return aside
