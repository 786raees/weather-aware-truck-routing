"""`manage.py export_api_fixtures`: the frontend fixtures are the pipeline's real output."""

import json
from pathlib import Path

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from tests.api import scenarios
from truckwx.api import serializers
from truckwx.api.management.commands.export_api_fixtures import OUT_DIR
from truckwx.domain import thresholds


@pytest.fixture
def only_reference(monkeypatch: pytest.MonkeyPatch) -> None:
    """One scenario is enough to see the command work, and keeps the test quick."""
    monkeypatch.setattr(scenarios, "SCENARIOS", {"reference": scenarios.SCENARIOS["reference"]})


def test_the_committed_fixtures_match_the_pipeline() -> None:
    assert sorted(path.stem for path in OUT_DIR.glob("*.json")) == sorted(scenarios.SCENARIOS)

    call_command("export_api_fixtures", "--check")  # raises CommandError on any difference


@pytest.mark.usefixtures("only_reference")
def test_a_change_to_the_pipeline_fails_the_check(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(serializers, "WEATHER_ATTRIBUTION", "Weather data by someone else")

    with pytest.raises(CommandError, match=r"Out of date: reference\.json"):
        call_command("export_api_fixtures", "--check")


@pytest.mark.usefixtures("only_reference")
def test_written_fixtures_pass_the_check_until_one_is_edited(tmp_path: Path) -> None:
    with pytest.raises(CommandError, match=r"Out of date: reference\.json"):
        call_command("export_api_fixtures", "--check", "--out", str(tmp_path))  # none yet

    call_command("export_api_fixtures", "--out", str(tmp_path))
    written = tmp_path / "reference.json"
    assert written.read_bytes() == (OUT_DIR / "reference.json").read_bytes()
    call_command("export_api_fixtures", "--check", "--out", str(tmp_path))

    edited = written.read_text(encoding="utf-8").replace('"LOW"', '"MODERATE"', 1)
    written.write_text(edited, encoding="utf-8")
    with pytest.raises(CommandError, match=r"Out of date: reference\.json"):
        call_command("export_api_fixtures", "--check", "--out", str(tmp_path))


@pytest.mark.usefixtures("only_reference")
def test_places_and_limits_come_from_the_api(tmp_path: Path) -> None:
    limits = tmp_path / "limits.json"
    call_command("export_api_fixtures", "--out", str(tmp_path), "--limits", str(limits))

    dall = json.loads((tmp_path / "places" / "dall.json").read_text(encoding="utf-8"))
    assert dall["results"][0]["label"] == "Dallas, TX, USA"
    assert dall["results"][0]["timezone"] == "America/Chicago"
    assert json.loads(limits.read_text(encoding="utf-8")) == {
        "load_min_lb": thresholds.LOAD_MIN_LB,
        "load_max_lb": thresholds.LOAD_MAX_LB,
        "intervals_mi": list(thresholds.CHECKPOINT_INTERVALS_MI),
        "default_interval_mi": thresholds.DEFAULT_INTERVAL_MI,
        "same_place_mi": serializers.SAME_PLACE_MI,
        "departure_earliest_s": serializers.DEPARTURE_EARLIEST.total_seconds(),
        "departure_latest_s": serializers.DEPARTURE_LATEST.total_seconds(),
        "place_query_min_chars": 3,
        "place_query_max_chars": 100,
    }
