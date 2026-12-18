"""Places typed as US states, the remote choice, and a plan whose model wrote a rule with no condition."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest
import yaml

from aihawk.config import Config, ConfigError, Filters, load_config, remote_countries, with_states
from aihawk.profile import save_setting
from fakes import publish
from test_jobs import found


def test_a_rule_with_neither_condition_is_dropped_and_the_plan_still_loads(tmp_path: Path) -> None:
    (tmp_path / "aihawk.yaml").write_text(
        "filters:\n  plan:\n    nodes: [{id: role, forms: [{text: Engineer}]}]\n"
        "    arcs: [{when: devops, unless: '', then: [{target: '*', multiplier: 0.5}]}, {when: '', unless: '', then: []}]\n",
        encoding="utf-8",
    )
    plan = load_config(tmp_path).filters.plan
    assert [arc.when for arc in plan.arcs] == ["devops"]


def test_places_can_be_changed_when_the_file_held_an_empty_rule(tmp_path: Path) -> None:
    (tmp_path / "aihawk.yaml").write_text(
        "filters:\n  locations: [Princeton]\n  plan:\n    nodes: [{id: role, forms: [{text: Engineer}]}]\n"
        "    arcs: [{when: '', unless: '', then: []}]\n",
        encoding="utf-8",
    )
    save_setting(Config(workspace=tmp_path), "places", "Princeton, NJ")
    filters = load_config(tmp_path).filters
    assert filters.locations == ("Princeton", "NJ", "New Jersey")
    # Places typed replace the CV's country: the search stays in them, not the whole country.
    assert filters.countries == ()


@pytest.mark.parametrize(
    ("typed", "places"),
    [
        (["NJ"], ["NJ", "New Jersey"]),
        (["nj"], ["nj", "New Jersey"]),
        (["New York"], ["New York", "NY"]),
        (["Princeton", "texas"], ["Princeton", "texas", "TX"]),
        (["NJ", "New Jersey"], ["NJ", "New Jersey"]),
        (["Toronto"], ["Toronto"]),
    ],
)
def test_a_us_state_brings_its_other_spelling(typed: list[str], places: list[str]) -> None:
    assert with_states(typed) == places


@pytest.mark.parametrize(
    ("places", "countries"),
    [(("Princeton", "NJ"), ("US",)), (("Austin", "Texas"), ("US",)), (("USA",), ("US",)), (("Toronto", "Ontario"), ())],
)
def test_remote_jobs_count_in_the_us_when_the_places_are_in_the_us(places: tuple[str, ...], countries: tuple[str, ...]) -> None:
    assert remote_countries(Filters(locations=places)) == countries


@pytest.mark.parametrize(("value", "remote"), [(None, "on"), ("only", "only"), ("OFF", "off"), (False, "off")])
def test_remote_is_read_from_the_settings(tmp_path: Path, value: object, remote: str) -> None:
    (tmp_path / "aihawk.yaml").write_text(yaml.safe_dump({} if value is None else {"filters": {"remote": value}}), encoding="utf-8")
    assert load_config(tmp_path).filters.remote == remote


def test_a_remote_choice_that_means_nothing_is_refused(tmp_path: Path) -> None:
    (tmp_path / "aihawk.yaml").write_text("filters:\n  remote: sometimes\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(tmp_path)


def postings(tmp_path: Path) -> str:
    connection = duckdb.connect()
    connection.execute(
        "CREATE TABLE t (key VARCHAR, url VARCHAR, title VARCHAR, company VARCHAR, location VARCHAR, country VARCHAR, remote BOOLEAN, description VARCHAR, posted_at VARCHAR)"
    )
    rows = [
        ("princeton", "Princeton, NJ", "US", False),
        ("state", "Newark, New Jersey", "US", False),
        ("texas", "Austin, TX", "US", False),
        ("us-remote", "Remote", "US", True),
        ("us-remote-named", "Remote - US", "US", True),
        ("open-remote", "Anywhere", None, True),
        ("uk-remote", "Remote, UK", "GB", True),
        ("georgia-country", "Tbilisi, Georgia", "GE", False),
    ]
    connection.executemany("INSERT INTO t VALUES (?, 'https://a.example/', 'Engineer', ?, ?, ?, ?, 'd', NULL)", [(row[0], *row) for row in rows])
    return publish(connection, tmp_path, 4)


def search_for(tmp_path: Path, remote: str) -> set[str]:
    filters = Filters(include=("Engineer",), locations=tuple(with_states(["Princeton", "NJ"])), remote=remote)
    return {job.id for job in found(postings(tmp_path), filters, 60, tmp_path)}


def test_remote_on_finds_the_places_and_the_remote_jobs_of_the_country(tmp_path: Path) -> None:
    assert search_for(tmp_path, "on") == {"princeton", "state", "us-remote", "us-remote-named", "open-remote"}


def test_remote_only_finds_remote_jobs_alone(tmp_path: Path) -> None:
    assert search_for(tmp_path, "only") == {"us-remote", "us-remote-named", "open-remote"}


def test_remote_off_leaves_every_remote_job_out(tmp_path: Path) -> None:
    assert search_for(tmp_path, "off") == {"princeton", "state"}


def test_the_remote_choice_is_saved_with_the_filters(tmp_path: Path) -> None:
    save_setting(Config(workspace=tmp_path), "remote", "only")
    assert load_config(tmp_path).filters.remote == "only"
