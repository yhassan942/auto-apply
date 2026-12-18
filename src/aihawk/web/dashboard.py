"""The dashboard's numbers: every job tried, counted by day, by how it ended and by site, with what it cost.

Read from the person's own store (Store.sent, Store.usage); nothing leaves the computer. The charts are drawn by the page
(pages/dashboard.html) from what `dashboard` returns.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from aihawk.apply import site_of
from aihawk.store import Sent
from aihawk.telemetry import vendor_of

# How many days the daily charts show, ending today.
DAYS = 30
# How many sites the site chart names; the rest are one bar, "Other".
TOP_SITES = 7

# How each ending is named, in the order the status chart lists them.
ENDINGS = {
    "submitted": "Sent and confirmed",
    "unconfirmed": "Sent, not confirmed",
    "refused": "Refused by the form",
    "blocked": "Stopped, needs you",
    "failed": "Failed",
}
SITE_NAMES = {
    "other": "Company sites", "smartrecruiters": "SmartRecruiters", "bamboohr": "BambooHR", "icims": "iCIMS", "jazzhr": "JazzHR",
    "successfactors": "SuccessFactors", "ukg": "UKG", "adp": "ADP",
}


@dataclass(frozen=True)
class Bar:
    label: str
    value: float
    # What the tooltip and the table say for it.
    words: str


def _day(when: str) -> date | None:
    try:
        moment = datetime.fromisoformat(when)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone().date()


def site_name(item: Sent) -> str:
    vendor = vendor_of(site_of(item.job.apply_url or item.job.url))
    return SITE_NAMES.get(vendor, vendor.replace("_", " ").title())


def money(amount: float) -> str:
    return f"${amount:,.2f}" if amount >= 0.995 or amount == 0 else f"{amount * 100:.1f}¢"


def dashboard(sent: list[Sent], spent_total: float, today: date | None = None) -> dict[str, Any]:
    """Everything the dashboard shows. `spent_total` is every AI call so far (finding and scoring jobs included), in dollars."""
    today = today or datetime.now().astimezone().date()
    applied = [item for item in sent if item.status in ("submitted", "unconfirmed")]
    form_cost = sum(item.cost or 0.0 for item in sent)
    days = [today - timedelta(days=back) for back in range(DAYS - 1, -1, -1)]
    sent_by_day = Counter(day for item in applied if (day := _day(item.when)))
    tried_by_day = Counter(day for item in sent if (day := _day(item.when)))
    cost_by_day: Counter[date] = Counter()
    for item in sent:
        if (day := _day(item.when)) and item.cost:
            cost_by_day[day] += item.cost

    def label(day: date) -> str:
        return f"{day:%b} {day.day}"

    per_day = [Bar(label(day), sent_by_day[day], f"{label(day)}: {sent_by_day[day]} sent of {tried_by_day[day]} tried") for day in days]
    spend = [Bar(label(day), round(cost_by_day[day], 4), f"{label(day)}: {money(cost_by_day[day])} on forms") for day in days]
    endings = Counter(item.status for item in sent)
    by_status = [Bar(words, endings[name], f"{words}: {endings[name]}") for name, words in ENDINGS.items() if endings[name]]
    sites = Counter(site_name(item) for item in sent)
    sent_sites = Counter(site_name(item) for item in applied)
    top = sites.most_common(TOP_SITES)
    by_site = [Bar(name, count, f"{name}: {count} tried, {sent_sites[name]} sent") for name, count in top]
    rest = sum(sites.values()) - sum(count for _, count in top)
    if rest:
        rest_sent = sum(sent_sites.values()) - sum(sent_sites[name] for name, _ in top)
        by_site.append(Bar("Other", rest, f"Other sites: {rest} tried, {rest_sent} sent"))
    week = sum(sent_by_day[day] for day in days[-7:])
    return {
        "tiles": [
            ("Applications sent", str(len(applied)), f"{week} in the last 7 days"),
            ("Tried, not sent", str(len(sent) - len(applied)), "see why on the Jobs page"),
            ("Spent on forms", money(form_cost), f"{money(form_cost / len(applied))} per application sent" if applied else "nothing sent yet"),
            # Never below the forms' own cost: a store from before the spending ledger has the forms' cost alone.
            ("All AI spending", money(max(spent_total, form_cost)), "finding, scoring and forms"),
        ],
        "per_day": per_day, "spend": spend, "by_status": by_status, "by_site": by_site,
        "tried": len(sent), "has_spend": any(bar.value for bar in spend),
    }
