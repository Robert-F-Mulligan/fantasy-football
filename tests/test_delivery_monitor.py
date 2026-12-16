from datetime import datetime, timezone
from unittest.mock import Mock

import pandas as pd
import pytest

from fantasyfootball.reports.delivery_monitor import monitor
from fantasyfootball.reports.reporting import delivery_key


def schedule():
    return pd.DataFrame([dict(season=2026, week=15, game_type="REG",
        gameday="2026-12-17", gametime="20:15")])


def check(ledger, mailer, *, send=True, now=None):
    return monitor(ledger, mailer, "test@example.com", "synthetic", 2026, schedule(),
        now or datetime(2026, 12, 15, 23, 17, tzinfo=timezone.utc), send=send)


def test_accepted_delivery_does_not_alert_or_reserve():
    ledger, mailer = Mock(), Mock()
    ledger.get.return_value = ({"status": "sent"}, "sha")
    assert check(ledger, mailer) == "accepted"
    ledger.put.assert_not_called()
    ledger.ensure_branch.assert_not_called()
    mailer.send.assert_not_called()


@pytest.mark.parametrize("status", [None, "pending", "unexpected"])
def test_missing_or_ambiguous_report_gets_distinct_deduplicated_alert(status):
    ledger, mailer = Mock(), Mock()
    report = None if status is None else {"status": status}
    ledger.get.side_effect = [(report, None), (None, None)]
    assert check(ledger, mailer) == "sent"
    report_key = ledger.get.call_args_list[0].args[0]
    alert_key = ledger.get.call_args_list[1].args[0]
    assert report_key != alert_key
    assert mailer.send.call_count == 1
    text = mailer.send.call_args.args[2]
    assert ("might already" in text) == (status is not None)
    ledger.get.side_effect = [(report, None), ({"status": "sent"}, "sha")]
    assert check(ledger, mailer) == "already_sent"
    assert mailer.send.call_count == 1


def test_manual_check_never_writes_or_sends():
    ledger, mailer = Mock(), Mock()
    ledger.get.return_value = (None, None)
    assert check(ledger, mailer, send=False) == "missing"
    ledger.put.assert_not_called()
    mailer.send.assert_not_called()


def test_late_alert_is_blocked_before_ledger_or_smtp():
    ledger, mailer = Mock(), Mock()
    with pytest.raises(ValueError, match="outside Tuesday"):
        check(ledger, mailer, now=datetime(2026, 12, 16, 12, tzinfo=timezone.utc))
    ledger.get.assert_not_called()
    mailer.send.assert_not_called()


def test_read_failure_does_not_claim_report_missing():
    ledger, mailer = Mock(), Mock()
    ledger.get.side_effect = RuntimeError("unreachable")
    with pytest.raises(RuntimeError):
        check(ledger, mailer)
    mailer.send.assert_not_called()


def test_legacy_delivery_keys_are_preserved():
    from hashlib import sha256
    assert delivery_key("TEST@example.com", "synthetic", 2026, 15) == sha256(
        b"test@example.com:synthetic:2026:15").hexdigest()
    assert delivery_key("test@example.com", "synthetic", 2026, 15, "waivers") == sha256(
        b"test@example.com:synthetic:2026:15:waivers").hexdigest()


def test_summer_window_uses_eastern_dst():
    ledger, mailer = Mock(), Mock()
    ledger.get.return_value = (None, None)
    # No upcoming games in this fixture: an in-window summer run is an offseason skip.
    assert check(ledger, mailer, now=datetime(2026, 7, 7, 22, 17, tzinfo=timezone.utc)) == "offseason"
    ledger.get.assert_not_called()
    mailer.send.assert_not_called()


@pytest.mark.parametrize("status,skip", [
    ("accepted", "true"), ("offseason", "true"), ("missing", "false"), ("uncertain", None),
])
def test_scheduled_preflight(status, skip, monkeypatch, tmp_path):
    from fantasyfootball.reports import delivery_monitor as module
    monkeypatch.setattr("sys.argv", ["monitor", "--preflight"])
    output = tmp_path / "result"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    for key in ["GITHUB_REPOSITORY", "GH_TOKEN", "REPORT_EMAIL_TO", "FF_LEAGUE_ID", "FF_SEASON"]:
        monkeypatch.setenv(key, "2026")
    monkeypatch.setattr(module.requests, "get", Mock(return_value=Mock(text="week\n15")))
    monkeypatch.setattr(module, "monitor", Mock(return_value=status))
    if skip is None:
        with pytest.raises(RuntimeError, match="Unresolved"):
            module.main()
        assert not output.exists()
    else:
        module.main()
        assert output.read_text().strip() == "skip=" + skip
    assert module.monitor.call_args.kwargs["send"] is False
