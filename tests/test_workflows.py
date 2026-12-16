from pathlib import Path

import pytest
import yaml


@pytest.mark.parametrize("filename", ["tests.yml", "weekly-report.yml", "waiver-delivery-monitor.yml"])
def test_workflows_parse_and_run_steps_are_strings(filename):
    path = Path(__file__).resolve().parents[1] / ".github/workflows" / filename
    workflow = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    assert workflow["on"]
    for job in workflow["jobs"].values():
        for step in job["steps"]:
            if "run" in step:
                assert isinstance(step["run"], str)
    if filename == "weekly-report.yml":
        assert workflow["on"]["schedule"][0]["timezone"] == "America/New_York"


def test_separate_tuesday_waivers_and_wednesday_lineups():
    path = Path(__file__).resolve().parents[1] / ".github/workflows/weekly-report.yml"
    workflow = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    assert {entry["cron"] for entry in workflow["on"]["schedule"]} == {
        "0 10 * * 2",
        "17 * * * 2",
        "0 10 * * 3",
    }
    assert all(
        entry.get("timezone", "UTC") == ("UTC" if entry["cron"] == "17 * * * 2" else "America/New_York")
        for entry in workflow["on"]["schedule"]
    )
    assert (
        "github.event.schedule == '0 10 * * 2'"
        in workflow["jobs"]["report"]["strategy"]["matrix"]["report_type"]
    )
    assert '--report-type "$REPORT_TYPE"' in next(
        s["run"]
        for s in workflow["jobs"]["report"]["steps"]
        if s.get("name") == "Refresh data and prepare report"
    )

    assert workflow["jobs"]["report"]["strategy"]["max-parallel"] == "1"
    route = workflow["jobs"]["report"]["strategy"]["matrix"]["report_type"]
    assert "github.event.schedule == '17 * * * 2' && '[\"waivers\"]'" in route
    assert "github.event.schedule == '0 10 * * 2' && '[\"trades\"]'" in route
    assert '["waivers","trades"]' not in route
    assert "trades" in workflow["on"]["workflow_dispatch"]["inputs"]["report_type"]["options"]


def test_monitor_is_separate_and_manual_runs_cannot_send():
    path = Path(__file__).resolve().parents[1] / ".github/workflows/waiver-delivery-monitor.yml"
    workflow = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    assert workflow["on"]["schedule"] == [{"cron": "47 1-23/2 * * 2"}, {"cron": "47 0,1 * * 3"}]
    assert workflow["concurrency"]["group"] == "waiver-delivery-monitor"
    command = workflow["jobs"]["monitor"]["steps"][-1]["run"]
    assert 'if [ "$EVENT_NAME" = "schedule" ]' in command
    assert command.count("--send") == 1

@pytest.mark.parametrize("instant,report,alert", [
    ("2026-12-15T17:59:00+00:00", False, False),
    ("2026-12-15T18:17:00+00:00", True, False),
    ("2026-07-07T17:17:00+00:00", True, False),
    ("2026-12-15T23:47:00+00:00", True, True),
    ("2026-12-16T01:47:00+00:00", False, True),
    ("2026-12-16T08:32:17+00:00", False, False),
])
def test_workflow_gates_use_actual_runner_time(instant, report, alert, tmp_path, monkeypatch):
    from datetime import datetime
    from unittest.mock import patch

    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    monkeypatch.setenv("WAIVER_TICK", "true")
    for filename, job, expected in [
        ("weekly-report.yml", "window", report),
        ("waiver-delivery-monitor.yml", "monitor", alert),
    ]:
        path = Path(__file__).resolve().parents[1] / ".github/workflows" / filename
        workflow = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        command = workflow["jobs"][job]["steps"][0]["run"]
        script = "\n".join(command.strip().splitlines()[1:-1])
        output = tmp_path / job
        monkeypatch.setenv("GITHUB_OUTPUT", str(output))
        with patch("datetime.datetime") as clock:
            clock.now.side_effect = lambda tz: datetime.fromisoformat(instant).astimezone(tz)
            exec(script, {})
        assert output.read_text().strip() == f"ready={str(expected).lower()}"
