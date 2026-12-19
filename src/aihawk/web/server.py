"""The web app's server: pages rendered from the person's own store, served on this computer only.

It listens on 127.0.0.1 unless AIHAWK_WEB_HOST says otherwise; in the Docker container it listens on 0.0.0.0 inside the
container, and compose.yml publishes it on the computer's 127.0.0.1 alone. Requests are answered only for a local
Host (TrustedHostMiddleware), so a web page elsewhere cannot reach it through a name that points here, and anything that
starts work (a POST) only from a page of its own (same_origin): another site's page cannot press its buttons.
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from jinja2 import Environment, PackageLoader, select_autoescape
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Receive, Scope, Send

from aihawk.store import Stored
from aihawk.web import onboarding
from aihawk.web import settings as settings_page
from aihawk.web.dashboard import dashboard
from aihawk.web.runner import Busy, Runner

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8080
LOCAL_HOSTS = ["127.0.0.1", "localhost", "[::1]"]
# How many jobs one page of the list shows.
PER_PAGE = 100

# The statuses as a person reads them, in the order the filter offers them.
STATUS_WORDS = {
    "scored": "Ready to apply",
    "new": "Not scored yet",
    "submitted": "Applied",
    "unconfirmed": "Applied, not confirmed",
    "failed": "Not sent",
    "refused": "Refused by the form",
    "blocked": "Blocked",
    "too_senior": "Above your level",
    "dealbreaker": "Ruled out by you",
    "closed": "Closed",
    "walled": "Needs your sign-in",
    "duplicate": "Repeat",
    "capped": "Repeat",
    "passed_over": "Passed over",
    "shortlisted": "Not scored yet",
}

PAGES = Environment(loader=PackageLoader("aihawk.web", "pages"), autoescape=select_autoescape(["html"]))


@dataclass(frozen=True)
class Row:
    """One job as the list shows it."""

    id: str
    title: str
    company: str
    location: str
    status: str
    status_word: str
    score: str
    url: str
    note: str


def status_word(status: str) -> str:
    return STATUS_WORDS.get(status, status.replace("_", " ").capitalize())


def row(item: Stored) -> Row:
    job = item.job
    return Row(
        id=job.id, title=job.title, company=job.company, location=job.location, status=item.status,
        status_word=status_word(item.status), score="–" if item.score is None else f"{item.score:.1f}",
        url=job.apply_url or job.url, note=item.note or "",
    )


def jobs_view(items: list[Stored], status: str = "", search: str = "", page: int = 1) -> dict:
    """What the jobs page shows: the jobs with this status and words, a page of them, and how many there are of each status."""
    counts: dict[str, int] = {}
    for item in items:
        counts[item.status] = counts.get(item.status, 0) + 1
    words = search.lower().split()
    chosen = [
        item for item in items
        if (not status or item.status == status)
        and all(word in f"{item.job.title} {item.job.company} {item.job.location}".lower() for word in words)
    ]
    pages = max(1, -(-len(chosen) // PER_PAGE))
    page = min(max(1, page), pages)
    order = list(STATUS_WORDS) + sorted(set(counts) - set(STATUS_WORDS))
    return {
        "rows": [row(item) for item in chosen[(page - 1) * PER_PAGE : page * PER_PAGE]],
        "found": len(chosen), "total": len(items), "page": page, "pages": pages,
        "status": status, "search": search,
        "statuses": [(name, status_word(name), counts[name]) for name in order if name in counts],
    }


class same_origin:
    """Every request that changes something (not GET or HEAD) refused unless it comes from a page of this server: its Origin, or
    failing that its Referer, must name a local host. A form on another site posting here is refused."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] not in ("GET", "HEAD"):
            headers = {key.decode("latin-1"): value.decode("latin-1") for key, value in scope["headers"]}
            source = headers.get("origin") or headers.get("referer") or ""
            host = urlsplit(source).hostname or ""
            if (f"[{host}]" if ":" in host else host) not in LOCAL_HOSTS:
                await PlainTextResponse("Refused: this request did not come from AIHawk's own page.", status_code=403)(scope, receive, send)
                return
        await self.app(scope, receive, send)


def make_app(home: Path, runner: Runner | None = None) -> Starlette:
    """The web app for the AIHawk folder `home`. `runner` runs the work the page starts (one of its own when not given)."""
    runner = runner or Runner(home)

    async def jobs(request: Request) -> HTMLResponse | RedirectResponse:
        if onboarding.step_now(runner.session):
            return RedirectResponse("/welcome", status_code=303)
        # The runner's session store, on this event loop thread (see Runner): a store opened per page would clear the answers
        # of a form still running.
        items = runner.session.store.all()
        try:
            page = int(request.query_params.get("page", "1"))
        except ValueError:
            page = 1
        view = jobs_view(items, request.query_params.get("status", ""), request.query_params.get("q", "").strip(), page)
        return HTMLResponse(PAGES.get_template("jobs.html").render(**view, viewer=VIEWER, here="jobs", missing=runner.missing_answers(), dry_run=runner.state()["dry_run"]))

    def back(request: Request) -> RedirectResponse:
        # Back to the page the button was on, with its filter: same_origin already held the Referer to this server.
        referer = urlsplit(request.headers.get("referer", ""))
        return RedirectResponse((referer.path or "/") + (f"?{referer.query}" if referer.query else ""), status_code=303)

    async def apply(request: Request) -> RedirectResponse:
        form = await request.form()
        try:
            runner.apply([str(value) for value in form.getlist("job")])
        except Busy:
            pass
        return back(request)

    async def autopilot(request: Request) -> RedirectResponse:
        try:
            runner.autopilot()
        except Busy:
            pass
        return back(request)

    async def stop(request: Request) -> RedirectResponse:
        runner.stop()
        return back(request)

    async def mail(request: Request) -> RedirectResponse:
        try:
            runner.sign_in_mail()
        except Busy:
            pass
        return back(request)

    async def mail_done(request: Request) -> RedirectResponse:
        runner.mail_done()
        return back(request)

    async def find(request: Request) -> RedirectResponse:
        try:
            runner.find()
        except Busy:
            pass
        return back(request)

    def render(name: str, **values: Any) -> HTMLResponse:
        return HTMLResponse(PAGES.get_template(name).render(viewer=VIEWER, **values))

    async def show_settings(request: Request, saved: list[str] | None = None, problems: list[str] | None = None) -> HTMLResponse:
        return render(
            "settings.html", here="settings", sections=settings_page.SECTIONS, now=settings_page.current(runner.session.config),
            saved=saved or [], problems=problems or [], busy=runner.running(),
        )

    async def change_settings(request: Request) -> HTMLResponse:
        if runner.running():
            return await show_settings(request, problems=["Settings can be changed once the work running now has ended."])
        form = await request.form()
        saved, problems = settings_page.save_settings(runner.session, settings_page.form_values(form))
        return await show_settings(request, saved, problems)

    async def show_questions(request: Request, changed: int | None = None) -> HTMLResponse:
        store = runner.session.store
        answers = store.answers()
        waiting = store.questions_for_person()
        return render(
            "questions.html", here="questions", common=settings_page.question_rows(answers), others=settings_page.other_answers(answers),
            asked=[(question, [f"{item.job.company}: {item.job.title}" for item in jobs]) for question, jobs in waiting.items()],
            sponsorship=answers.get(settings_page.NEEDS_SPONSORSHIP, ""), work_country=settings_page.work_country(answers),
            ready=len(store.ready_to_retry()), changed=changed, busy=runner.running(), setup=request.query_params.get("setup") == "1",
        )

    async def change_questions(request: Request) -> HTMLResponse | RedirectResponse:
        form = await request.form()
        asked = list(runner.session.store.questions_for_person())
        changed = settings_page.save_answers(runner.session.store, {key: str(value) for key, value in form.items() if key != "setup"}, asked)
        if form.get("setup") != "1":
            return await show_questions(request, changed)
        # The last step of first-run setup: on to the jobs, and the first search started when there are none yet.
        if not runner.session.store.all():
            try:
                runner.find()
            except Busy:
                pass
        return RedirectResponse("/", status_code=303)

    async def retry(request: Request) -> RedirectResponse:
        try:
            runner.apply([item.job.id for item in runner.session.store.ready_to_retry()])
        except Busy:
            pass
        return RedirectResponse("/", status_code=303)

    async def welcome(request: Request, problem: str = "", step: str = "") -> HTMLResponse:
        session = runner.session
        step = step or request.query_params.get("step", "") or onboarding.step_now(session) or "search"
        if step not in onboarding.STEPS:
            step = "key"
        return render(
            "welcome.html", here="welcome", step=step, steps=onboarding.STEPS, problem=problem,
            providers=onboarding.provider_rows(session.config), needs_key=bool(session.needs_key()),
            has_resume=not session.needs_resume(), resume_name=session.resume_name() if not session.needs_resume() else "",
            kinds=", ".join(onboarding.RESUME_KINDS),
            fields=[settings_page.FIELDS[name] for name in SETUP_SEARCH], now=settings_page.current(session.config),
            from_environment=session.config.key_from_environment(session.config.provider),
        )

    async def welcome_key(request: Request) -> HTMLResponse | RedirectResponse:
        form = await request.form()
        problem = await onboarding.save_provider_key(runner.session, str(form.get("provider", "")), str(form.get("key", "")))
        if problem:
            return await welcome(request, problem, "key")
        return RedirectResponse("/welcome?step=" + ("key" if runner.session.needs_key() else "resume"), status_code=303)

    async def welcome_resume(request: Request) -> HTMLResponse | RedirectResponse:
        if runner.running():
            return await welcome(request, "Something is running now: give the resume once it has ended.", "resume")
        form = await request.form()
        upload = form.get("resume")
        if upload is None or isinstance(upload, str) or not upload.filename:
            return await welcome(request, "Choose your resume file first.", "resume")
        problem = await onboarding.read_resume(runner.session, upload.filename, await upload.read())
        if problem:
            return await welcome(request, problem, "resume")
        return RedirectResponse("/welcome?step=search", status_code=303)

    async def welcome_search(request: Request) -> HTMLResponse | RedirectResponse:
        form = await request.form()
        _, problems = settings_page.save_settings(runner.session, {key: str(value) for key, value in form.items()}, SETUP_SEARCH)
        if problems:
            return await welcome(request, " ".join(problems), "search")
        return RedirectResponse("/welcome?step=questions", status_code=303)

    async def show_dashboard(request: Request) -> HTMLResponse:
        store = runner.session.store
        spent = sum(use.cost for use in store.usage())
        return render("dashboard.html", here="dashboard", **dashboard(store.sent(), spent))

    async def progress(request: Request) -> JSONResponse:
        return JSONResponse(runner.state())

    @asynccontextmanager
    async def lifespan(app: Starlette):
        yield
        runner.close()

    static = Path(__file__).with_name("static")
    return Starlette(
        routes=[
            Route("/", jobs),
            Route("/apply", apply, methods=["POST"]),
            Route("/autopilot", autopilot, methods=["POST"]),
            Route("/stop", stop, methods=["POST"]),
            Route("/find", find, methods=["POST"]),
            Route("/mail", mail, methods=["POST"]),
            Route("/mail/done", mail_done, methods=["POST"]),
            Route("/progress", progress),
            Route("/dashboard", show_dashboard),
            Route("/settings", show_settings, methods=["GET"]),
            Route("/settings", change_settings, methods=["POST"]),
            Route("/questions", show_questions, methods=["GET"]),
            Route("/questions", change_questions, methods=["POST"]),
            Route("/retry", retry, methods=["POST"]),
            Route("/welcome", welcome, methods=["GET"]),
            Route("/welcome/key", welcome_key, methods=["POST"]),
            Route("/welcome/resume", welcome_resume, methods=["POST"]),
            Route("/welcome/search", welcome_search, methods=["POST"]),
            Mount("/static", StaticFiles(directory=static), name="static"),
        ],
        middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=LOCAL_HOSTS), Middleware(same_origin)],
        lifespan=lifespan,
    )


# The settings asked during setup; the rest keep their defaults, and are on the Settings page.
SETUP_SEARCH = ("wants", "avoid", "places", "remote", "level", "experience_years")
# Where the browser AIHawk drives can be watched.
VIEWER = "http://localhost:6080"


def serve(home: Path) -> None:
    """The web app running until stopped (Ctrl+C), at AIHAWK_WEB_HOST:AIHAWK_WEB_PORT."""
    import uvicorn

    host = os.environ.get("AIHAWK_WEB_HOST", DEFAULT_HOST)
    port = int(os.environ.get("AIHAWK_WEB_PORT", DEFAULT_PORT))
    print(f"AIHawk web app: open http://localhost:{port} in your browser. Ctrl+C stops it.")
    uvicorn.run(make_app(home), host=host, port=port, log_level="warning")
