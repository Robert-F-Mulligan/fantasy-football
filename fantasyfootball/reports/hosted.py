"""Headless report pipeline for a hosted runner; preparation never sends email."""

import argparse
import contextlib
import io
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pandas as pd

from fantasyfootball.data.data_sync import DataSyncService
from fantasyfootball.data.sleeper import SleeperLeagueImporter, load_registry
from fantasyfootball.lineups.weekly import sync_weekly_context, write_weekly_plan
from fantasyfootball.reports.reporting import (
    GitHubDeliveryLedger,
    GmailSMTP,
    deliver_once,
    render_report,
)


def target_week(schedule, season, now):
    now = pd.Timestamp(now)
    if now.tzinfo is None:
        raise ValueError("Planning time must have a timezone")
    games = schedule.loc[
        (schedule.season == season) & (schedule.game_type == "REG")
    ].copy()
    games["kickoff"] = (
        pd.to_datetime(games.gameday + " " + games.gametime, format="%Y-%m-%d %H:%M")
        .dt.tz_localize("America/New_York")
        .dt.tz_convert("UTC")
    )
    future = games.loc[
        (games.kickoff > now)
        & (games.kickoff <= now.to_pydatetime() + timedelta(days=7))
    ]
    if future.empty:
        return None
    return int(future.sort_values("kickoff").iloc[0].week)


def require_recent_coverage(schedule, history, season, week):
    if week == 1:
        return
    games = schedule.loc[
        (schedule.season == season)
        & (schedule.week == week - 1)
        & (schedule.game_type == "REG")
    ]
    if games.empty or games[["home_score", "away_score"]].isna().any().any():
        raise ValueError(
            "Previous week schedule is incomplete; refusing a stale forecast"
        )
    expected = set(games.home_team) | set(games.away_team)
    observed = set(
        history.loc[(history.season == season) & (history.week == week - 1), "team"]
    )
    if not expected.issubset(observed):
        raise ValueError("Previous week player stats lack one or more scheduled teams")


def prepare(
    destination,
    league_id,
    team_name,
    season,
    now=None,
    archive_dir=None,
    report_type="lineup",
):
    if report_type not in {"lineup", "waivers", "trades"}:
        raise ValueError("Unknown report type")
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=False)
    now = now or datetime.now(timezone.utc)
    context = sync_weekly_context(destination / "context")
    schedule = pd.read_csv(context / "games.csv")
    if report_type == "trades":
        from fantasyfootball.data.sleeper import SleeperClient
        from fantasyfootball.trading.deadline import trade_window

        live_league = SleeperClient().get(f"league/{league_id}")
        if str(live_league.get("season")) != str(season):
            raise ValueError("Trade league season does not match")
        window = trade_window(live_league["settings"], schedule, season, now)
        if not window["allow_email"]:
            (destination / "delivery.json").write_text(
                json.dumps(
                    {
                        "status": "trade_suppressed",
                        "report_type": "trades",
                        "deadline": window,
                    }
                ),
                encoding="utf-8",
            )
            return "trade_suppressed"
    week = target_week(schedule, season, now)
    if week is None:
        (destination / "delivery.json").write_text(
            json.dumps({"status": "offseason"}), encoding="utf-8"
        )
        return "offseason"
    seasons = list(
        range(season - (4 if report_type == "trades" else 2), season + (week > 1))
    )
    snapshot, _ = DataSyncService().sync(seasons, season, destination / "data")
    history = pd.read_csv(snapshot / "weekly.csv")
    require_recent_coverage(schedule, history, season, week)
    importer = SleeperLeagueImporter()
    bundle = importer.fetch(league_id, season, team_name, load_registry(snapshot))
    if (
        bundle["report"]["unsupported_slots"]
        or not bundle["report"]["draft_config_supported"]
    ):
        raise ValueError("League configuration is not supported by the hosted planner")
    importer.save(bundle, destination / "league")
    args = SimpleNamespace(
        input=snapshot / "weekly.csv",
        league_dir=destination / "league",
        schedule=context / "games.csv",
        players=context / "players.json",
        season=season,
        week=week,
        as_of=now.isoformat(),
        allow_partial_scoring=True,
        output=destination / "plan",
        waivers=True,
        waiver_market=report_type == "waivers",
        shadow=True,
    )
    with contextlib.redirect_stdout(io.StringIO()):
        write_weekly_plan(args)
    from fantasyfootball.archives.evidence import runtime_provenance

    (args.output / "forecast-provenance.json").write_text(
        json.dumps(runtime_provenance(), indent=2), encoding="utf-8"
    )
    report_variant = {}
    if report_type == "trades":
        from fantasyfootball.reports.trades import render_trades
        from fantasyfootball.trading.application import build_trade_report
        from fantasyfootball.trading.picks import fetch_pick_inventory

        confirmed_rounds = None
        order_rule = "unknown"
        rules_path = os.environ.get("FF_TRADE_RULES")
        if rules_path:
            rules = json.loads(Path(rules_path).read_text(encoding="utf-8"))
            confirmed_rounds = (
                rules.get(str(league_id), {}).get(str(season + 1), {}).get("rounds")
            )
        if rules_path:
            order_rule = (
                rules.get(str(league_id), {})
                .get(str(season + 1), {})
                .get("draft_order_rule", "unknown")
            )
        inventory = fetch_pick_inventory(
            league_id, season, confirmed_rounds=confirmed_rounds, order_rule=order_rule
        )
        args.trade_uncertainty = True
        args.pick_inventory = inventory
        args.trade_rules = (
            rules.get(str(league_id), {}).get(str(season + 1), {}) if rules_path else {}
        )
        trade_report = build_trade_report(args)
        trade_report["pick_inventory"] = inventory
        (args.output / "trade-picks.json").write_text(
            json.dumps(inventory, indent=2), encoding="utf-8"
        )
        (args.output / "trade-report.json").write_text(
            json.dumps(trade_report, indent=2), encoding="utf-8"
        )
        subject, plain, html = render_trades(trade_report, team_name)
    elif report_type == "waivers":
        from html import escape

        from fantasyfootball.reports.waivers import render_waivers

        subject = f"{team_name} - Week {week} Waiver Wire ({season})"
        body, plain = render_waivers(args.output)
        html = (
            '<!doctype html><html><head><meta charset="utf-8"></head><body style="font-family:Arial,sans-serif"><h1>'
            + escape(subject)
            + "</h1><p>As of "
            + escape(now.isoformat())
            + "</p>"
            + body
            + "</body></html>"
        )
        plain = subject + "\n" + plain
    else:
        subject, plain, html = render_report(
            args.output, team_name, season, week, allow_blocked=True
        )
        plan = json.loads(
            (args.output / "plan-report.json").read_text(encoding="utf-8")
        )
        if plan["status"] == "blocked":
            report_variant = {"report_variant": "availability_alert"}
    (destination / "report.html").write_text(html, encoding="utf-8")
    (destination / "report.txt").write_text(plain, encoding="utf-8")
    (destination / "delivery.json").write_text(
        json.dumps(
            {
                "status": "ready",
                **report_variant,
                "report_type": report_type,
                "league_id": league_id,
                "season": season,
                "week": week,
                "subject": subject,
                "generated_at": now.isoformat(),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    if archive_dir is not None:
        from fantasyfootball.archives.evidence import capture

        capture(destination, archive_dir)
    return "ready"


def enforce_waiver_delivery_window(report_type, event_name, now):
    """Scheduled waiver advice must arrive before overnight claims, never next morning.

    Explicit manual sends retain their existing behavior. Retries share the normal
    recipient/league/week delivery key, so only the first successful run sends.
    """
    if report_type != "waivers" or event_name != "schedule":
        return
    if now.tzinfo is None:
        raise ValueError("Delivery window requires a timezone-aware clock")
    local = now.astimezone(ZoneInfo("America/New_York"))
    if local.weekday() != 1 or not 13 <= local.hour < 19:
        raise ValueError(
            "Scheduled waiver delivery missed the Tuesday 1-7 p.m. Eastern window; "
            "email withheld before reserving delivery. Review scheduler delay."
        )


def send(destination):
    destination = Path(destination)
    metadata = json.loads((destination / "delivery.json").read_text())
    if metadata["status"] in {"offseason", "trade_suppressed"}:
        return metadata["status"]
    if metadata["status"] != "ready":
        raise ValueError("Report is not ready")
    now = datetime.now(timezone.utc)
    enforce_waiver_delivery_window(
        metadata.get("report_type", "lineup"), os.environ.get("GITHUB_EVENT_NAME"), now
    )
    age = now - datetime.fromisoformat(metadata["generated_at"])
    if not 0 <= age.total_seconds() <= 86400:
        raise ValueError("Report is stale or timestamp is in the future")
    if metadata.get("report_type") == "trades":
        from fantasyfootball.trading.deadline import live_trade_window

        window = live_trade_window(
            metadata["league_id"], metadata["season"], datetime.now(timezone.utc)
        )
        if not window["allow_email"]:
            return "trade_suppressed"
    ledger = GitHubDeliveryLedger(
        os.environ["GITHUB_REPOSITORY"], os.environ["GH_TOKEN"]
    )
    mailer = GmailSMTP(os.environ["GMAIL_USERNAME"], os.environ["GMAIL_APP_PASSWORD"])
    return deliver_once(
        ledger,
        mailer,
        os.environ["REPORT_EMAIL_TO"],
        metadata["league_id"],
        metadata["season"],
        metadata["week"],
        metadata["subject"],
        (destination / "report.txt").read_text(encoding="utf-8"),
        (destination / "report.html").read_text(encoding="utf-8"),
        report_type=metadata.get("report_type", "lineup"),
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["prepare", "send"])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--report-type", choices=["lineup", "waivers", "trades"], default="lineup"
    )
    parser.add_argument(
        "--archive", type=Path, help="Private local evidence directory (prepare only)"
    )
    args = parser.parse_args()
    if args.mode == "send" and args.archive is not None:
        parser.error("--archive is only supported with prepare")
    if args.mode == "prepare":
        status = prepare(
            args.output,
            os.environ["FF_LEAGUE_ID"],
            os.environ["FF_TEAM_NAME"],
            int(os.environ["FF_SEASON"]),
            archive_dir=args.archive,
            report_type=args.report_type,
        )
    else:
        status = send(args.output)
    print("Report status:", status)
    # Actions summaries deliberately omit recipient and player details in this public repo.
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
            stream.write(f"Weekly report: **{status}**.\n")


if __name__ == "__main__":
    main()
