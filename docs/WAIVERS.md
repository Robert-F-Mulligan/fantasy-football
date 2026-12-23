# Waiver research and Tuesday email

The hosted workflow prepares a dedicated waiver email on Tuesday afternoons Eastern and a lineup email every Wednesday at 10 a.m. Eastern. Full waiver rankings belong to the Tuesday afternoon email. GitHub queues preparation on the schedule; scheduler, runner, and processing delays can make inbox arrival later. Explicit manual sends choose report_type; default dispatches are email-free. Separate durable delivery keys preserve existing lineup send history and prevent one report from suppressing the other. No claims, bids or drops are submitted.

Show the top five available candidates for QB/RB/WR/TE/K and each league flex category. FLEX uses the imported eligible positions and does not create a second copy of a player in optimization. Rank offense by projected weekly points using the production model; rank kickers with the existing kicking-only baseline. DEF has an alphabetically ordered, explicitly unranked watchlist, without point estimates or FAAB advice. No validated defense model exists yet.

Exclude league-owned IDs (including reserve and taxi lists), owned canonical aliases, inactive/out/doubtful players, unscheduled games, kickoff-locked candidates and unresolved identities from offensive recommendations. Questionable players remain flagged. Being unrostered does not establish immediate claim eligibility; pending claims, league deadlines and drop locks must be checked in Sleeper. Sleeper-listed depth context is shown where valid; starting roles are not verified. New/sparsely observed players may have weak forecasts; excluded and unresolved availability remains in the private coverage file.

Projected lineup gain compares the optimized current roster with that roster plus one candidate, respecting exact FLEX slots and kickoff locks. It assumes an open roster spot or a safe bench drop. It is not a drop recommendation or rest-of-season valuation. If a complete baseline lineup is unavailable, the gain and related dollar bid are withheld.

The 2026 league's cash rules live in the packaged [prize configuration](../fantasyfootball/league-prizes.json), keyed by Sleeper league and season. Finishing prizes are $1,000, $500 and $150. Most Points is a separate $150 award. The listed awards total $1,800. The amount charged for unsuccessful claims and whether FAAB payments increase the pool remain unconfirmed. The displayed balance is a bidding limit. With no projected weekly lineup improvement the cash policy suggests $0, or a pass if the minimum is positive. The explicit kicker coverage exception below still applies. Positive-gain ranges use the existing weekly guidelines. Calculating expected prize gains would require advancement probabilities and confirmed payment rules.

FAAB is a transparent spending policy, not a calibrated winning-bid estimate. For FAAB leagues with known integral original budget, used amount and minimum bid, remaining funds equal original budget minus used funds. Recheck commissioner adjustments/trades in Sleeper. Dollar ranges are percentages of the original budget, rounded outward and capped by that remaining balance:

| Projected one-week lineup gain | Budget range |
| --- | --- |
| No gain | 0–1% |
| Positive but below 2 points | 1–3% |
| 2 to below 5 points | 3–7% |
| At least 5 points | 7–15% |

Kickers, injury-designated players and players with fewer than four observations are capped at 1–3%. An eligible modeled kicker covering a rostered kicker with no scheduled game receives a 1–3% coverage guideline; no numerical lineup gain is invented. Unknown budget, insufficient minimum bid, unmodeled defense or unknown roster comparison means no dollar recommendation. Every range is an independent alternative; adding them together may exceed the available budget. These policy boundaries are configurable code, not empirically validated market prices.

Tuesday can still be too early if Monday game statistics have not arrived. Prior-week completeness checks remain mandatory. A failed preparation does not send stale advice. See [Sleeper API](https://docs.sleeper.com/) for read-only league settings, rosters and player data. Reports and full league snapshots remain in the private archive, never public Actions artifacts.

## Add/drop what-if comparisons

The email shows up to ten independent pairs drawn from the displayed offensive waiver candidates and eligible offensive bench players. The private `waiver-add-drop.csv` retains all evaluated feasible pairs. Each pair removes one rostered player, adds one candidate and reoptimizes all offensive slots, including FLEX. The signed change is relative to the optimized original roster; a negative value exposes lost production. Ties sort deterministically by names and IDs.

Assigned starters, reserve/taxi players, unavailable players and kickoff-locked players are protected from removal. Scenarios that cannot fill every offensive slot are omitted. If the baseline cannot be evaluated, comparisons are withheld. K/DEF are outside this comparison because full specialist optimization remains unvalidated.

These are weekly what-if calculations, not recommended drops: future value, keeper value, future availability, undroppable lists, pending claims, positional roster limits and platform drop eligibility are not modeled. The existing FAAB ranges remain add-only guidelines and are not recomputed as pair-specific bids. No lineup or transaction is submitted.

## Next-three-week schedule coverage

Each add/drop pair now shows offensive slots covered before and after the change for the next three regular-season weeks (capped at week 18). Maximum distinct-player matching respects each slot's eligible positions, including FLEX; one player cannot cover two slots. The full matrix is retained in private `waiver-coverage.csv`. The email displays the same weekly-gain ordering as before; coverage does not change bids or predicted points.

This is a schedule-only count assuming non-reserve/non-taxi offensive players are healthy and stay on their current teams. Current injuries and kickoff locks are not projected into future weeks. K/DEF, role changes, trades, future points and keeper value are not modeled. A missing team game means bye or schedule gap, not a verified bye. Entirely missing weeks, duplicate team schedules, unresolved players and unknown teams produce unknown coverage rather than an invented zero. Counts measure capacity, not the quality or certainty of the lineup. Check live eligibility before making claims.

## Provider-listed role context

Waiver rows display Sleeper depth-chart position/order from the existing captured player snapshot. Numeric positive integral orders are accepted only when the listed position matches the modeled position, the player is active and the team is present. Duplicate active listings for the same team/position/order (including LA/LAR aliases) are marked conflicting. Missing, malformed or mismatched entries remain unknown. The full candidate availability CSV preserves role status, accepted order and explanatory text; summary coverage is recorded in waiver-report.json.

A QB listed below first receives a warning that historical production may overstate current opportunity. RB/WR/TE depth order is shown without treating every non-first player as a backup. First depth does not guarantee starting, snaps or touches. The provider does not supply a verified game-lineup timestamp here: capture time is not evidence of the field's update time. This context does not adjust points, ranks, FAAB or future coverage and is not a historically validated predictive feature. Confirm current roles before acting. The existing [Sleeper players endpoint](https://docs.sleeper.com/#fetch-all-players) is reused; no extra bulk fetch is introduced.

## Tuesday afternoon delivery window

Hourly UTC Tuesday triggers begin Monday evening Eastern. Only runners starting Tuesday from 1 p.m. until 7 p.m. Eastern can prepare scheduled waivers. The first on-time afternoon trigger is 1:17 p.m. An earlier delayed trigger can also deliver during the window. A read-only preflight skips accepted deliveries and stops on unresolved attempts. Existing durable per-recipient/league/week/report reservations prevent duplicate emails. A retry can recover a preparation failure; an ambiguous SMTP attempt remains reserved and requires review rather than risking a duplicate.

Immediately before creating a delivery reservation, scheduled waiver sends require Tuesday between 1 p.m. and 7 p.m. Eastern. A delayed Wednesday run fails visibly without emailing or reserving delivery. Explicit manual sends remain available. This guard prevents late advice; it cannot guarantee that GitHub will start a job within the window. Processing and runner delays mean the scheduled time is not an exact inbox-arrival promise.

The December 9 incident confirmed a waiver job starting at 7:27 a.m. Eastern and reaching the send step around 7:30 a.m., despite the prior Tuesday evening configuration. Earlier starts, off-hour scheduling, retries, and the final send-window guard address separate failure modes; a clock change alone is insufficient.


## Delivery monitoring

A separate workflow checks the durable waiver delivery record when its runners start Tuesday between 6 and 10 p.m. Eastern. A `sent` record means SMTP accepted the message, not proof of inbox placement. Missing or unresolved delivery triggers one deduplicated alert asking the recipient to check Sleeper and review delivery. Pending SMTP attempts are never automatically resent. Alert delivery has its own weekly reservation and cannot suppress the actual waiver report.

Manual monitor dispatch is read-only and sends nothing. Scheduled alerts are blocked outside Tuesday 6-10 p.m. Eastern. The monitor has separate concurrency from report generation, but still runs on GitHub: a platform-wide scheduling delay can delay both. API/credential failures fail visibly rather than being mislabeled as missing email. No roster or recipient details are printed in public logs.

## Conditional multi-week add/drop outlook

Existing eligible RB/WR/TE add/drop pairs now receive a next-three-regular-season-week projection, ending at Week 17, matching the existing trade valuation horizon. The same production point model and distinct-player roster optimizer include FLEX, byes, bench depth and the lost production of the drop. Each future week optimizes the retained roster; no additional free-agent acquisitions are assumed. Comparisons with complete evidence are ordered by this week's locked-slot-aware change plus the future change. This is a conditional four-week outlook, not a validated expected-availability model or new FAAB formula.

Future values assume eligible players remain available. Current Out/IR and unknown return dates withhold future totals rather than extrapolating a zero for every future week. Missing identities, weak forecasts and missing schedule weeks also withhold totals. Questionable players remain conditional on playing. Reserve/taxi players stay excluded; no recovery or activation date is invented. Empty future slots contribute no points. Current-week protections and exact kickoff locks remain unchanged.

The search starts from the top five weekly candidates per category plus qualifying RB injury insurance. It does not yet find every stash or current-bye pickup. Weekly rankings and FAAB guidelines retain their existing interpretation; the new comparison table adds future lineup value rather than claiming a newly validated forecasting edge.

Unchanged, disconnected slot groups cancel out of the add/drop difference. An unavailable QB does not block an RB/WR/TE-only comparison when QB cannot occupy FLEX. Superflex eligibility connects those groups, so uncertain QB value remains relevant and withholds the total.


## Cash bids and competing teams

Hosted cash-league waiver reports read prior weeks of Sleeper waiver transactions, rosters, team names and the winners bracket. The ordinary weekly planner stays offline. Regular season comparisons include all rivals. During single-week, fixed-bracket playoffs the comparison focuses on teams still playing for first or a paid third place, including first-round byes. Confirmed results take precedence. Unresolved previous-round games can use projected winners from the previous scores, labeled in the email. Eliminated managers may still bid. Missing evidence, tied unresolved games and unsupported formats retain the usual weekly ranges.

Count unique completed claims, including zero-dollar bids, and failed claims explicitly lost to another manager. Omit pending, invalid and free-agent transactions. A rival with no balance is low risk. A short bench (healthy players at or below dedicated starter demand) raises risk to moderate, or high with at least two paid bids. A paid bidder with an injury at the position or a direct matchup also rates moderate. These are screening rules, not probabilities. The email shows up to four leading RB rivals.

For healthy candidates with four or more observations and positive weekly gain, use the median of at least two positive historical bids from moderate/high-risk teams, each capped at that team's remaining balance. Bids cover all positions because samples are small. Round up and add one dollar when a higher-priority rival previously bid that amount and can afford it. Cap the suggestion at the weekly ceiling and remaining balance. No actual pending bid is visible.

A cash exception allows insurance when your uniquely listed RB1 is unavailable and an eligible, uniquely listed RB2 on the same NFL team had at least five carries plus targets last week. A qualifying market bid can appear outside the top five and without immediate projected improvement. Its ceiling is 15% of the original budget, rounded up and capped by remaining funds. This exception leaves point forecasts unchanged. Historical bids do not establish an optimal price or expected prize gain.
