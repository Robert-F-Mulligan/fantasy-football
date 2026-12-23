"""Email-safe waiver tables with explicit scope and budget limitations."""

import json
from html import escape

import pandas as pd


def render_waivers(plan_dir):
    path = plan_dir / "waivers.csv"
    if not path.exists():
        return (
            "<h2>Waiver wire</h2><p>Waiver rankings unavailable for this snapshot.</p>",
            "\nWaiver rankings unavailable.",
        )
    meta = json.loads((plan_dir / "waiver-report.json").read_text(encoding="utf-8"))
    frame = pd.read_csv(path)
    balance = meta.get("remaining_faab")
    intro = (
        f"FAAB remaining: ${balance}"
        if balance is not None
        else "FAAB balance unavailable; dollar recommendations withheld."
    )
    note = "Weekly lineup gain uses your league's supported offensive scoring."
    rules = meta.get("prize_rules") or {}
    if rules.get("faab_real_money"):
        awards = rules["payouts"]
        intro = (
            f"Real-money FAAB | Remaining bid limit ${balance}" if balance is not None
            else "Real-money FAAB | Remaining bid limit unavailable"
        )
        note = (
            f"1st ${awards['first']:,} | 2nd ${awards['second']:,} | "
            f"3rd ${awards['third']:,} | Most Points ${awards['most_points']:,}. "
            "Weekly bids use lineup gain. Injury insurance is flagged separately."
        )
    html = [
        "<h2>Waiver wire by position</h2><p>"
        + escape(intro)
        + "</p><p>"
        + escape(note)
        + "</p>"
    ]
    plain = ["\nWaiver wire", intro, note]

    def team_label(value):
        return (
            str(value).strip()
            if pd.notna(value) and str(value).strip()
            else "Team unavailable"
        )

    def number(x):
        return f"{x:.1f}" if pd.notna(x) else "Unavailable"

    market = meta.get("competition", {})
    if market.get("status") == "unavailable":
        html.append("<p>Bid history unavailable. Showing weekly guidelines.</p>")
        plain.append("Bid history unavailable. Showing weekly guidelines.")
    elif market.get("status") == "ready":
        scope = "Playoff contenders" if market["playoffs"] else "League"
        if market["inferred"]:
            scope += " (projected from last week's scores)"
        lines = [scope + " | RB bidding competition"]
        rivals = market["groups"]["RB"]
        lines.append(
            f"{sum(r['claims'] for r in rivals)} prior valid claims across {len(rivals)} rivals. "
            "Estimates use past bids. Pending bids are private."
        )
        for rival in rivals[:4]:
            label = rival["name"] + (" (your matchup)" if rival["opponent"] else "")
            lines.append(
                f"{label} | {rival['risk']} | {rival['healthy']} healthy RBs, "
                f"{rival['injured']} flagged | ${rival['balance']} left | "
                f"{rival['claims']} claims, high ${rival['high']} | "
                f"priority {rival['priority']}" + (" (ahead)" if rival["ahead"] else "")
            )
        if market.get("rb_median") is not None:
            lines.append(
                f"RB bid guide uses a ${market['rb_median']:g} median across "
                f"{market['sample_size']} paid bids at all positions by moderate/high-risk rivals. "
                "Priority and spending limits can adjust the suggestion."
            )
        if "market_bid" in frame:
            for row in frame.loc[frame.category.eq("RB") & frame.market_bid.notna()].itertuples():
                lines.append(f"{row.player_name} ({row.team}) | Suggested ${row.market_bid:.0f} | {row.market_reason}")
        html.extend("<p>" + escape(line) + "</p>" for line in lines)
        plain.extend(lines)

    for category in meta["categories"]:
        data = frame.loc[frame.category.eq(category)]
        html.append(
            "<h3>"
            + escape(category)
            + (" (unranked watchlist)" if category == "DEF" else "")
            + "</h3>"
        )
        if data.empty:
            html.append("<p>No eligible modeled candidates.</p>")
            continue
        if category == "DEF":
            explanation = "Defense points and FAAB not modeled; available teams are listed alphabetically."
            html.append("<p>" + explanation + "</p>")
            plain.append("DEF: " + explanation)
            html.append(
                '<table border="1" cellpadding="6" cellspacing="0"><tr><th>Defense</th><th>Opponent</th><th>Watch</th></tr>'
            )
            for row in data.sort_values("player_name").to_dict("records"):
                warning = (
                    str(row.get("warning")) if pd.notna(row.get("warning")) else ""
                )
                warning = warning.replace(
                    "Defense points and FAAB not modeled.", ""
                ).strip()
                values = [str(row["player_name"]), str(row["opp"]), warning]
                html.append(
                    "<tr>"
                    + "".join("<td>" + escape(v) + "</td>" for v in values)
                    + "</tr>"
                )
                plain.append("DEF | " + " | ".join(values))
            html.append("</table>")
            continue
        if category == "K":
            explanation = "Kicker points use a kicking-only baseline; prediction ranges unavailable."
            html.append("<p>" + explanation + "</p>")
            plain.append(explanation)
        html.append(
            '<table border="1" cellpadding="6" cellspacing="0"><tr><th>Rank / player (team)</th><th>Pos / opponent</th><th>Points</th><th>Lineup gain</th><th>FAAB</th><th>Watch</th></tr>'
        )
        for row in data.to_dict("records"):
            bid = (
                f"${int(row['faab_low'])}-${int(row['faab_high'])}"
                if pd.notna(row["faab_low"]) and pd.notna(row["faab_high"])
                else "Unavailable"
            )
            if rules.get("faab_real_money"):
                if row.get("faab_high") == 0:
                    bid = "$0"
                elif row.get("bid_note") == "Pass on paid bid without projected lineup gain":
                    bid = "Pass"
            if pd.notna(row.get("market_bid")):
                bid = f"${row['market_bid']:.0f} suggested"
            rank = str(int(row["rank"])) if pd.notna(row["rank"]) else "Unranked"
            watch = str(row.get("warning")) if pd.notna(row.get("warning")) else ""
            watch = watch.replace("; recheck before kickoff", "")
            values = [
                rank
                + " / "
                + str(row["player_name"])
                + " ("
                + team_label(row.get("team"))
                + ")",
                str(row["pos"]) + " / " + str(row["opp"]),
                number(row["projected_points"]),
                number(row["lineup_gain"]),
                bid,
                watch,
            ]
            html.append(
                "<tr>" + "".join("<td>" + escape(v) + "</td>" for v in values) + "</tr>"
            )
            plain.append(category + " | " + " | ".join(values))
        html.append("</table>")
    comparison_path = plan_dir / "waiver-add-drop.csv"
    if comparison_path.exists():
        comparisons = pd.read_csv(comparison_path)
        comparisons = comparisons.loc[
            comparisons.add_pos.isin(["RB", "WR", "TE"])
            & comparisons.drop_pos.isin(["RB", "WR", "TE"])
        ].head(10)
        guidance = (
            "RB/WR/TE and FLEX scenarios; net change includes the dropped player."
            " Ordered by this week plus the next three weeks when modeled."
            " Future values assume availability; unknown return dates or weak forecasts are withheld."
        )
        html.append(
            "<h2>Add/drop what-if comparisons</h2><p>" + escape(guidance) + "</p>"
        )
        plain.extend(["\nAdd/drop what-if comparisons", guidance])
        if comparisons.empty:
            reason = meta.get(
                "add_drop_reason", "No eligible, feasible offensive bench-drop pairs."
            )
            html.append("<p>" + escape(reason) + "</p>")
            plain.append(reason)
        else:
            html.append(
                '<table border="1" cellpadding="6" cellspacing="0"><tr><th>Add</th><th>Drop scenario</th><th>This week change</th><th>Next 3 weeks change (if available)</th><th>Next 3 weeks: slots covered before -&gt; after</th></tr>'
            )
            for row in comparisons.to_dict("records"):
                values = [
                    str(row["add_player_name"])
                    + " ("
                    + str(row["add_pos"])
                    + " / "
                    + team_label(row.get("add_team"))
                    + ")",
                    str(row["drop_player_name"])
                    + " ("
                    + str(row["drop_pos"])
                    + " / "
                    + team_label(row.get("drop_team"))
                    + ")",
                    f"{row['net_gain']:+.1f}",
                    (
                        f"{row['future_gain']:+.1f} (weeks {row['future_weeks']})"
                        if row.get("future_value_status") == "conditional" and pd.notna(row.get("future_gain"))
                        else "No later weeks" if row.get("future_value_status") == "no_later_weeks"
                        else "Unknown"
                    ),
                    str(row.get("future_coverage", "Not recorded")),
                ]
                html.append(
                    "<tr>"
                    + "".join("<td>" + escape(v) + "</td>" for v in values)
                    + "</tr>"
                )
                plain.append(" | ".join(values))
            html.append("</table>")
    return "".join(html), "\n".join(plain)
