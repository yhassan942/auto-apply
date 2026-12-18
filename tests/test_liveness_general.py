"""The general still-open check, for sites with no check of their own, and the round of checks before scoring."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

import httpx
import pytest

from aihawk.liveness import CLOSED, OPEN, UNCLEAR, classify, plan_any, verdicts
from test_liveness import client_for

PAGE = "<html><head><title>{title}</title><script>var e = 404;</script></head><body>{body}</body></html>"


@pytest.mark.parametrize(
    "body",
    [
        # UnitedHealth Group's careers site, 2026-12-18, on a removed posting.
        "We're sorry this page was moved, deleted or does not exist. Luckily, we have lots of other content for you.",
        "This job is no longer accepting applications.",
        "Sorry, this position has been filled.",
        "The job you are looking for is no longer available.",
        "This posting has been removed by the employer.",
        "Job not found",
        "The page you're looking for doesn't exist.",
        "This job has expired.",
    ],
)
def test_a_page_that_says_the_job_is_gone_is_closed(body: str) -> None:
    assert classify("generic", 200, "https://careers.acme.example/job/1", PAGE.format(title="Careers", body=body)) == CLOSED


@pytest.mark.parametrize(
    "body",
    [
        "Software Engineer. Remote available. Apply now.",
        "Benefits are available from day one. Applications closed on Fridays are reviewed on Monday.",
        "We are no longer hiring for our old office, but this role is open.",
        "",
    ],
)
def test_an_ordinary_job_page_is_unclear_never_closed(body: str) -> None:
    # A script on the page holding "404" is not the page saying it is missing.
    assert classify("generic", 200, "https://careers.acme.example/job/1", PAGE.format(title="Engineer", body=body)) == UNCLEAR


@pytest.mark.parametrize("status", [404, 410])
def test_a_missing_or_gone_page_is_closed(status: int) -> None:
    assert classify("generic", status, "https://careers.acme.example/job/1") == CLOSED


@pytest.mark.parametrize(
    "final",
    ["https://acme.example/careers/job-not-found", "https://acme.example/JobNotFound?id=3", "https://acme.example/jobs/expired"],
)
def test_a_redirect_to_a_not_found_page_is_closed(final: str) -> None:
    assert classify("generic", 200, final) == CLOSED


@pytest.mark.parametrize("status", [403, 429, 500, 503])
def test_a_wall_or_an_error_is_unclear(status: int) -> None:
    assert classify("generic", status, "https://careers.acme.example/job/1", "Job not found") == UNCLEAR


def test_a_known_vendor_keeps_its_own_check_and_any_other_site_gets_the_general_one() -> None:
    assert plan_any("https://jobs.lever.co/acme/abc") == ("lever", "https://jobs.lever.co/acme/abc")
    assert plan_any("https://careers.acme.example/job/1") == ("generic", "https://careers.acme.example/job/1")
    assert plan_any("mailto:jobs@acme.example") is None


def run(urls: list[str], answer: Callable[[httpx.Request], httpx.Response]) -> list[str]:
    async def go() -> list[str]:
        async with client_for(answer) as client:
            return await verdicts(urls, client)

    return asyncio.run(go())


def test_verdicts_come_back_in_order_one_per_posting() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.host == "jobs.lever.co":
            return httpx.Response(200)
        if request.url.path == "/gone":
            return httpx.Response(404)
        return httpx.Response(200, text="An open role")

    urls = ["https://careers.acme.example/gone", "https://jobs.lever.co/acme/abc", "https://careers.acme.example/open"]
    assert run(urls, answer) == [CLOSED, OPEN, UNCLEAR]


def test_a_site_that_fails_is_unclear_and_does_not_stop_the_others() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.host == "down.example":
            raise httpx.ConnectError("down")
        return httpx.Response(404)

    assert run(["https://down.example/job", "https://careers.acme.example/job"], answer) == [UNCLEAR, CLOSED]
