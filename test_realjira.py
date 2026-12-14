"""Runs the whole engine through RealJira against an in-memory stand-in for Jira's REST API,
so the live adapter's code paths are exercised without a real site."""
import re
import jira as jmod

class FakeJira:
    STATUSES = ["Proposed", "Approved", "Rejected", "Parked", "In Progress", "In Review", "Done"]
    def __init__(self, lag=0): self.n, self.issues, self.props, self.comments, self.lag, self.calls, self.born = 0, {}, {}, {}, lag, 0, {}
    def handle(self, m, path, json=None, **k):
        self.calls += 1
        if m == "POST" and path == "issue":
            self.n += 1; key = f"SW-{self.n}"; f = json["fields"]
            self.born[key] = self.calls
            self.issues[key] = {"summary": f["summary"], "labels": f["labels"], "status": "Proposed",
                                "type": f["issuetype"]["name"], "parent": f.get("parent", {}).get("key"), "priority": f.get("priority", {}).get("name")}
            return {"key": key}
        if mt := re.fullmatch(r"issue/(SW-\d+)/properties/backloop", path):
            if m == "PUT": self.props[mt[1]] = json; return None
            if mt[1] not in self.props: raise KeyError("404")
            return {"value": dict(self.props[mt[1]])}
        if mt := re.fullmatch(r"issue/(SW-\d+)/transitions", path):
            if m == "GET": return {"transitions": [{"id": s, "to": {"name": s}} for s in self.STATUSES]}
            self.issues[mt[1]]["status"] = json["transition"]["id"]; return None
        if mt := re.fullmatch(r"issue/(SW-\d+)\?fields=status", path):
            return {"fields": {"status": {"name": self.issues[mt[1]]["status"]}}}
        if mt := re.fullmatch(r"issue/(SW-\d+)/comment(\?.*)?", path):
            if m == "GET": return {"comments": [{"body": b} for b in self.comments.get(mt[1], [])]}
            self.comments.setdefault(mt[1], []).append(json["body"]); return None
        if mt := re.fullmatch(r"issue/(SW-\d+)\?fields=summary,status,labels", path):
            i = self.issues[mt[1]]; return {"fields": {"summary": i["summary"], "labels": i["labels"], "status": {"name": i["status"]}}}
        if mt := re.fullmatch(r"issue/(SW-\d+)\?fields=summary", path):
            return {"fields": {"summary": self.issues[mt[1]]["summary"]}}
        if (mt := re.fullmatch(r"issue/(SW-\d+)", path)) and m == "PUT":
            fl = json["fields"]
            if "description" in fl: self.issues[mt[1]]["description"] = fl["description"]; self.desc_updates = getattr(self, "desc_updates", 0) + 1
            if "priority" in fl: self.issues[mt[1]]["priority"] = fl["priority"]["name"]
            return None
        if path == "search/jql":
            lab = re.search(r'labels = "([^"]+)"', json["jql"])[1]
            return {"issues": [{"key": k, "fields": {"summary": v["summary"], "labels": v["labels"], "status": {"name": v["status"]}}}
                               for k, v in self.issues.items() if lab in v["labels"] and self.calls - self.born[k] > self.lag]}
        raise AssertionError(f"unexpected call {m} {path}")

def test_engine_runs_through_real_adapter():
    import engine
    fake = FakeJira(); J = jmod.RealJira.__new__(jmod.RealJira); J.project = "SW"; J._r = fake.handle
    s, r, _, log = engine.run(True, jira=J); engine.run_platform(J, log, True)
    real = sorted((v["summary"], v["status"]) for v in fake.issues.values())
    s2, r2, M, log2 = engine.run(True); engine.run_platform(M, log2, True)
    mock = sorted((i["summary"], i["status"]) for i in M.issues.values())
    assert real == mock and fake.comments and getattr(fake, 'desc_updates', 0) > 0
    epics = {k for k, v in fake.issues.items() if v["type"] == "Epic"}
    kids = [v for v in fake.issues.values() if v["parent"]]
    assert epics and kids and all(v["parent"] in epics for v in kids)
    assert {"High", "Low", "Medium"} <= {v["priority"] for v in fake.issues.values()}
    ex = engine.export(J)
    sup = [x for x in ex["tickets"] if x["fields"].get("bucket") == "New revenue"][0]
    assert sup["children"] and any(c.startswith("Week ") for c in sup["comments"]) and sup["fields"]["value"] > 0


def test_no_duplicates_when_jira_search_lags():
    """Jira Cloud search is eventually consistent. With search hiding every ticket for its first 400 API calls,
    the run must still file exactly what the mock does: the register reads its own writes."""
    import engine
    fake = FakeJira(lag=400); J = jmod.RealJira.__new__(jmod.RealJira); J.project = "SW"; J._r = fake.handle
    s, r, _, log = engine.run(True, jira=J); engine.run_platform(J, log, True)
    s2, r2, M, log2 = engine.run(True); engine.run_platform(M, log2, True)
    assert sorted(v["summary"] for v in fake.issues.values()) == sorted(i["summary"] for i in M.issues.values())
