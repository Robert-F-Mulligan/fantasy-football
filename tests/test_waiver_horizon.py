from unittest.mock import Mock

import pandas as pd
import pytest

from fantasyfootball.waivers.horizon import WaiverHorizonEvaluator


def inputs():
    roster = pd.DataFrame([
        dict(player_id="rb", sleeper_id="rb", player_name="RB", pos="RB"),
        dict(player_id="wr", sleeper_id="wr", player_name="WR", pos="WR"),
        dict(player_id="bench", sleeper_id="bench", player_name="Bench", pos="WR"),
    ]).assign(starter_slot="", is_reserve=False, is_taxi=False)
    available = roster.iloc[[2]].assign(player_id="new", sleeper_id="new", player_name="New")
    details = {pid: dict(team="NE", status="Active", injury_status=None)
        for pid in ["rb", "wr", "bench", "new"]}
    games = pd.DataFrame([
        dict(season=2026, week=w, game_type="REG", game_id=str(w), home_team="NE",
            away_team="BUF", gameday=f"2026-12-{day}", gametime="13:00")
        for w, day in [(14, 6), (15, 13), (16, 20), (17, 27)]
    ])
    pairs = pd.DataFrame([dict(add_player_id="new", drop_player_id="bench", net_gain=0.0),
                          dict(add_player_id="new", drop_player_id="wr", net_gain=-3.0)])
    model = Mock()
    def predict(*, fixtures):
        return fixtures.assign(projected_points=fixtures.player_id.map(
            {"rb": 10.0, "wr": 12.0, "bench": 8.0, "new": 9.0}), history_games=8)
    model.predict.side_effect = predict
    return pairs, roster, available, details, games, model, {"RB1": ["RB"], "FLEX1": ["RB", "WR", "TE"]}


def evaluate(args, week=14):
    return WaiverHorizonEvaluator().evaluate(*args, season=2026, week=week,
        as_of="2026-12-01T18:00:00Z")


def test_future_drop_cost_and_flex_count_each_player_once():
    result = evaluate(inputs()).set_index("drop_player_id")
    assert result.loc["bench", "future_gain"] == 0
    assert result.loc["wr", "future_gain"] == -9
    assert result.future_weeks.eq("15, 16, 17").all()
    assert result.loc["wr", "horizon_gain"] == -12
    assert result.loc["wr", "net_gain"] == -3  # Current-week lock-aware result preserved.


def test_current_out_does_not_become_future_zero():
    args = list(inputs())
    args[3]["wr"]["injury_status"] = "Out"
    result = evaluate(args)
    assert result.future_gain.isna().all()
    assert result.future_value_status.eq("unknown").all()


def test_known_bye_reduces_future_value():
    args = list(inputs())
    args[3]["new"]["team"] = "BUF"
    args[4].loc[args[4].week.eq(15), "away_team"] = "NYJ"
    result = evaluate(args).set_index("drop_player_id")
    # Drop WR: bench scores 8 in bye week, pickup 9 in the two later weeks.
    assert result.loc["wr", "future_gain"] == -10


def test_weak_candidate_withholds_value():
    args = list(inputs())
    original = args[5].predict.side_effect
    args[5].predict.side_effect = lambda **kw: original(**kw).assign(history_games=1)
    assert evaluate(args).future_gain.isna().all()


def test_last_week_has_no_future_values_or_model_calls():
    args = inputs()
    result = evaluate(args, week=17)
    assert result.future_value_status.eq("no_later_weeks").all()
    args[5].predict.assert_not_called()


def test_duplicate_identity_rejected():
    args = list(inputs())
    args[2] = pd.concat([args[2], args[2]])
    with pytest.raises(ValueError, match="unique"):
        evaluate(args)


@pytest.mark.parametrize("superflex", [False, True])
def test_unknown_qb_cancels_only_when_slots_are_independent(superflex):
    args = list(inputs())
    qb = args[1].iloc[[0]].assign(player_id="qb", sleeper_id="qb", pos="QB")
    args[1] = pd.concat([args[1], qb], ignore_index=True)
    args[3]["qb"] = dict(team="NE", status="Active", injury_status="Out")
    args[6]["QB1"] = ["QB"]
    if superflex:
        args[6]["FLEX1"] = ["QB", "RB", "WR", "TE"]
    result = evaluate(args)
    if superflex:
        assert result.future_gain.isna().all()
    else:
        assert result.set_index("drop_player_id").loc["wr", "future_gain"] == -9
