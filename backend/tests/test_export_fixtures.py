"""`manage.py export_api_fixtures`: the frontend fixtures are the pipeline's real output."""

from pathlib import Path

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from tests.api import scenarios
from truckwx.api import serializers
from truckwx.api.management.commands.export_api_fixtures import OUT_DIR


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
