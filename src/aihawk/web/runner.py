"""The work the web app starts and the page watches: applying to chosen jobs, Autopilot, finding more jobs.

One piece of work runs at a time, in the server's own event loop, on one Session kept for the life of the server, as the
terminal screen keeps one. What it is doing is kept here (the log's last lines, each window's job and what it waits for) for
the page to read every few seconds (`progress`).
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aihawk.apply import MAILBOXES, Outcome, mail_provider
from aihawk.config import dry_run
from aihawk.readiness import browser_blockers
from aihawk.store import SUBMITTED, Stored

# How many lines of the log the page can show.
LOG_LINES = 200
# The answers the terminal asks for before the first applications (tui.ask_common_questions, ask_work_rights): without them a
# form that asks stops for the person, and the page says so.
NEEDS_SPONSORSHIP = "needs_sponsorship"
COMMON_ASKED = "_asked_common_questions"

APPLYING, AUTOPILOT, FINDING, MAIL = "applying", "autopilot", "finding", "mail"
WHAT = {APPLYING: "Applying", AUTOPILOT: "Autopilot", FINDING: "Finding more jobs", MAIL: "Signing in to your email"}
MAIL_NAMES = {"gmail": "Gmail", "outlook": "Outlook"}


class Busy(Exception):
    """Something is already running: one piece of work at a time holds the browser."""


@dataclass
class Window:
    company: str
    title: str
    doing: str = ""


@dataclass
class Progress:
    """What the runner is doing, as the page reads it."""

    running: str = ""
    stopping: bool = False
    number: int = 0
    total: int = 0
    windows: dict[int, Window] = field(default_factory=dict)
    sent: int = 0
    unsure: int = 0
    not_sent: int = 0
    log: deque[str] = field(default_factory=lambda: deque(maxlen=LOG_LINES))


def summary(outcomes: list[Outcome]) -> str:
    """One line for what ended: how many were sent, sent but not confirmed, and not sent."""
    sent = sum(outcome.status == "submitted" for outcome in outcomes)
    unsure = sum(outcome.status == "unconfirmed" for outcome in outcomes)
    counts = ((sent, "sent"), (unsure, "sent but not confirmed"), (len(outcomes) - sent - unsure, "not sent"))
    return ", ".join(f"{count} {words}" for count, words in counts if count) + "." if outcomes else "Nothing was sent."


class Runner:
    """The web app's one Session and the work running on it. Everything that touches the session, its store included, is
    called on the server's event loop thread (async endpoints): SQLite connections belong to the thread that opened them."""

    def __init__(self, home: Path, session_factory: Callable[[Path], Any] | None = None) -> None:
        self.home = home
        self._factory = session_factory
        self._session: Any = None
        self.progress = Progress()
        self._task: asyncio.Task[None] | None = None
        # Set when the person says they signed in to their mailbox in the browser it opened (mail_done).
        self._mail_done: asyncio.Event | None = None

    @property
    def session(self) -> Any:
        if self._session is None:
            if self._factory is not None:
                self._session = self._factory(self.home)
            else:
                from aihawk.session import Session

                self._session = Session(self.home)
        return self._session

    def close(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
        if self._session is not None:
            self._session.close()
            self._session = None

    # What the page reads.

    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def state(self) -> dict[str, Any]:
        progress = self.progress
        return {
            "running": progress.running if self.running() else "",
            "what": WHAT.get(progress.running, "") if self.running() else "",
            "stopping": progress.stopping,
            "number": progress.number,
            "total": progress.total,
            "windows": [
                {"window": number + 1, "company": window.company, "title": window.title, "doing": window.doing}
                for number, window in sorted(progress.windows.items())
            ],
            "sent": progress.sent, "unsure": progress.unsure, "not_sent": progress.not_sent,
            "log": list(progress.log),
            "dry_run": dry_run(),
        }

    def missing_answers(self) -> list[str]:
        """What the terminal asks before the first applications and this person has not answered yet, in plain words."""
        # The session's own store, read on the event loop's thread as every use of it is: a second connection would clear the
        # answers a running form has not settled yet (Store.__init__), and wait on its writes.
        answers = self.session.store.answers()
        missing = []
        if not answers.get(COMMON_ASKED):
            missing.append("the common form questions (salary, start date, degree…)")
        if NEEDS_SPONSORSHIP not in answers:
            missing.append("whether you need visa sponsorship")
        return missing

    # What the page starts.

    def say(self, line: str) -> None:
        self.progress.log.append(line)

    def _blocked(self) -> bool:
        session = self.session
        blockers = browser_blockers(None if session.browsers else session.config.browser_profile)
        for blocker in blockers:
            self.say(blocker.words)
        return bool(blockers)

    def _start(self, kind: str, work: Callable[[], Any]) -> None:
        if self.running():
            raise Busy(WHAT[self.progress.running])
        self.progress = Progress(running=kind, log=self.progress.log)
        self._task = asyncio.get_running_loop().create_task(self._run(work))

    async def _run(self, work: Callable[[], Any]) -> None:
        try:
            await work()
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001  Said in the log, as the terminal says it on the screen.
            self.say(f"Stopped: {error}")
        finally:
            self.progress.windows = {}

    def apply(self, job_ids: list[str]) -> int:
        """The chosen jobs sent, the best fit first, one already sent left out. How many go."""
        store = self.session.store
        chosen = [item for item in (store.get(job_id) for job_id in dict.fromkeys(job_ids)) if item]
        ready = sorted((item for item in chosen if item.status not in SUBMITTED), key=lambda item: -(item.score or 0))
        if not ready or self._blocked():
            return 0

        async def work() -> None:
            self.say(f"Applying to {len(ready)} job{'' if len(ready) == 1 else 's'}.")
            results = await self.session.send(ready, self.say, self._began, self._ended, self._note)
            self.say(summary([outcome for _, outcome in results]))

        self._start(APPLYING, work)
        return len(ready)

    def autopilot(self) -> bool:
        if self._blocked():
            return False

        async def work() -> None:
            self.say("Autopilot started.")
            results = await self.session.autopilot(self.say, self._began, self._ended, self._note, lambda: self.progress.stopping)
            self.say("Autopilot stopped. " + summary([outcome for _, outcome in results]))

        self._start(AUTOPILOT, work)
        return True

    def stop(self) -> None:
        """Autopilot told to stop: no new form starts, and the open ones finish."""
        if self.running() and self.progress.running == AUTOPILOT and not self.progress.stopping:
            self.progress.stopping = True
            self.say("Autopilot is stopping: no new form starts, and the ones open finish.")

    def find(self) -> None:
        """The job library brought up to date, searched, and the next round of jobs scored, as the terminal does."""

        async def work() -> None:
            session = self.session
            # The job library on this computer brought up to date first: all of it the first time (a long download), what is
            # new since the last time after that. Without it there is nothing to search, and nothing to score.
            first = not session.library.complete()
            self.say("Getting the jobs, first time only: this download takes a while." if first else "Checking for new jobs.")
            told = [-1]

            def downloaded(done: int, total: int) -> None:
                # One line for each tenth of the download, not one every half second.
                tenth = int(done * 10 / total) if total else 0
                if first and tenth > told[0]:
                    told[0] = tenth
                    self.say(f"Getting the jobs: {done / 1e6:,.0f} of {total / 1e6:,.0f} MB.")

            await session.sync(lambda done, size: None, lambda: None, downloaded)
            new = await session.find()
            self.say(f"{new:,} new job{'' if new == 1 else 's'} match your search." if new else "No new jobs match your search.")
            # Scored a round at a time, as the terminal does: a round whose postings were all set aside (closed, too senior)
            # goes on to the next, until one is scored or none is left.
            self.say("Scoring the best of them.") if session.store.with_status("new") else None
            found = 0
            while not found and session.store.with_status("new"):
                found = await session.read(self.say)
            self.say(f"{found} job{'' if found == 1 else 's'} scored." if found else "No new jobs to score.")

        self._start(FINDING, work)

    def sign_in_mail(self) -> bool:
        """The person's mailbox opened in AIHawk's browser for them to sign in once, so the codes and links sites mail are read
        there by AIHawk itself. Open until they say they are done (mail_done). Whether it opened: an address that is neither
        Gmail nor Outlook is said so."""
        session = self.session
        email, chosen = session.mail()
        provider = chosen if chosen in MAILBOXES else mail_provider(email)
        if provider not in MAILBOXES:
            self.say(f"AIHawk reads codes in Gmail or Outlook, and {email or 'your address'} is neither: a form that mails one stops for you.")
            return False
        if self._blocked():
            return False
        name = MAIL_NAMES[provider]
        self._mail_done = done = asyncio.Event()

        async def work() -> None:
            self.say(f"The browser opened {name}. Sign in as {email}, then press \"I've signed in\" on this page.")
            reached = await session.sign_in_mail(provider, done.wait)
            if reached:
                session.set_mail(email, provider)
                self.say(f"Signed in to {name}: codes and links that sites mail are read there from now on.")
            else:
                self.say(f"{name} still showed its sign-in page. Press \"Sign in to your email\" to try again.")

        self._start(MAIL, work)
        return True

    def mail_done(self) -> None:
        """The person signed in to their mailbox: the browser it opened in is closed and the inbox checked."""
        if self._mail_done is not None:
            self._mail_done.set()

    # What the session tells.

    def _began(self, number: int, total: int, item: Stored, window: int) -> None:
        self.progress.number, self.progress.total = number, total
        self.progress.windows[window] = Window(item.job.company, item.job.title, "filling the form")

    def _ended(self, item: Stored, outcome: Outcome) -> None:
        if outcome.status == "submitted":
            self.progress.sent += 1
        elif outcome.status == "unconfirmed":
            self.progress.unsure += 1
        else:
            self.progress.not_sent += 1
        for number, window in list(self.progress.windows.items()):
            if (window.company, window.title) == (item.job.company, item.job.title):
                del self.progress.windows[number]
        word = {"submitted": "sent", "unconfirmed": "sent, not confirmed"}.get(outcome.status, "not sent")
        self.say(f"{item.job.company}: {item.job.title}: {word}." + (f" {outcome.summary}" if outcome.status not in SUBMITTED and outcome.summary else ""))

    def _note(self, item: Stored, line: str) -> None:
        for window in self.progress.windows.values():
            if (window.company, window.title) == (item.job.company, item.job.title):
                window.doing = line or "filling the form"
