"""The model's job, and only its job: write the ticket title, a short spec and a draft code change
from evidence that code has already gathered. It never sets the bucket, the money or the decision.
MODEL=mock (default, offline) or MODEL=claude (needs ANTHROPIC_API_KEY)."""
import os, json, re
PROTECTED = ("src/billing/", "src/pricing/", "src/auth/", "src/permissions/", "infra/secrets")

SCRIPTED = {
 "src/export/bulk.py": ("Chunked bulk export for large libraries",
    "Export in 500-sheet chunks with progress so Enterprise exports stop failing at step 3.",
    "- rows = export_all(library)\n+ for chunk in batched(library, 500):\n+     write_chunk(job, chunk)\n+     job.progress = chunk.index"),
 "src/suppliers/requests.py": ("Automated supplier chase emails",
    "Weekly reminders to suppliers with overdue sheets; flagged cases queue for compliance review.",
    "+ @weekly\n+ def chase_overdue():\n+     for req in overdue(days=14):\n+         queue_for_review(req) if req.flagged else send_reminder(req.supplier)"),
 "src/audit/log.py": ("Change history for every sheet", "Record who changed what on each sheet, and when.",
    "+ class SheetChange(Model):\n+     sheet_id, user, field, old, new, at"),
 "src/export/queue.py": ("Refactor export job queue", "Replace the 2-thread pool with a retrying job queue.",
    "- queue = ThreadPool(2)\n+ queue = JobQueue(retry=3, timeout=900)"),
 "src/ui/theme.ts": ("Theme switcher", "Add a light and dark theme toggle.", "+ export const themes = ['light', 'dark']"),
}

# Offline story breakdowns for epics: (title, engineer-weeks). A live model writes its own.
# Offline discovery plans for epics: what a designer should test before anything is built.
DISCOVERY = {
 "src/suppliers/requests.py": {"hypothesis": "Compliance teams will let Sheetwise chase suppliers for them if they can see and stop every request.",
                               "test": "Clickable prototype of the request queue and reminder settings, walked through with three of the accounts behind it.",
                               "success": "Two of three would switch on automated chasing for their own suppliers."},
 "src/export/bulk.py": {"hypothesis": "Enterprise admins prefer a partial export with a failure report to an all-or-nothing export.",
                        "test": "Prototype of the progress and failure report, reviewed with the admins at the renewal-risk accounts.",
                        "success": "Both accounts say a partial export with a report would unblock their audit."},
 "src/audit/log.py": {"hypothesis": "Auditors need who changed a sheet and when, not a full field-by-field diff.",
                      "test": "Paper prototype of the history view with two customers' quality leads.",
                      "success": "Both can answer an auditor's question from the view in under a minute."},
}

STORIES = {
 "src/export/bulk.py": [("Diagnose export failures from logs and Pendo sessions", 1), ("Chunked export job with retries", 2),
                        ("Progress and resume for long exports", 1.5), ("Per-document failure report", 1), ("Load test at 10,000 sheets", 0.5)],
 "src/suppliers/requests.py": [("Supplier contacts and request queue", 1), ("Request emails and sending service", 1),
                               ("Overdue reminders and escalation rules", 1), ("Compliance review queue for flagged requests", 0.5),
                               ("Intake: attach returned SDS to the library", 1.5)],
 "src/audit/log.py": [("Capture every field change on a sheet", 2), ("History view per sheet", 2),
                      ("Approver sign-off record", 2), ("Audit export report", 2)],
}

class MockModel:
    name = "offline mock"
    def draft(self, path, evidence, context="", bucket="", want_stories=False, version=0):
        if path in SCRIPTED:
            d = dict(zip(("title", "spec", "diff"), SCRIPTED[path])); d["by"] = "offline script (no model)"
            if want_stories:
                d["stories"] = [{"title": t, "weeks": w} for t, w in STORIES.get(path, [])]
                if path in DISCOVERY: d["discovery"] = dict(DISCOVERY[path])
            return d
        area = path.strip("/").split("/")[-1].replace("_", " ")
        return dict(title=f"Investigate {area}", spec=f"Evidence points at {area}; scope a fix.", diff="", by="offline script (no model)")

class ClaudeModel:
    name = "Claude"
    def __init__(self, model=None):
        import anthropic; self.c = anthropic.Anthropic(); self.m = model or os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5"); self.cache = {}; self.usage = []
    def draft(self, path, evidence, context="", bucket="", want_stories=False, version=0):
        """One draft per idea, redrafted when its support changes (version = customers behind it)."""
        k = (path, version // 2)                                    # redraft only when support moves by 2+ customers
        if ("__stop__", 0) in self.cache:
            d = MockModel().draft(path, evidence, context, bucket, want_stories); d["by"] = "offline script, because the model account is out of credit"; return d
        if k not in self.cache: self.cache[k] = self._draft(path, evidence, context, bucket, want_stories)
        return self.cache[k]

    def _draft(self, path, evidence, context="", bucket="", want_stories=False):
        kind = (f"\nWork type, set by the roadmap rules and not yours to change: {bucket}. Title it as that kind of work: "
                "tech debt reads as internal engineering, metric only reads as a cosmetic tweak. "
                "Do not put the work type itself in the title; the ticket already carries it as a label. "
                "Do not make it sound bigger than the evidence.") if bucket else ""
        prompt = (f"You are drafting a Jira story for Sheetwise, a safety data sheet library.\n"
                  f"Code area: {path}\nCurrent code:\n{context or '(not provided)'}\nEvidence:\n"
                  + "\n".join(f"- {e}" for e in evidence) + kind +
                  "\n\nReturn JSON only: {\"title\": short feature name as a PM would write it, "
                  "\"spec\": two or three sentences on the problem and the approach, \"diff\": a minimal unified diff for that file, under 40 lines"
                  + (", \"stories\": the 3 to 6 stories this work really needs, each {\"title\": under 60 characters, \"detail\": one sentence of scope, \"weeks\": engineer-weeks as a number}, "
                     "covering every moving part (data, workflow, notifications, review, edge cases), not only the code in this file, "
                     "and \"discovery\": {\"hypothesis\": the riskiest assumption about whether customers want and can use this, "
                     "\"test\": a cheap prototype or test a designer could run with the customers behind it in two weeks, "
                     "\"success\": what result would justify building it}" if want_stories else "")
                  + "}. Do not quote counts of deals, accounts or dollars in the title or spec: the ticket lists the evidence separately. "
                  "Do not estimate cost, value or priority.")
        try:
            r = self.c.messages.create(model=self.m, max_tokens=4000, messages=[{"role": "user", "content": prompt}])
            u = getattr(r, "usage", None)
            self.usage.append({"path": path, "model": self.m, "input_tokens": getattr(u, "input_tokens", 0), "output_tokens": getattr(u, "output_tokens", 0)})
            t = "".join(getattr(b, "text", "") for b in r.content if getattr(b, "type", "") == "text")
            mt = re.search(r"\{.*\}", t, re.S)
            if not mt: raise ValueError(f"no JSON in reply (stop reason: {r.stop_reason}); starts: {t[:80]!r}")
            d = json.loads(mt.group(0))
            if not all(isinstance(d.get(k), str) for k in ("title", "spec", "diff")): raise ValueError("missing fields")
            if want_stories:
                s = d.get("stories")
                if not isinstance(s, list) or not s: raise ValueError("no story breakdown")
                short = lambda t: t if len(t) <= 80 else t[:80].rsplit(" ", 1)[0] + "..."
                d["stories"] = [{"title": short(str(x["title"])), "detail": str(x.get("detail", ""))[:400], "weeks": float(x["weeks"])} for x in s[:8]]
                dz = d.get("discovery")
                d["discovery"] = {k: str(dz.get(k, ""))[:400] for k in ("hypothesis", "test", "success")} if isinstance(dz, dict) else None
            d["by"] = self.m
            print(f"  drafted by {self.m}: {d['title']}")
            return d
        except Exception as e:                       # one bad reply should not stop a 12-week run
            print(f"  model draft failed for {path}: {type(e).__name__}: {str(e)[:160]}; using the scripted draft")
            d = MockModel().draft(path, evidence, context, bucket, want_stories)
            d["by"] = f"offline script, because the model call failed ({type(e).__name__})"
            if "credit balance" in str(e): self.cache[("__stop__", 0)] = True   # stop calling once credit is gone
            return d

def get_model():
    return ClaudeModel() if os.environ.get("MODEL") == "claude" else MockModel()

def guard(path, draft):
    """Code's job: block anything touching protected areas, and any diff aimed at another file."""
    if path.startswith(PROTECTED): return "blocked: protected area"
    for f in re.findall(r"^(?:\+\+\+|---) (?:[ab]/)?(\S+)", draft.get("diff", ""), re.M):
        if f != path and f != "/dev/null": return f"blocked: diff touches {f}"
    if not draft.get("title") or len(draft["title"]) > 80: return "blocked: bad title"
    return "ok"
