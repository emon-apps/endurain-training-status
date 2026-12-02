"""The titles the server names a watch run with are the app's, word for word, in every language."""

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

_SITE_LOCALES = pathlib.Path(__file__).resolve().parents[3] / "frontend" / "src" / "i18n" / "locales"
_SERVER_LOCALES = pathlib.Path(core_i18n.__file__).parent / "locales"
_SESSION_TYPES = typing.get_args(ts_schema.SuggestedSession.model_fields["type"].annotation)
_KEYS = {f"titles.{name}" for name in (*_SESSION_TYPES, "easy", "long", "quality")}


def _server(locale: str) -> dict[str, str]:
    return json.loads((_SERVER_LOCALES / locale / "training_status.json").read_text(encoding="utf-8"))


def _site(locale: str) -> dict[str, str]:
    catalog = json.loads((_SITE_LOCALES / locale / "trainingStatus.json").read_text(encoding="utf-8"))
    return catalog["today"]["titles"]


@pytest.mark.parametrize("locale", sorted(core_i18n.SUPPORTED_LOCALES))
def test_each_title_is_the_app_s_own(locale):
    site = _site(locale)

    assert {key: site[key.removeprefix("titles.")] for key in _server(locale)} == _server(locale)


@pytest.mark.parametrize("locale", sorted(core_i18n.SUPPORTED_LOCALES))
def test_every_language_titles_each_kind_of_run_sent(locale):
    assert set(_server(locale)) == _KEYS


@pytest.mark.parametrize("locale", sorted(core_i18n.SUPPORTED_LOCALES))
def test_a_title_holds_only_what_the_server_fills_in(locale):
    for title in _server(locale).values():
        fields = {field for _, field, _, _ in string.Formatter().parse(title) if field is not None}
        assert fields <= {"reps", "rep"}, title
        # vue-i18n reads these, str.format does not
        assert "@" not in title and "|" not in title, title


@pytest.mark.parametrize("locale", sorted(core_i18n.SUPPORTED_LOCALES))
def test_every_title_fits_the_name_of_a_planned_run(locale):
    longest = max((ts_planned_run_utils.duration(seconds) for seconds in range(1, 4 * 3600)), key=len)

    for title in _server(locale).values():
        name = title.format(reps="99", rep=longest)
        ts_contracts.PlannedRun(day=date(2026, 12, 2), kind="quality", name=name, steps=[])
