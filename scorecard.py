"""Scorecard: does the loop find the real problems in noisy data, and does it invent work from decoys?
Each seed adds noise to the synthetic data: random dips in feature completion (holiday weeks, a broken
tracking tag), extra lost deals for small one-off reasons, and +-25% noise on deal sizes.
Truth: the problems seeded on purpose. Everything else is a decoy."""
import copy, random, importlib, statistics as st
TRUE_PRODUCT = {"src/export/bulk.py", "src/suppliers/requests.py"}
TRUE_PLATFORM = {"src/parsing/sds_pdf.py", "runtime/python3.8", "db/primary"}
DECOY_REASONS = ["Missing SSO", "Wanted Spanish UI", "Needed on-prem", "Report colours", "Slow onboarding call"]

def noisy(engine, seed, hard=False):
    rnd = random.Random(seed)
    engine.pendo = copy.deepcopy(BASE["pendo"]); engine.sf = copy.deepcopy(BASE["sf"])
    if hard:   # weaker real signals: half the real lost deals vanish, export failures milder, decoys bigger
        engine.sf = [o for o in engine.sf if not (o["stage"] == "Closed Lost" and rnd.random() < .5)]
        for p in engine.pendo:
            if p["feature"] == "bulk_export": p["events_completed"] = str(int(int(p["events_started"]) * rnd.uniform(.5, .65)))
    for o in engine.sf: o["amount"] = str(int(int(o["amount"]) * rnd.uniform(.75, 1.25)))
    for _ in range(3):                                       # decoy dips: one feature, one week
        f = rnd.choice(["dashboard", "sds_search", "expiry_alerts", "sds_upload"]); wk = rnd.choice(engine.weeks)
        for p in engine.pendo:
            if p["feature"] == f and p["week"] == wk: p["events_completed"] = str(int(int(p["events_started"]) * .4))
    accts = [a for a in engine.acc]
    for k in range(rnd.randint(3, 6)):                       # decoy lost deals, small and scattered
        a = rnd.choice(accts)
        engine.sf.append(dict(opp_id=f"DEC{k}", account_id=a["account_id"], tier=a["tier"], amount=str(rnd.randint(8000, 40000) * (5 if hard else 1)),
                              stage="Closed Lost", loss_reason=rnd.choice(DECOY_REASONS), renewal_risk="False", week=rnd.randint(0, 11)))
    engine.SRC.clear(); engine.SRC.update(BASE["SRC"]); engine.CAT.clear(); engine.CAT.update(BASE["CAT"])

def score(J):
    tickets = list(J.issues.values())
    moved = lambda i: any(h[2] in ("Approved", "Done") for h in i["history"]) or i["fields"].get("escalated")
    paths = lambda pred: {i["fields"]["code_path"].split("#")[0] for i in tickets if pred(i)}
    acted = paths(moved); shown = paths(lambda i: True)
    found = (TRUE_PRODUCT | TRUE_PLATFORM | {"src/export/queue.py"}) & acted
    missed = (TRUE_PRODUCT | TRUE_PLATFORM) - acted
    decoy_shown = shown - TRUE_PRODUCT - TRUE_PLATFORM - {"src/export/queue.py", "src/audit/log.py", "src/ui/theme.ts"}
    decoy_approved = {p for p in decoy_shown if p in acted}
    return len(missed), sorted(missed), len(decoy_shown), len(decoy_approved), sorted(decoy_approved)

if __name__ == "__main__":
    import engine
    BASE = dict(pendo=copy.deepcopy(engine.pendo), sf=copy.deepcopy(engine.sf), SRC=dict(engine.SRC), CAT=dict(engine.CAT))
    for hard in (False, True):
        rows = []
        for seed in range(20):
            noisy(engine, seed, hard)
            s, r, J, log = engine.run(True); engine.run_platform(J, log, True)
            rows.append(score(J))
        print(f"20 noisy runs, {'HARD: weak real signals, large decoys' if hard else 'normal'}")
        print(f"  real problems missed: {sum(r[0] for r in rows)}; runs with a miss: {sum(1 for r in rows if r[0])}")
        from collections import Counter
        print("    missed:", Counter(m for r in rows for m in r[1]).most_common())
        print(f"  decoys shown to an approver: mean {st.mean(r[2] for r in rows):.1f} per run, max {max(r[2] for r in rows)}")
        print(f"  decoys approved: {sum(r[3] for r in rows)}", Counter(m for r in rows for m in r[4]).most_common())
