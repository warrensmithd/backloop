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

def generic(signal):
    """A signal with no known feature: propose a fix to investigate. Bucket starts as metric only; money upgrades it."""
    slug = re.sub(r"[^a-z]+", "_", signal.lower()).strip("_")
    t = f"Investigate {signal.replace('_', ' ')}"
    CAT.setdefault(t, ("Metric only", f"src/{slug}/", 3, .10, 0, "None"))
    return t

def proposals(w, rnd):
    """The model's job (mocked offline): turn signals into proposals with evidence and revenue at stake."""
    P = {}
    def add(t, ev, usd=0, acct=None):
        p = P.setdefault(t, {"title": t, "evidence": [], "usd": 0}); p["evidence"].append(ev); p["usd"] += usd
        p.setdefault("accts", set())
        if acct: p["accts"].add(acct)
        p["n_accounts"] = len(p["accts"])
    for f in sorted({p["feature"] for p in pendo}):
        r = [p for p in pendo if p["week"] == weeks[w] and p["feature"] == f and tier[p["account_id"]] == "Enterprise"]
        s = sum(int(x["events_started"]) for x in r); c = sum(int(x["events_completed"]) for x in r)
        if s and c / s < .6:
            t = SRC.get(f) or generic(f)
            add(t, f"Pendo: {f} completes {c/s:.0%} for Enterprise")
    MIN_ACCOUNTS = 3   # a loss reason counts only once it shows up across this many different accounts
    breadth = {}
    for o in sf:
        if o["week"] <= w and o["stage"] == "Closed Lost": breadth.setdefault(o["loss_reason"], set()).add(o["account_id"])
    for o in sf:
        if len(breadth.get(o["loss_reason"], ())) < MIN_ACCOUNTS: continue
        if o["week"] <= w and o["stage"] == "Closed Lost" and o["loss_reason"] not in ("Price", "Budget freeze", "Chose competitor"):
            SRC.setdefault(o["loss_reason"], generic(o["loss_reason"]))
            add(SRC[o["loss_reason"]], f"Salesforce: lost {o['opp_id']} ({o['loss_reason']})", int(o["amount"]), o["account_id"])
    if "Chunked bulk export for large libraries" in P:
        for o in sf:
            if o["week"] <= w and o["renewal_risk"] == "True" and o["tier"] == "Enterprise": P["Chunked bulk export for large libraries"]["accts"].add(o["account_id"])
        P["Chunked bulk export for large libraries"]["n_accounts"] = len(P["Chunked bulk export for large libraries"]["accts"])
        P["Chunked bulk export for large libraries"]["usd"] += sum(int(o["amount"]) for o in sf
            if o["week"] <= w and o["renewal_risk"] == "True" and o["tier"] == "Enterprise")
    if rnd[w][0] < .5: add("Refactor export job queue", "Jira: export times out over 2,000 sheets")
    if rnd[w][1] < .6: add("Theme switcher", "Pendo: dashboard sessions up 4%")
    return list(P.values())

def cost(p):
    """Code's job: cost and payback, never the model's."""
    b, path, ew, up, hum, role = CAT[p["title"]]
    if b == "Metric only" and p["usd"] > 0: b = "New revenue"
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
    grew = p.get("n_accounts", 0) >= last.get("accts", 0) + 2     # two or more new customers behind it
    if last["status"] == "rejected": return "resurfaced" if p["usd"] >= 1.5 * last["usd"] + 50000 or grew else "suppressed"
    return "merged" if p["usd"] > last["usd"] * 1.2 or grew else "suppressed"

def simulated_approver(p):
    """Stands in for a person in the benchmark only."""
    if p["bucket"] == "Metric only": return "rejected"
    n = p.get("n_accounts", 0)
    if p["usd"] >= 250000 or (n >= 4 and p["usd"] >= 100000): return "approved"
    if n >= 3 and p["bucket"] != "Tech debt": return "parked"   # broad support is never rejected outright
    if p["bucket"] == "Tech debt": return "parked"
    return "rejected" if p["usd"] < 100000 else "parked"

from jira import MockJira
from model import get_model, guard
from arch import platform_proposals, design_doc, engineering_lead

def describe(p):
    ev = "\n".join(f"- {e}" for e in dict.fromkeys(p["evidence"]))
    pb = f"{p['payback_months']} months" if p["payback_months"] else "no revenue case"
    return (f"{p.get('spec', '')}\n\n*Why*\n{ev}\n\n*Bucket*: {p['bucket']}\n*Code*: {p['path']}\n"
            f"*Build*: ${p['build']:,}  *Upkeep*: ${p['upkeep']:,}/yr  *Human role*: {p['human']}\n"
            f"*Customers behind it*: {p.get('n_accounts', 0)} accounts  *At stake*: ${p['usd']:,}  *Win-back*: ${p['value']:,.0f}  *Payback*: {pb}\n\n*Draft change*\n{{code}}\n{p.get('diff', '')}\n{{code}}")

def register(J):
    """The register is Jira: every ai-proposed ticket, its last decision and the money at that decision."""
    return [dict(title=i["summary"], path=i["fields"]["code_path"], usd=i["fields"]["usd_at_decision"], accts=i["fields"].get("accounts_at_decision", 0), lane=i["fields"].get("lane", "Product"),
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
            d = M.draft(p["path"], list(dict.fromkeys(p["evidence"])), bucket=p["bucket"])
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
                key = prior[-1]["key"]; J.set_fields(key, usd_at_decision=p["usd"], accounts_at_decision=p.get("n_accounts", 0))
                J.comment(key, f"{v}: evidence now ${p['usd']:,}\n" + describe(p), wk)
                J.update_description(key, describe(p))   # the ticket always shows the latest case
                if J.status(key) != "Proposed": J.transition(key, "Proposed", wk, note=v)
            else:
                key = J.create(p["title"], describe(p), ["ai-proposed", p["bucket"].lower().replace(" ", "-")],
                               {"code_path": p["path"], "usd_at_decision": p["usd"], "accounts_at_decision": p.get("n_accounts", 0), "build": p["build"], "upkeep": p["upkeep"]}, wk)
            d = simulated_approver(p)
            wl["shown"].append({k: p[k] for k in ("title", "bucket", "path", "spec", "diff", "build", "upkeep", "human", "usd", "value", "payback_months")} | {"n_accounts": p.get("n_accounts", 0)}
                               | {"evidence": list(dict.fromkeys(p["evidence"])), "verdict": v, "key": key, "decision": d})
            J.transition(key, d.capitalize(), wk, by="product-lead")
            if d == "approved": build_queue.append(key)
    return shown, rep, J, log

def run_platform(J, log, use_register=True):
    """Platform lane over the same 12 weeks and Jira. Approved designs queue, start one at a time,
    and move through In Progress, In Review and Done. A bigger risk can bump queued work."""
    import math
    from arch import BUDGET
    queue, active, committed, shown, bumped = [], None, 0, 0, []
    crew = 8 * 0.30                                       # engineers on the platform lane
    for w in range(12):
        wk = w + 1; wl = log[w]; wl.setdefault("platform", [])
        # 1. progress the active job, then start the next queued one
        if active:
            active["left"] -= 1
            if active["left"] == 0 and J.status(active["key"]) == "In Progress":
                J.transition(active["key"], "In Review", wk, by="platform-team", note="Design implemented; PR opened"); active["left"] = 1
            elif active["left"] == 0:
                J.transition(active["key"], "Done", wk, by="platform-team", note=f"Deployed, release 2026.{wk}"); active = None
        if not active and queue:
            active = queue.pop(0); active["left"] = math.ceil(active["weeks"] / crew)
            J.transition(active["key"], "In Progress", wk, by="platform-team")
        # 2. new proposals, highest risk first
        R = register(J)
        for p in sorted(platform_proposals(wk, sf, tier), key=lambda x: -x["risk"]):
            paths = [p["path"]] + p["covers"]
            prior = [r for r in R if r["path"] in paths or same_title(r["title"], p["title"])]
            if use_register and prior:
                last = prior[-1]
                if last["lane"] == "Platform" and last["status"] != "parked" or last["status"] in ("approved", "shipped", "in progress", "in review", "done"):
                    wl["filtered"].append({"title": p["title"], "why": f"matches {last['key']} ({last['status']})"}); continue
                key = last["key"]
                if last["lane"] == "Platform" and p["risk"] <= J.get_fields(key).get("risk", 0):
                    wl["filtered"].append({"title": p["title"], "why": f"parked as {key}; risk unchanged"}); continue
                J.comment(key, f"Platform lane, risk score {p['risk']}. Design proposal:\n" + design_doc(p), wk)
                J.update_description(key, design_doc(p))
                J.set_fields(key, lane="Platform", weeks=p["weeks"], risk=p["risk"])
                verdict = f"upgraded {key}" if last["lane"] != "Platform" else "risk grew"
                J.transition(key, "Proposed", wk, note=verdict)
            else:
                key = J.create(p["title"], design_doc(p), ["ai-proposed", "platform", "design-proposal"],
                               {"code_path": p["path"], "usd_at_decision": p["usd"], "build": p["build"], "upkeep": p["upkeep"],
                                "lane": "Platform", "weeks": p["weeks"], "risk": p["risk"]}, wk)
                verdict = "new"
            d, bump = engineering_lead(p, committed, queue)
            for q in bump:
                queue.remove(q); committed -= q["weeks"]
                J.transition(q["key"], "Parked", wk, by="engineering-lead", note=f"Bumped for {key} (risk {p['risk']} vs {q['risk']})")
                bumped.append((wk, q["key"], key))
            J.transition(key, d.capitalize(), wk, by="engineering-lead")
            if d == "parked" and p["risk"] >= 9 and not J.get_fields(key).get("escalated"):
                # too big for the lane and too risky to wait: phase 1 now, the full fix escalated past the lane budget
                J.set_fields(key, escalated=True)
                J.comment(key, f"Escalated to CTO: risk {p['risk']} exceeds what the platform budget can absorb this quarter. "
                               f"Phase 1 (read replicas, 4 weeks) filed to cut outage risk now.", wk)
                ph = J.create(f"Phase 1: {p['title'].lower()} (read replicas)", "Interim step from the parent design: read replicas to take load off the primary.\n" + design_doc(p),
                              ["ai-proposed", "platform", "phase-1"], {"code_path": p["path"] + "#phase1", "usd_at_decision": p["usd"], "build": 4 * 4000,
                              "upkeep": 1600, "lane": "Platform", "weeks": 4, "risk": p["risk"], "parent": key}, wk)
                d1, b1 = engineering_lead(dict(p, weeks=4), committed, queue)
                J.transition(ph, d1.capitalize(), wk, by="engineering-lead")
                if d1 == "approved": committed += 4; queue.insert(0, dict(key=ph, weeks=4, risk=p["risk"]))
                wl["platform"].append({"key": ph, "title": f"Phase 1 of {key}", "verdict": "phase split", "decision": d1, "risk": p["risk"], "weeks": 4,
                                       "build": 16000, "usd": p["usd"], "evidence": p["evidence"], "options": "", "migration": "", "bumped": []})
            if d == "approved":
                committed += p["weeks"]; queue.append(dict(key=key, weeks=p["weeks"], risk=p["risk"]))
                queue.sort(key=lambda q: -q["risk"])
            shown += 1
            wl["platform"].append({"key": key, "title": p["title"], "verdict": verdict, "decision": d, "risk": p["risk"], "weeks": p["weeks"],
                                   "build": p["build"], "usd": p["usd"], "evidence": p["evidence"], "options": p["options"],
                                   "migration": p["migration"], "bumped": [q["key"] for q in bump]})
    return shown, committed, bumped

if __name__ == "__main__":
    import json
    out = {}
    for use in (False, True):
        s, r, J, log = run(use)
        ps, used, bumped = run_platform(J, log, use)
        print(f"  platform lane: {ps} decisions, {used} engineer-weeks committed, bumps: {bumped}")
        out["with" if use else "without"] = {"shown": s, "repeats": r, "log": log,
            "tickets": [{k: i[k] for k in ("key", "summary", "status", "history", "comments")} for i in J.issues.values()]}
        print(f"{'With' if use else 'Without'} register: {s} shown, {r} repeats ({r/s:.0%}), {len(J.issues)} Jira tickets")
    for i in J.issues.values():
        print(f"  {i['key']}  {i['summary']:<42} {i['status']:<9} " + " > ".join(f"w{h[0]} {h[2]}" for h in i["history"]))

    (D / "run.json").write_text(json.dumps(out, indent=1))
    html = (Path(__file__).parent / "web" / "template.html").read_text().replace("__RUN__", json.dumps(out))
    (Path(__file__).parent / "web" / "index.html").write_text(html)
    print("Wrote data/run.json and web/index.html")
