# backloop

A working slice of self-improving software. Each week it reads product usage, the backlog, the sales pipeline and engineering health, proposes work in two lanes, files it in Jira the way a product manager or architect would, drafts the change, costs it, and stops for a person to approve, reject or park it.

Two lanes, because usage data only sees the surface. A loop fed on clicks and lost deals proposes screen-level fixes; the platform work engineering actually needs (stack upgrades, security fixes, architecture) comes from different signals and needs a different output and approver.

It is not recursive self-improvement. The model never changes; it improves the product, and a person approves every step.

## What is real and what is simulated

| Part | Status |
| --- | --- |
| Signal gathering from usage, backlog and sales data | Real code, run on synthetic data |
| Register that stops repeat proposals (title and code path) | Real code, tested |
| Rule that lets a rejected idea return when the money behind it grows | Real code, tested |
| Buckets, build cost, upkeep, human role, payback | Real code; rates are assumptions |
| Guard that blocks pricing, billing, login and permissions changes | Real code, tested |
| Platform lane: risk scoring, reserved budget, bumping, phase split, escalation | Real code, tested; risk weights are assumptions |
| Engineering signals (monitoring, dependencies, git churn, incidents, hosting cost) | Synthetic data |
| Jira filing and workflow | Mock by default; Jira Cloud adapter tested against a stand-in API, not yet against a live site |
| Ticket text and draft code | Scripted by default; live Claude option included, not yet run here |
| Approval decisions in the benchmark | Simulated by fixed rules, not a person |
| Build and deploy | Simulated as Jira transitions; no code is merged |

## The two lanes

| | Product lane | Platform lane |
| --- | --- | --- |
| Signals | Pendo usage, Jira backlog, Salesforce losses | Monitoring, dependency age and CVEs, git churn, incidents, hosting cost |
| Output | Ticket with spec and a draft code diff | Design proposal: problem, three options, migration plan, effort, owner |
| Measured by | Revenue at stake, payback | Risk score, revenue exposed |
| Approver | Product lead | Engineering lead |
| Budget | Remaining capacity | 30% of engineering capacity, reserved |

Both lanes share one register in Jira. When a platform design touches code that a product ticket already covers, it upgrades that ticket rather than filing a duplicate.

## How work is filed

- Ideas of 4 or more engineer-weeks are **epics**; the model proposes 3 to 6 stories and code checks them against the estimate, flagging a gap over 25%. Stories are created only when the epic is approved, and move with it.
- Smaller ideas are single stories.
- Every decision is written on the ticket with who made it and the numbers it rested on; re-opened ideas get a comment showing only what changed.
- Every dollar at stake has its own evidence line (deal or renewal, account, amount). Each ticket states its assumptions and a simulated date for each week.
- Priority comes from payback (High under 3 months) or platform risk; metric-only ideas are Low.
- When the stories add to more than 25% over the rule estimate, cost and payback use the larger figure, and the ticket shows both.
- A severe usage problem with no revenue evidence yet is parked, not rejected.
- **Discovery gate:** approved product epics go to Discovery for 2 weeks before any story exists. The model drafts the riskiest assumption, a test and a pass mark; a designer runs it with the customers behind the idea (simulated in this prototype) and can change the scope. Platform and tech-debt work skip it.
- Build time follows the story weeks (two engineers per epic); stories finish in order. Signals stop after week 12 and work in flight runs on for two more weeks.

## Cadence

| Clock | Cadence | Why |
| --- | --- | --- |
| Assessment | Weekly | Signals are cheap to read; the register stops repeats |
| Decisions | Weekly in the simulation; fortnightly in practice | Leads batch approvals in a review |
| Release | When ready, behind a feature flag | Shipping and judging are separate |
| Measurement | 6 weeks after release (SETTLE) | Deals and renewals lag; no new proposals on that code meanwhile |

## The split

- **The model** writes the ticket title, a two-sentence spec and a draft code change from evidence that code has already gathered.
- **Code** decides the bucket, the cost, the payback, whether the idea is a repeat, and whether it touches a protected area.
- **A person** decides what ships.

## Results: Kestrel Compliance, 12 synthetic weeks

Kestrel Compliance makes Sheetwise, a safety data sheet library with 140 customer accounts.

| Run | Proposals to approver | Repeats | Jira tickets |
| --- | --- | --- | --- |
| Without register | 33 | 29 (88%) | 74 |
| With register | 7 | 3 (43%) | 8 |

Ticket counts include both lanes. Every repeat with the register on came back because its evidence grew. Supplier chase emails were rejected at $58,000, parked at $162,000 and approved at $360,000, all on one ticket.

### Platform lane, same 12 weeks

- The PDF parser replacement (3 known CVEs) and the Python 3.8 upgrade were approved in week 1 and reached Done in weeks 7 and 11.
- The async export design found a parked tech-debt ticket on the same code, upgraded it, and was approved.
- Database partitioning, after three sev-2 outages, could not fit the quarter's reserved budget even after bumping lower-risk queued work. It was escalated to the CTO and a 4-week phase one (read replicas) was approved and started.

The lesson: a fixed budget spent first-come rewards whatever shows up early, and the largest fixes rarely fit a quarter. The loop has to bump, split and escalate, as a good engineering lead would.

## Scorecard: noise, decoys and weak signals

`python scorecard.py` runs 20 noisy versions of the data, then 20 hard ones (half the real lost deals removed, milder export failures, decoy losses five times larger). A loss reason counts only once it appears across 3 or more accounts.

| Runs | Real problems missed | Decoys shown per run | Decoys approved |
| --- | --- | --- | --- |
| Normal | 0 of 20 | about 2 | 0 |
| Hard | 12 of 20 | about 2 | 3 |

Before the three-account rule, the hard runs approved 12 decoys. Every hard-run miss was supplier chase emails, and none was rejected:

- In 6 runs the signal was genuinely absent (two or fewer accounts left in the data), so not proposing it was correct.
- In 6 runs it first reached three accounts in week 11, was proposed, and was parked with $109,000 to $241,000 behind it. It was waiting, not lost; the 12-week window simply ended.

Two changes got it there. Every ticket now shows how many customer accounts are behind it, and the approver treats breadth as well as dollars: 4 or more accounts with $100,000 or more is approved, 3 or more is never rejected outright, and a rejected idea comes back when 2 or more new accounts join it. Before those changes, the engine found the problem and the dollar-only approval rule turned it down.

## Run it

    python engine.py              # benchmark; writes data/run.json and web/index.html
    open web/index.html           # the demo
    python -m pytest              # register, comeback rule and guard tests
    MODEL=claude python engine.py # live model (needs ANTHROPIC_API_KEY)

For live Jira, put JIRA_URL, JIRA_EMAIL, JIRA_TOKEN and JIRA_PROJECT in a `.env` file (never committed), then:

    python run_live.py check   # credentials, project and statuses
    python run_live.py seed    # synthetic Kestrel backlog
    python run_live.py run     # 12 weeks, both lanes, in Jira
    python run_live.py reset   # delete what backloop created

Use a sandbox project. `test_realjira.py` runs the full engine through the live adapter against a stand-in Jira API.

## Leadership dashboard

    python3 run_live.py export && python3 make_dashboard.py   # from your Jira board
    python3 make_dashboard.py --offline                        # from a fresh offline run

`web/dashboard.html` is built from the exported board, so every row is a ticket and every number traces to one: stage and story progress, customers and money at the last decision, the dated decision trail, next quarter's release order on one shared engineering team, and settling and outcome-review dates. Simulated outcomes are shown only when toggled and are labelled. `data/usage.json` records model calls and tokens from a live run, for costing.

## Assumptions

$4,000 per loaded engineer-week. 30% win-back on lost revenue. Title matching uses a small synonym list; a production version should compare meaning with embeddings.

## Files

engine.py (loop, register, costs, both lanes) · arch.py (platform lane) · model.py (model and guard) · jira.py (mock and Jira Cloud) · test_engine.py (20 tests) · data/ (synthetic Pendo, Jira, Salesforce, accounts) · web/ (demo)
