"""The web app's first-run setup: an AI provider and its key, the resume, and what to search, in that order.

Everything is kept where the terminal keeps it, on this computer only: the key with the person's other keys (Config.save_key,
readable by its owner alone), the resume read into the CV and search plan (Session.load_resume), the settings in aihawk.yaml.
A key in the provider's own environment variable wins over one typed here, as everywhere in AIHawk.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aihawk.config import key_page, provider_name


# The providers offered, each with the models it fills the three roles with (form filling, short calls, scoring). Any other
# provider LiteLLM knows can still be named in aihawk.yaml.
@dataclass(frozen=True)
class Provider:
    name: str
    model: str
    quick_model: str
    decision_model: str
    note: str


PROVIDERS: tuple[Provider, ...] = (
    Provider("deepseek", "deepseek/deepseek-chat", "deepseek/deepseek-chat", "deepseek/deepseek-chat", "The cheapest: a few cents for dozens of applications."),
    Provider("anthropic", "anthropic/claude-sonnet-5-5", "anthropic/claude-haiku-5-5", "anthropic/claude-haiku-5-5", "Claude: the most careful with forms, and costs more."),
    Provider("openai", "openai/gpt-5-mini", "openai/gpt-5-mini", "openai/gpt-5-mini", "OpenAI's GPT models."),
    Provider("gemini", "gemini/gemini-3.5-flash", "gemini/gemini-3.5-flash", "gemini/gemini-3.5-flash", "Google's Gemini, with a free tier."),
)
BY_NAME = {provider.name: provider for provider in PROVIDERS}
# The kinds of resume file AIHawk reads.
RESUME_KINDS = (".pdf", ".docx", ".txt", ".md", ".tex")
MAX_RESUME_BYTES = 10 * 1024 * 1024

STEPS = ("key", "resume", "search", "questions")


def step_now(session: Any) -> str:
    """The first setup step not done yet, or empty when AIHawk can run: a key for every model, and a resume read."""
    if session.needs_key():
        return "key"
    if session.needs_resume():
        return "resume"
    return ""


def provider_rows(config: Any) -> list[dict[str, Any]]:
    current = config.provider
    return [
        {"name": provider.name, "words": provider_name(provider.name), "note": provider.note, "page": key_page(provider.name), "chosen": provider.name == current}
        for provider in PROVIDERS
    ]


async def save_provider_key(session: Any, provider: str, key: str) -> str:
    """The chosen provider's models set and its key checked and kept; what went wrong, or empty. A key the provider refuses is
    not kept. The key is never written anywhere but the person's own keys file, and never said back."""
    chosen = BY_NAME.get(provider)
    if chosen is None:
        return "Choose one of the AI services."
    if session.config.provider != chosen.name or session.config.model != chosen.model:
        for role in ("model", "quick_model", "decision_model"):
            session.change_setting(role, getattr(chosen, role))
    if session.config.key_from_environment(chosen.name):
        return ""
    key = key.strip()
    if not key:
        return "" if not session.needs_key() else f"Paste your {provider_name(chosen.name)} key."
    if not await session.key_accepted(key, chosen.name):
        return f"{provider_name(chosen.name)} refused that key. Check it was copied whole, or make a new one."
    session.save_key(key, chosen.name)
    return ""


async def read_resume(session: Any, filename: str, content: bytes) -> str:
    """The uploaded resume read in, as the terminal reads one; what went wrong, or empty. The upload is written to a temporary
    file of its own, read, and deleted: AIHawk keeps the text it reads, in the person's folder, as it always does."""
    suffix = Path(filename or "").suffix.lower()
    if suffix not in RESUME_KINDS:
        return f"AIHawk reads {', '.join(RESUME_KINDS)} files. Save your resume as one of these."
    if not content:
        return "The file was empty."
    if len(content) > MAX_RESUME_BYTES:
        return "The file is over 10 MB: a resume is far smaller. Save it again without images."
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"resume{suffix}"
        path.write_bytes(content)
        try:
            await session.load_resume(path)
        except Exception as error:  # noqa: BLE001  Said on the page: the person can try another file.
            return f"The resume could not be read: {error}"
    # A new resume is a new search: the old one's jobs nobody applied to give way, as in the terminal.
    session.store.forget_untried()
    return ""
