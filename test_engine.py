from engine import same_title, check
def R(**k): return [dict(title="Supplier reminder automation", path="src/suppliers/requests.py", usd=60000, status="rejected", key="SW-1", **k)]
def test_title_match_synonyms(): assert same_title("Supplier chase emails", "Supplier reminder automation")
def test_unrelated_titles(): assert not same_title("Theme switcher", "Supplier reminder automation")
def test_same_path_new_name_is_repeat(): assert check(dict(title="Brand new name", path="src/suppliers/requests.py", usd=70000), R()) == "suppressed"
def test_same_title_other_path_is_repeat(): assert check(dict(title="Supplier chase emails", path="src/other.py", usd=70000), R()) == "suppressed"
def test_rejected_returns_on_money(): assert check(dict(title="x", path="src/suppliers/requests.py", usd=150000), R()) == "resurfaced"
def test_rejected_stays_below_bar(): assert check(dict(title="x", path="src/suppliers/requests.py", usd=139999), R()) == "suppressed"
def test_new_idea(): assert check(dict(title="Search by CAS number", path="src/search/cas.py", usd=0), R()) == "new"

from model import guard
def test_guard_blocks_pricing(): assert guard("src/pricing/plans.py", dict(title="x", diff="")).startswith("blocked")
def test_guard_blocks_stray_file(): assert guard("src/export/bulk.py", dict(title="x", diff="+++ b/src/auth/login.py\n")).startswith("blocked")
def test_guard_ok(): assert guard("src/export/bulk.py", dict(title="Chunked export", diff="+++ b/src/export/bulk.py\n")) == "ok"

from arch import engineering_lead, BUDGET
def P(w, r): return dict(weeks=w, risk=r)
def test_lead_approves_within_budget(): assert engineering_lead(P(5, 3), 0, []) == ("approved", [])
def test_lead_bumps_lower_risk_queued_work():
    q = [dict(key="SW-1", weeks=10, risk=4)]
    d, b = engineering_lead(P(10, 9), BUDGET - 5, q); assert d == "approved" and [x["key"] for x in b] == ["SW-1"]
def test_lead_never_bumps_equal_or_higher_risk():
    assert engineering_lead(P(10, 4), BUDGET - 5, [dict(key="SW-1", weeks=10, risk=6)]) == ("parked", [])
def test_lead_parks_when_bumping_is_not_enough():
    assert engineering_lead(P(30, 12), BUDGET - 5, [dict(key="SW-1", weeks=4, risk=3)]) == ("parked", [])

def test_platform_run_escalates_and_splits_database():
    import engine
    s, r, J, log = engine.run(True); engine.run_platform(J, log, True)
    db = [i for i in J.issues.values() if i["fields"]["code_path"] == "db/primary"][0]
    ph = [i for i in J.issues.values() if i["fields"].get("parent") == db["key"]]
    assert db["fields"].get("escalated") and ph and ph[0]["status"] in ("Approved", "In Progress", "In Review", "Done")
def test_platform_upgrades_product_ticket_instead_of_duplicating():
    import engine
    s, r, J, log = engine.run(True); engine.run_platform(J, log, True)
    assert not [i for i in J.issues.values() if i["summary"].startswith("Move bulk export")]
    assert J.issues["SW-202"]["fields"].get("lane") == "Platform"

from engine import simulated_approver
def test_broad_support_approved_below_dollar_bar():
    assert simulated_approver(dict(bucket="New revenue", usd=120000, n_accounts=4)) == "approved"
def test_broad_support_never_rejected():
    assert simulated_approver(dict(bucket="New revenue", usd=60000, n_accounts=3)) == "parked"
def test_one_big_deal_alone_not_enough():
    assert simulated_approver(dict(bucket="New revenue", usd=200000, n_accounts=1)) == "parked"

def test_rejected_returns_on_breadth():
    R2 = [dict(title="Supplier reminder automation", path="src/suppliers/requests.py", usd=60000, accts=1, status="rejected", key="SW-1")]
    assert check(dict(title="x", path="src/suppliers/requests.py", usd=70000, n_accounts=3), R2) == "resurfaced"

import engine as E
def _p(**k):
    p = dict(title="Automated supplier chase emails", evidence=["Salesforce: lost X"], usd=360150, n_accounts=6)
    p.update(k); p.update(E.cost(p)); return p
def test_cost_uses_story_total_when_far_above_estimate():
    p = _p(); assert p["weeks"] == 4
    p.update(E.cost(p, weeks=8.5)); assert p["build"] == 34000 and p["payback_months"] > 5
def test_severe_usage_only_is_parked_not_rejected():
    p = dict(bucket="Reduced churn", usd=0, n_accounts=0, evidence=["Pendo: bulk_export completes 30% for Enterprise"])
    assert E.simulated_approver(p) == "parked"
def test_mild_usage_only_is_still_rejected():
    p = dict(bucket="New revenue", usd=0, n_accounts=0, evidence=["Pendo: x completes 55% for Enterprise"])
    assert E.simulated_approver(p) == "rejected"
def test_diff_check_flags_inconsistent_header():
    assert E.diff_check("a.py", "--- a/a.py\n+++ b/a.py\n@@ -0,0 +1,3 @@\n+x").startswith("Inconsistent")
    assert E.diff_check("a.py", "--- /dev/null\n+++ b/a.py\n@@ -0,0 +1,3 @@\n+x") == ""
def test_plural():
    assert E.pl(1, "account") == "1 account" and E.pl(6, "account") == "6 accounts" and E.pl(1.5, "wk") == "1.5 wks"

def _run():
    s, r, J, log = E.run(True); E.run_platform(J, log, True); return J
def test_no_stories_before_discovery_passes():
    J = _run()
    sup = [i for i in J.issues.values() if i["summary"].startswith("Automated supplier")][0]
    disc = [h for h in sup["history"] if h[2] == "Discovery"][0][0]
    kids = [J.issues[k] for k in sup["fields"]["children"]]
    assert kids and all(k["history"][0][0] >= disc + E.DISCOVERY_WEEKS for k in kids)
def test_discovery_can_change_scope():
    J = _run()
    sup = [i for i in J.issues.values() if i["summary"].startswith("Automated supplier")][0]
    titles = [J.issues[k]["summary"] for k in sup["fields"]["children"]]
    assert "Supplier upload link for returned sheets" in titles and sup["fields"]["discovery_result"] == "Passed with changes"
def test_platform_and_tech_debt_skip_discovery():
    J = _run()
    for i in J.issues.values():
        if i["fields"].get("lane") == "Platform" or i["fields"].get("bucket") == "Tech debt":
            assert all(h[2] != "Discovery" for h in i["history"])
def test_build_time_follows_story_weeks():
    J = _run()
    b = [i for i in J.issues.values() if i["summary"].startswith("Chunked bulk")][0]
    start = [h[0] for h in b["history"] if h[2] == "In Progress"][0]; rev = [h[0] for h in b["history"] if h[2] == "In Review"][0]
    assert rev - start >= b["fields"]["weeks"] / E.PARALLEL - 1
