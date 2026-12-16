"""Conditional future lineup value for existing, legal add/drop scenarios."""

import pandas as pd

from fantasyfootball.lineups.weekly import WeeklyLineupPlanner
from fantasyfootball.trading.value import RestOfSeasonValue


class WaiverHorizonEvaluator:
    """Optimize distinct players into roster slots, including FLEX, each future week.

    These are conditional forecasts, not medical return dates or a guarantee of
    waiver access. Injured players with an unknown return date withhold totals.
    Current-week eligibility and exact locks belong to AddDropEvaluator.
    """

    def evaluate(self, pairs, roster, available, details, schedule, model, slots,
                 *, season, week, as_of):
        weeks = list(range(week + 1, min(week + 3, 17) + 1))
        result = pairs.copy()
        result["future_gain"] = float("nan")
        result["horizon_gain"] = float("nan")
        result["future_weeks"] = ", ".join(map(str, weeks))
        result["future_value_status"] = "no_later_weeks" if not weeks else "unknown"
        if pairs.empty or not weeks:
            return result
        own = roster.loc[roster.pos.isin(["QB", "RB", "WR", "TE"])].copy()
        for flag in ("is_reserve", "is_taxi"):
            if not own[flag].isin([True, False]).all():
                raise ValueError("Explicit reserve/taxi flags required")
        own = own.loc[~own.is_reserve & ~own.is_taxi]
        added = available.loc[available.player_id.isin(pairs.add_player_id)].copy()
        players = pd.concat([own, added], ignore_index=True)
        if players.player_id.isna().any() or players.player_id.duplicated().any():
            raise ValueError("Future valuation requires unique canonical IDs")
        # Unchanged, disconnected slot groups cancel from the difference. An
        # unknown backup QB must not invalidate an RB/FLEX comparison, but a
        # superflex slot connects QB back into the affected group.
        changed_ids = set(pairs.add_player_id) | set(pairs.drop_player_id)
        affected = set(players.loc[players.player_id.isin(changed_ids), "pos"])
        while True:
            expanded = affected | {
                pos for accepted in slots.values() if affected.intersection(accepted)
                for pos in accepted
            }
            if expanded == affected:
                break
            affected = expanded
        slots = {slot: accepted for slot, accepted in slots.items()
                 if affected.intersection(accepted)}
        own = own.loc[own.pos.isin(affected)]
        players = players.loc[players.pos.isin(affected)].copy()
        # Future lineup placement is free; this week's locks remain in net_gain.
        players["starter_slot"] = ""
        planner = WeeklyLineupPlanner()
        frames = []
        for future in weeks:
            context = planner.availability(
                players, details, schedule, season=season, week=future, as_of=as_of,
            )
            fixtures = context.loc[context.availability.eq("eligible"),
                ["player_id", "player_name", "pos", "season", "week", "opp"]]
            predicted = model.predict(fixtures=fixtures) if not fixtures.empty else pd.DataFrame(
                columns=["player_id", "projected_points", "history_games"]
            )
            frame = context[["player_id", "week", "availability", "injury_status"]].merge(
                predicted[["player_id", "projected_points", "history_games"]],
                on="player_id", how="left", validate="one_to_one",
            )
            frame["status"] = frame.availability.map({
                "eligible": "projected", "no_scheduled_game": "bye",
            }).fillna("unknown")
            # No forecasted recovery date: never encode current Out/IR as future zero.
            weak = frame.projected_points.isna() | frame.history_games.isna() | frame.history_games.lt(4)
            frame.loc[frame.status.eq("projected") & weak, "status"] = "unknown"
            frames.append(frame)
        projections = pd.concat(frames, ignore_index=True)
        empty_players = players.iloc[:0]
        value = RestOfSeasonValue(
            players, projections, empty_players, projections.iloc[:0],
            players[["player_id"]].assign(probability=1.0), slots, weeks, samples=1,
        )
        baseline_ids = set(own.player_id)
        baseline = value.total(baseline_ids)
        if baseline is None:
            return result
        for index, pair in result.iterrows():
            if pair.drop_player_id not in baseline_ids or pair.add_player_id not in set(added.player_id):
                raise ValueError("Pair does not match roster and available pool")
            after = value.total((baseline_ids - {pair.drop_player_id}) | {pair.add_player_id})
            if after is not None:
                result.loc[index, "future_gain"] = after - baseline
                result.loc[index, "future_value_status"] = "conditional"
                result.loc[index, "horizon_gain"] = pair.net_gain + after - baseline
        return result.sort_values(
            ["horizon_gain", "net_gain", "add_player_id", "drop_player_id"],
            ascending=[False, False, True, True], na_position="last", kind="stable",
        ).reset_index(drop=True)
