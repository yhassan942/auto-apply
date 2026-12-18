"""The web app: the jobs page from the person's own store, and nothing answered for a host that is not this computer."""

from __future__ import annotations

from pathlib import Path

from starlette.testclient import TestClient

from aihawk.config import load_config
from aihawk.database import Job
from aihawk.store import Store
from aihawk.web.server import PER_PAGE, make_app


def stocked(home: Path, count: int = 3) -> None:
    store = Store(load_config(home).store_file)
    try:
        for n in range(count):
            store.add(Job(f"https://example.com/{n}", f"Co{n}", f"Engineer {n} <b>", "Princeton, NJ", f"https://example.com/{n}", "", ""))
        store.set_score(next(item.job.id for item in store.all() if item.job.company == "Co0"), 0.8)
    finally:
        store.close()


def client(home: Path) -> TestClient:
    return TestClient(make_app(home), base_url="http://localhost")


def test_the_jobs_page_lists_jobs_with_fit_and_status(tmp_path: Path) -> None:
    stocked(tmp_path)
    page = client(tmp_path).get("/")
    assert page.status_code == 200
    assert "Engineer 0 &lt;b&gt;" in page.text and "<b>" not in page.text.split("<main>")[1]
    assert ">0.8<" in page.text and "Ready to apply" in page.text and "Not scored yet (2)" in page.text


def test_filters_and_search(tmp_path: Path) -> None:
    stocked(tmp_path)
    web = client(tmp_path)
    assert "3 jobs" in web.get("/").text
    assert "1 job<" in web.get("/?status=scored").text
    assert "1 job<" in web.get("/?q=co2").text
    assert "No jobs match" in web.get("/?q=nothing-like-this").text


def test_long_lists_come_in_pages(tmp_path: Path) -> None:
    stocked(tmp_path, PER_PAGE + 5)
    web = client(tmp_path)
    assert "page 1 of 2" in web.get("/").text and "Next" in web.get("/").text
    assert "page 2 of 2" in web.get("/?page=2").text and "Previous" in web.get("/?page=9").text


def test_an_empty_store_and_a_foreign_host(tmp_path: Path) -> None:
    assert "No jobs here yet" in client(tmp_path).get("/").text
    assert TestClient(make_app(tmp_path), base_url="http://evil.example").get("/").status_code == 400
