"""Weekly roadmap loop for Sheetwise (Kestrel Compliance, dummy data).
Read signals, propose features, check the register, cost them, stop for a human."""
import csv, re, random
from pathlib import Path
D = Path(__file__).parent / "data"
RATE, WIN = 4000, 0.30   # loaded $ per engineer-week; win-back rate on lost revenue
load = lambda n: list(csv.DictReader(open(D / f"{n}.csv")))
pendo, sf, acc = load("pendo_usage"), load("salesforce_opps"), load("accounts")
tier = {a["account_id"]: a["tier"] for a in acc}
for i, o in enumerate(sf): o["week"] = i % 12
weeks = sorted({p["week"] for p in pendo})

# Catalogue: title -> bucket, code path, engineer-weeks, upkeep share, extra human cost per year, human role
CAT = {
 "Chunked bulk export for large libraries": ("Reduced churn", "src/export/bulk.py", 6, .15, 0, "None"),
 "Automated supplier chase emails": ("New revenue", "src/suppliers/requests.py", 4, .20, 12480, "Compliance ops reviews flagged emails, ~4 hrs/week"),
 "Change history for every sheet": ("New revenue", "src/audit/log.py", 8, .10, 0, "None"),
 "Refactor export job queue": ("Tech debt", "src/export/queue.py", 3, .05, 0, "None"),
 "Theme switcher": ("Metric only", "src/ui/theme.ts", 2, .10, 0, "None"),
}
SRC = {"bulk_export": "Chunked bulk export for large libraries", "Bulk export too slow": "Chunked bulk export for large libraries",
       "No supplier automation": "Automated supplier chase emails", "Missing audit trail": "Change history for every sheet",
       "audit_log": "Change history for every sheet"}

def proposals(w, rnd):
    """The model's job (mocked offline): turn signals into proposals with evidence and revenue at stake."""
    P = {}
    def add(t, ev, usd=0):
        p = P.setdefault(t, {"title": t, "evidence": [], "usd": 0}); p["evidence"].append(ev); p["usd"] += usd
    for f in ("bulk_export", "audit_log"):
        r = [p for p in pendo if p["week"] == weeks[w] and p["feature"] == f and tier[p["account_id"]] == "Enterprise"]
        s = sum(int(x["events_started"]) for x in r); c = sum(int(x["events_completed"]) for x in r)
        if s and c / s < .6: add(SRC[f], f"Pendo: {f} completes {c/s:.0%} for Enterprise")
    for o in sf:
        if o["week"] <= w and o["stage"] == "Closed Lost" and o["loss_reason"] in SRC:
            add(SRC[o["loss_reason"]], f"Salesforce: lost {o['opp_id']} ({o['loss_reason']})", int(o["amount"]))
    if "Chunked bulk export for large libraries" in P:
        P["Chunked bulk export for large libraries"]["usd"] += sum(int(o["amount"]) for o in sf
            if o["week"] <= w and o["renewal_risk"] == "True" and o["tier"] == "Enterprise")
    if rnd[w][0] < .5: add("Refactor export job queue", "Jira: export times out over 2,000 sheets")
    if rnd[w][1] < .6: add("Theme switcher", "Pendo: dashboard sessions up 4%")
    return list(P.values())

def cost(p):
    """Code's job: cost and payback, never the model's."""
    b, path, ew, up, hum, role = CAT[p["title"]]
    build = ew * RATE; upkeep = round(build * up) + hum; value = p["usd"] * WIN
    return dict(bucket=b, path=path, build=build, upkeep=upkeep, human=role, value=value,
                payback_months=round((build + upkeep) / value * 12, 1) if value else None)

SYN = {"chase": "reminder", "nudge": "reminder", "follow": "reminder", "remind": "reminder", "vendor": "supplier",
       "history": "audit", "trail": "audit", "change": "audit", "theme": "dark", "switcher": "mode", "chunked": "fast",
       "faster": "fast", "download": "export"}
STOP = {"for", "the", "a", "an", "every", "of", "to", "at", "on", "large", "libraries", "automated", "auto", "up"}
def words(s): return {SYN.get(w, w) for w in re.findall(r"[a-z]+", s.lower())} - STOP
def same_title(a, b):
    A, B = words(a), words(b); return len(A & B) / max(1, len(A | B)) >= 0.34

def check(p, R):
    """Code's job: the register. A repeat shares the code path OR means the same thing by title.
    A rejected idea comes back only on materially more money."""
    hits = [r for r in R if r["path"] == p["path"] or same_title(r["title"], p["title"])]
    if not hits: return "new"
    last = hits[-1]
    if last["status"] in ("approved", "shipped"): return "suppressed"
    if last["status"] == "rejected": return "resurfaced" if p["usd"] >= 1.5 * last["usd"] + 50000 else "suppressed"
    return "merged" if p["usd"] > last["usd"] * 1.2 else "suppressed"

def simulated_approver(p):
    """Stands in for a person in the benchmark only."""
    if p["bucket"] == "Metric only": return "rejected"
    if p["usd"] >= 250000: return "approved"
    if p["bucket"] == "Tech debt": return "parked"
    return "rejected" if p["usd"] < 100000 else "parked"

from jira import MockJira
from model import get_model, guard

def describe(p):
    ev = "\n".join(f"- {e}" for e in dict.fromkeys(p["evidence"]))
    pb = f"{p['payback_months']} months" if p["payback_months"] else "no revenue case"
    return (f"{p.get('spec', '')}\n\n*Why*\n{ev}\n\n*Bucket*: {p['bucket']}\n*Code*: {p['path']}\n"
            f"*Build*: ${p['build']:,}  *Upkeep*: ${p['upkeep']:,}/yr  *Human role*: {p['human']}\n"
            f"*At stake*: ${p['usd']:,}  *Win-back*: ${p['value']:,.0f}  *Payback*: {pb}\n\n*Draft change*\n{{code}}\n{p.get('diff', '')}\n{{code}}")

def register(J):
    """The register is Jira: every ai-proposed ticket, its last decision and the money at that decision."""
    return [dict(title=i["summary"], path=i["fields"]["code_path"], usd=i["fields"]["usd_at_decision"],
                 status={"Done": "shipped", "In Progress": "approved", "In Review": "approved"}.get(i["status"], i["status"].lower()),
                 key=i["key"]) for i in J.search()]

def run(use_register, seed=7, jira=None):
    random.seed(seed); rnd = [(random.random(), random.random()) for _ in range(12)]
    J = jira or MockJira(D / "jira_live.json"); M = get_model(); blocked = 0; log = []; seen, shown, rep, build_queue = set(), 0, 0, []
    for w in range(12):
        wk = w + 1
        for key in list(build_queue):            # approved work moves through Jira to production
            st = J.status(key)
            nxt = {"Approved": "In Progress", "In Progress": "In Review", "In Review": "Done"}[st]
            note = {"In Review": "PR opened", "Done": "Deployed to production, release 2026.%d" % wk}.get(nxt, "")
            J.transition(key, nxt, wk, by="dev-team", note=note)
            if nxt == "Done": build_queue.remove(key)
        R = register(J); wl = {"week": wk, "shown": [], "filtered": [], "blocked": []}; log.append(wl)
        for p in proposals(w, rnd):
            p.update(cost(p))
            d = M.draft(p["path"], list(dict.fromkeys(p["evidence"])))
            g = guard(p["path"], d)
            if g != "ok": blocked += 1; wl["blocked"].append({"path": p["path"], "why": g}); continue
            p["title"], p["spec"], p["diff"] = d["title"], d["spec"], d["diff"]
            v = check(p, R) if use_register else "new"
            if v == "suppressed":
                last = [r for r in R if r["path"] == p["path"] or same_title(r["title"], p["title"])][-1]
                wl["filtered"].append({"title": p["title"], "why": f"matches {last['key']} ({last['status']} at ${last['usd']:,}); evidence now ${p['usd']:,}"})
                continue
            shown += 1; rep += p["title"] in seen; seen.add(p["title"])
            prior = [r for r in R if r["path"] == p["path"] or same_title(r["title"], p["title"])] if use_register else []
            if prior and v in ("merged", "resurfaced"):   # reopen the same ticket, don't file a duplicate
                key = prior[-1]["key"]; J.set_fields(key, usd_at_decision=p["usd"])
                J.comment(key, f"{v}: evidence now ${p['usd']:,}\n" + describe(p), wk)
                if J.status(key) != "Proposed": J.transition(key, "Proposed", wk, note=v)
            else:
                key = J.create(p["title"], describe(p), ["ai-proposed", p["bucket"].lower().replace(" ", "-")],
                               {"code_path": p["path"], "usd_at_decision": p["usd"], "build": p["build"], "upkeep": p["upkeep"]}, wk)
            d = simulated_approver(p)
            wl["shown"].append({k: p[k] for k in ("title", "bucket", "path", "spec", "diff", "build", "upkeep", "human", "usd", "value", "payback_months")}
                               | {"evidence": list(dict.fromkeys(p["evidence"])), "verdict": v, "key": key, "decision": d})
            J.transition(key, d.capitalize(), wk, by="product-lead")
            if d == "approved": build_queue.append(key)
    return shown, rep, J, log

if __name__ == "__main__":
    import json
    out = {}
    for use in (False, True):
        s, r, J, log = run(use)
        out["with" if use else "without"] = {"shown": s, "repeats": r, "log": log,
            "tickets": [{k: i[k] for k in ("key", "summary", "status", "history", "comments")} for i in J.issues.values()]}
        print(f"{'With' if use else 'Without'} register: {s} shown, {r} repeats ({r/s:.0%}), {len(J.issues)} Jira tickets")
    for i in J.issues.values():
        print(f"  {i['key']}  {i['summary']:<42} {i['status']:<9} " + " > ".join(f"w{h[0]} {h[2]}" for h in i["history"]))

    (D / "run.json").write_text(json.dumps(out, indent=1))
    html = (Path(__file__).parent / "web" / "template.html").read_text().replace("__RUN__", json.dumps(out))
    (Path(__file__).parent / "web" / "index.html").write_text(html)
    print("Wrote data/run.json and web/index.html")
