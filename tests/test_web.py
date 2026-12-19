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

import pytest

from aihawk.apply import Outcome
from aihawk.web import runner as runner_module
from aihawk.web.runner import Runner

LOCAL = {"origin": "http://localhost"}


class FakeLibrary:
    """The job library: not on this computer until the first sync brings it."""

    def __init__(self) -> None:
        self.here = False

    def complete(self) -> bool:
        return self.here


class FakeSession:
    def __init__(self, home: Path) -> None:
        self.library = FakeLibrary()
        self.store = Store(load_config(home).store_file)
        self.home = home
        self.config = load_config(home)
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

    async def sync(self, progress, arrived, on_bytes=lambda done, total: None):
        for done in (50_000_000, 100_000_000):
            on_bytes(done, 100_000_000)
        self.library.here = True

    async def find(self):
        found = [Job(f"https://found.example/{n}", f"Found{n}", "Engineer", "Remote", f"https://found.example/{n}", "", "") for n in range(2)]
        return self.store.add_all(found)

    # Set up already, unless a test says otherwise.
    key_missing = ""
    resume_missing = False
    good_key = "sk-good"

    def needs_key(self) -> str:
        return self.key_missing

    def needs_resume(self) -> bool:
        return self.resume_missing

    def resume_name(self) -> str:
        return "jane.pdf"

    async def key_accepted(self, key: str, provider: str | None = None) -> bool:
        return key == self.good_key

    def save_key(self, key: str, provider: str | None = None) -> None:
        self.saved_key = (key, provider)
        self.key_missing = ""

    async def load_resume(self, path: Path) -> None:
        self.resume_read = (path.suffix, path.read_bytes())
        self.resume_missing = False

    def change_setting(self, name: str, value: str) -> None:
        from aihawk.profile import save_setting

        save_setting(self.config, name, value)
        self.config = load_config(self.home)

    def mail(self) -> tuple[str, str]:
        answers = self.store.answers()
        return answers.get("email", ""), answers.get("mail_provider", "")

    def set_mail(self, email: str, provider: str) -> None:
        self.store.set_answer("email", email)
        self.store.set_answer("mail_provider", provider)

    async def sign_in_mail(self, provider: str, wait) -> bool:
        self.mailbox_opened = provider
        await wait()
        return True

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
    client, runner, _ = web
    client.post("/find", headers=LOCAL)
    log = settle(client, lambda state: not state["running"] and len(state["log"]) > 1)["log"]
    # The library downloaded first, then searched, then the best scored.
    assert log[0].startswith("Getting the jobs, first time only") and "Getting the jobs: 100 of 100 MB." in log
    assert "2 new jobs match your search." in log and log[-1] == "4 jobs scored."
    assert {"Found0", "Found1"} <= {item.job.company for item in runner.session.store.all()}
    # The next time, only what is new since.
    client.post("/find", headers=LOCAL)
    log = settle(client, lambda state: not state["running"] and state["log"][-1].endswith("scored."))["log"]
    assert "Checking for new jobs." in log and "No new jobs match your search." in log


def test_the_mailbox_is_signed_in_to_from_the_page(web) -> None:
    client, runner, _ = web
    runner.session.store.set_answer("email", "jane@gmail.com")
    assert "Sign in to your email" in client.get("/").text
    client.post("/mail", headers=LOCAL)
    state = settle(client, lambda state: state["running"] == "mail")
    assert any("The browser opened Gmail. Sign in as jane@gmail.com" in line for line in state["log"])
    # Open until the person says they signed in: then checked, and kept as the mailbox codes are read in.
    client.post("/mail/done", headers=LOCAL)
    state = settle(client, lambda state: not state["running"])
    assert any(line.startswith("Signed in to Gmail") for line in state["log"])
    assert runner.session.mailbox_opened == "gmail" and runner.session.mail() == ("jane@gmail.com", "gmail")


def test_an_address_that_is_no_known_mailbox_is_said_so(web) -> None:
    client, runner, _ = web
    runner.session.store.set_answer("email", "jane@acme.com")
    client.post("/mail", headers=LOCAL)
    assert any("neither" in line for line in client.get("/progress").json()["log"]) and not client.get("/progress").json()["running"]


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


# Settings and questions.


def test_settings_show_what_is_set_and_save_what_changed(web) -> None:
    client, _, _ = web
    page = client.get("/settings").text
    assert 'name="max_browsers" value="5"' in page and "Tailor every resume" in page
    form = {"places": "Princeton, NJ", "exclude": "Senior", "remote": "only", "max_age_days": "20", "level": "entry",
            "experience_years": "0", "years_allowance": "1", "tailor_every_application": "on", "max_browsers": "3", "max_per_site": "2"}
    page = client.post("/settings", data=form, headers=LOCAL).text
    assert "Saved:" in page and "Find more jobs" in page
    assert 'name="max_browsers" value="3"' in page and 'value="only" selected' in page and 'value="entry" selected' in page
    assert 'name="tailor_every_application" value="on" checked' in page
    assert 'name="experience_years" value="0"' in page


def test_settings_refuse_what_would_not_load(web) -> None:
    client, _, _ = web
    page = client.post("/settings", data={"max_browsers": "99", "max_per_site": "2", "remote": "on", "level": "any", "max_age_days": "15", "years_allowance": "2"}, headers=LOCAL).text
    assert "Windows at once: type a whole number from 1 to 8." in page and 'name="max_browsers" value="5"' in page


def test_questions_are_answered_from_the_page(web) -> None:
    client, _, _ = web
    page = client.get("/questions").text
    assert "Do you need visa sponsorship?" in page and "salary" in page.lower()
    form = {"sponsorship": "no", "work_country": "United States", "q:salary_expectation": "Open to discussion", "new_name": "LinkedIn", "new_value": "linkedin.com/in/jane"}
    page = client.post("/questions", data=form, headers=LOCAL).text
    assert "4 answers saved." in page
    assert 'value="United States"' in page and 'value="Open to discussion"' in page and "linkedin.com/in/jane" in page
    assert "Before applying" not in client.get("/").text


def test_saving_the_questions_at_the_end_of_setup_starts_the_first_search(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner_module, "browser_blockers", lambda profile=None: [])
    runner = Runner(tmp_path, FakeSession)
    with TestClient(make_app(tmp_path, runner), base_url="http://localhost") as client:
        assert 'href="/questions?setup=1"' in client.get("/welcome?step=questions").text
        assert "Save and find my jobs" in client.get("/questions?setup=1").text
        answer = client.post("/questions", data={"setup": "1", "q:salary_expectation": "70000"}, headers=LOCAL, follow_redirects=False)
        assert answer.status_code == 303 and answer.headers["location"] == "/"
        settle(client, lambda state: not state["running"])
        assert runner.session.store.answers()["salary_expectation"] == "70000"
        assert "2 new jobs match your search." in client.get("/progress").json()["log"]
        # Saved from the Questions page itself: the page again, no search.
        assert "1 answer saved." in client.post("/questions", data={"q:gpa": "3.5"}, headers=LOCAL).text


def test_another_site_cannot_change_settings_or_answers(web) -> None:
    client, _, _ = web
    evil = {"origin": "https://evil.example"}
    assert client.post("/settings", data={"max_browsers": "1"}, headers=evil).status_code == 403
    assert client.post("/questions", data={"sponsorship": "yes"}, headers=evil).status_code == 403
    assert 'name="max_browsers" value="5"' in client.get("/settings").text


# Setup.


class Newcomer(FakeSession):
    key_missing = "deepseek"
    resume_missing = True


@pytest.fixture
def newcomer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """The web app for someone with no key and no resume yet."""
    monkeypatch.setattr(runner_module, "browser_blockers", lambda profile=None: [])
    runner = Runner(tmp_path, Newcomer)
    with TestClient(make_app(tmp_path, runner), base_url="http://localhost") as client:
        client.get("/welcome")  # The session is made on the app's own thread, where its store belongs.
        yield client, runner


def test_a_newcomer_is_sent_to_setup(newcomer) -> None:
    client, _ = newcomer
    answer = client.get("/", follow_redirects=False)
    assert answer.status_code == 303 and answer.headers["location"] == "/welcome"
    page = client.get("/welcome").text
    assert "1. Your AI service" in page and "DeepSeek" in page and 'type="password"' in page


def test_a_refused_key_is_not_kept_and_a_good_one_is(newcomer) -> None:
    client, runner = newcomer
    page = client.post("/welcome/key", data={"provider": "deepseek", "key": "sk-bad"}, headers=LOCAL).text
    assert "DeepSeek refused that key" in page and "sk-bad" not in page
    assert not hasattr(runner.session, "saved_key")
    answer = client.post("/welcome/key", data={"provider": "deepseek", "key": "sk-good"}, headers=LOCAL, follow_redirects=False)
    assert answer.headers["location"] == "/welcome?step=resume"
    assert runner.session.saved_key == ("sk-good", "deepseek") and runner.session.config.model == "deepseek/deepseek-chat"


def test_the_resume_is_read_and_a_wrong_file_is_refused(newcomer) -> None:
    client, runner = newcomer
    runner.session.key_missing = ""
    page = client.post("/welcome/resume", files={"resume": ("cv.exe", b"MZ", "application/octet-stream")}, headers=LOCAL).text
    assert "AIHawk reads .pdf" in page and not hasattr(runner.session, "resume_read")
    answer = client.post("/welcome/resume", files={"resume": ("cv.pdf", b"%PDF-1.4 jane", "application/pdf")}, headers=LOCAL, follow_redirects=False)
    assert answer.headers["location"] == "/welcome?step=search"
    assert runner.session.resume_read == (".pdf", b"%PDF-1.4 jane")
    assert client.get("/", follow_redirects=False).status_code == 200


def test_the_search_step_saves_only_its_own_settings(newcomer) -> None:
    client, runner = newcomer
    runner.session.key_missing, runner.session.resume_missing = "", False
    runner.session.change_setting("headless", "on")
    answer = client.post("/welcome/search", data={"places": "Austin, TX", "remote": "only", "level": "entry", "experience_years": "1"}, headers=LOCAL, follow_redirects=False)
    assert answer.headers["location"] == "/welcome?step=questions"
    config = runner.session.config
    assert config.filters.remote == "only" and config.level == "entry" and config.experience_years == 1 and config.headless
    assert "Answer the questions" in client.get("/welcome?step=questions").text


def test_another_site_cannot_set_a_key(newcomer) -> None:
    client, runner = newcomer
    assert client.post("/welcome/key", data={"provider": "deepseek", "key": "sk-good"}, headers={"origin": "https://evil.example"}).status_code == 403
    assert not hasattr(runner.session, "saved_key")


# The dashboard.


def test_the_dashboard_counts_by_day_ending_and_site() -> None:
    from datetime import date

    from aihawk.store import Proof, Sent
    from aihawk.web.dashboard import DAYS, dashboard

    def tried(status: str, when: str, url: str, cost: float) -> Sent:
        return Sent(Job(url, "Co", "Engineer", "", url, url, ""), status, "", when, Proof(), cost)

    today = date(2026, 12, 18)
    sent = [
        tried("submitted", "2026-12-18T15:00:00+00:00", "https://boards.greenhouse.io/a/1", 0.01),
        tried("unconfirmed", "2026-12-18T16:00:00+00:00", "https://x.wd1.myworkdayjobs.com/j/2", 0.03),
        tried("blocked", "2026-12-17T12:00:00+00:00", "https://jobs.lever.co/b/3", 0.02),
        tried("submitted", "2026-10-01T12:00:00+00:00", "https://careers.acme.com/4", 0.0),
    ]
    view = dashboard(sent, spent_total=1.5, today=today)
    assert [tile[1] for tile in view["tiles"]] == ["3", "1", "6.0¢", "$1.50"]
    assert len(view["per_day"]) == DAYS and view["per_day"][-1].value == 2 and view["per_day"][-2].value == 0
    assert view["per_day"][-1].words == "Dec 18: 2 sent of 2 tried"
    assert [(bar.label, bar.value) for bar in view["by_status"]] == [("Sent and confirmed", 2), ("Sent, not confirmed", 1), ("Stopped, needs you", 1)]
    assert {bar.label for bar in view["by_site"]} == {"Greenhouse", "Workday", "Lever", "Company sites"}
    assert view["has_spend"] and round(view["spend"][-1].value, 2) == 0.04
    empty = dashboard([], 0.0, today=today)
    assert empty["tried"] == 0 and empty["tiles"][2][2] == "nothing sent yet"


def test_the_dashboard_page(web) -> None:
    client, _, _ = web
    page = client.get("/dashboard").text
    assert "Applications sent" in page and "Nothing applied to yet" in page


def test_the_dashboard_draws_its_charts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stocked(tmp_path)
    store = Store(load_config(tmp_path).store_file)
    first, second, *_ = [item.job.id for item in store.all()]
    store.set_status(first, "submitted")
    store.set_cost(first, 0.02)
    store.set_status(second, "blocked")
    store.close()
    with TestClient(make_app(tmp_path, Runner(tmp_path, FakeSession)), base_url="http://localhost") as client:
        page = client.get("/dashboard").text
    assert "Applications sent per day" in page and page.count('class="mark"') == 2 and page.count('class="hbar hit"') >= 3
    assert "Sent and confirmed: 1" in page and "Show as a table" in page and "2.0¢" in page


def test_dealbreakers_on_the_settings_page(web) -> None:
    client, runner, _ = web
    page = client.post("/settings", data={"min_salary": "70000", "exclude_job_types": ["internship", "contract"], "avoid_clearance": "on",
                                          "remote": "on", "level": "any", "max_age_days": "15", "years_allowance": "2", "max_browsers": "5", "max_per_site": "2"}, headers=LOCAL).text
    assert "Minimum yearly pay" in page and "Saved:" in page
    config = runner.session.config
    assert config.min_salary == 70000 and config.exclude_job_types == ("internship", "contract") and config.avoid_clearance
    assert 'value="contract" checked' in page and 'value="part_time" checked' not in page
    client.post("/settings", data={"min_salary": "", "remote": "on", "level": "any", "max_age_days": "15", "years_allowance": "2", "max_browsers": "5", "max_per_site": "2"}, headers=LOCAL)
    assert runner.session.config.min_salary is None and runner.session.config.exclude_job_types == () and not runner.session.config.avoid_clearance


def test_the_profile_on_the_settings_page(web) -> None:
    client, runner, _ = web
    client.get("/settings")  # The session is made on the app's own thread, where its store belongs.
    runner.session.change_setting("goals", "A junior backend role.")
    page = client.post("/settings", data={"wants": "Fintech backend work", "avoid": "QA-only roles"}, headers=LOCAL).text
    assert "scored with your profile" in page
    config = runner.session.config
    assert (config.goals, config.wants, config.avoid) == ("A junior backend role.", "Fintech backend work", "QA-only roles")
    assert "x" * 601 not in client.post("/settings", data={"wants": "x" * 601}, headers=LOCAL).text.split("<textarea")[0]
    assert runner.session.config.wants == "Fintech backend work"
