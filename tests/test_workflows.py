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
        "17 13,15,17 * * 2",
        "0 10 * * 3",
    }
    assert all(
        entry["timezone"] == "America/New_York" for entry in workflow["on"]["schedule"]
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
    assert "github.event.schedule == '17 13,15,17 * * 2' && '[\"waivers\"]'" in route
    assert "github.event.schedule == '0 10 * * 2' && '[\"trades\"]'" in route
    assert '["waivers","trades"]' not in route
    assert "trades" in workflow["on"]["workflow_dispatch"]["inputs"]["report_type"]["options"]


def test_monitor_is_separate_and_manual_runs_cannot_send():
    path = Path(__file__).resolve().parents[1] / ".github/workflows/waiver-delivery-monitor.yml"
    workflow = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    assert workflow["on"]["schedule"] == [{"cron": "17,47 18 * * 2", "timezone": "America/New_York"}]
    assert workflow["concurrency"]["group"] == "waiver-delivery-monitor"
    command = workflow["jobs"]["monitor"]["steps"][-1]["run"]
    assert 'if [ "$EVENT_NAME" = "schedule" ]' in command
    assert command.count("--send") == 1
