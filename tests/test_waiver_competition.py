import json
from types import SimpleNamespace

import pandas as pd
import pytest
import requests

from fantasyfootball.reports.waivers import render_waivers
from fantasyfootball.waivers import competition as market


def test_score_inference_and_confirmed_results_take_precedence():
    settings = dict(playoff_week_start=15, playoff_round_type=0, playoff_seed_type=0)
    bracket = [
        dict(m=1, r=1, t1=1, t2=2),
        dict(m=2, r=1, t1=3, t2=4, w=4),
        dict(m=3, r=2, t1=5, t2_from={"w": 1}),
        dict(m=4, r=2, t1=6, t2_from={"w": 2}),
        dict(m=5, r=2, p=5, t1=2, t2=3),
    ]
    assert market.playoff_field(settings, 16, bracket, {1: 101, 2: 100}, 5, True) == (
        {1, 4, 5, 6}, 1, True
    )
    assert market.playoff_field(settings, 15, bracket, {}, 5, True)[0] == set(range(1, 7))
    with pytest.raises(ValueError):
        market.playoff_field(settings, 16, bracket, {1: 100, 2: 100}, 5, True)
    bracket[0]["w"] = 2
    assert market.playoff_field(settings, 16, bracket, {}, 5, True) == ({2, 4, 5, 6}, 2, False)


def test_claim_history_omits_invalid_and_pending_claims():
    def tx(key, status, note="", bid=0):
        return dict(transaction_id=key, type="waiver", status=status,
                    adds={"player": 1}, settings={"waiver_bid": bid}, metadata={"notes": note})
    assert market.bid_history([
        tx("a", "complete"), tx("a", "complete"), tx("b", "pending", bid=90),
        tx("c", "failed", "Too many players", 20),
        tx("d", "failed", "This player was claimed by another owner.", 7),
    ]) == {1: [0, 7]}


def test_price_accounts_for_priority_budget_and_sample_size():
    policy = SimpleNamespace(remaining=20, minimum=0)
    row = dict(risk="High", balance=18, ahead=True, paid=[8, 8])
    assert market.price([row], policy, 15) == 9
    assert market.price([dict(row, ahead=False)], policy, 15) == 8
    assert market.price([row], policy, 3) == 3
    assert market.price([dict(row, paid=[8])], policy, 15) is None
    policy.remaining = 2
    assert market.price([row], policy, 15) == 2


def test_risk_accounts_for_roster_need_and_excludes_eliminated_teams():
    rosters = [dict(roster_id=i, owner_id=str(i), players=[str(i)],
                    settings=dict(waiver_position=i, waiver_budget_used=4)) for i in (1, 2, 3)]
    players = {str(i): dict(position="RB", status="Active") for i in (1, 2, 3)}
    rows = market.competitors(rosters, [], players, {1: [3, 4]}, {1, 2}, 2, 1, "RB",
                              dict(waiver_budget=100, required=2))
    assert len(rows) == 1 and rows[0]["risk"] == "High"
    assert rows[0]["opponent"] and rows[0]["ahead"] and rows[0]["balance"] == 96


def test_cash_insurance_is_conditional_and_escaped(monkeypatch, tmp_path):
    rival = dict(name="<Rival>", risk="Moderate", healthy=2, injured=1, balance=80,
                 priority=1, ahead=True, claims=2, high=15, paid=[7, 15], opponent=True)
    monkeypatch.setattr(market, "market_snapshot", lambda *a: dict(
        groups={"RB": [rival]}, inferred=True, playoffs=True, rb_median=11, sample_size=2))
    policy = SimpleNamespace(remaining=78, minimum=0, total=100)
    player = dict(team="SEA", position="RB", status="Active", depth_chart_position="RB")
    details = {"a": dict(player, depth_chart_order=1, injury_status="Out", full_name="Starter"),
               "b": dict(player, depth_chart_order=2)}
    roster = pd.DataFrame([dict(pos="RB", sleeper_id="a")])
    history = pd.DataFrame([dict(season=2026, week=15, player_id="x", rushing_att=9, receiving_tgt=4)])
    row = dict(player_id="x", player_name="Backup", team="SEA", pos="RB", sleeper_id="b",
               history_games=8, faab_low=0, faab_high=0, lineup_gain=0, category="RB",
               rank=6, projected_points=6, opp="LA")
    def evaluate():
        records = [row.copy()]
        result = market.apply_market(records, policy, {"season": 2026}, 16, details, roster, history)
        return records, result
    records, result = evaluate()
    assert records[0]["market_bid"] == 11 and records[0]["faab_high"] == 11
    pd.DataFrame(records).to_csv(tmp_path / "waivers.csv", index=False)
    (tmp_path / "waiver-report.json").write_text(json.dumps(dict(categories=["RB"], competition=result)))
    html, plain = render_waivers(tmp_path)
    assert "&lt;Rival&gt;" in html and "<Rival>" in plain
    for body in [html, plain]:
        assert "$11 median" in body and "projected" in body and "Starter" in body
    details["a"]["injury_status"] = "Questionable"
    assert "market_bid" not in evaluate()[0][0]
    details["a"]["injury_status"] = "Out"
    history["week"] = 16
    assert "market_bid" not in evaluate()[0][0]


def test_provider_failure_preserves_existing_advice(monkeypatch):
    def fail(*args):
        raise requests.Timeout()
    monkeypatch.setattr(market, "market_snapshot", fail)
    rows = [{"faab_high": 3}]
    assert market.apply_market(rows, None, {}, 16, {}, None, None)["status"] == "unavailable"
    assert rows == [{"faab_high": 3}]
