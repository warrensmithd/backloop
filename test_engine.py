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
