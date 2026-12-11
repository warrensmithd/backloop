"""Platform lane: engineering signals -> design proposals (not diffs) for the engineering lead.
Shares the Jira register with the product lane, so a platform proposal and a product proposal
that touch the same code are recognised as the same idea."""
import csv
from pathlib import Path
D = Path(__file__).parent / "data"
RATE = 4000
CAPACITY_WEEKS = 8 * 12          # 8 engineers x 12 weeks per quarter
PLATFORM_SHARE = 0.30            # reserved so UI work cannot crowd this lane out

sig = list(csv.DictReader(open(D / "eng_signals.csv")))
def series(metric, target, upto):
    return [float(r["value"]) for r in sig if r["metric"] == metric and r["target"] == target and int(r["week"]) <= upto]

# Each design: what triggers it (code decides), and the design text (model's job; scripted offline)
DESIGNS = [
 dict(title="Move bulk export to an async worker and object storage", stories=[("Worker queue for export jobs", 4), ("Write export files to object storage", 3), ("Dual-write, migrate Enterprise tenants, retire old path", 3)], path="src/export/bulk.py",
      covers=["src/export/queue.py"], weeks=10, upkeep=0.10, owner="Platform team",
      trigger=lambda w: (s := series("p95_latency_ms", "src/export/bulk.py", w)) and s[-1] > 5500,
      why=lambda w: f"Monitoring: export p95 latency {series('p95_latency_ms','src/export/bulk.py',w)[-1]:,.0f} ms and rising every week",
      risk_usd=lambda w: 0, options="A: bigger thread pool (2 wks, buys a quarter). B: worker queue + S3 (10 wks). C: rewrite export as a separate service (20 wks).",
      migration="Dual-write for two weeks behind a flag, move Enterprise tenants first, retire the old path."),
 dict(title="Replace the SDS PDF parser and its vulnerable library", stories=[("Parser interface and new library behind a flag", 3), ("Side-by-side comparison on every upload for a month", 3), ("Cut over and retire pdfminer-2019", 2)], path="src/parsing/sds_pdf.py",
      covers=["lib/pdfminer-2019"], weeks=8, upkeep=0.10, owner="Platform team",
      trigger=lambda w: True,
      why=lambda w: f"Dependencies: 3 known CVEs in pdfminer-2019; monitoring: parser error rate {series('error_rate_pct','src/parsing/sds_pdf.py',w)[-1]}%; git: most-changed file",
      risk_usd=lambda w: 0, options="A: patch in place (1 wk, CVEs only). B: swap library behind an interface (8 wks). C: managed document AI service (6 wks, adds per-page cost).",
      migration="Run old and new parsers side by side on every upload for a month and compare outputs before cutting over."),
 dict(title="Upgrade from Python 3.8, past end of life", stories=[("CI and test suite on Python 3.12", 1), ("Upgrade blocked dependencies", 2), ("Roll out service by service", 2)], path="runtime/python3.8", covers=[], weeks=5, upkeep=0.0, owner="Platform team",
      trigger=lambda w: True, why=lambda w: "Dependencies: Python 3.8 has been out of support for 14 months",
      risk_usd=lambda w: 0, options="A: 3.12 in one step (5 wks). B: 3.10 then 3.12 (7 wks, lower risk).",
      migration="Upgrade CI first, then services one at a time, oldest dependencies last."),
 dict(title="Partition the primary database by tenant", stories=[("Read replicas to take load off the primary (phase 1)", 4), ("Partition the largest tables by tenant", 6), ("Move Enterprise tenants in waves", 4), ("Rollback tooling for each wave", 2)], path="db/primary", covers=[], weeks=16, upkeep=0.15, owner="Platform team + DBA",
      trigger=lambda w: sum(series("sev2_count", "db/primary", w)) >= 2,
      why=lambda w: f"Incidents: {int(sum(series('sev2_count','db/primary',w)))} sev-2 outages on the primary database; billing: ${series('hosting_usd_per_enterprise_tenant','db/primary',w)[-1]:,.0f} per Enterprise tenant per month and rising",
      risk_usd=lambda w: 0, options="A: read replicas (4 wks, eases load only). B: partition by tenant (16 wks). C: database per Enterprise tenant (24 wks, highest cost).",
      migration="Partition the largest tables first; move Enterprise tenants in waves with rollback at each wave."),
]

def platform_proposals(w, sf, tiers):
    out = []
    for d in DESIGNS:
        if not d["trigger"](w): continue
        # value for this lane = revenue exposed to the risk, plus hosting saved, plus incident hours
        ent_arr = sum(int(o["amount"]) for o in sf if o["tier"] == "Enterprise" and o["stage"] != "Closed Lost")
        incidents = int(sum(series("sev2_count", "db/primary", w))) if d["path"] == "db/primary" else 0
        exposure = ent_arr * (0.02 * incidents if incidents else 0.01)
        build = d["weeks"] * RATE
        risk = {"src/export/bulk.py": 4, "src/parsing/sds_pdf.py": 6, "runtime/python3.8": 3}.get(d["path"], 0) + 3 * incidents
        out.append(dict(risk=risk, title=d["title"], path=d["path"], covers=d["covers"], lane="Platform", bucket="Platform risk",
                        evidence=[d["why"](w)], usd=int(exposure), build=build, upkeep=round(build * d["upkeep"]),
                        weeks=d["weeks"], human=d["owner"], options=d["options"], migration=d["migration"],
                        stories=[{"title": t, "weeks": w} for t, w in d["stories"]]))
    return out

def design_doc(p):
    return (f"*Problem*\n" + "\n".join(f"- {e}" for e in p["evidence"]) +
            f"\n\n*Options*\n{p['options']}\n\n*Recommended migration*\n{p['migration']}\n\n"
            f"*Effort*: {p['weeks']} engineer-weeks (${p['build']:,})  *Upkeep*: ${p['upkeep']:,}/yr  *Owner*: {p['human']}\n"
            f"*Revenue exposed to this risk*: ${p['usd']:,}\n\n*Planned stories*\n" +
            "\n".join(f"- {s['title']} ({s['weeks']:g} wks)" for s in p.get("stories", [])))

BUDGET = CAPACITY_WEEKS * PLATFORM_SHARE
def engineering_lead(p, committed, queue):
    """Simulated approver. Approves within the reserved budget. If the budget is spent, a higher-risk proposal
    bumps approved work that has not started, lowest risk first. Returns (decision, keys to bump)."""
    if committed + p["weeks"] <= BUDGET: return "approved", []
    bump, free = [], BUDGET - committed
    for q in sorted(queue, key=lambda q: q["risk"]):
        if q["risk"] >= p["risk"]: break
        bump.append(q); free += q["weeks"]
        if free >= p["weeks"]: return "approved", bump
    return "parked", []
