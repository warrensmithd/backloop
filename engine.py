"""Weekly roadmap loop for Sheetwise (Kestrel Compliance, dummy data).
Read signals, propose features, check the register, cost them, stop for a human."""
import csv, re, random
from pathlib import Path
D = Path(__file__).parent / "data"
RATE, WIN = 4000, 0.30   # loaded $ per engineer-week; win-back rate on lost revenue
load = lambda n: list(csv.DictReader(open(D / f"{n}.csv")))
pendo, sf, acc = load("pendo_usage"), load("salesforce_opps"), load("accounts")
tier = {a["account_id"]: a["tier"] for a in acc}
name = {a["account_id"]: a["name"] for a in acc}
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
            add(SRC[o["loss_reason"]], f"Salesforce: lost {o['opp_id']}, {name[o['account_id']]}, ${int(o['amount']):,} ({o['loss_reason']})", int(o["amount"]), o["account_id"])
    if "Chunked bulk export for large libraries" in P:          # Enterprise renewals at risk, each named with its value
        for o in sf:
            if o["week"] <= w and o["renewal_risk"] == "True" and o["tier"] == "Enterprise":
                add("Chunked bulk export for large libraries",
                    f"Salesforce: renewal at risk {o['opp_id']}, {name[o['account_id']]}, ${int(o['amount']):,}", int(o["amount"]), o["account_id"])
    if rnd[w][0] < .5: add("Refactor export job queue", "Jira: export times out over 2,000 sheets")
    if rnd[w][1] < .6: add("Theme switcher", "Pendo: dashboard sessions up 4%")
    return list(P.values())

def usd(n): return f"${int(round(n)):,}"

def pl(n, word): return f"{n:g} {word}" + ("" if n == 1 else "s")

def cost(p, weeks=None):
    """Code's job: cost and payback, never the model's. weeks overrides the rule estimate."""
    b, path, ew, up, hum, role = CAT[p["title"]]
    ew = weeks or ew
    if b == "Metric only" and p["usd"] > 0: b = "New revenue"
    build = int(round(ew * RATE)); upkeep = int(round(build * up)) + hum; value = p["usd"] * WIN
    return dict(bucket=b, path=path, weeks=ew, build=build, upkeep=upkeep, human=role, value=value,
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

def severe(p):
    """A usage signal bad enough that no lead would reject it outright: completion under 40%."""
    return any(re.search(r"completes (\d+)%", x) and int(re.search(r"completes (\d+)%", x)[1]) < 40 for x in p["evidence"])

def simulated_approver(p):
    """Stands in for a person in the benchmark only."""
    if p["bucket"] == "Metric only": return "rejected"
    n = p.get("n_accounts", 0)
    if p["usd"] == 0 and severe(p): return "parked"          # a serious usage problem waits for revenue evidence
    if p["usd"] >= 250000 or (n >= 4 and p["usd"] >= 100000): return "approved"
    if n >= 3 and p["bucket"] != "Tech debt": return "parked"   # broad support is never rejected outright
    if p["bucket"] == "Tech debt": return "parked"
    return "rejected" if p["usd"] < 100000 else "parked"

from jira import MockJira, when
EPIC_WEEKS = 4      # work this size or larger is an epic with stories, not one story
SETTLE = 6          # weeks a release runs before its outcome is judged; no new proposals on that code meanwhile
RUNOUT = 2          # weeks after the last signal week in which approved work keeps moving
DISCOVERY_WEEKS = 2 # a designer tests the riskiest assumption before an approved product epic is built

# What the designer found. A person's job: simulated here, and labelled so on the ticket.
FINDINGS = {
 "src/suppliers/requests.py": ("Passed with changes",
    "Pass mark met. What the designer also learned: two of three compliance managers wanted suppliers to upload returned sheets "
    "through a secure link rather than reply by email, and found 7-day reminders pushy; the default is now 10 days.",
    [{"title": "Supplier upload link for returned sheets", "weeks": 1.0, "detail": "A secure link where the supplier uploads the sheet, replacing email attachments."}]),
 "src/export/bulk.py": ("Passed",
    "Pass mark met. What the designer also learned: both admins said a partial export with a failure report would unblock their audits; "
    "one asked to be emailed when it finishes, which is already in scope.", []),
}
from model import get_model, guard
from arch import platform_proposals, design_doc, engineering_lead

ASSUME = (f"*Assumptions*: ${RATE:,} per engineer-week, loaded. {WIN:.0%} of lost or at-risk revenue won back. "
          "Payback = (build + first-year upkeep) / win-back. Revenue counts only after release.")

def stories_block(p):
    s = p.get("stories") or []
    if not s: return ""
    total = sum(x["weeks"] for x in s); est = p.get("weeks_rules") or p.get("weeks", 0)
    lines = "\n".join(f"- {x['title']} ({pl(x['weeks'], 'wk')})" for x in s)
    check = (f"*Estimate check*: the stories add to {total:g} weeks against the {est:g}-week estimate. "
             + ("Over 25% apart, so cost and payback use the larger figure." if est and abs(total - est) / est > .25 else "Within 25%."))
    return f"\n\n*Planned stories*\n{lines}\n{check}"

def discovery_block(p):
    z = p.get("discovery")
    if not z: return ""
    return (f"\n\n*Discovery plan* (run by a designer before anything is built)\n- Riskiest assumption: {z['hypothesis']}\n"
            f"- Test: {z['test']}\n- Build only if: {z['success']}")

def needs_discovery(p): return p.get("weeks", 0) >= EPIC_WEEKS and p["bucket"] in ("New revenue", "Reduced churn")

def describe(p):
    ev = "\n".join(f"- {e}" for e in dict.fromkeys(p["evidence"]))
    pb = f"{p['payback_months']} months" if p["payback_months"] else "no revenue case"
    n = p.get("n_accounts", 0)
    return (f"{p.get('spec', '')}\n\n*Why*\n{ev}\n\n*Bucket*: {p['bucket']}\n*Code*: {p['path']}\n"
            f"*Build*: ${p['build']:,} ({pl(p.get('weeks', 0), 'engineer-week')}"
            + (f", raised from the rule estimate of {pl(p['weeks_rules'], 'week')} to match the story breakdown" if p.get("weeks_rules") else "") + ")"
            + f"  *Upkeep*: ${p['upkeep']:,}/yr  *Human role*: {p['human']}\n"
            f"*Customers behind it*: {pl(n, 'account')}  *At stake*: ${p['usd']:,}  *Win-back*: ${p['value']:,.0f}  *Payback*: {pb}"
            + stories_block(p) + discovery_block(p) + (f"\n*Draft check*: {p['diff_note']}" if p.get("diff_note") else "") + f"\n{ASSUME}\n*Written by*: {p.get('drafted_by') or 'unknown'}. Numbers, bucket and decision are set by code, never the model.\n\n*Draft change*\n{{code}}\n{p.get('diff', '') or 'No code change drafted.'}\n{{code}}")

def diff_check(path, diff):
    """Code's sanity check on the model's draft change."""
    if not diff.strip(): return "No code change drafted."
    if re.search(r"^--- a/", diff, re.M) and re.search(r"^@@ -0,0 ", diff, re.M):
        return "Inconsistent: the header edits an existing file but the change starts from an empty one. Treat as a sketch."
    return ""

def priority(p):
    if p.get("lane") == "Platform": return "High" if p.get("risk", 0) >= 6 else "Medium"
    if p["bucket"] == "Metric only": return "Low"
    return "High" if p["payback_months"] and p["payback_months"] < 3 else "Medium"

def reason(p, d):
    """The decision note written on the ticket: who decided, what, and on which numbers."""
    n, usd = p.get("n_accounts", 0), p["usd"]
    pb = f"payback {p['payback_months']} months" if p["payback_months"] else "no revenue case"
    est = f" Costed at {pl(p['weeks'], 'week')}, the larger of the rule estimate and the story breakdown." if p.get("weeks_rules") else ""
    if d == "approved": return f"Approved by product lead: ${usd:,} at stake across {pl(n, 'account')}, {pb}.{est}"
    if d == "parked" and usd == 0 and severe(p):
        sig = next(x for x in p["evidence"] if "completes" in x)
        return (f"Parked by product lead: serious usage problem ({sig.split(': ', 1)[1]}) but no revenue evidence yet. "
                "Returns as soon as a deal or renewal is tied to it.")
    if p["bucket"] == "Metric only": return "Rejected by product lead: metric only, no customer or revenue case."
    if p["bucket"] == "Tech debt": return "Parked by product lead: tech debt with no customer case yet; waits for capacity or platform review."
    if d == "parked": return (f"Parked by product lead: {pl(n, 'account')} and ${usd:,} at stake, below the approval bar "
                              "($250,000, or 4+ accounts with $100,000+). Returns when more customers or money join.")
    return f"Rejected by product lead: ${usd:,} across {pl(n, 'account')} is below the bar. Returns only if the evidence grows materially."

def delta(p, last):
    new = [x for x in dict.fromkeys(p["evidence"]) if x not in set(last.get("ev", []))]
    head = (f"Evidence grew since {when(last['week'])}: ${last['usd']:,} to ${p['usd']:,} at stake, "
            f"{pl(last['accts'], 'account')} to {pl(p.get('n_accounts', 0), 'account')}.") if last.get("week") else f"Evidence now ${p['usd']:,} at stake."
    return head + ("\nNew evidence:\n" + "\n".join(f"- {x}" for x in new) if new else "")

def spawn_stories(J, key, p, wk, by):
    """On approval, an epic gets its stories as child tickets, ready to build."""
    if J.get_fields(key).get("type") != "Epic" or J.get_fields(key).get("children"): return
    kids = []
    for i, s in enumerate(p.get("stories") or []):
        c = J.create(s["title"], f"Part of {key}: {p['title']}.\n\n{s.get('detail', '')}\n\n*Estimate*: {pl(s['weeks'], 'engineer-week')}",
                     ["ai-proposed-child", p["bucket"].lower().replace(" ", "-")],
                     {"code_path": f"{p['path']}#story-{i + 1}", "usd_at_decision": 0, "weeks": s["weeks"], "epic": key},
                     wk, issuetype="Story", parent=key, priority=priority(p))
        J.transition(c, "Approved", wk, by=by); kids.append(c)
    J.set_fields(key, children=kids)
    if kids: J.comment(key, f"{len(kids)} stories created: " + ", ".join(kids), wk)

PARALLEL = 2   # stories a team works on at once inside one epic, and engineer-weeks burned per calendar week

def finish_stories(J, key, done_weeks, wk):
    """Stories finish in order as engineer-weeks are burned; the next ones start as engineers free up."""
    kids, total = J.get_fields(key).get("children", []), 0
    started = 0
    for c in kids:
        total += J.get_fields(c).get("weeks", 0)
        st = J.status(c)
        if total <= done_weeks and st != "Done":
            for step in ("In Progress", "In Review", "Done"):
                if J.status(c) in (step, "Done"): continue
                J.transition(c, step, wk, by="dev-team")
        elif st not in ("Done",) and started < PARALLEL:
            if st == "Approved": J.transition(c, "In Progress", wk, by="dev-team")
            started += 1

def move(J, key, to, wk, by, note=""):
    """Move a ticket and its stories. Stories start a couple at a time, not all at once."""
    J.transition(key, to, wk, by=by, note=note)
    kids = J.get_fields(key).get("children", [])
    path = {"In Progress": ["In Progress"], "In Review": ["In Progress", "In Review"], "Done": ["In Progress", "In Review", "Done"]}.get(to, [])
    targets = kids[:PARALLEL] if to == "In Progress" else kids
    for c in targets:
        for step in path:
            if J.status(c) in (step, "Done"): continue
            try: J.transition(c, step, wk, by=by)
            except ValueError: pass

def register(J):
    """The register is Jira: every ai-proposed ticket, its last decision and the money at that decision."""
    return [dict(title=i["summary"], path=i["fields"]["code_path"], usd=i["fields"]["usd_at_decision"], accts=i["fields"].get("accounts_at_decision", 0), lane=i["fields"].get("lane", "Product"),
                 ev=i["fields"].get("evidence_at_decision", []), week=i["fields"].get("week_at_decision"), done_week=i["fields"].get("done_week"),
                 status={"Done": "shipped", "In Progress": "approved", "In Review": "approved", "Discovery": "approved"}.get(i["status"], i["status"].lower()),
                 key=i["key"]) for i in J.search()]

def run(use_register, seed=7, jira=None):
    random.seed(seed); rnd = [(random.random(), random.random()) for _ in range(12)]
    global LAST_MODEL
    J = jira or MockJira(D / "jira_live.json"); M = get_model(); LAST_MODEL = M; blocked = 0; log = []; seen, shown, rep, build_queue, discovery, build = set(), 0, 0, [], [], {}
    for w in range(12 + RUNOUT):              # signals stop after week 12; work in flight keeps moving
        wk = w + 1
        for item in list(discovery):            # designer testing before build
            if wk < item["until"]: continue
            key, p = item["key"], item["p"]; discovery.remove(item)
            verdict, finding, extra = FINDINGS.get(p["path"], ("Passed", "Pass mark met; no scope change.", []))
            mark = (p.get("discovery") or {}).get("success", "")
            who = ", ".join(sorted(name[a] for a in p.get("accts", set()))[:3]) or "customers behind it"
            p["stories"] = list(p.get("stories") or []) + extra
            added = sum(x["weeks"] for x in extra)
            note = (f"Discovery {verdict.lower()} (designer, simulated in this prototype): tested with {who}. "
                    + (f"Pass mark set in advance: \"{mark}\" " if mark else "") + finding
                    + (f" Scope change: {len(extra)} {'story' if len(extra) == 1 else 'stories'} added, +{pl(added, 'engineer-week')}." if extra else ""))
            if added:                               # scope grew: re-cost on the new size, keep the approval-time payback on record
                title = next(t for t, c in CAT.items() if c[1] == p["path"])
                p.update(cost(p | {"title": title}, weeks=p["weeks"] + added))
                J.set_fields(key, weeks=p["weeks"], build=p["build"], upkeep=p["upkeep"], payback_now=p["payback_months"],
                             stories_total=sum(x["weeks"] for x in p["stories"]))
                note += f" Re-costed at {pl(p['weeks'], 'week')}: {usd(p['build'])} to build, payback now {p['payback_months']} months."
            J.comment(key, note, wk)
            J.set_fields(key, discovery_result=verdict, discovery_finding=finding, discovery_week=wk, discovery_pass_mark=mark)
            spawn_stories(J, key, p, wk, by="designer"); build_queue.append(key)
        for key in list(build_queue):            # approved work moves through Jira to production
            st = J.status(key)
            if st == "In Progress":                # two engineers burn down the stories in order
                done = build[key] = build.get(key, 0) + PARALLEL
                finish_stories(J, key, done, wk)
                if done < J.get_fields(key).get("weeks", 0): continue
            nxt = {"Approved": "In Progress", "Discovery": "In Progress", "In Progress": "In Review", "In Review": "Done"}[st]
            note = {"In Progress": f"Build started by product engineering: {pl(J.get_fields(key).get('weeks', 0), 'engineer-week')} of stories, two engineers.",
                    "In Review": "Code complete; pull request opened for review.",
                    "Done": (f"Deployed to production in release 2026.{wk}, behind a feature flag. Settling until {when(wk + SETTLE)}: "
                             "no new proposals on this code, and the outcome review then compares revenue, renewals and usage with the forecast.")}[nxt]
            move(J, key, nxt, wk, by="dev-team", note=note)
            if nxt == "Done": build_queue.remove(key); J.set_fields(key, done_week=wk)
        R = register(J); wl = {"week": wk, "shown": [], "filtered": [], "blocked": []}; log.append(wl)
        for p in (proposals(w, rnd) if w < 12 else []):
            p.update(cost(p))
            d = M.draft(p["path"], list(dict.fromkeys(p["evidence"])), bucket=p["bucket"],
                        want_stories=p["weeks"] >= EPIC_WEEKS, version=p.get("n_accounts", 0))
            g = guard(p["path"], d)
            if g != "ok": blocked += 1; wl["blocked"].append({"path": p["path"], "why": g}); continue
            p["title"], p["spec"], p["diff"], p["stories"] = d["title"], d["spec"], d["diff"], d.get("stories", [])
            p["discovery"] = d.get("discovery") if needs_discovery(p) else None
            p["drafted_by"] = d.get("by", "")
            total = sum(x["weeks"] for x in p["stories"])
            if total > p["weeks"] * 1.25:                         # trust the fuller breakdown, not the rule of thumb
                rules = p["weeks"]; p.update(cost(p | {"title": next(t for t, c in CAT.items() if c[1] == p["path"])}, weeks=total)); p["weeks_rules"] = rules
            p["diff_note"] = diff_check(p["path"], p["diff"])
            v = check(p, R) if use_register else "new"
            if v == "suppressed":
                last = [r for r in R if r["path"] == p["path"] or same_title(r["title"], p["title"])][-1]
                why = (f"settling: {last['key']} shipped in week {last['done_week']}; outcome review at {when(last['done_week'] + SETTLE)}"
                       if last.get("done_week") else f"matches {last['key']} ({last['status']} at ${last['usd']:,}); evidence now ${p['usd']:,}")
                wl["filtered"].append({"title": p["title"], "why": why})
                continue
            shown += 1; rep += p["title"] in seen; seen.add(p["title"])
            prior = [r for r in R if r["path"] == p["path"] or same_title(r["title"], p["title"])] if use_register else []
            if prior and v in ("merged", "resurfaced"):   # reopen the same ticket, don't file a duplicate
                key = prior[-1]["key"]
                J.update_description(key, describe(p))   # the ticket always shows the latest case
                J.set_priority(key, priority(p))
                if J.status(key) != "Proposed":
                    J.transition(key, "Proposed", wk, by="roadmap-bot",
                                 note=("Returned for a new decision. " if v == "resurfaced" else "Re-opened with more evidence. ") + delta(p, prior[-1]))
            else:
                key = J.create(p["title"], describe(p), ["ai-proposed", p["bucket"].lower().replace(" ", "-")],
                               {"code_path": p["path"], "usd_at_decision": p["usd"], "build": p["build"], "upkeep": p["upkeep"], "weeks": p["weeks"]}, wk,
                               issuetype="Epic" if p["weeks"] >= EPIC_WEEKS else "Story", priority=priority(p))
            d = simulated_approver(p)
            wl["shown"].append({k: p[k] for k in ("title", "bucket", "path", "spec", "diff", "build", "upkeep", "human", "usd", "value", "payback_months")} | {"n_accounts": p.get("n_accounts", 0)}
                               | {"evidence": list(dict.fromkeys(p["evidence"])), "verdict": v, "key": key, "decision": d})
            J.transition(key, d.capitalize(), wk, by="product-lead", note=reason(p, d))
            J.set_fields(key, usd_at_decision=p["usd"], accounts_at_decision=p.get("n_accounts", 0),
                         evidence_at_decision=list(dict.fromkeys(p["evidence"])), week_at_decision=wk,
                         first_week=J.get_fields(key).get("first_week", wk), bucket=p["bucket"], human=p["human"],
                         value=round(p["value"]), payback=p["payback_months"], build=p["build"], upkeep=p["upkeep"],
                         weeks=p["weeks"], weeks_rules=p.get("weeks_rules"), stories_total=sum(x["weeks"] for x in p.get("stories") or []),
                         spec=p.get("spec", ""), drafted_by=p.get("drafted_by", ""), title=p["title"], priority=priority(p), decision=d,
                         discovery_plan=p.get("discovery"))
            if d == "approved" and p.get("discovery") and not J.get_fields(key).get("discovery_result"):
                J.transition(key, "Discovery", wk, by="designer",
                             note=f"Discovery started: a designer tests the riskiest assumption with the customers behind it for {DISCOVERY_WEEKS} weeks. "
                                  f"Nothing is built and no stories are created until it passes. Assumption: {p['discovery']['hypothesis']}")
                discovery.append({"key": key, "p": p, "until": wk + DISCOVERY_WEEKS})
            elif d == "approved": spawn_stories(J, key, p, wk, by="product-lead"); build_queue.append(key)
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
                move(J, active["key"], "In Review", wk, by="platform-team", note="Design implemented; pull request opened for review."); active["left"] = 1
            elif active["left"] == 0:
                move(J, active["key"], "Done", wk, by="platform-team",
                     note=f"Deployed to production in release 2026.{wk}. Settling until {when(wk + SETTLE)}; the outcome review then checks the risk it was meant to remove.")
                J.set_fields(active["key"], done_week=wk); active = None
        if not active and queue:
            active = queue.pop(0); active["left"] = math.ceil(active["weeks"] / crew)
            move(J, active["key"], "In Progress", wk, by="platform-team", note="Build started by the platform team.")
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
                J.update_description(key, design_doc(p))
                J.set_fields(key, lane="Platform", weeks=p["weeks"], risk=p["risk"])
                verdict = f"upgraded {key}" if last["lane"] != "Platform" else "risk grew"
                J.transition(key, "Proposed", wk, by="roadmap-bot",
                             note=(f"Upgraded by the platform lane: the same code needs an architectural fix (risk {p['risk']}). "
                                   "The description now holds the design proposal." if verdict.startswith("upgraded")
                                   else f"Risk grew to {p['risk']}; returned for a new decision."))
            else:
                key = J.create(p["title"], design_doc(p), ["ai-proposed", "platform", "design-proposal"],
                               {"code_path": p["path"], "usd_at_decision": p["usd"], "build": p["build"], "upkeep": p["upkeep"],
                                "lane": "Platform", "weeks": p["weeks"], "risk": p["risk"]}, wk,
                               issuetype="Epic" if p["weeks"] >= EPIC_WEEKS else "Story", priority=priority(dict(p, lane="Platform")))
                verdict = "new"
            d, bump = engineering_lead(p, committed, queue)
            for q in bump:
                queue.remove(q); committed -= q["weeks"]
                J.transition(q["key"], "Parked", wk, by="engineering-lead",
                             note=f"Parked by engineering lead: bumped for {key}, which carries more risk ({p['risk']} against {q['risk']}).")
                bumped.append((wk, q["key"], key))
            J.transition(key, d.capitalize(), wk, by="engineering-lead",
                         note=(f"Approved by engineering lead: risk {p['risk']}; {p['weeks']} weeks fits the reserved platform budget "
                               f"({committed + p['weeks']:g} of {BUDGET:g} weeks committed)." if d == "approved" else
                               f"Parked by engineering lead: risk {p['risk']}, but {p['weeks']} weeks does not fit the reserved platform budget "
                               f"({committed:g} of {BUDGET:g} weeks committed) and nothing lower-risk can be bumped."))
            J.set_fields(key, bucket="Platform risk", first_week=J.get_fields(key).get("first_week", wk), week_at_decision=wk,
                         evidence_at_decision=p["evidence"], risk=p["risk"], human=p["human"], decision=d, title=p["title"],
                         spec=f"Options: {p['options']} Migration: {p['migration']}", drafted_by="design template (platform lane)",
                         priority=priority(dict(p, lane="Platform")), stories_total=sum(x["weeks"] for x in p.get("stories") or []))
            if d == "approved": spawn_stories(J, key, dict(p, bucket="Platform risk"), wk, by="engineering-lead")
            if d == "parked" and p["risk"] >= 9 and not J.get_fields(key).get("escalated"):
                # too big for the lane and too risky to wait: phase 1 now, the full fix escalated past the lane budget
                J.set_fields(key, escalated=True)
                J.comment(key, f"Escalated to CTO: risk {p['risk']} is too high to wait, and the full fix does not fit this quarter's "
                               "platform budget. Phase 1 (read replicas, 4 weeks) filed as a story under this epic to cut outage risk now.", wk)
                ph = J.create(f"Phase 1: {p['title'].lower()} (read replicas)",
                              f"Interim step from {key}: read replicas to take load off the primary database while the CTO decides on the full partition.\n\n"
                              f"*Estimate*: 4 engineer-weeks ($16,000)\n*Risk addressed*: {p['evidence'][0]}",
                              ["ai-proposed", "platform", "phase-1"], {"code_path": p["path"] + "#phase1", "usd_at_decision": p["usd"], "build": 4 * 4000,
                              "upkeep": 1600, "lane": "Platform", "weeks": 4, "risk": p["risk"], "parent": key,
                              "first_week": wk, "week_at_decision": wk, "bucket": "Platform risk", "evidence_at_decision": p["evidence"],
                              "human": p["human"], "title": f"Phase 1 of {key}", "spec": "Read replicas to take load off the primary database while the CTO decides on the full partition.",
                              "drafted_by": "design template (platform lane)", "priority": "High"}, wk,
                              issuetype="Story", parent=key if J.get_fields(key).get("type") == "Epic" else None, priority="High")
                d1, b1 = engineering_lead(dict(p, weeks=4), committed, queue)
                J.transition(ph, d1.capitalize(), wk, by="engineering-lead",
                             note=f"{'Approved' if d1 == 'approved' else 'Parked'} by engineering lead: phase 1 of {key}, 4 weeks.")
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

def summarize(log):
    f = [x for l in log for x in l.get("filtered", [])]
    return {"filtered": len(f), "settling": sum("settling" in x["why"] for x in f),
            "repeats_stopped": sum("settling" not in x["why"] for x in f),
            "shown": sum(len(l.get("shown", [])) for l in log), "platform": sum(len(l.get("platform", [])) for l in log)}

def export(J, summary=None):
    """Everything the dashboard shows, read back from Jira (or the mock), so every number traces to a ticket."""
    out = []
    for i in J.search("ai-proposed"):
        f = dict(i["fields"]); key = i["key"]
        kids = [{"key": c, "title": J.summary(c), "status": J.status(c), "weeks": J.get_fields(c).get("weeks", 0)} for c in f.get("children", [])]
        out.append({"key": key, "title": i["summary"], "status": i["status"], "type": f.get("type", "Story"),
                    "lane": f.get("lane", "Product"), "fields": f, "children": kids, "comments": J.comments(key)})
    return {"start": str(__import__("jira").START), "settle_weeks": SETTLE, "rate": RATE, "win": WIN, "weeks": 12 + RUNOUT,
            "summary": summary or {}, "tickets": out}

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
