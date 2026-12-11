# roadmap-loop

A working slice of self-improving software. Each week it reads product usage, the backlog and the sales pipeline, proposes features, files them in Jira the way a product manager would, drafts the code change, costs each one, and stops for a person to approve, reject or park it.

It is not recursive self-improvement. The model never changes; it improves the product, and a person approves every step.

## What is real and what is simulated

| Part | Status |
| --- | --- |
| Signal gathering from usage, backlog and sales data | Real code, run on synthetic data |
| Register that stops repeat proposals (title and code path) | Real code, tested |
| Rule that lets a rejected idea return when the money behind it grows | Real code, tested |
| Buckets, build cost, upkeep, human role, payback | Real code; rates are assumptions |
| Guard that blocks pricing, billing, login and permissions changes | Real code, tested |
| Jira filing and workflow | Mock by default; Jira Cloud adapter included, not yet run against a live site |
| Ticket text and draft code | Scripted by default; live Claude option included, not yet run here |
| Approval decisions in the benchmark | Simulated by fixed rules, not a person |
| Build and deploy | Simulated as Jira transitions; no code is merged |

## The split

- **The model** writes the ticket title, a two-sentence spec and a draft code change from evidence that code has already gathered.
- **Code** decides the bucket, the cost, the payback, whether the idea is a repeat, and whether it touches a protected area.
- **A person** decides what ships.

## Results: Kestrel Compliance, 12 synthetic weeks

Kestrel Compliance makes Sheetwise, a safety data sheet library with 140 customer accounts.

| Run | Proposals to approver | Repeats | Jira tickets |
| --- | --- | --- | --- |
| Without register | 44 | 39 (89%) | 44 |
| With register | 9 | 4 (44%) | 5 |

Every repeat with the register on came back because its evidence grew. Supplier chase emails were rejected at $58,000, parked at $162,000 and approved at $360,000, all on one ticket.

## Run it

    python engine.py              # benchmark; writes data/run.json and web/index.html
    open web/index.html           # the demo
    python -m pytest              # register, comeback rule and guard tests
    MODEL=claude python engine.py # live model (needs ANTHROPIC_API_KEY)

For live Jira, set JIRA_URL, JIRA_EMAIL, JIRA_TOKEN and JIRA_PROJECT, and pass `jira=RealJira()` to `run()`. Use a sandbox project.

## Assumptions

$4,000 per loaded engineer-week. 30% win-back on lost revenue. Title matching uses a small synonym list; a production version should compare meaning with embeddings.

## Files

engine.py (loop, register, costs) · model.py (model and guard) · jira.py (mock and Jira Cloud) · test_engine.py · data/ (synthetic Pendo, Jira, Salesforce, accounts) · web/ (demo)
