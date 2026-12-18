"""The web app's server: pages rendered from the person's own store, served on this computer only.

It listens on 127.0.0.1 unless AIHAWK_WEB_HOST says otherwise; in the Docker container it listens on 0.0.0.0 inside the
container, and compose.yml publishes it on the computer's 127.0.0.1 alone. Requests are answered only for a local
Host (TrustedHostMiddleware), so a web page elsewhere cannot reach it through a name that points here.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from jinja2 import Environment, PackageLoader, select_autoescape
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from aihawk.config import load_config
from aihawk.store import Store, Stored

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


def make_app(home: Path) -> Starlette:
    """The web app for the AIHawk folder `home`."""

    def jobs(request: Request) -> HTMLResponse:
        config = load_config(home)
        store = Store(config.store_file)
        try:
            items = store.all()
        finally:
            store.close()
        try:
            page = int(request.query_params.get("page", "1"))
        except ValueError:
            page = 1
        view = jobs_view(items, request.query_params.get("status", ""), request.query_params.get("q", "").strip(), page)
        return HTMLResponse(PAGES.get_template("jobs.html").render(**view, viewer=VIEWER))

    static = Path(__file__).with_name("static")
    return Starlette(
        routes=[Route("/", jobs), Mount("/static", StaticFiles(directory=static), name="static")],
        middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=LOCAL_HOSTS)],
    )


# Where the browser AIHawk drives can be watched.
VIEWER = "http://localhost:6080"


def serve(home: Path) -> None:
    """The web app running until stopped (Ctrl+C), at AIHAWK_WEB_HOST:AIHAWK_WEB_PORT."""
    import uvicorn

    host = os.environ.get("AIHAWK_WEB_HOST", DEFAULT_HOST)
    port = int(os.environ.get("AIHAWK_WEB_PORT", DEFAULT_PORT))
    print(f"AIHawk web app: open http://localhost:{port} in your browser. Ctrl+C stops it.")
    uvicorn.run(make_app(home), host=host, port=port, log_level="warning")
