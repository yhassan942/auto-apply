"""AIHawk's folder: the settings and everything it remembers about one person's search."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from aihawk.dealbreakers import JOB_TYPES
from aihawk.level import LEVELS, YEARS_ALLOWANCE

CONFIG_FILE = "aihawk.yaml"
# The keys a person typed in, one per provider, readable by its owner alone. A key in the provider's own variable wins.
KEYS_FILE = "keys.yaml"

# A model is named as LiteLLM names it, "provider/model": anthropic/claude-sonnet-5-5, openai/gpt-5-mini,
# gemini/gemini-3.5-flash, ollama/qwen3:14b. Each call goes from this computer straight to that provider with the person's key.
# Fills the forms and reads their screenshots: it needs tool calls and pictures.
DEFAULT_MODEL = "anthropic/claude-sonnet-5-5"
# For the plan and the other short calls of a search.
DEFAULT_QUICK_MODEL = "anthropic/claude-haiku-5-5"
# Scores each posting against the CV.
# Under a minute of typing: a short cover letter, and far more than any other answer needs.
DEFAULT_MAX_TYPED_CHARS = 300
# 0 types every text at once, as fast as the page takes the keys. 10 to 140 types at that pace with a person's rhythm (the
# browser's own is some 35 words a minute).
DEFAULT_TYPING_WPM = 0
MAX_TYPING_WPM = 140
# A short field (a name, an email, a phone number, a link, a city) is typed this fast: what a person types every day, from
# memory. 0 types it at typing_wpm.
DEFAULT_SHORT_TYPING_WPM = 200
MAX_SHORT_TYPING_WPM = 300
DEFAULT_DECISION_MODEL = "anthropic/claude-haiku-5-5"
# Every filled form waits this long for the person's Send, Skip or Change before anything leaves; unanswered, it is skipped.
# 0 sends without asking.
DEFAULT_REVIEW_MINUTES = 15
# How many browser windows apply at once, each to its own job. 1 applies to one job at a time.
DEFAULT_MAX_BROWSERS = 5
# How many of those windows may work on one application site's vendor at once (Greenhouse, Lever, Workday, Ashby...).
DEFAULT_MAX_PER_SITE = 2
# The most postings one company keeps in a search's list (repeats.py); 0 for no limit.
DEFAULT_MAX_PER_COMPANY = 5
# The most one form may take of the model before it is left for the person: turns, and tokens sent in all.
# A safety net against a run that loops, far above what a real form takes: the dollar cap is what ends a long form.
DEFAULT_MAX_FORM_TURNS = 150
DEFAULT_MAX_FORM_TOKENS = 5_000_000
# When one application is told to finish with what it has, and the most all applying may spend in one day, in dollars; 0 is no
# limit. Neither cuts off a form for its cost before it is told to finish.
DEFAULT_MAX_COST_PER_APPLICATION = 0.0
DEFAULT_DAILY_BUDGET = 0.0
# What is done with a site that wants its own sign-in before its form (Workday, Oracle, Y Combinator's Work at a Startup,
# Wellfound, LinkedIn, Indeed): left for the person (needs_you), or tried like any other (try).
WALLED_SITES = ("needs_you", "try")
# Those sites by the name walled_sites gives them, and "*" for every one not named.
WALLED_NAMES = ("workday", "oracle", "ycombinator", "wellfound", "linkedin", "indeed", "jobicy", "successfactors", "eightfold")
ANY_WALLED = "*"
# Workday is tried: its account is made and signed in to by code, with no model turn (signin.py). Oracle and Eightfold are tried
# too, since 2026-12-07: a form there has its older readings cut (apply.TRIMMED_SITES), stops at max_cost_per_application, and ends once it
# stops changing the page, where the runs before went to 1.5 million; and the first way in the agent gets through is learned
# and replayed with no model on every company on that vendor (replay.py). The rest wait for the person.
DEFAULT_WALLED = {ANY_WALLED: "needs_you", "workday": "try", "oracle": "try", "eightfold": "try"}
MAX_BROWSERS = 8
MAX_REVIEW_MINUTES = 240

# The variable each provider's key is read from, when it is not PROVIDER_API_KEY.
KEY_VARIABLES = {
    "gemini": "GEMINI_API_KEY",
    "together_ai": "TOGETHERAI_API_KEY",
    "fireworks_ai": "FIREWORKS_AI_API_KEY",
    "azure": "AZURE_API_KEY",
}
# Where a person makes a key for each provider; one not here is told to look on its own site.
KEY_PAGES = {
    "anthropic": "https://console.anthropic.com/settings/keys",
    "openai": "https://platform.openai.com/api-keys",
    "gemini": "https://aistudio.google.com/apikey",
    "mistral": "https://console.mistral.ai/api-keys",
    "groq": "https://console.groq.com/keys",
    "deepseek": "https://platform.deepseek.com/api_keys",
    "xai": "https://console.x.ai",
}
# How each provider is named on the screen; one not here is named as LiteLLM names it.
PROVIDER_NAMES = {
    "anthropic": "Anthropic", "openai": "OpenAI", "gemini": "Gemini", "vertex_ai": "Vertex AI", "mistral": "Mistral",
    "groq": "Groq", "deepseek": "DeepSeek", "xai": "xAI", "ollama": "Ollama", "ollama_chat": "Ollama", "azure": "Azure OpenAI",
    "bedrock": "Bedrock", "together_ai": "Together AI", "fireworks_ai": "Fireworks AI", "lm_studio": "LM Studio",
}  # fmt: skip
# Providers that take no key of AIHawk's: a model on this computer or this network, or a cloud's own sign-in.
KEYLESS = frozenset({"ollama", "ollama_chat", "lm_studio", "hosted_vllm", "llamafile", "bedrock", "vertex_ai", "sagemaker"})
# The defaults of the versions built on a model router, which a settings file may still name: they mean the defaults now.
OLD_DEFAULTS = frozenset({"deepseek/deepseek-v4.1-flash", "google/gemini-3.5-flash", "typesafe/jev-1.14"})
# Services that resell other providers' models through one key. AIHawk talks to providers directly, so these are refused.
ROUTERS = ("openrouter", "orcarouter")

# Set in the environment, an application is a trial: the form is filled and the send control named, and nothing is sent, nor
# counted. Read in one place, so what is sent and what is counted can never disagree about it.
DRY_RUN_ENV = "AIHAWK_DRY_RUN"
DEFAULT_DATABASE = "https://huggingface.co/datasets/feder-cr/jobs/resolve/main/library/manifest.json"
# The manifest of the layout before 2026-11-09, which a settings file may still name: it means the default now.
OLD_DATABASE = "https://huggingface.co/datasets/feder-cr/jobs/resolve/main/manifest.json"
# A search looks back this many days by default: the owner's decision of 2026-11-09. The database holds 60.
DEFAULT_MAX_AGE_DAYS = 15


class ConfigError(Exception):
    """aihawk.yaml or a file it needs says something that cannot be used."""


@dataclass(frozen=True)
class Form:
    """One wording a title may use for a node. The weight says how surely that exact wording means the job."""

    text: str
    weight: float = 1.0


@dataclass(frozen=True)
class Node:
    """One facet of the job, and the wordings that stand for it. The weight says how telling the facet is; 0 only conditions arcs."""

    id: str
    weight: float
    forms: tuple[Form, ...]


@dataclass(frozen=True)
class Arc:
    """When or unless a node (or a phrase) is in the title, scale the nodes named in `then`; "*" scales the whole title."""

    then: tuple[tuple[str, float], ...]
    when: str = ""
    unless: str = ""


@dataclass(frozen=True)
class Plan:
    nodes: tuple[Node, ...] = ()
    arcs: tuple[Arc, ...] = ()


@dataclass(frozen=True)
class Filters:
    include: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    locations: tuple[str, ...] = ()
    cities: tuple[str, ...] = ()
    countries: tuple[str, ...] = ()
    plan: Plan = field(default_factory=Plan)
    # Remote postings: "on" also takes them (in the countries searched, when there are any), "only" takes nothing else,
    # "off" leaves every posting that says remote out.
    remote: str = "on"

    def titles(self) -> str:
        """What a person reads as the job titles searched: the first wording of each of the plan's first nodes, not their ids."""
        nodes = [node for node in self.plan.nodes if node.forms][:3]
        return ", ".join(node.forms[0].text for node in nodes) or ", ".join(self.include[:3])


@dataclass(frozen=True)
class Config:
    workspace: Path
    goals: str = ""
    # The person's own words on what they want next (titles, industries, kinds of work) and would rather not do: both go into
    # the question every job is scored against (scoring.question).
    wants: str = ""
    avoid: str = ""
    database: str = DEFAULT_DATABASE
    max_age_days: int = DEFAULT_MAX_AGE_DAYS
    model: str = DEFAULT_MODEL
    quick_model: str = DEFAULT_QUICK_MODEL
    decision_model: str = DEFAULT_DECISION_MODEL
    filters: Filters = field(default_factory=Filters)
    # A provider's address, for a model served somewhere other than its default: {"ollama": "http://192.168.1.20:11434"}.
    api_base: dict[str, str] = field(default_factory=dict)
    # Whether the forms model is shown pictures of the page: auto (as LiteLLM knows the model), or True or False to say so.
    vision: bool | None = None
    # The longest text the browser is asked to type, in characters; 0 for no limit.
    max_typed_chars: int = DEFAULT_MAX_TYPED_CHARS
    # How fast the browser types, in words a minute, with a person's rhythm; 0 types at once.
    typing_wpm: int = DEFAULT_TYPING_WPM
    # How fast a short field is typed, in words a minute; 0 for typing_wpm.
    short_typing_wpm: int = DEFAULT_SHORT_TYPING_WPM
    # How long a filled form waits for the person to look before the send click, in minutes; 0 sends without asking.
    review_minutes: int = DEFAULT_REVIEW_MINUTES
    # Whether every filled form is sent without the review: off unless the person turns it on in Settings. A form the model
    # could not finish (missing information, a screening question it may not answer) still stops and is never sent.
    auto_approve: bool = False
    # Whether a required field the CV and the answers do not answer ends the form as missing information, instead of being
    # given the most plausible answer. For applying on someone else's behalf, where nothing may be guessed in their name.
    strict_answers: bool = True
    # Whether the applications run with no window on the screen. A sign-in, the recorder and the mail always show one.
    headless: bool = False
    # The list shows only the jobs their own site confirmed open (liveness.verdicts), not the ones it could not tell.
    verified_only: bool = False
    # Whether AIHawk may accept a job site's applicant terms for the person, as Oracle's way in asks: off, such a job waits for them.
    accept_site_terms: bool = False
    # Whether each application goes with a resume tailored to its job (tailor.py), made before its form and ahead of it.
    tailor_every_application: bool = False
    # The person's level and years of experience: a job above them is set aside before it is scored (level.py). "any" and
    # None leave every job in.
    level: str = "any"
    experience_years: int | None = None
    years_allowance: int = YEARS_ALLOWANCE
    # Dealbreakers (dealbreakers.py), read from a posting before it is scored: off until set.
    min_salary: int | None = None
    avoid_clearance: bool = False
    exclude_job_types: tuple[str, ...] = ()
    # How many browser windows apply at once, each to its own job.
    max_browsers: int = DEFAULT_MAX_BROWSERS
    # How many of them may be on one vendor's site at once: more is faster when a batch is mostly one vendor, and shows that
    # site more forms from one person at a time.
    max_per_site: int = DEFAULT_MAX_PER_SITE
    max_per_company: int = DEFAULT_MAX_PER_COMPANY
    # The most one form may take of the model: turns, and tokens sent in all.
    max_form_turns: int = DEFAULT_MAX_FORM_TURNS
    max_form_tokens: int = DEFAULT_MAX_FORM_TOKENS
    max_cost_per_application: float = DEFAULT_MAX_COST_PER_APPLICATION
    daily_budget: float = DEFAULT_DAILY_BUDGET
    # A site that wants its own sign-in before its form, by its name in WALLED_NAMES ("*" for the others): needs_you (not
    # opened, listed for the person) or try.
    walled_sites: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_WALLED))

    @property
    def review_wait(self) -> int:
        """The minutes a filled form waits for the person: none when auto_approve sends every finished form."""
        return 0 if self.auto_approve else self.review_minutes

    @property
    def cv(self) -> Path:
        return self.workspace / "cv.md"

    @property
    def answers_file(self) -> Path:
        """Where the answers were kept before they moved into the store: read once, to import them."""
        return self.workspace / "answers.yaml"

    @property
    def store_file(self) -> Path:
        return self.data_dir / "jobs.db"

    @property
    def data_dir(self) -> Path:
        return self.workspace / "data"

    @property
    def key_file(self) -> Path:
        return self.workspace / KEYS_FILE

    @property
    def browser_profile(self) -> Path:
        """The one Firefox profile for everything the browser does: the person's sign-ins and the applications."""
        return self.workspace / "browser-profile"

    def window_profile(self, window: int) -> Path:
        """The profile of browser window `window`: the first window uses the person's own, each other one a copy of it made at
        the start of a batch, since a profile is held by one browser at a time."""
        return self.browser_profile if window == 0 else self.workspace / "browser-windows" / f"window-{window + 1}"

    @property
    def models(self) -> tuple[str, ...]:
        """Every model AIHawk calls, the forms model first."""
        return tuple(dict.fromkeys((self.model, self.quick_model, self.decision_model)))

    @property
    def provider(self) -> str:
        """The forms model's provider: the one a key is asked for first."""
        return provider_of(self.model)

    def _typed_keys(self) -> dict[str, str]:
        if not self.key_file.is_file():
            return {}
        try:
            keys = yaml.safe_load(self.key_file.read_text(encoding="utf-8-sig")) or {}
        except yaml.YAMLError:
            return {}
        return {str(name): str(value).strip() for name, value in keys.items() if value} if isinstance(keys, dict) else {}

    def api_key(self, provider: str | None = None) -> str:
        """A provider's key, the forms model's by default: from its own variable, or the one the person typed in."""
        provider = provider or self.provider
        from_environment = os.environ.get(key_variable(provider), "").strip()
        if from_environment:
            return from_environment
        return self._typed_keys().get(provider, "")

    def all_keys(self) -> list[str]:
        """Every key AIHawk knows, to mask them in its logs."""
        return [key for key in (self.api_key(provider_of(model)) for model in self.models) if key]

    def key_from_environment(self, provider: str | None = None) -> bool:
        return bool(os.environ.get(key_variable(provider or self.provider), "").strip())

    def missing_key(self) -> str:
        """The first provider of the models in use that needs a key and has none; empty when every one is covered."""
        for model in self.models:
            provider = provider_of(model)
            if provider not in KEYLESS and not self.api_key(provider):
                return provider
        return ""

    def save_key(self, key: str, provider: str | None = None) -> None:
        self.workspace.mkdir(parents=True, exist_ok=True)
        keys = self._typed_keys()
        keys[provider or self.provider] = key.strip()
        self.key_file.touch(mode=0o600, exist_ok=True)
        self.key_file.write_text(yaml.safe_dump(keys, sort_keys=True), encoding="utf-8")

    def forget_key(self, provider: str | None = None) -> None:
        keys = self._typed_keys()
        if keys.pop(provider or self.provider, None) is not None:
            self.key_file.write_text(yaml.safe_dump(keys, sort_keys=True), encoding="utf-8")


def provider_of(model: str) -> str:
    """The provider a model name starts with; a bare name is OpenAI's, as LiteLLM reads it."""
    return model.split("/", 1)[0].strip().lower() if "/" in model else "openai"


def key_variable(provider: str) -> str:
    """The environment variable a provider's key is read from, as LiteLLM reads it."""
    return KEY_VARIABLES.get(provider, f"{provider.upper()}_API_KEY")


def provider_name(provider: str) -> str:
    return PROVIDER_NAMES.get(provider, provider)


# Where a provider's account takes more credit, when that is not its key page.
BILLING_PAGES = {
    "anthropic": "https://console.anthropic.com/settings/billing",
    "openai": "https://platform.openai.com/settings/organization/billing",
    "deepseek": "https://platform.deepseek.com/top_up",
}


def billing_page(provider: str) -> str:
    """Where this provider's account takes more credit; empty when AIHawk does not know."""
    return BILLING_PAGES.get(provider, "")


def key_page(provider: str) -> str:
    return KEY_PAGES.get(provider, "")


def _model(value: object, default: str, name: str) -> str:
    model = str(value or default).strip()
    if model in OLD_DEFAULTS:
        return default
    if any(router in model.lower() for router in ROUTERS):
        raise ConfigError(f"{name}: {model} goes through a model router. Name the provider directly, such as anthropic/..., openai/... or ollama/...")
    return model


def _typed(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConfigError(f"max_typed_chars must be a whole number, 0 or more (0 for no limit), not {value!r}")
    return value


def _wpm(value: object, name: str = "typing_wpm", top: int = MAX_TYPING_WPM, zero: str = "instant typing") -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not (value == 0 or 10 <= value <= top):
        raise ConfigError(f"{name} must be a whole number from 10 to {top} (0 for {zero}), not {value!r}")
    return value


def _review(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not (0 <= value <= MAX_REVIEW_MINUTES):
        raise ConfigError(f"review_minutes must be a whole number from 0 to {MAX_REVIEW_MINUTES} (0 sends without asking), not {value!r}")
    return value


def _flag(value: object, name: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(f"{name} must be true or false, not {value!r}")
    return value


def _browsers(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not (1 <= value <= MAX_BROWSERS):
        raise ConfigError(f"max_browsers must be a whole number from 1 to {MAX_BROWSERS} (1 applies to one job at a time), not {value!r}")
    return value


def _per_site(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not (1 <= value <= MAX_BROWSERS):
        raise ConfigError(f"max_per_site must be a whole number from 1 to {MAX_BROWSERS}, not {value!r}")
    return value


def _whole(value: object, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not (low <= value <= high):
        raise ConfigError(f"{name} must be a whole number from {low:,} to {high:,}, not {value!r}")
    return value


def _dollars(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1000:
        raise ConfigError(f"{name} must be an amount in dollars from 0 (no limit) to 1000, not {value!r}")
    return float(value)


def _walled(value: object) -> dict[str, str]:
    """walled_sites: one of WALLED_SITES for every site, or a mapping of site names to one, over the default for the rest."""
    if value is None:
        return dict(DEFAULT_WALLED)
    if isinstance(value, str):
        if value not in WALLED_SITES:
            raise ConfigError(f"walled_sites must be one of {', '.join(WALLED_SITES)}, or a site name for each, not {value!r}")
        return {ANY_WALLED: value}
    if not isinstance(value, dict):
        raise ConfigError(f"walled_sites must be one of {', '.join(WALLED_SITES)}, or a site name for each, not {value!r}")
    chosen = dict(DEFAULT_WALLED)
    for name, what in value.items():
        if name not in (*WALLED_NAMES, ANY_WALLED):
            raise ConfigError(f"walled_sites names a site it does not know: {name!r}. The sites are {', '.join(WALLED_NAMES)}, and * for all")
        if what not in WALLED_SITES:
            raise ConfigError(f"walled_sites.{name} must be one of {', '.join(WALLED_SITES)}, not {what!r}")
        chosen[str(name)] = str(what)
    return chosen


def _vision(value: object) -> bool | None:
    """auto (or nothing) asks LiteLLM; YAML reads on, yes and true as True, and off, no and false as False."""
    if value is None or (isinstance(value, str) and value.strip().lower() in ("", "auto")):
        return None
    if isinstance(value, bool):
        return value
    words = {"on": True, "yes": True, "true": True, "off": False, "no": False, "false": False}
    if isinstance(value, str) and value.strip().lower() in words:
        return words[value.strip().lower()]
    raise ConfigError(f"vision must be auto, on or off, not {value!r}")


def _bases(value: object) -> dict[str, str]:
    if value in (None, ""):
        return {}
    if not isinstance(value, dict):
        raise ConfigError("api_base must be a mapping of provider to address, such as {ollama: http://localhost:11434}")
    bases = {str(name).lower(): str(address).strip() for name, address in value.items() if address}
    for address in bases.values():
        if any(router in address.lower() for router in ROUTERS):
            raise ConfigError(f"api_base: {address} is a model router. Point it at the provider itself.")
    return bases


def dry_run() -> bool:
    """Whether this run is a trial that sends nothing."""
    return bool(os.environ.get(DRY_RUN_ENV, "").strip())


HOME_ENV = "AIHAWK_HOME"


def default_home() -> Path:
    """The AIHawk folder: AIHAWK_HOME when it is set, so one computer can keep a folder per person, else ~/.aihawk."""
    if chosen := os.environ.get(HOME_ENV, "").strip():
        return Path(chosen).expanduser()
    return Path.home() / ".aihawk"


def _words(value: object, name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ConfigError(f"{name} must be a list of words")
    return tuple(value)


def _items(value: object, name: str) -> list[Any]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ConfigError(f"{name} must be a list")
    return value


def _days(value: object, name: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ConfigError(f"{name} must be a whole number of days, not {value!r}") from None


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{name} must be a word or phrase, not {value!r}")
    return value


def _weight(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise ConfigError(f"{name} must be a number, 0 or more, not {value!r}")
    return float(value)


def _node(entry: object) -> Node:
    if not isinstance(entry, dict):
        raise ConfigError(f"a node needs id, weight and forms: {entry!r}")
    forms = tuple(_form(item) for item in _items(entry.get("forms"), "a node's forms"))
    return Node(_text(entry.get("id"), "a node's id"), _weight(entry.get("weight", 1.0), "a node's weight"), forms)


def _form(entry: object) -> Form:
    if not isinstance(entry, dict):
        raise ConfigError(f"a form needs text and weight: {entry!r}")
    return Form(_text(entry.get("text"), "a form's text"), _weight(entry.get("weight", 1.0), "a form's weight"))


def _arc(entry: object) -> Arc:
    if not isinstance(entry, dict):
        raise ConfigError(f"an arc needs when or unless, and then: {entry!r}")
    when = str(entry.get("when") or "")
    unless = str(entry.get("unless") or "")
    # Exactly one condition: an arc with both, or with neither, would not say what it means.
    if bool(when) == bool(unless):
        raise ConfigError(f"an arc needs exactly one of when or unless: {entry!r}")
    then = tuple(_target(item) for item in _items(entry.get("then"), "an arc's then"))
    return Arc(then, when, unless)


def _target(entry: object) -> tuple[str, float]:
    if not isinstance(entry, dict):
        raise ConfigError(f"a target needs target and multiplier: {entry!r}")
    multiplier = entry.get("multiplier")
    if isinstance(multiplier, bool) or not isinstance(multiplier, (int, float)):
        raise ConfigError(f"a multiplier must be a number, not {multiplier!r}")
    return _text(entry.get("target"), "a target"), float(multiplier)


def _empty_arc(entry: object) -> bool:
    """An arc a model wrote with neither condition, to say it had none: nothing to keep, and no reason to refuse the plan."""
    return isinstance(entry, dict) and not str(entry.get("when") or "") and not str(entry.get("unless") or "")


REMOTE_CHOICES = ("on", "only", "off")


def _remote(value: object) -> str:
    if value is None:
        return "on"
    if isinstance(value, bool):
        return "on" if value else "off"
    word = str(value).strip().lower()
    if word not in REMOTE_CHOICES:
        raise ConfigError(f"remote must be on, only or off, not {value!r}")
    return word


# US states, both ways, so that a place typed as "NJ" also finds "New Jersey" and the other way round.
US_STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine",
    "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri",
    "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico",
    "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee",
    "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia",
}
_STATE_CODES = {name.lower(): code for code, name in US_STATES.items()}


def with_states(places: list[str]) -> list[str]:
    """The places as typed, each US state followed by its other spelling: "NJ" brings "New Jersey", "texas" brings "TX"."""
    out: list[str] = []
    for place in places:
        out.append(place)
        if len(place.strip()) == 2 and (name := US_STATES.get(place.strip().upper())):
            out.append(name)
        elif code := _STATE_CODES.get(place.strip().lower()):
            out.append(code)
    return list(dict.fromkeys(out))


def remote_countries(filters: Filters) -> tuple[str, ...]:
    """The countries a remote posting may be open in: the search's own, else the US when its places are in the US."""
    if filters.countries:
        return filters.countries
    us = ("US", "USA", "UNITED STATES")
    if any(place.strip().upper() in US_STATES or place.strip().lower() in _STATE_CODES or place.strip().upper() in us for place in filters.locations):
        return ("US",)
    return ()


# How long a profile answer may be: a few sentences, not a document.
PROFILE_CHARS = 600


def _profile_text(value: object, name: str) -> str:
    text = "" if value is None else str(value).strip()
    if len(text) > PROFILE_CHARS:
        raise ConfigError(f"{name} is longer than {PROFILE_CHARS} characters: say it in a few sentences")
    return text


def _salary(value: object) -> int | None:
    if value is None or value == "" or value == 0:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 10_000_000:
        raise ConfigError(f"min_salary must be a whole yearly amount in dollars, like 70000, not {value!r}")
    return value


def _job_types(value: object) -> tuple[str, ...]:
    if value is None or value == "":
        return ()
    words = [part.strip().lower().replace("-", "_") for part in value.split(",")] if isinstance(value, str) else value
    if not isinstance(words, list | tuple) or any(word not in JOB_TYPES for word in words):
        raise ConfigError(f"exclude_job_types must be some of {', '.join(JOB_TYPES)}, not {value!r}")
    return tuple(dict.fromkeys(words))


def _level(value: object) -> str:
    word = "any" if value is None else str(value).strip().lower()
    if word not in LEVELS:
        raise ConfigError(f"level must be one of {', '.join(LEVELS)}, not {value!r}")
    return word


def _experience(value: object) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 60:
        raise ConfigError(f"experience_years must be a whole number of years, 0 or more, not {value!r}")
    return value


def _plan(value: object) -> Plan:
    if value is None:
        return Plan()
    if not isinstance(value, dict):
        raise ConfigError("filters.plan must be a mapping with nodes and arcs")
    nodes = tuple(_node(entry) for entry in _items(value.get("nodes"), "filters.plan.nodes"))
    arcs = tuple(_arc(entry) for entry in _items(value.get("arcs"), "filters.plan.arcs") if not _empty_arc(entry))
    ids = {node.id for node in nodes}
    for arc in arcs:
        for target, _ in arc.then:
            if target != "*" and target not in ids:
                raise ConfigError(f"an arc targets {target!r}, which is no node in filters.plan")
    return Plan(nodes, arcs)


def load_config(workspace: Path) -> Config:
    """The settings in the folder. Nothing there yet is a new search, not an error."""
    path = workspace / CONFIG_FILE
    if not path.is_file():
        return Config(workspace=workspace)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8-sig")) or {}
    except yaml.YAMLError as error:
        raise ConfigError(f"{path} is not valid YAML: {error}") from error
    if not isinstance(raw, dict):
        raise ConfigError(f"{path} must be a mapping of settings")

    filters = raw.get("filters") or {}
    if not isinstance(filters, dict):
        raise ConfigError("filters must be a mapping with include, exclude, locations, cities, countries and plan")
    return Config(
        workspace=workspace,
        goals=str(raw.get("goals") or ""),
        wants=_profile_text(raw.get("wants"), "wants"),
        avoid=_profile_text(raw.get("avoid"), "avoid"),
        database=DEFAULT_DATABASE if str(raw.get("database") or OLD_DATABASE) == OLD_DATABASE else str(raw["database"]),
        max_age_days=_days(raw.get("max_age_days", DEFAULT_MAX_AGE_DAYS), "max_age_days"),
        model=_model(raw.get("model"), DEFAULT_MODEL, "model"),
        quick_model=_model(raw.get("quick_model"), DEFAULT_QUICK_MODEL, "quick_model"),
        decision_model=_model(raw.get("decision_model"), DEFAULT_DECISION_MODEL, "decision_model"),
        api_base=_bases(raw.get("api_base")),
        vision=_vision(raw.get("vision")),
        max_typed_chars=_typed(raw.get("max_typed_chars", DEFAULT_MAX_TYPED_CHARS)),
        typing_wpm=_wpm(raw.get("typing_wpm", DEFAULT_TYPING_WPM)),
        short_typing_wpm=_wpm(raw.get("short_typing_wpm", DEFAULT_SHORT_TYPING_WPM), "short_typing_wpm", MAX_SHORT_TYPING_WPM, "typing_wpm"),
        max_form_turns=_whole(raw.get("max_form_turns", DEFAULT_MAX_FORM_TURNS), "max_form_turns", 5, 500),
        max_form_tokens=_whole(raw.get("max_form_tokens", DEFAULT_MAX_FORM_TOKENS), "max_form_tokens", 20_000, 20_000_000),
        max_cost_per_application=_dollars(raw.get("max_cost_per_application", DEFAULT_MAX_COST_PER_APPLICATION), "max_cost_per_application"),
        daily_budget=_dollars(raw.get("daily_budget", DEFAULT_DAILY_BUDGET), "daily_budget"),
        walled_sites=_walled(raw.get("walled_sites")),
        max_browsers=_browsers(raw.get("max_browsers", DEFAULT_MAX_BROWSERS)),
        max_per_site=_per_site(raw.get("max_per_site", DEFAULT_MAX_PER_SITE)),
        max_per_company=_whole(raw.get("max_per_company", DEFAULT_MAX_PER_COMPANY), "max_per_company", 0, 1000),
        review_minutes=_review(raw.get("review_minutes", DEFAULT_REVIEW_MINUTES)),
        auto_approve=_flag(raw.get("auto_approve", False), "auto_approve"),
        headless=_flag(raw.get("headless", False), "headless"),
        verified_only=_flag(raw.get("verified_only", False), "verified_only"),
        accept_site_terms=_flag(raw.get("accept_site_terms", False), "accept_site_terms"),
        tailor_every_application=_flag(raw.get("tailor_every_application", False), "tailor_every_application"),
        level=_level(raw.get("level")),
        experience_years=_experience(raw.get("experience_years")),
        years_allowance=_whole(raw.get("years_allowance", YEARS_ALLOWANCE), "years_allowance", 0, 20),
        min_salary=_salary(raw.get("min_salary")),
        avoid_clearance=_flag(raw.get("avoid_clearance", False), "avoid_clearance"),
        exclude_job_types=_job_types(raw.get("exclude_job_types")),
        strict_answers=_flag(raw.get("strict_answers", True), "strict_answers"),
        filters=Filters(
            _words(filters.get("include"), "filters.include"),
            _words(filters.get("exclude"), "filters.exclude"),
            _words(filters.get("locations"), "filters.locations"),
            _words(filters.get("cities"), "filters.cities"),
            _words(filters.get("countries"), "filters.countries"),
            _plan(filters.get("plan")),
            _remote(filters.get("remote")),
        ),
    )
