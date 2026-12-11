"""Run backloop against a real Jira Cloud site and, optionally, a live model.

    python run_live.py check    # credentials, project, issue type and statuses
    python run_live.py seed     # load the synthetic Kestrel backlog (13 issues) so the board looks real
    python run_live.py run      # 12 simulated weeks, both lanes, filed and moved in Jira
    python run_live.py export   # read the board back into data/export.json for the dashboard
    python run_live.py reset    # delete every issue this tool created (asks first)

Settings come from the environment or a .env file in this folder (never committed):
    JIRA_URL=https://yoursite.atlassian.net
    JIRA_EMAIL=you@example.com
    JIRA_TOKEN=your-api-token
    JIRA_PROJECT=SW
    MODEL=claude                  # optional; leave out for the offline scripted drafts
    ANTHROPIC_API_KEY=sk-...      # only if MODEL=claude
"""
import csv, os, sys
from pathlib import Path
HERE = Path(__file__).parent
NEEDED = ["Proposed", "Approved", "Rejected", "Parked", "In Progress", "In Review", "Done"]

def load_env():
    f = HERE / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1); os.environ.setdefault(k.strip(), v.strip().strip('"'))

def jira():
    from jira import RealJira
    missing = [k for k in ("JIRA_URL", "JIRA_EMAIL", "JIRA_TOKEN", "JIRA_PROJECT") if not os.environ.get(k)]
    if missing: sys.exit(f"Missing settings: {', '.join(missing)}. Put them in .env (see the top of this file).")
    return RealJira()

def check(J):
    me = J._r("GET", "myself"); print(f"Signed in as {me.get('displayName')} ({me.get('emailAddress', 'email hidden')})")
    p = J._r("GET", f"project/{J.project}"); print(f"Project {p['key']}: {p['name']} ({p.get('style', 'unknown')}-managed)")
    types = J._r("GET", f"project/{J.project}/statuses")
    story = [t for t in types if t["name"] == "Story"]
    epic = [t for t in types if t["name"] == "Epic"]
    print("Epics:", "available, statuses " + ", ".join(s["name"] for s in epic[0]["statuses"]) if epic else
          "not available in this project; large ideas will be filed as stories with their planned stories listed")
    J._epic_ok = bool(epic)
    if not story: sys.exit("No 'Story' issue type in this project. Use the Scrum template, or add Story under Project settings > Work types.")
    have = {s["name"] for s in story[0]["statuses"]}
    want = {J.MAP.get(n, n) for n in NEEDED}
    gaps = sorted(want - have, key=str.lower)
    print("Story statuses:", ", ".join(sorted(have)))
    if "Discovery" not in have | {s["name"] for s in (epic[0]["statuses"] if epic else [])}:
        print("Tip: add a Discovery column to the board so epics show the discovery gate; decisions are recorded on the ticket either way.")
    print("All needed statuses present." if not gaps else "Missing statuses: " + ", ".join(gaps) + "\nAdd them as board columns, or map your names in RealJira.MAP in jira.py.")
    return not gaps

def seed(J):
    if J.search("kestrel-seed"): return print("Backlog already seeded; skipping.")
    for row in csv.DictReader(open(HERE / "data" / "jira_issues.csv")):
        key = J._r("POST", "issue", json={"fields": {"project": {"key": J.project}, "issuetype": {"name": "Story"},
              "summary": row["summary"], "labels": ["kestrel-seed", row["labels"]],
              "description": J._adf(f"Synthetic backlog item. Linked customer requests: {row['linked_requests']}. Original key {row['key']}.")}})["key"]
        J._r("PUT", f"issue/{key}/properties/backloop", json={"code_path": "", "usd_at_decision": 0, "seed": True})
        print("created", key, row["summary"])

def run(J):
    import engine
    s, r, _, log = engine.run(True, jira=J)
    ps, used, bumped = engine.run_platform(J, log, True)
    import json as _j; (HERE / "data" / "run_summary.json").write_text(_j.dumps(engine.summarize(log)))
    import json
    usage = getattr(engine.LAST_MODEL, "usage", [])
    (HERE / "data" / "usage.json").write_text(json.dumps({"calls": usage}, indent=1))
    if usage: print(f"Model calls: {len(usage)}; tokens in {sum(u['input_tokens'] for u in usage):,}, out {sum(u['output_tokens'] for u in usage):,} (saved to data/usage.json)")
    print(f"Product lane: {s} proposals to the approver, {r} repeats. Platform lane: {ps} decisions, {used} engineer-weeks committed.")
    print(f"Open {os.environ['JIRA_URL'].rstrip('/')}/jira/software/projects/{J.project}/issues/?jql=labels%3Dai-proposed")

def export(J):
    import json, engine
    sp = HERE / "data" / "run_summary.json"
    data = engine.export(J, json.loads(sp.read_text()) if sp.exists() else None)
    (HERE / "data" / "export.json").write_text(json.dumps(data, indent=1))
    print(f"Exported {len(data['tickets'])} tickets to data/export.json. Next: python3 make_dashboard.py")

def reset(J):
    mine = J.search("ai-proposed-child") + J.search("ai-proposed") + J.search("kestrel-seed")   # stories before their epics
    if input(f"Delete {len(mine)} issues created by backloop in {J.project}? Type yes: ").strip() != "yes": return print("Nothing deleted.")
    for i in mine: J._r("DELETE", f"issue/{i['key']}"); print("deleted", i["key"])

if __name__ == "__main__":
    load_env(); cmd = (sys.argv[1:] or ["check"])[0]; J = jira()
    {"check": check, "seed": seed, "run": lambda J: check(J) and run(J), "reset": reset, "export": export}[cmd](J)
