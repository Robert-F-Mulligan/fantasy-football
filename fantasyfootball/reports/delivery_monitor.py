"""Read the durable SMTP ledger independently of report preparation."""

import argparse
from datetime import datetime, timezone
from io import StringIO
import os
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from fantasyfootball.reports.hosted import target_week
from fantasyfootball.reports.reporting import (
    GitHubDeliveryLedger, GmailSMTP, delivery_key, deliver_once,
)

SCHEDULE_URL = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"


def check_delivery(ledger, recipient, league_id, season, week):
    record, _ = ledger.get(delivery_key(recipient, league_id, season, week, "waivers"))
    if record is None:
        return "missing"
    return "accepted" if record.get("status") == "sent" else "uncertain"


def monitor(ledger, mailer, recipient, league_id, season, schedule, now, *, send=False):
    if now.tzinfo is None:
        raise ValueError("Monitor requires a timezone-aware clock")
    local = now.astimezone(ZoneInfo("America/New_York"))
    # Never turn a delayed monitor into another Wednesday morning email.
    if send and (local.weekday() != 1 or not 18 <= local.hour < 22):
        raise ValueError("Delivery alert outside Tuesday 6-10 p.m. Eastern window")
    week = target_week(schedule, season, now)
    if week is None:
        return "offseason"
    status = check_delivery(ledger, recipient, league_id, season, week)
    if status == "accepted" or not send:
        return status
    subject = f"Waiver email delivery needs attention - Week {week}"
    detail = (
        "No delivery reservation was found. The report has not been confirmed sent."
        if status == "missing" else
        "A delivery attempt is unresolved. The report might already be in your inbox; do not resend until Gmail Sent has been checked."
    )
    text = (
        f"Tuesday waiver report: {detail} "
        "Check Sleeper before tonight's claims and review the report workflow. "
        "This alert does not place claims or resend the report."
    )
    return deliver_once(
        ledger, mailer, recipient, league_id, season, week, subject, text,
        "<p>" + text + "</p>", report_type="waiver_delivery_alert",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--preflight", action="store_true", help="Skip already accepted waiver runs")
    mode.add_argument("--send", action="store_true", help="Send a deduplicated alert if missing")
    args = parser.parse_args()
    if args.send and os.environ.get("REPORT_EMAIL_ENABLED") != "true":
        raise ValueError("Email delivery is not enabled")
    response = requests.get(SCHEDULE_URL, timeout=30)
    response.raise_for_status()
    schedule = pd.read_csv(StringIO(response.text))
    ledger = GitHubDeliveryLedger(os.environ["GITHUB_REPOSITORY"], os.environ["GH_TOKEN"])
    mailer = GmailSMTP(os.environ["GMAIL_USERNAME"], os.environ["GMAIL_APP_PASSWORD"]) if args.send else None
    result = monitor(
        ledger, mailer, os.environ["REPORT_EMAIL_TO"], os.environ["FF_LEAGUE_ID"],
        int(os.environ["FF_SEASON"]), schedule, datetime.now(timezone.utc), send=args.send,
    )
    print("Waiver delivery monitor:", result)
    if args.preflight:
        if result == "uncertain":
            raise RuntimeError("Unresolved waiver delivery. Check Gmail Sent before retrying.")
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            print("skip=" + str(result in {"accepted", "offseason"}).lower(), file=output)


if __name__ == "__main__":
    main()
