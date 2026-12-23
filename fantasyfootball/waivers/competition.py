"""Read-only, league-specific waiver competition estimates for cash bids."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from math import ceil, isfinite
from statistics import median

import requests

from fantasyfootball.data.sleeper import SleeperClient
from fantasyfootball.waivers.roles import SleeperRoleContext


def playoff_field(settings, week, bracket, scores, mine, third_paid):
    """Return contenders, direct opponent and whether score inference was needed."""
    start = settings.get("playoff_week_start", 0)
    if not start or week < start:
        return None, None, False
    if settings.get("playoff_round_type") != 0 or settings.get("playoff_seed_type") != 0:
        raise ValueError("Unsupported playoff format")
    current = week - start + 1
    matches = {game["m"]: game for game in bracket}
    inferred = False

    def side(game, key):
        nonlocal inferred
        if game.get(key):
            return game[key]
        source = game[key + "_from"]
        outcome, match = next(iter(source.items()))
        previous = matches[match]
        if previous.get(outcome):
            return previous[outcome]
        if previous["r"] != current - 1 or outcome not in {"w", "l"}:
            raise ValueError("Unresolved bracket")
        a, b = previous["t1"], previous["t2"]
        x, y = scores[a], scores[b]
        if not isfinite(x) or not isfinite(y) or x == y:
            raise ValueError("Unsettled score")
        inferred = True
        return a if (x > y) == (outcome == "w") else b

    field, opponent = set(), None
    for game in bracket:
        if game["r"] != current or game.get("p") not in ({None, 1, 3} if third_paid else {None, 1}):
            continue
        a, b = side(game, "t1"), side(game, "t2")
        if a == b or a in field or b in field:
            raise ValueError("Ambiguous bracket")
        field.update([a, b])
        if mine in (a, b):
            opponent = b if a == mine else a
    # First-round bye teams are already in the next round.
    if current == 1:
        field.update(g.get(k) for g in bracket if g["r"] == 2 for k in ("t1", "t2") if g.get(k))
    if mine not in field:
        raise ValueError("No active prize matchup")
    return field, opponent, inferred


def bid_history(transactions):
    bids = defaultdict(list)
    seen = set()
    for tx in transactions:
        if tx["type"] != "waiver" or tx["status"] not in {"complete", "failed"}:
            continue
        if tx["transaction_id"] in seen:
            continue
        seen.add(tx["transaction_id"])
        if tx["status"] == "failed":
            notes = (tx.get("metadata") or {}).get("notes") or ""
            if "claimed by another owner" not in notes.lower():
                continue
        owners = set((tx.get("adds") or {}).values())
        amount = (tx.get("settings") or {}).get("waiver_bid")
        if len(owners) != 1 or type(amount) is not int or amount < 0:
            raise ValueError("Invalid waiver history")
        bids[owners.pop()].append(amount)
    return bids


def competitors(rosters, users, details, history, field, mine, opponent, position, settings):
    names = {u["user_id"]: (u.get("metadata") or {}).get("team_name") or u.get("display_name")
             for u in users}
    rows = []
    own_priority = next(r["settings"]["waiver_position"] for r in rosters if r["roster_id"] == mine)
    for roster in rosters:
        rid = roster["roster_id"]
        if rid == mine or (field is not None and rid not in field):
            continue
        flags = roster["settings"]
        balance = settings["waiver_budget"] - flags["waiver_budget_used"]
        if not 0 <= balance <= settings["waiver_budget"]:
            raise ValueError("Invalid remaining budget")
        ids = set(roster["players"]) - set(roster.get("reserve") or []) - set(roster.get("taxi") or [])
        players = [details[i] for i in ids if details[i].get("position") == position]
        healthy = sum(p.get("status") == "Active" and not p.get("injury_status") for p in players)
        injured = sum(bool(p.get("injury_status")) for p in players)
        bids = history.get(rid, [])
        paid = [bid for bid in bids if bid > 0]
        need = healthy <= settings["required"]
        direct = rid == opponent
        threat = "Low"
        if balance and paid and (need or injured or direct):
            threat = "High" if need and len(paid) >= 2 else "Moderate"
        elif balance and need:
            threat = "Moderate"
        rows.append(dict(name=names.get(roster["owner_id"]) or f"Team {rid}", balance=balance,
                         priority=flags["waiver_position"], ahead=flags["waiver_position"] < own_priority,
                         healthy=healthy, injured=injured, opponent=direct, risk=threat,
                         claims=len(bids), high=max(bids, default=0), paid=paid))
    if field and len(rows) != len(field) - 1:
        raise ValueError("Incomplete roster snapshot")
    return sorted(rows, key=lambda r: (["High", "Moderate", "Low"].index(r["risk"]),
                                        -r["high"], -r["claims"], r["name"]))


def bid_sample(rows):
    return [
        min(bid, rival["balance"])
        for rival in rows if rival["risk"] != "Low" and rival["balance"]
        for bid in rival["paid"]
    ]


def price(rows, policy, ceiling):
    """Use observed rival bids as anchors, with at most a one-dollar tie premium."""
    if policy.remaining is None or policy.remaining < policy.minimum:
        return None
    amounts = bid_sample(rows)
    if len(amounts) < 2:
        return None
    limit = min(ceiling, policy.remaining)
    if limit < policy.minimum:
        return None
    target = ceil(median(amounts))
    if any(r["ahead"] and r["balance"] >= target and target in r["paid"]
           for r in rows if r["risk"] != "Low"):
        target += 1
    return min(limit, max(policy.minimum, target))


def market_snapshot(report, week, policy, details, client=None):
    client = client or SleeperClient()
    settings = report["waiver_settings"]
    mine = report["roster_id"]
    prefix = "league/" + str(report["league_id"]) + "/"
    paths = ["rosters", "users"] + [f"transactions/{n}" for n in range(1, week)]
    start = settings.get("playoff_week_start", 0)
    if start and week >= start:
        paths.append("winners_bracket")
        if week > start:
            paths.append(f"matchups/{week - 1}")
    with ThreadPoolExecutor(max_workers=4) as pool:
        data = dict(zip(paths, pool.map(lambda path: client.get(prefix + path), paths)))
    scores = {r["roster_id"]: r.get("custom_points") if r.get("custom_points") is not None
              else r["points"] for r in data.get(f"matchups/{week - 1}", [])}
    field, opponent, inferred = playoff_field(
        settings, week, data.get("winners_bracket"), scores, mine,
        policy.prizes["payouts"]["third"] > 0,
    )
    history = bid_history(tx for n in range(1, week) for tx in data[f"transactions/{n}"])
    groups = {}
    for pos in ("RB", "WR", "TE", "QB"):
        groups[pos] = competitors(
            data["rosters"], data["users"], details, history, field, mine, opponent, pos,
            dict(settings, required=report["roster_positions"].count(pos)),
        )
    sample = bid_sample(groups["RB"])
    return dict(groups=groups, inferred=inferred, playoffs=field is not None,
                sample_size=len(sample), rb_median=median(sample) if len(sample) >= 2 else None)


def apply_market(records, policy, report, week, details, roster, history, client=None):
    """Enrich the email only. The baseline board survives unavailable market data."""
    try:
        market = market_snapshot(report, week, policy, details, client)
    except (requests.RequestException, KeyError, IndexError, TypeError, ValueError, StopIteration, AttributeError):
        return {"status": "unavailable"}
    roles = SleeperRoleContext(details)
    missing = {}
    for sid in roster.loc[roster.pos.eq("RB"), "sleeper_id"].astype(str):
        player = details.get(sid, {})
        if (roles.describe(sid, "RB")[1] == 1 and
                player.get("injury_status") in {"Out", "IR", "PUP", "Suspended"}):
            missing[roles.entries[sid][0]] = player.get("full_name") or "your starter"
    for row in records:
        pos = row["pos"]
        if pos not in market["groups"] or row.get("faab_high") is None:
            continue
        if not row.get("history_games", 0) >= 4 or details.get(str(row["sleeper_id"]), {}).get("injury_status"):
            continue
        insurance = None
        if (
            pos == "RB" and row["team"] in missing
            and roles.describe(row["sleeper_id"], pos)[1] == 2
            and {"rushing_att", "receiving_tgt"}.issubset(history)
        ):
            recent = history.loc[(history.season == report["season"]) & (history.week == week - 1)
                                 & history.player_id.eq(row["player_id"])]
            if len(recent) == 1:
                usage = recent.iloc[0]
                touches = usage.rushing_att + usage.receiving_tgt
                if isfinite(touches) and touches >= 5:
                    insurance = f"RB2 behind {missing[row['team']]} (unavailable), {touches:.0f} carries + targets last week"
        if not insurance and row["lineup_gain"] <= 0:
            continue
        ceiling = ceil(policy.total * 0.15) if insurance else row["faab_high"]
        target = price(market["groups"][pos], policy, ceiling)
        if target is None:
            continue
        row["market_bid"] = target
        row["market_reason"] = insurance or "Weekly lineup upgrade"
        if insurance:
            row["faab_low"], row["faab_high"] = target, target
            row["bid_note"] = insurance
        else:
            row["faab_low"] = min(row["faab_low"], target)
    return dict(status="ready", **market)
