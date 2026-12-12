"""The names the server gives what it sends to a watch are the app's, word for word, in every language."""

import json
import pathlib
import string
import typing
from datetime import date

import pytest

import core.i18n as core_i18n
import modules.training_status.contracts as ts_contracts
import modules.training_status.planned_run_utils as ts_planned_run_utils
import modules.training_status.schema as ts_schema
from modules.training_status import strength

_SITE_LOCALES = pathlib.Path(__file__).resolve().parents[3] / "frontend" / "src" / "i18n" / "locales"
_SERVER_LOCALES = pathlib.Path(core_i18n.__file__).parent / "locales"
_SESSION_TYPES = typing.get_args(ts_schema.SuggestedSession.model_fields["type"].annotation)
_KEYS = {f"titles.{name}" for name in (*_SESSION_TYPES, "easy", "long", "quality")}
_STRENGTH_KEYS = {
    "strength.titles.a",
    "strength.titles.b",
    "strength.per_side",
    "strength.about_reps",
    "strength.reserve",
    "strength.hold",
}
_STRENGTH_FIELDS = {"strength.about_reps": {"n"}, "strength.reserve": {"n"}, "strength.hold": {"seconds"}}


def _server(locale: str) -> dict[str, str]:
    return json.loads((_SERVER_LOCALES / locale / "training_status.json").read_text(encoding="utf-8"))


def _run_titles(locale: str) -> dict[str, str]:
    return {key: title for key, title in _server(locale).items() if key.startswith("titles.")}


def _strength_texts(locale: str) -> dict[str, str]:
    return {key: text for key, text in _server(locale).items() if key.startswith("strength.")}


def _site_catalog(locale: str) -> dict:
    return json.loads((_SITE_LOCALES / locale / "trainingStatus.json").read_text(encoding="utf-8"))


def _site(locale: str) -> dict[str, str]:
    return _site_catalog(locale)["today"]["titles"]


def _fields(text: str) -> set[str]:
    return {field for _, field, _, _ in string.Formatter().parse(text) if field is not None}


@pytest.mark.parametrize("locale", sorted(core_i18n.SUPPORTED_LOCALES))
def test_each_title_is_the_app_s_own(locale):
    site = _site(locale)

    assert {key: site[key.removeprefix("titles.")] for key in _run_titles(locale)} == _run_titles(locale)


@pytest.mark.parametrize("locale", sorted(core_i18n.SUPPORTED_LOCALES))
def test_every_language_titles_each_kind_of_run_sent(locale):
    assert set(_run_titles(locale)) == _KEYS


@pytest.mark.parametrize("locale", sorted(core_i18n.SUPPORTED_LOCALES))
def test_every_server_text_is_a_run_title_a_strength_text_or_the_page_title(locale):
    assert set(_server(locale)) == _KEYS | _STRENGTH_KEYS | {"title"}


@pytest.mark.parametrize("locale", sorted(core_i18n.SUPPORTED_LOCALES))
def test_the_page_title_is_the_app_s_own_and_fills_in_nothing(locale):
    title = _server(locale)["title"]

    assert title == _site_catalog(locale)["title"]
    assert not _fields(title)


@pytest.mark.parametrize("locale", sorted(core_i18n.SUPPORTED_LOCALES))
def test_a_title_holds_only_what_the_server_fills_in(locale):
    for title in _run_titles(locale).values():
        assert _fields(title) <= {"reps", "rep"}, title
        # vue-i18n reads these, str.format does not
        assert "@" not in title and "|" not in title, title


@pytest.mark.parametrize("locale", sorted(core_i18n.SUPPORTED_LOCALES))
def test_every_title_fits_the_name_of_a_planned_run(locale):
    longest = max((ts_planned_run_utils.duration(seconds) for seconds in range(1, 4 * 3600)), key=len)

    for title in _run_titles(locale).values():
        name = title.format(reps="99", rep=longest)
        ts_contracts.PlannedRun(day=date(2026, 12, 2), kind="quality", name=name, steps=[])


@pytest.mark.parametrize("locale", sorted(core_i18n.SUPPORTED_LOCALES))
def test_each_strength_title_is_the_app_s_own(locale):
    site = _site_catalog(locale)["strength"]["titles"]

    assert {slot: _server(locale)[f"strength.titles.{slot}"] for slot in ("a", "b")} == site


@pytest.mark.parametrize("locale", sorted(core_i18n.SUPPORTED_LOCALES))
def test_each_strength_note_says_what_the_app_says(locale):
    site, server = _site_catalog(locale)["strength"], _strength_texts(locale)

    assert site["dose"]["repsPerSide"].endswith(" " + server["strength.per_side"])
    assert server["strength.hold"] == site["hold"]
    assert server["strength.reserve"] in [form.strip() for form in site["reserve"].split("|")]


@pytest.mark.parametrize(
    "locale",
    [
        locale
        for locale in sorted(core_i18n.SUPPORTED_LOCALES)
        if _run_titles(locale)["titles.easy"] != _run_titles("en")["titles.easy"]
    ],
)
def test_a_language_with_its_own_titles_writes_no_strength_note_in_english(locale):
    english = _strength_texts("en")
    notes = ("strength.per_side", "strength.about_reps", "strength.reserve", "strength.hold")

    assert [key for key in notes if _strength_texts(locale)[key] == english[key]] == []


def test_the_english_reserve_is_the_plural_the_watch_shows():
    assert _strength_texts("en")["strength.reserve"] == "keep {n} reps in reserve"


@pytest.mark.parametrize("locale", sorted(core_i18n.SUPPORTED_LOCALES))
def test_a_strength_text_holds_only_what_the_server_fills_in(locale):
    for key, text in _strength_texts(locale).items():
        assert _fields(text) == _STRENGTH_FIELDS.get(key, set()), text
        # vue-i18n reads these, str.format does not
        assert "@" not in text and "|" not in text, text


def test_the_reserve_is_never_one_rep_so_its_note_needs_only_the_plural():
    reserves = {row[2] for row in strength.DOSES} | {strength.LIGHT_MAIN[1]}

    assert min(reserves) > 1


@pytest.mark.parametrize("locale", sorted(core_i18n.SUPPORTED_LOCALES))
def test_every_strength_title_fits_the_name_of_a_planned_session(locale):
    for slot in ("a", "b"):
        name = _server(locale)[f"strength.titles.{slot}"]
        ts_contracts.PlannedStrength(day=date(2026, 12, 2), slot=slot, name=name, minutes=30, exercises=[])
