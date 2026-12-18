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
    return TestClient(make_app(home, Runner(home, FakeSession)), base_url="http://localhost")


def test_the_jobs_page_lists_jobs_with_fit_and_status(tmp_path: Path) -> None:
    stocked(tmp_path)
    page = client(tmp_path).get("/")
    assert page.status_code == 200
    assert "Engineer 0 &lt;b&gt;" in page.text and "<b>" not in page.text.split("<main>")[1]
    assert "<title>Jobs · AIHawk</title>" in page.text and page.text.count('src="/static/run.js"') == 1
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
    assert TestClient(make_app(tmp_path, Runner(tmp_path, FakeSession)), base_url="http://evil.example").get("/").status_code == 400


# The actions: a stand-in session that sends nothing, opens no browser and records what it was asked.

import asyncio
import time
from types import SimpleNamespace

import pytest

from aihawk.apply import Outcome
from aihawk.web import runner as runner_module
from aihawk.web.runner import Runner

LOCAL = {"origin": "http://localhost"}


class FakeSession:
    def __init__(self, home: Path) -> None:
        self.store = Store(load_config(home).store_file)
        self.config = SimpleNamespace(browser_profile=home / "profile")
        self.browsers = 0
        self.sent: list[str] = []
        self.release = asyncio.Event()

    async def send(self, items, log, begin, done, note=None, review=None, more=None):
        results = []
        for number, item in enumerate(items, 1):
            begin(number, len(items), item, 0)
            note(item, "waiting for the page")
            self.sent.append(item.job.id)
            outcome = Outcome("submitted", "ok")
            done(item, outcome)
            results.append((item, outcome))
        return results

    async def autopilot(self, log, begin, done, note, stopping):
        while not stopping():
            await asyncio.sleep(0.01)
        return []

    async def read(self, log):
        return 4

    def close(self) -> None:
        self.store.close()


@pytest.fixture
def web(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(runner_module, "browser_blockers", lambda profile=None: [])
    stocked(tmp_path)
    chosen = ids(tmp_path)
    runner = Runner(tmp_path, FakeSession)
    with TestClient(make_app(tmp_path, runner), base_url="http://localhost") as client:
        yield client, runner, chosen


def settle(client: TestClient, done) -> dict:
    for _ in range(200):
        state = client.get("/progress").json()
        if done(state):
            return state
        time.sleep(0.02)
    raise AssertionError(state)


def ids(home: Path) -> list[str]:
    """The jobs' ids, read before the app opens its store."""
    store = Store(load_config(home).store_file)
    try:
        return [item.job.id for item in store.all()]
    finally:
        store.close()


def test_applying_to_chosen_jobs_shows_in_progress(web) -> None:
    client, runner, every = web
    chosen = every[:2]
    answer = client.post("/apply", data={"job": chosen}, headers={**LOCAL, "referer": "http://localhost/?status=scored"}, follow_redirects=False)
    assert answer.status_code == 303 and answer.headers["location"] == "/?status=scored"
    state = settle(client, lambda state: not state["running"] and state["sent"] == 2)
    assert sorted(runner.session.sent) == sorted(chosen)
    assert any("2 sent." in line for line in state["log"])


def test_autopilot_starts_and_stops(web) -> None:
    client, _, _ = web
    client.post("/autopilot", headers=LOCAL)
    assert settle(client, lambda state: state["running"] == "autopilot")["what"] == "Autopilot"
    client.post("/stop", headers=LOCAL)
    state = settle(client, lambda state: not state["running"])
    assert any("Autopilot stopped" in line for line in state["log"])


def test_finding_more_jobs(web) -> None:
    client, _, _ = web
    client.post("/find", headers=LOCAL)
    assert any("4 more jobs scored." in line for line in settle(client, lambda state: not state["running"] and len(state["log"]) > 1)["log"])


def test_another_site_cannot_press_the_buttons(web) -> None:
    client, runner, every = web
    for headers in ({"origin": "https://evil.example"}, {"referer": "https://evil.example/page"}, {}):
        assert client.post("/apply", data={"job": every[:1]}, headers=headers).status_code == 403
        assert client.post("/autopilot", headers=headers).status_code == 403
    assert (runner._session is None or runner._session.sent == []) and not client.get("/progress").json()["running"]


def test_the_page_says_which_answers_are_missing(tmp_path: Path) -> None:
    stocked(tmp_path)
    with TestClient(make_app(tmp_path, Runner(tmp_path, FakeSession)), base_url="http://localhost") as client:
        assert "whether you need visa sponsorship" in client.get("/").text
    store = Store(load_config(tmp_path).store_file)
    store.set_answer("needs_sponsorship", "no")
    store.set_answer("_asked_common_questions", "yes")
    store.close()
    with TestClient(make_app(tmp_path, Runner(tmp_path, FakeSession)), base_url="http://localhost") as client:
        assert "Before applying" not in client.get("/").text
