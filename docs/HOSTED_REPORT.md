# Hosted Wednesday email report

The GitHub Actions workflow runs on GitHub's Ubuntu runner. Your PC and desktop app can be off after cutover. It is scheduled for Wednesdays at 10 a.m. America/New_York, with daylight saving handled by GitHub. GitHub can delay or drop scheduled jobs; this is not a guaranteed 10:00 delivery service. Public-repository schedules can be disabled after 60 days without activity.

## One-time setup

1. Push the branch and merge PR #10 after CI passes. Scheduled and manually dispatched workflows must exist on the default branch (`main`).
2. Create a Gmail app password for this workflow using Google's account settings. It requires 2-Step Verification and is unavailable for some accounts. Do not use your regular Google password, paste the app password into chat, or commit it. The Gmail connector in the desktop app does not provide credentials to GitHub Actions.
3. Run `./scripts/configure-hosted-report.ps1` from an authenticated PowerShell. It sets league/team/season variables and prompts through `gh` for `REPORT_EMAIL_TO`, `GMAIL_USERNAME`, and `GMAIL_APP_PASSWORD`. Use `your Gmail address` for the first two. The script does not activate email.
4. In GitHub Actions, run **Wednesday fantasy report** on `main` with `send_email=false`. A successful report prints `ready`; `offseason` means no upcoming regular-season game was found. Failures are real blockers, not successful deliveries. Personal report contents are intentionally not uploaded as public artifacts or printed in job logs.
5. After the dry run succeeds, pause the desktop automation `bower-rangers-wednesday-start-sit-report` to avoid two independent senders. Then set repository variable `REPORT_EMAIL_ENABLED=true` and manually run with `send_email=true` for the first hosted delivery. Confirm the email arrived and the job reports `sent`. Do not leave both schedules active.
6. Subsequent Wednesday runs send once per recipient, league, season and week. Update the season and league ID for a future league rather than silently following another league.

Variables and secrets can also be entered under repository Settings Ã¢â€ â€™ Secrets and variables Ã¢â€ â€™ Actions. Never put the app password in an issue, PR, workflow YAML or shell command argument. Gmail secrets are available only to the report job; the CI test workflow receives none. The report job only runs on main in the original repository and is never triggered by PR contents.

## Delivery semantics and recovery

A `report-delivery-state` branch stores hashed delivery keys and Message-IDs, not reports, email addresses or credentials. The job has contents-write permission to maintain this ledger. It records `pending` **before** SMTP, then `sent` after Gmail accepts the message. A second run skips a sent key. A pending key blocks retries: this deliberately prioritizes avoiding duplicate mail over automatic retry after an ambiguous failure.

If a run fails after reservation, inspect Gmail Sent for the Message-ID from the ledger. If already sent, mark the record sent. Delete a pending record only after confirming no email was sent; then rerun. SMTP acceptance does not prove inbox placement. If the ledger update fails after SMTP acceptance, the next run remains blocked rather than resending. Do not delete the state branch during cleanup.

## Data and model scope

Each run downloads a fresh schedule, player status, canonical IDs and two prior seasons plus current-season stats (from week 2 onward). It selects the next regular-season game week in the configured season, checks that the previous week's games have scores and both teams have player-stat coverage, then trains only on earlier weeks. This team-level check does not prove every individual player record is present.

The email includes start/sit choices, projected points, opponents, availability warnings, changes from imported starters, and nominal 80% historical error ranges with later-week coverage checks. It uses the existing offensive model; defense forecasts, full special-teams scoring, individual volatility estimates and formal coverage guarantees remain unfinished. Kicking-only baselines are reported separately as described below. Infeasible plans and stale inputs fail without sending advice. This job has no LLM API dependency and does not submit lineup changes.

## Verification

Local live preparation completed on October 24, 2026 and produced the week-7 HTML/plain-text report. SMTP behavior and reservation/retry behavior are tested with fakes. Hosted preparation and Gmail SMTP delivery were verified on October 25, 2026 (Actions run 40201365106), and the user confirmed inbox receipt. REPORT_EMAIL_ENABLED is true and the desktop schedule is paused. PostgreSQL/dbt are not used by this workflow.

Official references: [GitHub schedules](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule), [Gmail app passwords](https://support.google.com/mail/answer/185833).


Changes to the application or report workflow merged into main also trigger an automatic email-free hosted dry run. Workflow syntax is parsed by regression tests; the dependency-version command uses a YAML block scalar so Python dictionary colons cannot invalidate it. Mail remains restricted to the Wednesday schedule or an explicit `send_email=true` dispatch.


## Kicker and defense coverage

Reports include a separate specialist section with actual Sleeper slots, opponents, kickoffs, injury/byes and kickoff locks. The offensive table now names assigned slots, including FLEX1.

Kicker estimates use the last eight observed current-team games, shrunk toward the recent league kicker average with four games of prior weight. At least four current-team observations are required. These are kicking-only research baselines, not the offensive factor model; they exclude rare offensive contributions, weather, opponent effects and DNP probabilities. No calibrated kicker interval or superiority over expert projections is claimed. Unknown kicking rules disable these estimates, and only single-kicker leagues receive baseline start/bench labels. Defense remains context-only, without point forecasts or start/sit advice.

Kicking scores include blocked FG/PAT misses and stack general and distance-specific penalties. A live comparison matched all 68 available rostered kicker scores from this league's 2026 weeks 1?6. This validates those scoring observations, not future prediction quality.

References: [nflverse player statistics](https://nflreadr.nflverse.com/articles/dictionary_player_stats.html), [Sleeper scoring rules](https://support.sleeper.com/en/articles/3998131-what-scoring-options-are-available). Defense scoring still needs play-level reconciliation because [Sleeper points allowed](https://support.sleeper.com/en/articles/4126495-how-are-points-allowed-calculated) differs from the game's final score.


## Midweek readiness checks

A manual or merge-triggered dry run can fail with `Previous week schedule is incomplete; refusing a stale forecast` while the last game of the previous week is still in progress or the provider has not posted its final score. A second guard checks that prior-week player statistics cover every scheduled team. Do not remove either guard or substitute older statistics to make a dry run pass.

The October 26, 2026 post-organization run reached report preparation with the new module paths, then stopped before archive upload or email. A live local reproduction found Week 8 was the target and Week 7 DallasÃ¢â‚¬â€œPhiladelphia was missing final scores. This verifies the readiness safeguard, not a completed hosted report. Retry the email-free workflow after final scores and player statistics have arrived; the Wednesday schedule remains enabled.


## Tuesday waiver email

The workflow now has three schedules: Tuesday 8 p.m. Eastern for waiver rankings/FAAB, Tuesday 10 a.m. Eastern for trades, and Wednesday 10 a.m. Eastern for start/sit. Manual dispatch selects `report_type` (`waivers` or `lineup`) and defaults to no email. See [waiver scope and spending rules](WAIVERS.md). These schedules become active when the workflow change reaches main. The existing lineup delivery keys are preserved; waiver delivery uses a separate namespace.

### Reading nested prediction ranges

The lineup email shows a point marker, a thick 50% inner prediction range and a thin 80% outer prediction range on the same points scale. Both ranges also have numeric labels in HTML and plain text. They are separately estimated quantiles of position-level absolute forecast errors from chronological out-of-sample forecasts, not confidence intervals around a mean. The inner range is not a scaled version of the outer range. Their widths can coincide when calibration errors are tied.

Both coverage rates are checked on later weeks excluded from calibration, and both are recorded in prospective scorecards when final outcomes arrive. Calibration excludes players with fewer than four prior games and requires sufficient position samples. Missing evidence produces no fabricated range; older forecasts can still show their outer range alone. DNP/injury risk is separate, and overlapping ranges are not a significance test or a probability of beating another player.


The [saved-snapshot validation](validation/nested-prediction-ranges.json) checked weeks 6-7 of 2026 separately from calibration: inner coverage was 46-59% by position and outer coverage 78-88%. These are retrospective checks, not guarantees or prospective results.

### Reading the Wednesday lineup email

The email leads with start/bench actions and any slot moves, followed by recommended starters (including FLEX) and the bench. Kickoffs use Eastern time with EST/EDT labels. Injury, bye/schedule, locked-player and limited-history notes stay beside the player. Fewer than four historical games triggers a descriptive limited-history note; it is not a statistical confidence threshold.

A projected points gain is shown only when the current offensive lineup is complete, eligible and fully projected. Moving a retained starter into FLEX is a slot assignment, not a player replacement. For a single replacement with overlapping historical prediction ranges, a close-call note highlights uncertainty; overlap is not a significance test or a win probability. Multiple changes are summarized together without inventing pairwise comparisons. Locked players retain their preweek estimates.

The range chart and separate kicker/defense section follow the lineup. Full waiver rankings remain in the Tuesday waiver email rather than being repeated on Wednesday. HTML and plain-text versions carry the same lineup actions and player notes.

### Injury backup plans

Questionable recommended starters receive a one-player contingency when the plan includes exact offensive slot eligibility and a valid snapshot timestamp. The planner keeps every other recommended starter, considers unflagged eligible bench players with projections and known future kickoffs, and checks the entire assignment against league slots. Required FLEX moves are listed explicitly. Players already locked, or whose kickoff is at or before the decision deadline, stay in their assigned slots.

The highest-projected feasible backup playing at or after the starter is preferred. If only an earlier option exists, the email labels the earlier deadline; it is not a last-minute replacement. Individual scenarios assume one absence. When at least two recommended starters are questionable, a separate combined plan checks the case where all of them are ruled out, using each backup once. No claim about injury probability or adjusted fantasy points is made. Historical plan files without saved slot rules omit this section rather than guessing the league configuration.

### Preserve late-game FLEX options

Weekly lineup selection still maximizes projected points. A second assignment pass keeps exactly those starters and the same projected total, preferring later kickoffs in slots accepting more distinct positions. It respects each league's actual eligibility, including superflex, rather than relying on the slot name. Locked players remain in their imported slots. Equal timing priorities retain as many original assignments as possible; missing kickoff times leave the original assignment unchanged. This preserves substitution options without claiming a scoring gain from a slot shuffle.

### Multiple questionable starters

The combined injury plan retains unaffected starters and checks a complete legal lineup using distinct unflagged, projected bench players. It first tries a decision before the earliest affected starter kicks off. If needed, it searches earlier bench kickoffs from latest to earliest and labels the earlier deadline. At a feasible deadline it maximizes projected points, while preserving locked slots and preferring later FLEX placement. It does not assume injury news will arrive before that deadline.

If the roster cannot fill every opening under those conditions, the email says so even when each individual plan is feasible. This is an all-listed-starters-out scenario, not a probability estimate or an analysis of every injury subset. Missing league rules or timestamps suppress scenarios rather than inventing eligibility or timing.

## Tuesday trade digest

The workflow also prepares a [trade-opportunity digest](TRADES.md) on Tuesdays at 10 a.m. Eastern, independently of the waiver delivery. Choose `trades` for a manual dry run. Pushes to main validate lineup and trade preparation without sending email. Each report is archived privately and has an independent send reservation.

Trade reports now include the deadline date and review period. They stop before the final deadline game's kickoff (a conservative email cutoff; league trading remains open until the game ends). Preparation and sending independently check live rules. Suppressed runs do not reserve a delivery key, send SMTP, or archive an empty report. Pick scenarios refresh from standings on each preparation and remain separate from lineup-point gains.
