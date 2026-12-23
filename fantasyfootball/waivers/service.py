"""Available-player rankings with explicit, uncalibrated FAAB spending ranges."""

import json
import math
from importlib.resources import files

import pandas as pd

from fantasyfootball.data.sleeper import load_registry
from fantasyfootball.forecasting.specialists import specialist_context
from fantasyfootball.lineups.weekly import WeeklyLineupPlanner


class FaabPolicy:
    """Percent of original budget, capped by observed remaining funds; not auction prices."""

    def __init__(self, report):
        rules = files("fantasyfootball").joinpath("league-prizes.json")
        leagues = json.loads(rules.read_text(encoding="utf-8"))
        self.prizes = leagues.get(str(report.get("league_id")), {}).get(
            str(report.get("season")), {}
        )
        settings = report.get("waiver_settings", {})
        self.total = settings.get("waiver_budget")
        self.used = report.get("waiver_budget_used")
        self.minimum = settings.get("waiver_bid_min")
        self.remaining = None
        values = [self.total, self.used, self.minimum]
        if (
            settings.get("waiver_type") == 2
            and all(
                isinstance(v, (int, float))
                and not isinstance(v, bool)
                and math.isfinite(v)
                and v == int(v)
                for v in values
            )
            and self.total > 0
            and 0 <= self.used <= self.total
            and self.minimum >= 0
        ):
            self.remaining = int(self.total - self.used)

    def recommend(self, gain, *, kicker=False, uncertain=False):
        if self.remaining is None or pd.isna(gain):
            return None, None, "Budget or roster comparison unavailable"
        if self.prizes.get("faab_real_money") and gain <= 0:
            if self.minimum > 0:
                return None, None, "Pass on paid bid without projected lineup gain"
            return 0, 0, "Zero-dollar bid only without projected lineup gain"
        low, high = (
            (0, 1)
            if gain <= 0
            else ((1, 3) if gain < 2 else ((3, 7) if gain < 5 else (7, 15)))
        )
        if kicker or uncertain:
            low, high = min(low, 1), min(high, 3)
        if self.remaining < self.minimum:
            return None, None, "Remaining balance below minimum bid"
        return (
            min(
                self.remaining,
                max(int(self.minimum), math.floor(self.total * low / 100)),
            ),
            min(
                self.remaining,
                max(int(self.minimum), math.ceil(self.total * high / 100)),
            ),
            "Heuristic spending range; one-week value, not a winning-bid estimate",
        )


def candidates(registry, details, rosters, extra_owned=()):
    """Ownership is excluded by both provider and canonical ID, before modeling."""
    if rosters.sleeper_id.isna().any() or rosters.sleeper_id.duplicated().any():
        raise ValueError("Invalid league ownership snapshot")
    owned = set(rosters.sleeper_id.astype(str)) | {str(p) for p in extra_owned}
    owned_canonical = set(rosters.player_id.dropna().astype(str))
    aliases = registry.aliases.loc[registry.aliases.provider.eq("sleeper")]
    mapping = aliases.set_index("external_id").player_id.to_dict()
    rows = []
    for sid, info in details.items():
        sid = str(sid)
        pos = info.get("position")
        pid = mapping.get(sid)
        if (
            sid in owned
            or pid in owned_canonical
            or pos not in {"QB", "RB", "WR", "TE", "K", "DEF"}
        ):
            continue
        rows.append(
            {
                "sleeper_id": sid,
                "player_id": pid,
                "player_name": info.get("full_name") or sid,
                "pos": pos,
                "starter_slot": "",
                "is_reserve": False,
                "is_taxi": False,
            }
        )
    columns = [
        "sleeper_id",
        "player_id",
        "player_name",
        "pos",
        "starter_slot",
        "is_reserve",
        "is_taxi",
    ]
    result = pd.DataFrame(rows, columns=columns)
    duplicate = result.player_id.notna() & result.player_id.duplicated(keep=False)
    return result.loc[~duplicate].copy()


def write_waivers(
    args, history, model, ranges, availability, projections, report, slots
):
    source = args.league_dir / "rosters.csv"
    if not source.exists():
        return {
            "status": "unavailable",
            "reason": "League-wide ownership snapshot missing",
        }
    details = json.loads(args.players.read_text(encoding="utf-8-sig"))
    rosters = pd.read_csv(source, dtype={"sleeper_id": str, "player_id": str})
    pool = candidates(
        load_registry(args.input.parent),
        details,
        rosters,
        report.get("owned_sleeper_ids", []),
    )
    policy = FaabPolicy(report)
    metadata = {
        "status": "ready",
        "remaining_faab": policy.remaining,
        "prize_rules": policy.prizes,
        "original_budget": policy.total,
        "as_of": args.as_of,
        "limits": "Unrostered is not a guarantee of claim eligibility. Check pending claims, drop locks and waiver deadlines in Sleeper. FAAB ranges are independent alternatives, not a combined spending plan. Weekly rankings with conditional future add/drop comparisons; no bidding-market model. Defense is unranked.",
    }
    planner = WeeklyLineupPlanner()
    schedule = pd.read_csv(args.schedule)
    context = planner.availability(
        pool, details, schedule, season=args.season, week=args.week, as_of=args.as_of
    )
    from fantasyfootball.waivers.roles import SleeperRoleContext, workload_notes

    context = SleeperRoleContext(details).annotate(context)
    metadata["role_context"] = (
        "Sleeper-listed depth at the captured snapshot, not a verified game lineup. Provider update time unknown; no point, ranking or FAAB adjustment."
    )
    metadata["role_coverage"] = (
        context.loc[context.pos.isin(["QB", "RB", "WR", "TE"]), "role_status"]
        .value_counts()
        .to_dict()
    )
    context.to_csv(args.output / "waiver-availability.csv", index=False)
    eligible = context.loc[
        context.availability.eq("eligible") & context.pos.isin(["QB", "RB", "WR", "TE"])
    ].copy()
    board = pd.DataFrame()
    if not eligible.empty:
        fixtures = eligible[
            ["player_id", "player_name", "pos", "season", "week", "opp"]
        ]
        board = ranges.apply(model.predict(fixtures=fixtures))
        board = board.drop(columns="team", errors="ignore").merge(
            eligible[
                [
                    "player_id",
                    "sleeper_id",
                    "team",
                    "warning",
                    "kickoff",
                    "role_status",
                    "depth_order",
                    "role_note",
                ]
            ],
            on="player_id",
            validate="one_to_one",
        )
    base = None
    try:
        base = float(
            planner.recommend(projections, availability, slots).projected_points.sum()
        )
    except ValueError:
        metadata["lineup_comparison"] = (
            "Unavailable: current offensive lineup incomplete"
        )
    usage_flags = workload_notes(history, args.season, args.week)
    records = []
    for row in board.to_dict("records"):
        gain = float("nan")
        if base is not None:
            added = context.loc[context.player_id.eq(row["player_id"])]
            proposed = pd.concat([availability, added], ignore_index=True)
            projected = pd.concat([projections, pd.DataFrame([row])], ignore_index=True)
            gain = max(
                0.0,
                float(
                    planner.recommend(projected, proposed, slots).projected_points.sum()
                )
                - base,
            )
        row["warning"] = (row.get("warning") or "") + " " + row["role_note"]
        if row["player_id"] in usage_flags:
            row["warning"] += " " + usage_flags[row["player_id"]]
        if row["history_games"] < 4:
            row["warning"] += " Fewer than four historical games; weak forecast."
        row["lineup_gain"] = gain
        low, high, note = policy.recommend(
            gain,
            uncertain="Injury designation" in row["warning"]
            or row["history_games"] < 4,
        )
        row.update(
            faab_low=low,
            faab_high=high,
            bid_note=note,
            model_note="Offensive model",
            rank=None,
        )
        records.append(row)
    raw_path = args.input.parent / "kickers.csv"
    spec, _spec_audit = specialist_context(
        pool,
        details,
        schedule,
        pd.read_csv(raw_path, dtype={"player_id": str}) if raw_path.exists() else None,
        report["scoring_settings"],
        season=args.season,
        week=args.week,
        as_of=args.as_of,
        kicker_slots=0,
    )
    own_path = args.output / "specialists.csv"
    own = pd.read_csv(own_path) if own_path.exists() else pd.DataFrame()
    for row in (
        spec.loc[spec.availability.eq("eligible")].to_dict("records")
        if not spec.empty
        else []
    ):
        gain = float("nan")
        # K comparisons only for the supported single-K league and a known unlocked baseline.
        if (
            row["pos"] == "K"
            and report["roster_positions"].count("K") == 1
            and not own.empty
        ):
            ks = own.loc[own.pos.eq("K")]
            valid = ks.loc[ks.availability.eq("eligible")]
            if (
                not ks.availability.isin(["unknown", "locked_starter"]).any()
                and not valid.empty
                and valid.projected_points.notna().all()
                and pd.notna(row["projected_points"])
            ):
                gain = max(0.0, row["projected_points"] - valid.projected_points.max())
        coverage_need = (
            row["pos"] == "K"
            and pd.notna(row["projected_points"])
            and report["roster_positions"].count("K") == 1
            and not own.empty
            and len(own.loc[own.pos.eq("K")]) == 1
            and own.loc[own.pos.eq("K"), "availability"].eq("no_scheduled_game").all()
        )
        low, high, note = policy.recommend(
            1.0 if coverage_need else gain,
            kicker=True,
            uncertain=bool(row.get("warning")),
        )
        if coverage_need:
            row["warning"] = (
                "Rostered kicker has no scheduled game; coverage bid, not a measured lineup gain."
            )
        row.update(
            lineup_gain=gain, faab_low=low, faab_high=high, bid_note=note, rank=None
        )
        records.append(row)
    if getattr(args, "waiver_market", False) and policy.prizes.get("faab_real_money"):
        from fantasyfootball.waivers.competition import apply_market

        metadata["competition"] = apply_market(
            records, policy, report, args.week, details, availability, history
        )
    rankings = pd.DataFrame(records)
    categories = {p: [p] for p in ["QB", "RB", "WR", "TE", "K", "DEF"]}
    for slot, positions in slots.items():
        if len(positions) > 1:
            categories[slot.rstrip("0123456789")] = positions
    output = []
    for category, positions in categories.items():
        if rankings.empty:
            continue
        subset = (
            rankings.loc[rankings.pos.isin(positions)]
            .sort_values(
                ["projected_points", "player_name"],
                ascending=[False, True],
                na_position="last",
            )
            .copy()
        )
        subset["category"] = category
        subset["rank"] = range(1, len(subset) + 1)
        subset.loc[subset.projected_points.isna(), "rank"] = None
        shortlist = subset.head(5)
        if category == "RB" and "market_reason" in subset:
            insurance = subset.loc[subset.market_reason.fillna("").str.startswith("RB2 behind")]
            shortlist = pd.concat([shortlist, insurance]).drop_duplicates("player_id")
        output.append(shortlist)
    columns = [
        "category",
        "rank",
        "player_id",
        "sleeper_id",
        "player_name",
        "pos",
        "team",
        "opp",
        "projected_points",
        "lineup_gain",
        "faab_low",
        "faab_high",
        "warning",
        "bid_note",
        "model_note",
    ]
    result = (
        pd.concat(output, ignore_index=True)
        if output
        else pd.DataFrame(columns=columns)
    )
    result.to_csv(args.output / "waivers.csv", index=False)
    from fantasyfootball.waivers.comparisons import AddDropEvaluator

    comparison_note = (
        "Independent add/drop what-if pairs, not transaction instructions. Protects assigned starters, "
        "reserve/taxi players and kickoff locks. Net gain is versus your optimized current offense. "
        "Future coverage counts scheduled players only, assuming healthy active-roster players; reserve/taxi excluded. Counts are not forecasts. No game may mean a bye or schedule gap. Conditional future points are evaluated separately; no keeper value. Check positional roster limits, "
        "undroppable lists, pending claims and drop eligibility in Sleeper. FAAB above remains an add-only guideline."
    )
    metadata["add_drop_note"] = comparison_note
    evaluator = AddDropEvaluator()
    comparison = pd.DataFrame(columns=evaluator.columns)
    try:
        selected = result.loc[
            result.pos.isin(["QB", "RB", "WR", "TE"])
        ].drop_duplicates("player_id")
        comparison = evaluator.evaluate(
            availability, projections, context, selected, slots
        )
        metadata["add_drop_status"] = (
            "ready" if not comparison.empty else "no_eligible_pairs"
        )
    except ValueError as exc:
        metadata["add_drop_status"] = "unavailable"
        metadata["add_drop_reason"] = str(exc)
    from fantasyfootball.waivers.coverage import ScheduleCoverage

    coverage = ScheduleCoverage().evaluate(
        comparison,
        availability,
        context,
        details,
        schedule,
        slots,
        season=args.season,
        week=args.week,
    )
    coverage.to_csv(args.output / "waiver-coverage.csv", index=False)
    comparison["future_coverage"] = [
        ScheduleCoverage.summarize(
            coverage.loc[
                coverage.add_player_id.eq(row.add_player_id)
                & coverage.drop_player_id.eq(row.drop_player_id)
            ]
        )
        for row in comparison.itertuples()
    ]
    from fantasyfootball.waivers.horizon import WaiverHorizonEvaluator

    try:
        comparison = WaiverHorizonEvaluator().evaluate(
            comparison, availability, context, details, schedule, model, slots,
            season=args.season, week=args.week, as_of=args.as_of,
        )
        metadata["future_value_status"] = "evaluated"
    except ValueError:
        # Missing future schedule/identity evidence must not suppress weekly advice.
        metadata["future_value_status"] = "unavailable"
    metadata["future_value_note"] = (
        "Next three regular-season weeks: conditional lineup-point change after the drop, "
        "assuming eligible players remain available. Unknown return dates or weak forecasts "
        "withhold future totals. No keeper value or additional waiver pickups assumed."
    )
    comparison.to_csv(args.output / "waiver-add-drop.csv", index=False)

    metadata["categories"] = list(categories)
    metadata["unranked_offensive_candidates"] = int(
        (
            context.pos.isin(["QB", "RB", "WR", "TE"])
            & ~context.availability.eq("eligible")
        ).sum()
    )
    metadata["lineup_gain_note"] = (
        "Gain from adding one player to the optimized roster, including FLEX and kickoff locks. Conditional on an open roster spot or a safe bench drop; not drop advice."
    )
    (args.output / "waiver-report.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    return metadata
