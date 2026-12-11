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
